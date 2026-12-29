# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A2A governance envelope — identity, delegation, and evidence for
agent-to-agent requests.

Agent-to-agent (A2A) protocols standardise *how* agents talk to each other;
they do not answer the governance questions an operator must answer before
letting an external agent act: who is this agent, who vouches for it, what
exactly was it delegated to do, under which policy version, and where does
the evidence land if something goes wrong?

This module defines a signed, auditable envelope that carries those answers
alongside any A2A request:

- **Identity and accountability** — agent id/version, issuing organisation,
  and the organisation accountable for the agent's actions. Verification
  fails closed when accountability is absent.
- **Delegation chain with capability attenuation** — an ordered chain of
  delegation links. Each link may only *narrow* the scope it received
  (subset semantics); verification rejects any link that widens scope, and
  rejects requests outside the final delegated scope. This mirrors the
  engine's decision monotonicity: authority can be reduced along a chain,
  never amplified.
- **Policy and evidence binding** — the policy version the counterparty
  evaluated, a reference to the governing decision (e.g. a DecisionEnvelope
  id or tool-call hash), and content-addressed evidence references, so a
  dispute can be replayed against the exact policy and evidence involved.
- **Integrity** — HMAC-SHA256 over a canonical serialisation, same signing
  discipline as ``remora.enforcement.token`` (PDP → PEP tokens). Each
  delegation link additionally carries its own signature and key id
  (``kid``), verified against a caller-supplied key registry, so the
  envelope issuer cannot fabricate the delegation history when link
  verification is enabled.
- **Replay and binding protection** — a mandatory ``audience`` (intended
  verifier), a per-envelope ``nonce`` checked against a caller-supplied
  replay guard, and an optional ``tool_call_hash`` binding the envelope to
  the exact action arguments (same canonical hash the enforcement gate
  recomputes before execution).
- **Task binding** (quality program Q7.2) — optional ``context_id`` and
  ``task_id`` naming the task the request was delegated under
  (:mod:`remora.governance.task_identity`). They enter the signed payload only
  when set, so an envelope without them signs the same bytes as before.
- **Declared operation** — an optional ``declared_operation``: the action and
  resources this hop says it will touch, between the opaque
  ``requested_scope`` and the exact ``tool_call_hash``. The rule is
  ``actual ⊆ declared ⊆ authorized``: the declared action must be in the
  requested and delegated scope, and the operation a verifier observes must
  lie inside the declaration. A declaration only narrows; an absent one
  never widens, because the observed action must still be authorized.

- **Argument conditions and task, signed per link** — a link may carry
  ``conditions`` on the call's arguments, in the vocabulary of
  :mod:`remora.capabilities.constraints` (``lte``, ``in``, ``eq`` ...), and
  the task it delegates for. The conditions of every link hold together, so
  a later hop can add a condition and cannot drop or loosen one: each sits in
  a link signed by the delegator who set it. An intermediary that holds the
  envelope key can therefore still issue an envelope, but not for arguments
  an earlier link excludes.
- **Anchored root** — ``expected_roots`` names the principals that may start
  a chain. Without it, any holder of a registered key could start a chain of
  its own and grant itself any scope.
- **No shared link keys** — the same symmetric key registered for two
  principals lets either sign as the other, so a link signed with such a key
  never verifies.
- **Bound parent** — a link after the first signs the digest of the link
  before it (``parent_digest``, set by :func:`sign_delegation_link` with
  ``parent``). Without it, a holder of two links from the same delegator
  could put the looser one in front of a link issued under the stricter one,
  and drop its conditions or task. Strict mode requires it.
- **No link states more than the links before it** — a widened scope is
  refused, and so is a later expiry (``expiry_widened_at_link``) and a looser
  condition on the same argument with the same operator
  (``condition_widened_at_link``). A link that names no expiry or no
  condition inherits the earlier ones; it does not have to repeat them.
- **Not before** — a link may name ``not_before``, signed only when set and
  checked without clock skew (``delegation_link_not_yet_valid``).
  ``issued_at`` keeps its 300 second tolerance.
- **Bounded depth** — a chain has at most ``MAX_CHAIN_DEPTH`` links (the root
  grant and the re-delegations ``remora.capabilities.delegation`` allows), and
  a verifier may ask for fewer (``max_chain_depth``).
- **Distinct keys** — a link's HMAC key is never the envelope key, nor a key
  HMAC treats as equal to it (zero padding, or a long key and its SHA-256).
- **Origin-verifiable links** — a link may be signed with the delegator's
  Ed25519 key (:func:`sign_delegation_link` with ``signing_key``). Its
  registry entry then holds only the public key, so the verifier, and anyone
  who copies the registry, cannot write a link in the delegator's name.

Scope strings are opaque capability names (e.g. ``"workorder:read"``,
``"workorder:propose_change"``). Hierarchical wildcard matching is
deliberately NOT supported — a wildcard grant cannot be attenuated safely,
and the RBAC audit (REM-022/023) removed wildcard authority for the same
reason.

Trust-model scope (stated plainly)
----------------------------------
The envelope itself is signed with a symmetric HMAC key
(``REMORA_A2A_SIGNING_KEY`` or an explicit per-counterparty key). Links are
signed with a ``kid`` from a verifier-owned registry: an HMAC key bound to a
principal, or that principal's Ed25519 public key. A symmetric key shared
between issuer and verifier proves integrity, not third-party origin, so the
envelope's own fields (requested scope, call binding) are only as strong as
the custody of that key. What a delegator decided is carried in its signed
link, and that is what the conditions and the anchored root rest on. A production deployment should replace the HMAC layer
with asymmetric signatures (JWS with key ids, published verification keys,
and rotation, as A2A-style agent-card specifications define) without
changing the envelope's field contract or verification semantics. Unsigned
envelopes can be created (development mode) but never verify as valid.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from dataclasses import replace as dataclass_replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from remora.capabilities.delegation import MAX_DELEGATION_DEPTH
from remora.timebase import utc_now

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from typing import Any

    from remora.crypto import SigningKey, VerificationKey
    from remora.governance.task_identity import TaskIdentity

