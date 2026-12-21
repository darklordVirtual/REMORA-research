# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Who may act, worked out by REMORA from signed mandate statements.

REMORA's implementation of the rule for signed mandate statements that
Agentic-Datacenter publishes under the MIT licence
(``docs/reference/mandate-statements.md`` in agentic-datacenter, with its test
vectors). A site states who holds which mandate as a chain of Ed25519-signed
statements; REMORA checks the signatures and works out, from the statements
that count, whether a principal holds a mandate for an action now.

Three steps. A statement counts when its content address, its signature, its
issuer's key and the key's validity at issue and at first sight all check out,
and it is either a delegation or from an issuer trusted to give a mandate of
its own. The statements that count for one principal must form one chain. The
last of the chain decides: the principal holds what it lists until it expires,
and a delegation holds only while whoever passed it on holds the contract too.

A site declares how a delegation is read:

- ``holdings``: a delegation holds while its issuer holds the contract now.
- ``grant_bound``: it holds only while the grant its issuer held when it was
  issued is still the issuer's last statement, and only if it lists nothing
  that grant did not list. A delegation wider than its grant gives nothing.

The answer is never more than the statements show. Nothing established means
no authority; a check that cannot be made (a missing ``cryptography`` package,
say) is refused, never passed.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

SCHEMA = "agentic_datacenter.mandate/2"
#: The fields that are signed and content-addressed, in no particular order.
SIGNED_FIELDS = (
    "schema", "principal", "contracts", "issuer", "issued_at_ms", "expires_at_ms",
    "supersedes", "delegation", "reason",
)  # fmt: skip
#: Links of delegation followed before authority is not established.
MAX_DEPTH = 8
HOLDINGS, GRANT_BOUND = "holdings", "grant_bound"
MODELS = (HOLDINGS, GRANT_BOUND)

Statement = Mapping[str, Any]
Issuer = Mapping[str, Any]


class MandateCheckError(RuntimeError):
    """The check cannot be made here: the ``cryptography`` package is not installed."""


@dataclass(frozen=True)
class MandateFinding:
    """What a set of statements establishes for one principal and one contract.

    Attributes:
        established: The statements that count form one chain, for the
            principal and for everyone its mandate was passed on from.
        holds: The principal holds a mandate for the contract now.
        kind: Without a mandate: ``ended`` when it was once held,
            ``never_held`` when it was not, ``unbound`` when, under
            ``grant_bound``, a delegation is not under its grant. The local
            ``non_transferable`` result means an upstream grant is restricted
            to its holder by the site. Empty when it
            holds or nothing is established.
    """

    established: bool
    holds: bool
    kind: str = ""


def signed_bytes(statement: Statement) -> bytes:
    """Return the bytes that are signed and content-addressed: the body as canonical JSON.

    Keys sorted, no whitespace, UTF-8, characters outside ASCII written as they
    are. For a body of strings, integers, booleans, null and lists of strings
    this is what RFC 8785 gives.
    """
    body = {name: statement.get(name) for name in SIGNED_FIELDS}
    return json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _verify_ed25519(public_key: bytes, signature: bytes, message: bytes) -> bool:
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise MandateCheckError(
            "verifying a mandate statement needs the cryptography package "
            "(pip install 'remora-assurance[security]')"
        ) from exc
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


def _well_formed(statement: Statement) -> bool:
    contracts = statement.get("contracts")
    expires = statement.get("expires_at_ms")
    supersedes = statement.get("supersedes")
    return (
        statement.get("schema") == SCHEMA
        and isinstance(contracts, list)
        and all(isinstance(c, str) for c in contracts)
        and type(statement.get("issued_at_ms")) is int
        and (expires is None or type(expires) is int)
        and type(statement.get("delegation")) is bool
        and type(statement.get("issuer")) is str
        and type(statement.get("reason")) is str
        and (supersedes is None or type(supersedes) is str)
    )


