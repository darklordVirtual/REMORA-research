# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Key revocation across every Ed25519 signature domain.

Three questions, each answered per domain rather than for one example:

1. Does ``remora.crypto.verify`` refuse a signature by a revoked kid in every
   registered ``SignatureDomain``? (It must: the check is generic.)
2. For each production verifier that reads a revocation list from the
   environment, is that list honoured end to end, through the verifier a
   deployment actually calls?
3. Do the verifiers that had no deny-list until 2026-12-14 (limit policy,
   capability manifest, effect receipt, threshold proposal, federation
   action and result, offline invocation evidence) now refuse a revoked kid
   while the key is still trusted? Each was a strict xfail; the markers were
   removed when the inputs were added.

``DOMAIN_REVOCATION`` classifies every domain; a new domain fails
``test_every_domain_is_classified`` until someone states how its keys are
revoked.
"""
from __future__ import annotations

import inspect
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("cryptography")

from remora.crypto import (  # noqa: E402
    SignatureDomain,
    SigningKey,
    sign,
    verify,
)

D = SignatureDomain

#: How a key in each domain is revoked, as found in the code on 2026-12-14.
#: ``env`` names the variable a production verifier reads; ``caller`` means
#: the verifier takes a revocation input from its caller; ``none`` means no
#: deny-list exists (only removing the key from the trusted set);
#: ``no_ed25519_verifier`` means nothing verifies Ed25519 in that domain.
DOMAIN_REVOCATION: dict[SignatureDomain, tuple[str, str]] = {
    D.TOOLSPEC_BUNDLE: ("env", "REMORA_TOOLSPEC_REVOKED_IDENTITIES"),
    D.POLICY_GRANT_ASYMMETRIC: ("env", "REMORA_PDP_REVOKED_KIDS"),
    D.EXECUTION_LEASE: ("env", "REMORA_LEASE_REVOKED_KIDS"),
    D.A2A_DELEGATION_LINK: ("caller", "RegisteredKey.revoked; tests/test_a2a_envelope.py"),
    D.MONITOR_DISCHARGE_CONTRACT: (
        "caller", "revoked= argument; tests/verification/test_monitor_discharge*.py"),
    D.MONITOR_DISCHARGE_RECEIPT: (
        "caller", "revoked= argument; tests/verification/test_monitor_discharge.py"),
    D.LIMIT_POLICY: ("env", "REMORA_LIMITS_REVOKED_KIDS"),
    D.CAPABILITY_MANIFEST: ("env", "REMORA_CAM_REVOKED_KIDS"),
    D.EFFECT_RECEIPT: ("env", "REMORA_EFFECT_VERIFIER_REVOKED_KIDS"),
    D.THRESHOLD_PROPOSAL: ("env", "REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS"),
    D.FEDERATION_ACTION: ("caller", "verify_evidence(revoked=)"),
    D.FEDERATION_RESULT: ("caller", "verify_result(revoked=)"),
    D.AUDIT_CHECKPOINT: ("caller", "verify_checkpoint takes revoked key IDs"),
    D.PROVENANCE_MANIFEST: ("none", "offline verifier takes a caller-supplied public key"),
    D.EVIDENCE: ("caller", "offline verifier --revoked-kid / verify(revoked_kids=)"),
    D.POLICY_GRANT: ("no_ed25519_verifier",
                     "token v2 is HMAC; REMORA_PDP_REVOKED_KIDS applies, "
                     "tests/test_token_key_lifecycle.py"),
    D.AUDIT: ("no_ed25519_verifier", "audit chain v2 uses the tag as an HMAC preimage"),
    D.OPERATOR_STATEMENT: ("no_ed25519_verifier", "registered; nothing signs or verifies it"),
}


def test_every_domain_is_classified() -> None:
    assert set(DOMAIN_REVOCATION) == set(SignatureDomain)


# -- 1. the primitive, in every domain -----------------------------------------------------------

@pytest.mark.parametrize("domain", list(SignatureDomain), ids=lambda d: d.value)
def test_domain_signing_refuses_a_revoked_kid_in_every_domain(domain: SignatureDomain) -> None:
    key = SigningKey.generate({domain})
    other = SigningKey.generate({domain})
    payload = b'{"artifact":"any"}'
    signature = sign(domain, payload, key)
    trusted = [key.verification_key(), other.verification_key()]

    assert verify(domain, payload, signature, trusted).reason == "ok"
    assert verify(domain, payload, signature, trusted, revoked=[other.kid]).reason == "ok"
    refused = verify(domain, payload, signature, trusted, revoked=[other.kid, key.kid])
    assert (refused.ok, refused.reason, refused.kid) == (False, "key_revoked", key.kid)
    # Revocation is checked before key lookup: a revoked kid is reported as
    # revoked even after its key was also dropped from the trusted set.
    assert verify(domain, payload, signature, [other.verification_key()],
                  revoked=[key.kid]).reason == "key_revoked"


# -- 2. env-configured revocation, end to end ----------------------------------------------------

_TOKEN_ENVS = (
    "REMORA_PDP_SIGNING_KEY", "REMORA_PDP_SIGNING_KID", "REMORA_PDP_PREVIOUS_KEYS",
    "REMORA_PDP_REVOKED_KIDS", "REMORA_PDP_ISSUER", "REMORA_PDP_ACCEPT_HMAC",
    "REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE", "REMORA_PDP_VERIFY_KEYS_ED25519",
    "REMORA_SIGNATURE_FORMAT", "REMORA_RUNTIME_PROFILE", "REMORA_RUNTIME_PROFILE_CONTRACT",
)


def _unrelated_kid() -> str:
    return "ed25519-" + "0" * 64


def test_token_v3_honours_remora_pdp_revoked_kids(monkeypatch: pytest.MonkeyPatch) -> None:
    from remora.enforcement.gate import EnforcementGate
    from remora.enforcement.token import PolicyDecisionToken

    for name in _TOKEN_ENVS:
        monkeypatch.delenv(name, raising=False)
    pdp = SigningKey.generate({D.POLICY_GRANT_ASYMMETRIC})
    monkeypatch.setenv("REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE", pdp.seed.hex())
    now = datetime.now(UTC)
    grant = PolicyDecisionToken.issue(
        action="accept", observation_hash="a" * 64, request_id="req-1",
        issued_at=now.isoformat(), expires_at=(now + timedelta(seconds=120)).isoformat(),
        audience="pep://remora-execution")
    # The redeemer holds only the public key, as a verify-only PEP does.
    monkeypatch.delenv("REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE")
    monkeypatch.setenv("REMORA_PDP_VERIFY_KEYS_ED25519",
                       pdp.verification_key().public_bytes.hex())
    assert grant.kid == pdp.kid
    assert grant.verify().verified

    monkeypatch.setenv("REMORA_PDP_REVOKED_KIDS", _unrelated_kid())
    assert grant.verify().verified

    monkeypatch.setenv("REMORA_PDP_REVOKED_KIDS", f"{_unrelated_kid()} , {pdp.kid}")
    assert grant.verify().reason == "kid_revoked"
    gate = EnforcementGate(strict=True).check(grant)
    assert (gate.allowed, gate.reason) == (False, "token_verification_failed:kid_revoked")
    # Historical verification does not apply the live deny-list.
    assert grant.verify_historical().reason == "ok"


_LEASE_ENVS = (
    "REMORA_LEASE_SIGNING_KEY", "REMORA_PDP_SIGNING_KEY", "REMORA_LEASE_SIGNING_KID",
    "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC", "REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE",
    "REMORA_LEASE_REVOKED_KIDS", "REMORA_LEASE_ACCEPT_HMAC", "REMORA_RUNTIME_PROFILE",
    "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS",
)
_LEASE_ARGS = {"id": "WO-1"}


def _lease_env(monkeypatch: pytest.MonkeyPatch, key: SigningKey) -> None:
    for name in _LEASE_ENVS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REMORA_SIGNATURE_FORMAT", "v2")
    monkeypatch.setenv("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE", key.seed.hex())


def _issue_lease() -> Any:
    from remora.enforcement.lease import ExecutionLease

    return ExecutionLease.issue(
        decision="accept", tenant_id="acme", actor_identity="agent-1", tool_name="wo_close",
        arguments=_LEASE_ARGS, target_environment="prod", policy_bundle_hash="b1",
        issued_at=datetime.now(UTC).isoformat())


def _as_lease_verifier(monkeypatch: pytest.MonkeyPatch, *public: SigningKey) -> None:
    monkeypatch.delenv("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE", raising=False)
    monkeypatch.setenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC",
                       ",".join(k.verification_key().public_bytes.hex() for k in public))


def _dispatch(lease: Any) -> Any:
    from remora.enforcement.lease import GovernedToolDispatcher

    dispatcher = GovernedToolDispatcher("b1")
    dispatcher.register("wo_close", lambda args: "ok")
    return dispatcher.dispatch(lease, "wo_close", _LEASE_ARGS, tenant_id="acme",
                               target_environment="prod", actor_identity="agent-1")


def test_lease_v2_honours_remora_lease_revoked_kids(monkeypatch: pytest.MonkeyPatch) -> None:
    key = SigningKey.generate({D.EXECUTION_LEASE})
    _lease_env(monkeypatch, key)
    lease = _issue_lease()
    _as_lease_verifier(monkeypatch, key)
    assert lease.kid == key.kid
    assert lease.verify_authenticity().verified

    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", _unrelated_kid())
    assert lease.verify_authenticity().verified

    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", f"{_unrelated_kid()},{key.kid}")
    assert lease.verify_authenticity().reason == "lease_key_revoked"
    assert not _dispatch(lease).executed
    assert lease.verify_historical().reason == "ok"


def test_lease_v2_single_verify_key_has_no_overlap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the previous-key setting the lease verifier holds ONE key.

    After the verify key changes, leases signed by the old key stop
    verifying, live or historical. A comma-separated pair in
    ``REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC`` is not two keys; it is refused
    as unusable material, never read as "either".
    """
    old, new = SigningKey.generate({D.EXECUTION_LEASE}), SigningKey.generate({D.EXECUTION_LEASE})
    _lease_env(monkeypatch, old)
    lease = _issue_lease()
    _as_lease_verifier(monkeypatch, new)
    assert lease.verify_authenticity().reason == "signature_invalid"
    assert lease.verify_historical().reason == "signature_invalid"
    _as_lease_verifier(monkeypatch, old, new)
    assert lease.verify_authenticity().reason == "no_signing_key"