PROTOCOL_VERSION = "remora-a2a-governance/v1"
_ENV_KEY = "REMORA_A2A_SIGNING_KEY"


def _get_signing_key() -> bytes | None:
    val = os.environ.get(_ENV_KEY, "").strip()
    return val.encode() if val else None


def _utcnow_iso() -> str:
    return utc_now().isoformat()


@dataclass(frozen=True)
class AgentIdentity:
    """Who the acting agent is, and who is accountable for it."""

    agent_id: str
    agent_version: str
    issuer_org: str          # organisation that operates / attests the agent
    responsible_org: str     # organisation accountable for the agent's actions
    attestation_ref: str | None = None  # URI or hash of an attestation artifact


@dataclass(frozen=True)
class DelegationLink:
    """One link in a delegation chain: delegator grants delegatee a scope.

    ``scope`` is the full capability set granted by this link. A valid chain
    only ever narrows: ``link[n].scope ⊆ link[n-1].scope``.

    ``kid`` names the delegator's signing key in the verifier's key registry;
    ``signature`` is HMAC-SHA256 over the link's canonical payload (everything
    except the signature itself). Sign with :func:`sign_delegation_link`.
    When the verifier supplies a key registry, every link must carry a valid
    signature from a registered key — the envelope issuer alone cannot
    fabricate the delegation history.
    """

    delegator: str
    delegatee: str
    scope: tuple[str, ...]
    issued_at: str
    expires_at: str | None = None
    kid: str | None = None
    signature: str = ""
    #: Conditions on the call's arguments, each a canonical
    #: :class:`remora.capabilities.constraints.Condition` (``{"lte": 250,
    #: "argument": "amount"}``). Argument conditions only: a verifier on a
    #: trust boundary has no trusted state to read.
    conditions: tuple[dict, ...] = ()
    #: The task this link delegates for, both halves or neither.
    context_id: str | None = None
    task_id: str | None = None
    #: :func:`link_digest` of the link before this one, so the delegator's
    #: signature fixes which parent it delegated under.
    parent_digest: str | None = None
    #: The link grants nothing before this time. Checked without clock skew:
    #: a delegator that names a start means it. ``issued_at`` says when the
    #: link was written and keeps its skew tolerance.
    not_before: str | None = None

    def _canonical(self, *, with_signature: bool) -> bytes:
        data = asdict(self)
        if not with_signature:
            data.pop("signature", None)
        # Left out when absent, so a link without them signs the bytes it
        # signed before they existed.
        if not data.get("conditions"):
            data.pop("conditions", None)
        for key in ("context_id", "task_id", "parent_digest", "not_before"):
            if data.get(key) is None:
                data.pop(key, None)
        return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode()

    def signable_payload(self) -> bytes:
        return self._canonical(with_signature=False)


def _condition_looser(later: Any, earlier: Any) -> bool:
    """Whether ``later`` admits a value ``earlier`` (same operator) refuses."""
    operator, new, old = later.operator, later.operand, earlier.operand
    if operator in ("lt", "lte"):
        return bool(new > old)
    if operator in ("gt", "gte"):
        return bool(new < old)
    if operator == "eq":
        return bool(new != old)
    if operator == "in":
        return any(value not in old for value in new)
    if operator == "not_in":
        return any(value not in new for value in old)
    if operator == "within":
        def covered(pattern: str) -> bool:
            return any(pattern == parent
                       or (parent.endswith("/*") and pattern.startswith(parent[:-1]))
                       for parent in old)
        return not all(covered(pattern) for pattern in new)
    return False  # ``ne``: another excluded value excludes no less


def link_digest(link: DelegationLink) -> str:
    """SHA-256 of a signed link, signature included: one issued instance."""
    return "sha256:" + hashlib.sha256(link._canonical(with_signature=True)).hexdigest()


#: The prefix of a link signature made with an Ed25519 key.
ED25519_PREFIX = "ed25519:"


def sign_delegation_link(link: DelegationLink, *, key: bytes | None = None,
                         kid: str | None = None,
                         signing_key: SigningKey | None = None,
                         parent: DelegationLink | None = None) -> DelegationLink:
    """Return a copy of *link* signed by the delegator.

    With ``key`` and ``kid``, an HMAC-SHA256 signature under that registry
    key. With ``signing_key``, an Ed25519 signature in the
    ``REMORA/A2A-DELEGATION-LINK/v1`` domain, whose ``kid`` is the key's
    derived id. Which one a verifier accepts is decided by its registry entry,
    never by the link. ``parent``, the signed link this one delegates under,
    is bound by its digest (``parent_digest``).
    """
    if (key is None) == (signing_key is None):
        raise ValueError("sign with exactly one of key (HMAC) or signing_key (Ed25519)")
    if parent is not None:
        if not parent.signature:
            raise ValueError("a parent link is bound once it is signed")
        link = dataclass_replace(link, parent_digest=link_digest(parent))
    if signing_key is not None:
        from remora.crypto import SignatureDomain
        from remora.crypto import sign as ed25519_sign

        stamped = dataclass_replace(link, kid=signing_key.kid, signature="")
        sig = ed25519_sign(SignatureDomain.A2A_DELEGATION_LINK, stamped.signable_payload(),
                           signing_key)
        return dataclass_replace(stamped, signature=ED25519_PREFIX + sig.value)
    if not kid or key is None:
        raise ValueError("an HMAC-signed link names its registry kid")
    stamped = dataclass_replace(link, kid=kid, signature="")
    signature = hmac.new(key, stamped.signable_payload(), hashlib.sha256).hexdigest()
    return dataclass_replace(stamped, signature=signature)


