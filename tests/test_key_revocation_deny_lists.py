# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The deny-lists added on 2026-12-14, through the path a deployment uses.

``tests/test_key_revocation_all_domains.py`` shows that each verifier takes a
revocation input. This file drives the deployment-facing readers:

* ``REMORA_LIMITS_REVOKED_KIDS`` at the limit-policy loader;
* ``REMORA_CAM_REVOKED_KIDS`` at the capability-manifest loader;
* ``REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS`` in the AROMER bridge, where a
  signed proposal by a revoked key moves no threshold;
* ``--revoked-kid`` on the offline invocation-evidence verifier;
* ``REMORA_LEASE_REVOKED_KIDS`` for a format v1 Ed25519 lease, whose kid is
  derived from the verifying key.

In every case an unrelated kid on the list changes nothing, and the key stays
in the trusted set while it is refused.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("cryptography")

from remora.crypto import SignatureDomain, SigningKey, derive_kid, revoked_kids_from_text  # noqa: E402

D = SignatureDomain
ROOT = Path(__file__).resolve().parents[1]
UNRELATED = derive_kid(b"\x01" * 32)


def test_revoked_kids_from_text_drops_blanks() -> None:
    assert revoked_kids_from_text(None) == frozenset()
    assert revoked_kids_from_text(" , a ,,b ") == frozenset({"a", "b"})


# -- limit policy loader ---------------------------------------------------------------------------