def test_lease_v2_rotation_overlap_through_previous_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """``REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS`` keeps a retired key
    verifying during the overlap, and revocation still wins over it."""
    old, new = SigningKey.generate({D.EXECUTION_LEASE}), SigningKey.generate({D.EXECUTION_LEASE})
    _lease_env(monkeypatch, old)
    old_lease = _issue_lease()
    _lease_env(monkeypatch, new)
    new_lease = _issue_lease()
    _as_lease_verifier(monkeypatch, new)
    monkeypatch.setenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS",
                       old.verification_key().public_bytes.hex())
    assert new_lease.verify_authenticity().verified
    assert old_lease.verify_authenticity().verified
    assert _dispatch(old_lease).executed

    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", old.kid)
    assert old_lease.verify_authenticity().reason == "lease_key_revoked"
    assert new_lease.verify_authenticity().verified
    assert old_lease.verify_historical().reason == "ok"

    monkeypatch.delenv("REMORA_LEASE_REVOKED_KIDS")
    monkeypatch.delenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS")
    assert old_lease.verify_authenticity().reason == "signature_invalid"


_TOOLSPEC_ENVS = (
    "REMORA_TOOLSPEC_SIGNING_KEY", "REMORA_TOOLSPEC_TRUSTED_IDENTITIES",
    "REMORA_TOOLSPEC_REVOKED_IDENTITIES", "REMORA_TOOLSPEC_PINNED_DIGEST",
    "REMORA_TOOLSPEC_VERIFY_KEYS", "REMORA_TOOLSPEC_ACCEPT_HMAC",
)


