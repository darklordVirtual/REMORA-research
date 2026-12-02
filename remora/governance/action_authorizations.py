# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Whether one exact action is signed for, worked out by REMORA itself.

REMORA's implementation of the rule for signed authorizations of exact
actions that Agentic-Datacenter publishes under the MIT licence
(``docs/reference/action-authorizations.md`` in agentic-datacenter, ADR 0049,
with its test vectors). A mandate says what a principal may do for a while.
Some sites ask for more before a step: a person signs that one agent may take
one exact action, with these arguments, until a given moment, once.

An authorization **holds** for a step when:

1. Its ``id`` is the content address of its body, it names a signer the site
   lists, it is signed with that signer's key, and the Ed25519 signature
   verifies.
2. It is for this principal, this contract and these arguments: the same in
   canonical JSON, no more and no fewer.
3. It was issued no later than now, and now is before its ``expires_at_ms``.
4. It has not been used: the site has not carried out an action under it.

An authorization that does not hold neither gives nor takes away. The answer
is never more than the authorizations show: nothing presented means not
authorized, and a check that cannot be made (a missing ``cryptography``
package, say) is refused, never passed.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

SCHEMA = "agentic_datacenter.action_authorization/1"
#: The signed fields, which are also what the ``id`` addresses.
BODY = (
    "schema", "principal", "contract_id", "arguments", "signer", "issued_at_ms",
    "expires_at_ms", "reason",
)  # fmt: skip
#: Why an authorization does not let a step run, in the order they are tried.
WHY = ("not_signed", "no_standing", "other_action", "not_yet", "expired", "used")
#: What is said when nothing at all was presented for the step.
NONE_PRESENTED = "none_presented"

Authorization = Mapping[str, Any]
Signer = Mapping[str, Any]


class ActionAuthorizationCheckError(RuntimeError):
    """The check cannot be made here: the ``cryptography`` package is not installed."""


@dataclass(frozen=True)
class ActionAuthorizationFinding:
    """What the authorizations presented show about one exact step.

    Attributes:
        authorized: An authorization holds for the step now.
        authorization_id: The ``id`` of the one that holds; empty when none does.
        why_not: Why none does: one of :data:`WHY`, the nearest any came, or
            :data:`NONE_PRESENTED`. Empty when one holds.
    """

    authorized: bool
    authorization_id: str
    why_not: str


def _numbers_as_in_rfc_8785(value: Any) -> Any:
    """Return *value* with each number as RFC 8785 writes it, so every language agrees.

    A number with no fraction is written as an integer (``21.0`` as ``21``),
    as JavaScript writes it. One that JavaScript would write with an exponent
    is refused: no step of a contract needs one.

    Raises:
        ValueError: If a number is not finite or would need an exponent, or a
            value is not JSON.
    """
    if isinstance(value, bool) or value is None or isinstance(value, str | int):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("a number in an authorization is finite")
        if value != 0 and not 1e-6 <= abs(value) < 1e21:
            raise ValueError(f"{value!r} would be written with an exponent")
        return int(value) if value.is_integer() else value
    if isinstance(value, list | tuple):
        return [_numbers_as_in_rfc_8785(v) for v in value]
    if isinstance(value, Mapping):
        return {str(k): _numbers_as_in_rfc_8785(v) for k, v in value.items()}
    raise ValueError(f"{type(value).__name__} is not JSON")