@dataclass(frozen=True)
class DeclaredOperation:
    """The action and resources a hop declares it will touch.

    ``action`` is a capability name from the same vocabulary as
    ``requested_scope``. ``resources`` are opaque identifiers, compared and
    never parsed; an empty tuple declares no resource and so covers none.
    """

    action: str
    resources: tuple[str, ...]

    def covers(self, action: str, resource: str) -> bool:
        return action == self.action and resource in self.resources


@dataclass(frozen=True)
class RegisteredKey:
    """A key-registry entry binding key material to a principal.

    A bare ``kid -> key`` mapping proves only that *some* registered key
    signed a link - not that the key belongs to the identity the link names
    as delegator. Binding the principal into the registry entry closes that
    gap: verification rejects a link whose ``delegator`` differs from the
    registered principal of the signing key, and revocation is an explicit
    flag rather than silent removal.
    """

    key: bytes
    principal: str
    revoked: bool = False
    #: The principal's Ed25519 public key, for links it signs with
    #: ``signing_key``. Exactly one of ``key`` and this is set: an entry with
    #: a public key holds no material that can sign.
    verification_key: VerificationKey | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.key, (bytes, bytearray)):
            raise TypeError("a registry key is bytes (use b'' for an Ed25519-only entry)")


@dataclass(frozen=True)
class VerificationResult:
    valid: bool
    failures: tuple[str, ...]