def test_limit_policy_loader_reads_remora_limits_revoked_kids(
        monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    from remora.enforcement import cumulative_limits as cl
    from servers import execution_api
    from tests.limits.test_limits_unit import LIMITS, METERS

    key = SigningKey.generate({D.LIMIT_POLICY})
    document = cl.sign_policy({"schema": cl.SCHEMA, "meters": METERS, "limits": LIMITS},
                              key, "2026-12-14T00:00:00Z")
    monkeypatch.setenv("REMORA_LIMITS_TRUSTED_KEYS", key.verification_key().public_bytes.hex())
    monkeypatch.setenv("REMORA_LIMITS_REVOKED_KIDS", UNRELATED)
    assert execution_api._verified_limit_policy(document, True)["schema"] == cl.SCHEMA

    monkeypatch.setenv("REMORA_LIMITS_REVOKED_KIDS", f"{UNRELATED},{key.kid}")
    with pytest.raises(cl.LimitPolicyError, match="key_revoked"):
        execution_api._verified_limit_policy(document, True)


# -- capability manifest loader --------------------------------------------------------------------

def test_capability_manifest_loader_reads_remora_cam_revoked_kids(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    yaml = pytest.importorskip("yaml")
    from remora.governance.activation_manifest import (
        ManifestError,
        load_manifest_from_env,
        sign_manifest,
    )
    from tests.test_activation_manifest import MANIFEST

    key = SigningKey.generate({D.CAPABILITY_MANIFEST})
    path = tmp_path / "cam.yaml"
    path.write_text(yaml.safe_dump(sign_manifest(MANIFEST, key, "2026-12-14T00:00:00Z")),
                    encoding="utf-8")
    monkeypatch.setenv("REMORA_CAM_FILE", str(path))
    monkeypatch.setenv("REMORA_CAM_TRUSTED_KEYS", key.verification_key().public_bytes.hex())
    monkeypatch.setenv("REMORA_CAM_REVOKED_KIDS", UNRELATED)
    loaded = load_manifest_from_env(strict=True)
    assert loaded is not None and loaded.signer_kid == key.kid

    monkeypatch.setenv("REMORA_CAM_REVOKED_KIDS", key.kid)
    with pytest.raises(ManifestError) as exc:
        load_manifest_from_env(strict=True)
    assert "key_revoked" in str(exc.value)


# -- threshold proposals ---------------------------------------------------------------------------

def _signed_proposal(tmp_path: Path) -> tuple[SigningKey, Path]:
    from remora.aromer.integration.bridge import canonical_threshold_proposal_payload
    from remora.crypto import sign

    key = SigningKey.generate({D.THRESHOLD_PROPOSAL})
    payload = {
        "adjustments": [{"approved": True, "max_delta": 0.05}],
        "holdout_evidence_sha256": "ab" * 32,
        "issued_at": _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_id": "2026-W50",
    }
    signature = sign(D.THRESHOLD_PROPOSAL, canonical_threshold_proposal_payload(**payload), key)
    path = tmp_path / "candidate_threshold_adjustments.json"
    path.write_text(json.dumps({**payload, "signature": signature.to_dict()}), encoding="utf-8")
    return key, path


@pytest.mark.parametrize("via_env", [False, True])
def test_a_revoked_proposal_key_moves_no_threshold(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via_env: bool) -> None:
    from remora.aromer.integration.bridge import AromerAdapterBridge

    key, proposals = _signed_proposal(tmp_path)
    kwargs: dict[str, Any] = {}
    if via_env:
        monkeypatch.setenv("REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS", f"{UNRELATED},{key.kid}")
    else:
        kwargs["revoked_proposal_kids"] = [key.kid]
    bridge = AromerAdapterBridge(state_path=tmp_path / "state.json", proposals_path=proposals,
                                 proposal_verification_keys=[key.verification_key()], **kwargs)
    start = bridge.get_threshold("trust_critical_min")
    result = bridge._apply_friction_optimizer_proposals()
    assert result["applied"] == 0
    assert "key_revoked" in result["error"]
    assert bridge.get_threshold("trust_critical_min") == pytest.approx(start)
    assert proposals.exists()


def test_an_unrelated_revoked_kid_leaves_proposals_applying(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from remora.aromer.integration.bridge import AromerAdapterBridge

    key, proposals = _signed_proposal(tmp_path)
    monkeypatch.setenv("REMORA_THRESHOLD_PROPOSAL_REVOKED_KIDS", UNRELATED)
    bridge = AromerAdapterBridge(state_path=tmp_path / "state.json", proposals_path=proposals,
                                 proposal_verification_keys=[key.verification_key()])
    start = bridge.get_threshold("trust_critical_min")
    assert bridge._apply_friction_optimizer_proposals()["applied"] == 1
    assert bridge.get_threshold("trust_critical_min") == pytest.approx(start - 0.05)


# -- offline invocation-evidence verifier ----------------------------------------------------------

FIXTURES = ROOT / "integrations" / "invocation-evidence" / "fixtures"
VERIFIER = ROOT / "integrations" / "invocation-evidence" / "verify_invocation_evidence.py"


def _offline_verifier() -> Any:
    spec = importlib.util.spec_from_file_location("_offline_verifier", VERIFIER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _matching_case() -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    keys = json.loads((FIXTURES / "keys.json").read_text())
    bundle = json.loads((FIXTURES / "cases" / "01-matching-pair" / "bundle.json").read_text())
    body = (FIXTURES / "request-7.json").read_bytes()
    return keys, bundle, {"jsonrpc_id": "7", "body_sha256": hashlib.sha256(body).hexdigest()}


@pytest.mark.parametrize(("which", "claim", "code"), [
    ("evidence", "export_authentic", "evidence_key_revoked"),
    ("grant", "authority_bound", "grant_key_revoked"),
    ("lease", "authority_bound", "lease_key_revoked"),
])
def test_offline_verifier_reports_a_revoked_pinned_key_as_not_established(
        which: str, claim: str, code: str) -> None:
    verifier = _offline_verifier()
    keys, bundle, ref = _matching_case()
    raw = {k: bytes.fromhex(keys[f"{k}_public_key_hex"]) for k in ("evidence", "grant", "lease")}

    def check(revoked: list[str]) -> dict[str, Any]:
        return verifier.verify(bundle, evidence_key=raw["evidence"], grant_key=raw["grant"],
                               lease_key=raw["lease"], tenant=keys["tenant"], capture_ref=ref,
                               revoked_kids=revoked)

    assert check([UNRELATED])["claims"][claim]["result"] == "ESTABLISHED"
    result = check([verifier.kid_of(raw[which])])["claims"][claim]
    assert result["result"] == "NOT_ESTABLISHED"
    assert code in result["codes"]


def test_offline_verifier_cli_takes_revoked_kid() -> None:
    verifier = _offline_verifier()
    keys, _bundle, ref = _matching_case()
    lease_kid = verifier.kid_of(bytes.fromhex(keys["lease_public_key_hex"]))
    out = subprocess.run(
        [sys.executable, "-I", str(VERIFIER), "--tenant", keys["tenant"],
         "--evidence-key", keys["evidence_public_key_hex"],
         "--grant-key", keys["grant_public_key_hex"],
         "--lease-key", keys["lease_public_key_hex"],
         "--bundle", str(FIXTURES / "cases" / "01-matching-pair" / "bundle.json"),
         "--jsonrpc-id", ref["jsonrpc_id"], "--body-sha256", ref["body_sha256"],
         "--revoked-kid", lease_kid],
        capture_output=True, text=True, check=False)
    # A revocation is not a contradiction: the exit code stays 0.
    assert out.returncode == 0, out.stderr
    claims = json.loads(out.stdout)["claims"]
    assert claims["authority_bound"]["result"] == "NOT_ESTABLISHED"


# -- format v1 Ed25519 lease -----------------------------------------------------------------------

_LEASE_ENVS = (
    "REMORA_LEASE_SIGNING_KEY", "REMORA_PDP_SIGNING_KEY", "REMORA_LEASE_SIGNING_KID",
    "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC", "REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE",
    "REMORA_LEASE_REVOKED_KIDS", "REMORA_LEASE_ACCEPT_HMAC", "REMORA_RUNTIME_PROFILE",
    "REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS",
)


def _v1_lease(monkeypatch: pytest.MonkeyPatch, key: SigningKey) -> Any:
    from remora.enforcement.lease import ExecutionLease

    for name in _LEASE_ENVS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REMORA_SIGNATURE_FORMAT", "v1")
    monkeypatch.setenv("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE", key.seed.hex())
    lease = ExecutionLease.issue(
        decision="accept", tenant_id="acme", actor_identity="agent-1", tool_name="wo_close",
        arguments={"id": "WO-1"}, target_environment="prod", policy_bundle_hash="b1",
        issued_at=datetime.now(UTC).isoformat())
    assert lease.sig_alg == "ed25519"
    monkeypatch.delenv("REMORA_LEASE_SIGNING_KEY_ED25519_PRIVATE")
    monkeypatch.setenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC",
                       key.verification_key().public_bytes.hex())
    return lease


def test_a_v1_lease_by_a_revoked_key_is_refused_live_and_read_historically(
        monkeypatch: pytest.MonkeyPatch) -> None:
    key = SigningKey.generate({D.EXECUTION_LEASE})
    lease = _v1_lease(monkeypatch, key)
    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", UNRELATED)
    assert lease.verify_authenticity().verified
    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", key.kid)
    assert lease.verify_authenticity().reason == "lease_key_revoked"
    historical = lease.verify_historical()
    assert historical.verified and historical.reason == "historical_v1"


def test_a_v1_lease_by_a_previous_key_verifies_during_the_overlap(
        monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = SigningKey.generate({D.EXECUTION_LEASE}), SigningKey.generate({D.EXECUTION_LEASE})
    lease = _v1_lease(monkeypatch, old)
    monkeypatch.setenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC",
                       new.verification_key().public_bytes.hex())
    assert lease.verify_authenticity().reason == "signature_invalid"
    monkeypatch.setenv("REMORA_LEASE_VERIFY_KEY_ED25519_PUBLIC_PREVIOUS",
                       old.verification_key().public_bytes.hex())
    assert lease.verify_authenticity().verified
    monkeypatch.setenv("REMORA_LEASE_REVOKED_KIDS", old.kid)
    assert lease.verify_authenticity().reason == "lease_key_revoked"