def canonical(value: Any) -> bytes:
    """Return *value* as the rule's canonical JSON: RFC 8785 for these values.

    Keys sorted, no whitespace, UTF-8, characters outside ASCII as they are,
    and numbers as RFC 8785 writes them.
    """
    return json.dumps(
        _numbers_as_in_rfc_8785(value), sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")  # fmt: skip


def signed_bytes(authorization: Authorization) -> bytes:
    """Return the bytes that are signed and addressed: the body in canonical JSON."""
    return canonical({name: authorization.get(name) for name in BODY})


def authorization_id(authorization: Authorization) -> str:
    """Return the content address of *authorization*: SHA-256 over its body."""
    return "sha256:" + hashlib.sha256(signed_bytes(authorization)).hexdigest()


def _verify_ed25519(public_key: bytes, signature: bytes, message: bytes) -> bool:
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise ActionAuthorizationCheckError(
            "signed authorizations of actions are checked with the cryptography package"
            " (pip install 'remora[security]'); without it no step is authorized"
        ) from exc
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


def _verifies(authorization: Authorization, signers: Sequence[Signer]) -> bool | None:
    """True when signed as it reads; False when not; None when the signer is not listed."""
    signature = authorization.get("signature")
    if not isinstance(signature, Mapping) or signature.get("alg") != "Ed25519":
        return False
    try:
        if authorization.get("id") != authorization_id(authorization):
            return False
    except (TypeError, ValueError):
        return False
    signer = next(
        (s for s in signers if s.get("name") == authorization.get("signer")), None
    )
    if signer is None:
        return None
    if signature.get("key_id") != signer.get("key_id"):
        return False
    try:
        public = base64.b64decode(str(signer["public_key"]), validate=True)
        value = base64.b64decode(str(signature.get("value")), validate=True)
    except (KeyError, ValueError):
        return False
    return _verify_ed25519(public, value, signed_bytes(authorization))


def why_not(
    authorization: Authorization,
    signers: Sequence[Signer],
    principal: str,
    contract_id: str,
    arguments: Mapping[str, Any],
    now_ms: int,
    used: Sequence[str] = (),
) -> str:
    """Return why *authorization* does not let this step run (:data:`WHY`); empty if it does.

    Raises:
        ActionAuthorizationCheckError: If signatures cannot be checked here.
    """
    if authorization.get("schema") != SCHEMA:
        return "not_signed"
    verified = _verifies(authorization, signers)
    if verified is False:
        return "not_signed"
    if verified is None:
        return "no_standing"
    if not _for_this_step(authorization, principal, contract_id, arguments):
        return "other_action"
    issued, expires = (
        authorization.get("issued_at_ms"),
        authorization.get("expires_at_ms"),
    )
    if type(issued) is not int or type(expires) is not int:
        return "not_signed"
    if issued > now_ms:
        return "not_yet"
    if now_ms >= expires:
        return "expired"
    if authorization.get("id") in used:
        return "used"
    return ""


def _for_this_step(
    authorization: Authorization,
    principal: str,
    contract_id: str,
    arguments: Mapping[str, Any],
) -> bool:
    """Whether *authorization* reads as one for this step, whether or not it holds."""
    try:
        same = canonical(authorization.get("arguments")) == canonical(dict(arguments))
    except (TypeError, ValueError):
        return False
    return (
        same
        and authorization.get("principal") == principal
        and authorization.get("contract_id") == contract_id
    )


def evaluate_action_authorization(
    authorizations: Sequence[Authorization],
    signers: Sequence[Signer],
    principal: str,
    contract_id: str,
    arguments: Mapping[str, Any],
    now_ms: int,
    used: Sequence[str] = (),
) -> ActionAuthorizationFinding:
    """Return whether an authorization presented holds for this exact step now.

    The first that holds, in the order given. When none does, the reason is
    the nearest any came, of those that read as for this step (the latest in
    :data:`WHY`); ``other_action`` when none reads as for it;
    :data:`NONE_PRESENTED` when nothing was presented.

    Raises:
        ActionAuthorizationCheckError: If signatures cannot be checked here.
    """
    nearest = -1
    for authorization in authorizations:
        if not _for_this_step(authorization, principal, contract_id, arguments):
            continue
        why = why_not(
            authorization, signers, principal, contract_id, arguments, now_ms, used
        )
        if not why:
            return ActionAuthorizationFinding(True, str(authorization["id"]), "")
        nearest = max(nearest, WHY.index(why))
    if nearest >= 0:
        return ActionAuthorizationFinding(False, "", WHY[nearest])
    return ActionAuthorizationFinding(
        False, "", "other_action" if authorizations else NONE_PRESENTED
    )