@dataclass(frozen=True)
class A2AGovernanceEnvelope:
    """Signed governance context accompanying an agent-to-agent request."""

    envelope_id: str
    protocol: str
    identity: AgentIdentity
    delegation_chain: tuple[DelegationLink, ...]
    requested_scope: tuple[str, ...]
    policy_version: str
    decision_ref: str | None
    evidence_refs: tuple[str, ...]
    issued_at: str
    expires_at: str | None
    # Intended verifier — a receiving control plane must check this names it.
    audience: str = ""
    # Per-envelope nonce for replay protection (checked via replay_guard).
    nonce: str = ""
    # Canonical hash of the exact tool call this envelope authorises
    # (remora.policy.observation.canonical_tool_call_hash). Binds delegation
    # to arguments: the same envelope cannot authorise a different payload.
    tool_call_hash: str | None = None
    # The task this request was delegated under. None-valued fields are left
    # out of the signed payload and the JSON form, so every envelope issued
    # before they existed keeps its bytes and its signature.
    context_id: str | None = None
    task_id: str | None = None
    # Signed only when set, like the task fields.
    declared_operation: DeclaredOperation | None = None
    signature: str = ""
    is_signed: bool = False
    # Non-signed convenience metadata (display only; never trusted).
    display_name: str | None = field(default=None, compare=False)

    # ------------------------------------------------------------------
    # Canonical serialisation and signing
    # ------------------------------------------------------------------

    def _signable_payload(self) -> bytes:
        data = asdict(self)
        data.pop("signature", None)
        data.pop("is_signed", None)
        data.pop("display_name", None)
        _drop_absent_task(data)
        return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode()

    def task_identity(self) -> TaskIdentity | None:
        """The bound task, or None. Raises ValueError when only one half is set."""
        from remora.governance.task_identity import TaskIdentity

        return TaskIdentity.from_fields(
            {"context_id": self.context_id, "task_id": self.task_id})

    @classmethod
    def issue(
        cls,
        *,
        identity: AgentIdentity,
        delegation_chain: tuple[DelegationLink, ...],
        requested_scope: tuple[str, ...],
        policy_version: str,
        audience: str,
        decision_ref: str | None = None,
        evidence_refs: tuple[str, ...] = (),
        tool_call_hash: str | None = None,
        expires_at: str | None = None,
        signing_key: bytes | None = None,
        task_identity: TaskIdentity | None = None,
        declared_operation: DeclaredOperation | None = None,
    ) -> A2AGovernanceEnvelope:
        """Create an envelope, signed when a key is available.

        ``signing_key`` overrides the ``REMORA_A2A_SIGNING_KEY`` environment
        variable (useful for tests and per-counterparty keys).
        ``audience`` names the intended verifier and is mandatory.
        """
        envelope = cls(
            envelope_id=str(uuid.uuid4()),
            protocol=PROTOCOL_VERSION,
            identity=identity,
            delegation_chain=delegation_chain,
            requested_scope=tuple(requested_scope),
            policy_version=policy_version,
            decision_ref=decision_ref,
            evidence_refs=tuple(evidence_refs),
            issued_at=_utcnow_iso(),
            expires_at=expires_at,
            audience=audience,
            nonce=str(uuid.uuid4()),
            tool_call_hash=tool_call_hash,
            context_id=task_identity.context_id if task_identity else None,
            task_id=task_identity.task_id if task_identity else None,
            declared_operation=declared_operation,
        )
        key = signing_key if signing_key is not None else _get_signing_key()
        if key is None:
            return envelope
        if not key:
            raise ValueError("an empty key signs nothing: anyone can compute its MAC")
        signature = hmac.new(key, envelope._signable_payload(), hashlib.sha256).hexdigest()
        return dataclass_replace(envelope, signature=signature, is_signed=True)

    # ------------------------------------------------------------------
    # Verification — fail closed
    # ------------------------------------------------------------------

    # Tolerated clock skew when rejecting envelopes issued "in the future".
    CLOCK_SKEW_SECONDS = 300
    #: Most links a chain may have: the root grant and as many re-delegations
    #: as the capability path allows. Without a cap a chain of valid,
    #: narrowing links could be re-delegated without end.
    MAX_CHAIN_DEPTH = 1 + MAX_DELEGATION_DEPTH

    def verify(
        self,
        *,
        signing_key: bytes | None = None,
        now: datetime | None = None,
        expected_audience: str | None = None,
        expected_tool_call_hash: str | None = None,
        link_keys: dict[str, RegisteredKey] | None = None,
        replay_guard: Callable[[str], bool] | None = None,
        strict: bool = True,
        expected_task_identity: TaskIdentity | None = None,
        actual_operation: tuple[str, str] | None = None,
        expected_roots: Collection[str] | None = None,
        actual_arguments: Mapping[str, Any] | None = None,
        max_chain_depth: int | None = None,
    ) -> VerificationResult:
        """Verify integrity, accountability, and delegation attenuation.

        Every check failure is reported (not just the first) so audit logs
        show the complete defect set. An envelope with any failure is invalid.

        Parameters
        ----------
        strict:
            Default. Refuses to return ``valid=True`` when any of
            ``expected_audience``, ``expected_tool_call_hash``, ``link_keys``
            or ``replay_guard`` was omitted, because each omission silently
            skips a check on a cross-organisation trust boundary: forged
            delegation links, replayed nonces and unbound tool calls all
            verify clean. Pass ``strict=False`` only for envelope-level
            integrity checks (inspection tooling, tests), never on an
            authorisation path.
        expected_audience:
            The verifier's own identity. When given, the envelope's
            ``audience`` must match exactly. Audience must be non-empty
            regardless (an envelope addressed to no one verifies invalid).
        expected_tool_call_hash:
            Canonical hash of the tool call actually being authorised. When
            given, the envelope must be bound to exactly that hash.
        link_keys:
            ``kid`` → :class:`RegisteredKey` registry for per-link signature
            verification. When given, every delegation link must carry a
            valid signature from a registered, non-revoked key whose bound
            ``principal`` equals the link's ``delegator`` — a valid internal
            key cannot sign a link claiming to be issued by someone else.
            When omitted, link signatures are not checked (envelope-level
            integrity only) — pass a registry in any cross-organisation
            deployment.
        replay_guard:
            Callable returning True if this nonce has been seen before.
            The caller owns nonce persistence (REMORA is stateless).
        expected_task_identity:
            The task the receiving side is executing. When given, the envelope
            must have been issued under exactly that task: ``task_unbound``
            when it names none, ``task_mismatch`` when it names another. Not
            required by ``strict`` for an envelope and chain that bind no
            task; ``strict`` fails one that binds a task this was not given
            for (below). A malformed identity (one half only) fails regardless.
        actual_operation:
            ``(action, resource)`` the receiving side is about to perform.
            With a declaration it must lie inside it
            (``actual_operation_exceeds_declaration``); without one, the
            action must still be in the delegated scope
            (``actual_operation_exceeds_authority``). A declared action outside
            the requested or delegated scope fails whether or not this is
            given (``declared_operation_exceeds_authority``).
        expected_roots:
            The principals whose authority a chain may start from. The first
            link's delegator must be one of them
            (``untrusted_delegation_root``). Required by ``strict``: without
            it, any holder of a registered key can start a chain of its own.
            A collection of names; a bare string raises ``TypeError``.
        actual_arguments:
            The arguments of the call being authorised, the same call
            ``expected_tool_call_hash`` was computed from. Every link's
            conditions must hold on them (``argument_outside_delegation``).
            A chain with conditions and no arguments to check them against
            fails (``link_conditions_unchecked``), in every mode.
        max_chain_depth:
            The most links the verifier accepts in the chain, the root grant
            included. It can only tighten :attr:`MAX_CHAIN_DEPTH`, which holds
            in every mode; a longer chain fails
            (``delegation_chain_too_deep``) even when every link is signed and
            narrowing. Anything but a positive integer raises.

        In ``strict`` mode a binding the envelope carries but the caller did
        not ask to check fails: a task bound in the envelope or a link without
        ``expected_task_identity`` (``strict_unchecked_task_binding``), and a
        declared operation without ``actual_operation``
        (``strict_unchecked_declared_operation``). An unchecked binding must
        not read as a checked one. So does a link after the first that does
        not bind its parent (``strict_unbound_parent_at_link``).
        """
        if isinstance(expected_roots, (str, bytes)):
            # A string would be read as a set of its characters.
            raise TypeError("expected_roots is a collection of principal names")
        depth_limit = self.MAX_CHAIN_DEPTH
        if max_chain_depth is not None:
            if isinstance(max_chain_depth, bool) or not isinstance(max_chain_depth, int):
                raise TypeError("max_chain_depth is a positive integer")
            if max_chain_depth < 1:
                raise ValueError("max_chain_depth is a positive integer")
            depth_limit = min(depth_limit, max_chain_depth)
        failures: list[str] = []

        # 0. Strict mode: an omitted argument is a skipped check, and a
        # skipped check must never read as a passed one.
        if strict:
            if expected_audience is None:
                failures.append("strict_missing_expected_audience")
            if expected_tool_call_hash is None:
                failures.append("strict_missing_expected_tool_call_hash")
            if link_keys is None:
                failures.append("strict_missing_link_keys")
            if replay_guard is None:
                failures.append("strict_missing_replay_guard")
            if expected_roots is None:
                failures.append("strict_missing_expected_roots")
            binds_task = self.context_id is not None or self.task_id is not None or any(
                link.context_id is not None or link.task_id is not None
                for link in self.delegation_chain)
            if binds_task and expected_task_identity is None:
                failures.append("strict_unchecked_task_binding")
            if self.declared_operation is not None and actual_operation is None:
                failures.append("strict_unchecked_declared_operation")
            for i, link in enumerate(self.delegation_chain[1:], start=1):
                if link.parent_digest is None:
                    failures.append(f"strict_unbound_parent_at_link:{i}")

        # 1. Signature — unsigned never verifies.
        key = signing_key if signing_key is not None else _get_signing_key()
        if not self.is_signed or not self.signature:
            failures.append("unsigned_envelope")
        elif not key:
            # An empty key signs nothing: anyone can compute its MAC.
            failures.append("no_verification_key")
        else:
            expected = hmac.new(key, self._signable_payload(), hashlib.sha256).hexdigest()
            if not _same_text(expected, self.signature):
                failures.append("signature_mismatch")

        # 2. Protocol pin.
        if self.protocol != PROTOCOL_VERSION:
            failures.append(f"unsupported_protocol:{self.protocol}")

        # 3. Accountability — issuer and responsible org are mandatory.
        # Non-string values are malformed-field failures, never exceptions.
        def _field(value: object, field: str) -> str | None:
            """Return the stripped string, or record a failure and None."""
            if not isinstance(value, str):
                failures.append(f"malformed_field:{field}")
                return None
            return value.strip()

        agent_id = _field(self.identity.agent_id, "agent_id")
        if agent_id == "":
            failures.append("missing_agent_id")
        issuer = _field(self.identity.issuer_org, "issuer_org")
        if issuer == "":
            failures.append("missing_issuer_org")
        responsible = _field(self.identity.responsible_org, "responsible_org")
        if responsible == "":
            failures.append("missing_responsible_org")

        # 4. Policy binding.
        policy = _field(self.policy_version, "policy_version")
        if policy == "":
            failures.append("missing_policy_version")

        # 5. Audience — envelope must name its verifier, and match it.
        audience = _field(self.audience, "audience")
        if audience == "":
            failures.append("missing_audience")
        elif audience and expected_audience is not None and self.audience != expected_audience:
            failures.append("audience_mismatch")

        # 6. Replay protection — presence only, here. The guard itself is
        # consulted LAST (below), and only for an otherwise-valid envelope:
        # consulting it earlier would let an attacker consume a victim's
        # nonce with a tampered envelope (signature invalid, nonce burned),
        # turning the replay guard into a denial-of-service primitive.
        nonce = _field(self.nonce, "nonce")
        if nonce == "":
            failures.append("missing_nonce")

        # 7. Argument binding — the envelope authorises exactly one payload.
        if expected_tool_call_hash is not None:
            if self.tool_call_hash is None:
                failures.append("missing_tool_call_binding")
            elif not _same_text(self.tool_call_hash, expected_tool_call_hash):
                failures.append("tool_call_binding_mismatch")

        # 7b. Task binding.
        try:
            bound_task = self.task_identity()
        except (TypeError, ValueError):
            failures.append("malformed_task_identity")
        else:
            if expected_task_identity is not None:
                if bound_task is None:
                    failures.append("task_unbound")
                elif not expected_task_identity.matches(bound_task):
                    failures.append("task_mismatch")

        # 7c. Declared operation: actual ⊆ declared ⊆ authorized.
        authorized = set(self.requested_scope) & self.effective_scope()
        declared = self.declared_operation
        if declared is not None:
            if not isinstance(declared, DeclaredOperation) or not declared.action:
                failures.append("malformed_declared_operation")
                declared = None
            elif declared.action not in authorized:
                failures.append("declared_operation_exceeds_authority")
        if actual_operation is not None:
            action, resource = actual_operation
            if declared is not None:
                if not declared.covers(action, resource):
                    failures.append("actual_operation_exceeds_declaration")
            elif action not in authorized:
                failures.append("actual_operation_exceeds_authority")

        # 8. Delegation chain attenuation (+ per-link signatures if registry given).
        failures.extend(self._verify_delegation_chain(link_keys, envelope_key=key))
        if len(self.delegation_chain) > depth_limit:
            failures.append(
                f"delegation_chain_too_deep:{len(self.delegation_chain)}>{depth_limit}")

        # 8b. Anchored root: the chain starts at an authority the verifier names.
        if expected_roots is not None and self.delegation_chain:
            root = self.delegation_chain[0].delegator
            if root not in set(expected_roots):
                failures.append(f"untrusted_delegation_root:{root}")

        # 8c. The task the chain delegates for, as its links signed it.
        failures.extend(self._verify_chain_task(bound_task_or_none(self)))

        # 8d. Argument conditions of every link, together.
        failures.extend(self._verify_link_conditions(actual_arguments))

        # 9. Requested scope must be covered by the effective delegated scope.
        effective = self.effective_scope()
        if not self.requested_scope:
            failures.append("empty_requested_scope")
        else:
            excess = set(self.requested_scope) - effective
            if excess:
                failures.append(f"scope_exceeds_delegation:{','.join(sorted(excess))}")

        # 10. Timestamps — malformed values are failures, never exceptions.
        now_dt = now or utc_now()
        issued = _parse_iso_or_none(self.issued_at)
        if issued is None:
            failures.append("malformed_timestamp:issued_at")
        elif (issued - now_dt).total_seconds() > self.CLOCK_SKEW_SECONDS:
            failures.append("issued_in_future")
        if self.expires_at is not None:
            expires = _parse_iso_or_none(self.expires_at)
            if expires is None:
                failures.append("malformed_timestamp:expires_at")
            elif expires <= now_dt:
                failures.append("envelope_expired")
        for i, link in enumerate(self.delegation_chain):
            link_issued = _parse_iso_or_none(link.issued_at)
            if link_issued is None:
                failures.append(f"malformed_timestamp:delegation_link_issued_at:{i}")
            elif (link_issued - now_dt).total_seconds() > self.CLOCK_SKEW_SECONDS:
                failures.append(f"delegation_link_issued_in_future:{i}")
            if link.expires_at is not None:
                link_expires = _parse_iso_or_none(link.expires_at)
                if link_expires is None:
                    failures.append(f"malformed_timestamp:delegation_link:{i}")
                elif link_expires <= now_dt:
                    failures.append(f"delegation_link_expired:{i}")
            if link.not_before is not None:
                link_starts = _parse_iso_or_none(link.not_before)
                if link_starts is None:
                    failures.append(f"malformed_timestamp:delegation_link_not_before:{i}")
                elif now_dt < link_starts:
                    failures.append(f"delegation_link_not_yet_valid:{i}")

        # 10b. Replay guard — the ONLY stateful check, run last and only when
        # every stateless check passed, so invalid envelopes cannot consume a
        # nonce. Callers should implement the guard as an atomic
        # check-and-consume.
        if not failures and nonce and replay_guard is not None:
            if replay_guard(self.nonce):
                failures.append("replay_detected")

        return VerificationResult(valid=not failures, failures=tuple(failures))

    def _verify_delegation_chain(
        self, link_keys: dict[str, RegisteredKey] | None = None,
        *, envelope_key: bytes | None = None,
    ) -> list[str]:
        failures: list[str] = []
        if not self.delegation_chain:
            failures.append("empty_delegation_chain")
            return failures
        previous_scope: set[str] | None = None
        previous_delegatee: str | None = None
        earliest_expiry: datetime | None = None
        shared = _shared_hmac_kids(link_keys) if link_keys is not None else set()
        envelope_hmac = _hmac_equivalent(envelope_key) if envelope_key else None
        for i, link in enumerate(self.delegation_chain):
            if link.parent_digest is not None:
                # The delegator signed which link it delegated under.
                if i == 0:
                    failures.append("parent_digest_on_root_link")
                elif not isinstance(link.parent_digest, str) or not _same_text(
                        link.parent_digest, link_digest(self.delegation_chain[i - 1])):
                    failures.append(f"parent_mismatch_at_link:{i}")
            if link_keys is not None:
                if not link.kid or not link.signature:
                    failures.append(f"unsigned_delegation_link:{i}")
                elif link.kid not in link_keys:
                    failures.append(f"unknown_or_revoked_kid_at_link:{i}:{link.kid}")
                else:
                    registered = link_keys[link.kid]
                    if registered.revoked:
                        failures.append(f"revoked_kid_at_link:{i}:{link.kid}")
                    elif registered.principal != link.delegator:
                        # The signing key is valid but belongs to a different
                        # principal than the link claims as delegator.
                        failures.append(
                            f"kid_principal_mismatch_at_link:{i}:"
                            f"{link.kid}!={link.delegator}"
                        )
                    elif bool(registered.key) == (registered.verification_key is not None):
                        failures.append(f"malformed_registry_entry_at_link:{i}:{link.kid}")
                    elif link.kid in shared:
                        # One symmetric key registered for two principals lets
                        # either sign as the other: it binds no principal.
                        failures.append(f"shared_link_key_at_link:{i}:{link.kid}")
                    elif registered.key and envelope_hmac is not None and \
                            _hmac_equivalent(registered.key) == envelope_hmac:
                        # Whoever holds the envelope key could sign this link.
                        failures.append(f"link_key_is_envelope_key_at_link:{i}:{link.kid}")
                    elif not _link_signature_ok(link, registered):
                        failures.append(f"link_signature_mismatch:{i}")
            if not link.scope:
                failures.append(f"empty_scope_at_link:{i}")
            if any("*" in capability for capability in link.scope):
                failures.append(f"wildcard_scope_at_link:{i}")
            if previous_scope is not None:
                widened = set(link.scope) - previous_scope
                if widened:
                    failures.append(
                        f"scope_widened_at_link:{i}:{','.join(sorted(widened))}"
                    )
                if previous_delegatee is not None and link.delegator != previous_delegatee:
                    failures.append(f"broken_chain_at_link:{i}")
            # A link that names no expiry ends with the links before it. One
            # that names a later expiry declares more than it was given.
            link_expiry = _parse_iso_or_none(link.expires_at) if link.expires_at else None
            if link_expiry is not None:
                if earliest_expiry is not None and link_expiry > earliest_expiry:
                    failures.append(f"expiry_widened_at_link:{i}")
                else:
                    earliest_expiry = link_expiry
            previous_scope = set(link.scope)
            previous_delegatee = link.delegatee
        final = self.delegation_chain[-1]
        if final.delegatee != self.identity.agent_id:
            failures.append("final_delegatee_is_not_acting_agent")
        return failures

    def _verify_chain_task(self, envelope_task: TaskIdentity | None) -> list[str]:
        """Links may bind the task they delegate for; a later link keeps it."""
        from remora.governance.task_identity import TaskIdentity

        failures: list[str] = []
        chain_task: TaskIdentity | None = None
        for i, link in enumerate(self.delegation_chain):
            if link.context_id is None and link.task_id is None:
                continue
            try:
                task = TaskIdentity.from_fields(
                    {"context_id": link.context_id, "task_id": link.task_id})
            except (TypeError, ValueError):
                failures.append(f"malformed_link_task:{i}")
                continue
            if task is None:
                continue
            if chain_task is None:
                chain_task = task
            elif not chain_task.matches(task):
                failures.append(f"task_changed_at_link:{i}")
        if chain_task is not None and (envelope_task is None
                                       or not chain_task.matches(envelope_task)):
            failures.append("task_outside_delegation")
        return failures

    def _verify_link_conditions(self, arguments: Mapping[str, Any] | None) -> list[str]:
        """Every link's conditions, together, on the actual arguments."""
        from remora.capabilities.constraints import (
            Condition,
            ToolConstraint,
            evaluate_constraint,
        )

        failures: list[str] = []
        parsed: list[tuple[int, Condition]] = []
        for i, link in enumerate(self.delegation_chain):
            for raw in link.conditions or ():
                try:
                    condition = Condition.from_dict(raw)
                except (TypeError, ValueError, AttributeError):
                    failures.append(f"malformed_link_condition:{i}")
                    continue
                if condition.needs_state or condition.argument is None:
                    failures.append(f"malformed_link_condition:{i}")
                    continue
                parsed.append((i, condition))
        if not parsed or failures:
            return failures
        # A later link may add a condition or tighten one. One that states a
        # looser condition than an earlier link, on the same argument with the
        # same operator, declares more than it was given.
        widened: set[tuple[int, str]] = set()
        for position, (i, condition) in enumerate(parsed):
            for j, earlier in parsed[:position]:
                if j < i and earlier.argument == condition.argument \
                        and earlier.operator == condition.operator \
                        and _condition_looser(condition, earlier):
                    widened.add((i, str(condition.argument)))
        failures.extend(f"condition_widened_at_link:{i}:{argument}"
                        for i, argument in sorted(widened))
        if arguments is None:
            return [*failures, "link_conditions_unchecked"]
        for i, condition in parsed:
            if evaluate_constraint(ToolConstraint(conditions=(condition,)), arguments) is not None:
                failures.append(f"argument_outside_delegation:{i}:{condition.argument}")
        return failures

    def effective_scope(self) -> set[str]:
        """The scope actually available to the acting agent: the final link's
        scope intersected with every ancestor (attenuation-safe even when the
        chain itself is invalid)."""
        if not self.delegation_chain:
            return set()
        effective = set(self.delegation_chain[0].scope)
        for link in self.delegation_chain[1:]:
            effective &= set(link.scope)
        return effective

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_json(self) -> str:
        data = asdict(self)
        _drop_absent_task(data)
        return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)

    @classmethod
    def from_json(cls, raw: str) -> A2AGovernanceEnvelope:
        """Parse an envelope from JSON — fail closed on malformed input.

        Any structural defect (bad JSON, missing/unknown fields, wrong types)
        raises ``ValueError`` with a stable ``malformed_envelope:`` prefix.
        Callers must treat a parse failure as a rejected envelope; nothing is
        partially constructed.
        """
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise TypeError("top-level value must be an object")

            def _require_str_list(value: object, field: str) -> list:
                # A string is iterable and would silently become a tuple of
                # single characters - reject anything that is not a real list
                # of strings.
                if not isinstance(value, list):
                    raise TypeError(
                        f"{field} must be a list, got {type(value).__name__}"
                    )
                if not all(isinstance(v, str) for v in value):
                    raise TypeError(f"{field} must contain only strings")
                return value

            identity_data = data.pop("identity")
            if not isinstance(identity_data, dict):
                raise TypeError("identity must be an object")
            for key in ("agent_id", "agent_version", "issuer_org", "responsible_org"):
                if not isinstance(identity_data.get(key), str):
                    raise TypeError(f"identity.{key} must be a string")
            identity = AgentIdentity(**identity_data)

            chain_data = data.pop("delegation_chain")
            if not isinstance(chain_data, list):
                raise TypeError("delegation_chain must be a list")
            for link in chain_data:
                if not isinstance(link, dict):
                    raise TypeError("delegation link must be an object")
                for key in ("delegator", "delegatee", "issued_at"):
                    if not isinstance(link.get(key), str):
                        raise TypeError(f"link.{key} must be a string")
                for key in ("expires_at", "kid", "context_id", "task_id", "parent_digest",
                            "not_before"):
                    if key in link and link[key] is not None and not isinstance(link[key], str):
                        raise TypeError(f"link.{key} must be a string or null")
                conditions = link.get("conditions", [])
                if not isinstance(conditions, list) or not all(
                        isinstance(c, dict) for c in conditions):
                    raise TypeError("link.conditions must be a list of objects")
                if "signature" in link and not isinstance(link["signature"], str):
                    raise TypeError("link.signature must be a string")
            chain = tuple(
                DelegationLink(**{
                    **link,
                    "scope": tuple(_require_str_list(link.get("scope"), "link.scope")),
                    "conditions": tuple(dict(c) for c in link.get("conditions", [])),
                })
                for link in chain_data
            )
            declared_data = data.pop("declared_operation", None)
            declared = None
            if declared_data is not None:
                if not isinstance(declared_data, dict) or not isinstance(
                        declared_data.get("action"), str):
                    raise TypeError("declared_operation must be an object with an action")
                declared = DeclaredOperation(
                    action=declared_data["action"],
                    resources=tuple(_require_str_list(
                        declared_data.get("resources"), "declared_operation.resources")),
                )
            data["declared_operation"] = declared
            data["requested_scope"] = tuple(
                _require_str_list(data.get("requested_scope") or [], "requested_scope")
            )
            data["evidence_refs"] = tuple(
                _require_str_list(data.get("evidence_refs") or [], "evidence_refs")
            )
            for key in ("envelope_id", "protocol", "policy_version",
                        "issued_at", "audience", "nonce", "signature"):
                if key in data and not isinstance(data[key], str):
                    raise TypeError(f"{key} must be a string")
            for key in ("expires_at", "decision_ref", "tool_call_hash",
                        "display_name", "context_id", "task_id"):
                if key in data and data[key] is not None and not isinstance(data[key], str):
                    raise TypeError(f"{key} must be a string or null")
            if "is_signed" in data and not isinstance(data["is_signed"], bool):
                raise TypeError("is_signed must be a boolean")
            return cls(identity=identity, delegation_chain=chain, **data)
        except (TypeError, KeyError, AttributeError, json.JSONDecodeError) as exc:
            raise ValueError(f"malformed_envelope:{exc}") from exc