def counts(
    statement: Statement,
    issuers: Sequence[Issuer],
    now_ms: int,
    first_seen: Mapping[str, int] | None = None,
) -> bool:
    """Rule 1: whether *statement* counts. One that does not is ignored.

    *first_seen* is when the site first saw each statement, by ``id``. The site
    keeps it, not the issuer, so a statement cannot be dated back past it.
    """
    if not _well_formed(statement):
        return False
    try:
        address = "sha256:" + hashlib.sha256(signed_bytes(statement)).hexdigest()
    except (TypeError, ValueError):
        return False
    if statement.get("id") != address:
        return False
    signature = statement.get("signature")
    if not isinstance(signature, Mapping) or signature.get("alg") != "Ed25519":
        return False
    key = next(
        (
            i
            for i in issuers
            if i.get("name") == statement.get("issuer")
            and i.get("key_id") == signature.get("key_id")
        ),
        None,
    )
    if key is None:
        return False
    try:
        public = base64.b64decode(str(key["public_key"]), validate=True)
        value = base64.b64decode(str(signature.get("value")), validate=True)
    except (KeyError, ValueError):
        return False
    if not _verify_ed25519(public, value, signed_bytes(statement)):
        return False
    issued = int(statement["issued_at_ms"])
    valid_from, valid_until = key.get("valid_from_ms"), key.get("valid_until_ms")
    if type(valid_from) is not int or issued < valid_from:
        return False
    if valid_until is not None and (
        type(valid_until) is not int or issued >= valid_until
    ):
        return False
    if first_seen is not None:
        seen = first_seen.get(str(statement["id"]))
        if seen is None or seen < issued or seen > now_ms:
            return False
        if valid_until is not None and seen >= valid_until:
            return False
    # Only an issuer the site trusts gives a mandate of its own; anyone else
    # can only pass on what they hold, and must say so.
    if not statement["delegation"] and key.get("root") is not True:
        return False
    return issued <= now_ms


def chain_of(
    statements: Sequence[Statement],
    issuers: Sequence[Issuer],
    principal: str,
    now_ms: int,
    first_seen: Mapping[str, int] | None = None,
) -> list[Statement] | None:
    """Rule 2: the statements that count for *principal*, oldest first; None if not one chain."""
    counted = {
        str(s["id"]): s
        for s in statements
        if s.get("principal") == principal and counts(s, issuers, now_ms, first_seen)
    }
    roots = [s for s in counted.values() if s.get("supersedes") is None]
    followers: dict[str, Statement] = {}
    for statement in counted.values():
        earlier = statement.get("supersedes")
        if earlier is None:
            continue
        if earlier not in counted or earlier in followers:
            return None  # follows something that does not count, or a fork
        followers[str(earlier)] = statement
    if len(roots) != 1:
        return None
    chain = [roots[0]]
    while str(chain[-1]["id"]) in followers:
        chain.append(followers[str(chain[-1]["id"])])
    return chain if len(chain) == len(counted) else None


def _under_grant(
    head: Statement,
    statements: Sequence[Statement],
    issuers: Sequence[Issuer],
    now_ms: int,
    first_seen: Mapping[str, int] | None,
) -> bool | None:
    """Whether a delegation is under the grant its issuer holds now; None if nothing is established."""
    chain = chain_of(statements, issuers, str(head["issuer"]), now_ms, first_seen)
    if chain is None:
        return None
    earlier = [s for s in chain if int(s["issued_at_ms"]) <= int(head["issued_at_ms"])]
    if not earlier or earlier[-1] is not chain[-1]:
        return False  # passed on before any grant, or the grant has been replaced since
    return set(head["contracts"]) <= set(chain[-1]["contracts"])


def _ever_held(
    statements: Sequence[Statement],
    issuers: Sequence[Issuer],
    principal: str,
    contract: str,
    now_ms: int,
    first_seen: Mapping[str, int] | None,
    depth: int,
) -> bool:
    if depth == 0:
        return False
    for statement in statements:
        if statement.get("principal") != principal:
            continue
        if not counts(statement, issuers, now_ms, first_seen):
            continue
        if contract not in statement["contracts"]:
            continue
        if not statement["delegation"]:
            return True
        giver = str(statement["issuer"])
        if _ever_held(
            statements, issuers, giver, contract, now_ms, first_seen, depth - 1
        ):
            return True
    return False