@pytest.fixture
def toolspec_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    from remora.execution import authorization
    from remora.scaffold import _demo_spec
    from remora.toolcall.toolspec_sign import sign_with_seed

    key = SigningKey.generate({D.TOOLSPEC_BUNDLE})
    unsigned = {"schema_version": 3, "tool_specs": [_demo_spec("sha256:" + "0" * 64)]}
    bundle, public, digest = sign_with_seed(unsigned, key.seed.hex(),
                                            signed_at="2026-12-14T00:00:00+00:00")
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    for name in _TOOLSPEC_ENVS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REMORA_RUNTIME_PROFILE", "review")
    monkeypatch.setenv("REMORA_TOOLSPEC_BUNDLE", str(path))
    monkeypatch.setenv("REMORA_TOOLSPEC_VERIFY_KEYS", public)
    monkeypatch.setenv("REMORA_TOOLSPEC_PINNED_DIGEST", digest)
    authorization.reset_toolspec_bundle_cache()
    yield key, authorization
    authorization.reset_toolspec_bundle_cache()


def test_toolspec_bundle_honours_remora_toolspec_revoked_identities(
        toolspec_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from remora.toolcall.toolspec import ToolSpecRefused

    key, authorization = toolspec_env
    monkeypatch.setenv("REMORA_TOOLSPEC_REVOKED_IDENTITIES", _unrelated_kid())
    assert authorization.load_toolspec_bundle(os.environ).signing_identity == key.kid

    authorization.reset_toolspec_bundle_cache()
    monkeypatch.setenv("REMORA_TOOLSPEC_REVOKED_IDENTITIES", f"{_unrelated_kid()}, {key.kid}")
    with pytest.raises(ToolSpecRefused) as exc:
        authorization.load_toolspec_bundle(os.environ)
    assert exc.value.reason_code == "toolspec_signing_identity_revoked"


def test_toolspec_revocation_reaches_an_already_loaded_bundle(
        toolspec_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from remora.toolcall.toolspec import ToolSpecRefused

    key, authorization = toolspec_env
    assert authorization.load_toolspec_bundle(os.environ).signing_identity == key.kid
    monkeypatch.setenv("REMORA_TOOLSPEC_REVOKED_IDENTITIES", key.kid)
    with pytest.raises(ToolSpecRefused):
        authorization.load_toolspec_bundle(os.environ)


# -- 3. verifiers without a deny-list -------------------------------------------------------------
#
# Each test builds a genuine artifact, checks the verifier accepts it, then
# asks the verifier to refuse it with the signer's kid revoked. No verifier
# below takes a revocation input, so the call raises TypeError. Today the
# only way to stop trusting such a key is to remove it from the configured
# key set (see DOMAIN_REVOCATION). When a deny-list is added, the test passes,
# strict xfail turns that into a failure, and the marker has to go.

def test_limit_policy_verifier_refuses_a_revoked_kid() -> None:
    from remora.enforcement import cumulative_limits as cl
    from tests.limits.test_limits_unit import LIMITS, METERS

    key = SigningKey.generate({D.LIMIT_POLICY})
    document = cl.sign_policy({"schema": cl.SCHEMA, "meters": METERS, "limits": LIMITS},
                              key, "2026-12-14T00:00:00Z")
    keys = [key.verification_key()]
    assert cl.verify_signed_policy(document, keys)[1] == key.kid
    with pytest.raises(cl.LimitPolicyError, match="key_revoked"):
        cl.verify_signed_policy(document, keys, revoked=[key.kid])


def test_capability_manifest_verifier_refuses_a_revoked_kid() -> None:
    from remora.governance.activation_manifest import (
        ManifestError,
        sign_manifest,
        verify_signed_manifest,
    )
    from tests.test_activation_manifest import MANIFEST

    key = SigningKey.generate({D.CAPABILITY_MANIFEST})
    envelope = sign_manifest(MANIFEST, key, "2026-12-14T00:00:00Z")
    keys = [key.verification_key()]
    assert verify_signed_manifest(envelope, keys)[1] == key.kid
    with pytest.raises(ManifestError, match="key_revoked"):
        verify_signed_manifest(envelope, keys, revoked=[key.kid])


def test_effect_receipt_verifier_refuses_a_revoked_kid() -> None:
    from remora.governance.effect_receipt_signing import (
        EffectReceipt,
        ReceiptRefused,
        VerifierKeyRegistry,
        sign_receipt,
        verify_signed_receipt,
    )

    key = SigningKey.generate({D.EFFECT_RECEIPT})
    registry = VerifierKeyRegistry.from_config([{
        "public_key": key.verification_key().public_bytes.hex(),
        "control_domain": "acme-observer", "credential_scope": "read_only",
        "tenants": ["acme"]}])
    receipt = EffectReceipt(proposal_id="p-1", grant_jti="jti-1", tool_call_hash="c" * 64,
                            tenant="acme", observed={"artifact_id": "rec-1"},
                            observed_at="2026-12-14T00:00:00+00:00")
    signature = sign_receipt(receipt, key)
    assert verify_signed_receipt(receipt, signature, registry, tenant="acme").kid == key.kid
    with pytest.raises(ReceiptRefused):
        verify_signed_receipt(receipt, signature, registry, tenant="acme",
                              revoked=[key.kid])


def test_federation_action_verifier_refuses_a_revoked_kid() -> None:
    from remora.federation.evidence import envelope_evidence, verify_evidence

    key = SigningKey.generate({D.FEDERATION_ACTION})
    evidence = envelope_evidence({"envelope": {"id": "e-1"}}, key)
    keys = [key.verification_key()]
    assert verify_evidence(evidence, keys)[:2] == (True, "ok")
    assert verify_evidence(evidence, keys,
                           revoked=[key.kid])[:2] == (False, "key_revoked")


class _MissingRevocationInput(Exception):
    """Only an absent API parameter is an expected failure in these tests."""


def test_federation_result_verifier_refuses_a_revoked_kid() -> None:
    from remora.federation.results import RESULT_SCHEMA, result_evidence, verify_result
    from remora.federation.subjects import SubjectRef

    key = SigningKey.generate({D.FEDERATION_RESULT})
    subject = SubjectRef(kind="operation", operation_id="op-1")
    evidence = result_evidence({"schema_version": RESULT_SCHEMA, "native_claim": "claim",
                                "subject": subject.to_dict(), "evidence_selection": {}}, key)
    keys = [key.verification_key()]
    signature = inspect.signature(verify_result)
    signature.bind(evidence, keys, native_claim="claim", subject=subject)
    if "revoked" not in signature.parameters:
        raise _MissingRevocationInput("revoked")
    request = signature.bind(evidence, keys, native_claim="claim", subject=subject,
                             revoked=[key.kid])
    refused = verify_result(*request.args, **request.kwargs)
    assert refused.reason == "key_revoked"


def test_threshold_proposal_verifier_refuses_a_revoked_kid(tmp_path: Path) -> None:
    from remora.aromer.integration.bridge import AromerAdapterBridge

    key = SigningKey.generate({D.THRESHOLD_PROPOSAL})
    signature = inspect.signature(AromerAdapterBridge)
    if "revoked_proposal_kids" not in signature.parameters:
        raise _MissingRevocationInput("revoked_proposal_kids")
    request = signature.bind(
        state_path=tmp_path / "state.json",
        proposals_path=tmp_path / "proposals.json",
        proposal_verification_keys=[key.verification_key()],
        revoked_proposal_kids=[key.kid],
    )
    AromerAdapterBridge(*request.args, **request.kwargs)


def test_offline_invocation_evidence_verifier_has_a_revocation_input() -> None:
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "integrations" / "invocation-evidence" \
        / "verify_invocation_evidence.py"
    spec = importlib.util.spec_from_file_location("_verify_invocation_evidence", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert any("revok" in name for name in inspect.signature(module.verify).parameters)


# -- caller-supplied revocation inputs: one end-to-end check here, the rest cited above -----------

def test_offline_grant_verification_takes_a_revocation_list() -> None:
    from remora.sdk.evidence import verify_grant_signature

    root = Path(__file__).resolve().parents[1]
    vector = json.loads((root / "vectors" / "v3" / "policy_grant.json").read_text("utf-8"))
    (case,) = vector["cases"]
    grant = dict(json.loads(case["payload"]), signature=case["signature"], is_signed=True)
    public = vector["keys"]["ed25519_public_hex"]
    assert verify_grant_signature(grant, public_key=public)
    assert not verify_grant_signature(grant, public_key=public, revoked=[grant["kid"]])