def durable_replay_guard(store: Any, *, verifier: str) -> Callable[[str], bool]:
    """A ``replay_guard`` over a durable nonce store, for one verifier identity.

    ``store`` is a :class:`remora.enforcement.nonce_store.DurableNonceStore`
    (SQLite file, PostgreSQL or the state endpoint). A nonce is consumed by an
    atomic insert, so it is refused after a restart and by every verifier
    process sharing the store. ``verifier`` should be the audience the
    verifier checks: nonces are kept per verifier identity, in a namespace of
    their own beside the lease nonces. A store that cannot answer raises; the
    envelope is then not verified at all, rather than verified as fresh.
    """
    if not verifier:
        raise ValueError("a replay guard names the verifier it consumes nonces for")
    scope = f"a2a:{verifier}"

    def seen(nonce: str) -> bool:
        return not store.try_consume(nonce, tenant_id=scope)

    return seen


_HMAC_BLOCK = 64  # SHA-256's block size, in bytes


def _hmac_equivalent(key: bytes) -> bytes:
    """The key HMAC-SHA256 actually uses (RFC 2104): a key longer than the
    block is replaced by its hash, and every key is zero-padded to the block.
    Two keys with the same result produce the same MACs."""
    raw = bytes(key)
    if len(raw) > _HMAC_BLOCK:
        raw = hashlib.sha256(raw).digest()
    return raw.ljust(_HMAC_BLOCK, b"\0")