def evaluate_mandate(
    statements: Sequence[Statement],
    issuers: Sequence[Issuer],
    principal: str,
    contract: str,
    now_ms: int,
    first_seen: Mapping[str, int] | None = None,
    model: str = HOLDINGS,
    depth: int = MAX_DEPTH,
    *,
    non_transferable_ids: frozenset[str] = frozenset(),
) -> MandateFinding:
    """Return whether *principal* holds a mandate for *contract* at *now_ms*.

    A trusted site may supply *non_transferable_ids* to restrict active
    statement IDs to their own holders for all listed contracts. Apply the
    same policy snapshot on every evaluation. A replacement statement has
    a new ID and needs its own policy entry. This is local policy only.
    It does not extend the signed ADC schema or read unsigned flags.

    Raises:
        ValueError: If *model* is not one of :data:`MODELS`.
        MandateCheckError: If signatures cannot be checked here.
    """
    if model not in MODELS:
        raise ValueError(
            f"an authorization model is one of {', '.join(MODELS)}, not {model!r}"
        )
    nothing = MandateFinding(False, False)
    chain = chain_of(statements, issuers, principal, now_ms, first_seen)
    if chain is None or depth == 0:
        return nothing
    head = chain[-1]
    expires = head.get("expires_at_ms")
    holds = contract in head["contracts"] and (expires is None or now_ms < int(expires))
    unbound = False
    if holds and head["delegation"] and model == GRANT_BOUND:
        under = _under_grant(head, statements, issuers, now_ms, first_seen)
        if under is None:
            return nothing
        holds, unbound = under, not under
    if holds and head["delegation"]:
        giver = evaluate_mandate(
            statements, issuers, str(head["issuer"]), contract, now_ms, first_seen, model,
            depth - 1, non_transferable_ids=non_transferable_ids,
        )  # fmt: skip
        if not giver.established:
            return nothing
        if giver.kind == "non_transferable":
            return giver
        if giver.holds and non_transferable_ids:
            source = chain_of(
                statements, issuers, str(head["issuer"]), now_ms, first_seen
            )
            if not source:
                return nothing
            if source[-1]["id"] in non_transferable_ids:
                return MandateFinding(True, False, "non_transferable")
        holds, unbound = giver.holds, giver.kind == "unbound"
    if holds:
        return MandateFinding(True, True)
    if unbound:
        return MandateFinding(True, False, "unbound")
    before = _ever_held(
        statements, issuers, principal, contract, now_ms, first_seen, depth
    )
    return MandateFinding(True, False, "ended" if before else "never_held")


def transfer_restrictions_v1(
    statements: Sequence[Statement],
    *,
    site_policy: Mapping[str, bool],
) -> frozenset[str]:
    """Compile trusted site decisions for one exact batch of mandate statements.

    Supply a boolean per statement ID, including roots and replacements.
    True permits onward delegation subject to the normal mandate checks.
    False restricts use to the holder. Never read decisions from the statements.
    Reject incomplete or stale snapshots instead of falling back to defaults.
    Pass the result to evaluate_mandate as non_transferable_ids with the same
    batch. This helper does not authenticate statements or grant authority.
    """
    policy = dict(site_policy)
    ids: set[str] = set()
    for statement in statements:
        identifier = statement.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in ids:
            raise ValueError("expected distinct nonempty statement IDs")
        ids.add(identifier)
    if policy.keys() != ids:
        raise ValueError("site policy must cover exactly the supplied statement IDs")
    if any(type(value) is not bool for value in policy.values()):
        raise ValueError("site transfer decisions must be boolean")
    return frozenset(key for key, allowed in policy.items() if not allowed)