def _shared_hmac_kids(link_keys: Mapping[str, RegisteredKey]) -> set[str]:
    """Kids whose HMAC key, as HMAC uses it, is registered for more than one principal."""
    owners: dict[bytes, set[str]] = {}
    for entry in link_keys.values():
        if entry.key:
            owners.setdefault(_hmac_equivalent(entry.key), set()).add(entry.principal)
    return {kid for kid, entry in link_keys.items()
            if entry.key and len(owners.get(_hmac_equivalent(entry.key), set())) > 1}


def _link_signature_ok(link: DelegationLink, registered: RegisteredKey) -> bool:
    """The link's signature under the registry entry's own algorithm."""
    unsigned = dataclass_replace(link, signature="")
    if registered.verification_key is not None:
        # The entry decides the algorithm: an HMAC signature never passes
        # against a public key, and an Ed25519 one never against an HMAC key.
        if not link.signature.startswith(ED25519_PREFIX):
            return False
        encoded = link.signature[len(ED25519_PREFIX):]
        try:
            canonical = base64.b64encode(base64.b64decode(encoded, validate=True)).decode()
        except (ValueError, TypeError):
            return False
        if canonical != encoded:
            # Unused padding bits would give one signature many spellings, and
            # the link many digests (link_digest names one issued instance).
            return False
        from remora.crypto import ALGORITHM, Signature, SignatureDomain
        from remora.crypto import verify as ed25519_verify

        signature = Signature(ALGORITHM, SignatureDomain.A2A_DELEGATION_LINK.value,
                              str(link.kid), link.signature[len(ED25519_PREFIX):])
        return ed25519_verify(SignatureDomain.A2A_DELEGATION_LINK, unsigned.signable_payload(),
                              signature, [registered.verification_key]).ok
    if link.signature.startswith(ED25519_PREFIX):
        return False
    expected = hmac.new(registered.key, unsigned.signable_payload(), hashlib.sha256).hexdigest()
    return _same_text(expected, link.signature)


def bound_task_or_none(envelope: A2AGovernanceEnvelope) -> TaskIdentity | None:
    """The envelope's task, or None when it names none or a malformed one."""
    try:
        return envelope.task_identity()
    except (TypeError, ValueError):
        return None


def _same_text(a: str, b: str) -> bool:
    """Constant-time equality for any text. ``compare_digest`` raises on a
    ``str`` that is not ASCII, and these values arrive from outside."""
    return hmac.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


def _drop_absent_task(data: dict) -> None:
    """Remove None-valued optional signed fields in place (see ``context_id``)."""
    for key in ("context_id", "task_id", "declared_operation"):
        if data.get(key) is None:
            data.pop(key, None)
    # The links' optional fields too, so a chain without them serialises and
    # signs as it did before they existed.
    for link in data.get("delegation_chain") or ():
        if isinstance(link, dict):
            if not link.get("conditions"):
                link.pop("conditions", None)
            for key in ("context_id", "task_id", "parent_digest", "not_before"):
                if link.get(key) is None:
                    link.pop(key, None)


def _parse_iso_or_none(value: str) -> datetime | None:
    """Parse an ISO-8601 timestamp; return None on any malformed input."""
    try:
        dt = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt
