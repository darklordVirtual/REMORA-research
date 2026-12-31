# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Falsification tests for the public key register gate.

The gate passes on the committed register; each test below breaks one
property and asserts the gate reports it.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTER_PATH = ROOT / "docs" / "assurance" / "key_register_v1.yaml"


def _load_gate():
    spec = importlib.util.spec_from_file_location(
        "check_key_register", ROOT / "scripts" / "check_key_register.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load_gate()


@pytest.fixture
def register() -> dict:
    return yaml.safe_load(REGISTER_PATH.read_text(encoding="utf-8"))


def _purpose(register: dict, pid: str) -> dict:
    return next(p for p in register["purposes"] if p["id"] == pid)


def _findings(register: dict) -> list[str]:
    return gate.check(register, ROOT)


def test_committed_register_passes(register: dict) -> None:
    assert _findings(register) == []
    assert gate.main([]) == 0


def test_published_lease_key_kid_is_derived_and_matches_published_fingerprint(
    register: dict,
) -> None:
    key = _purpose(register, "KP-01")["keys"][0]
    digest = hashlib.sha256(bytes.fromhex(key["public_key"])).hexdigest()
    assert key["kid"] == "ed25519-" + digest
    # authority-custody-evidence.md publishes the first 8 bytes of the digest.
    assert digest.startswith("07801ac026e4c470")


def test_kid_mismatch_fails(register: dict) -> None:
    key = _purpose(register, "KP-01")["keys"][0]
    key["kid"] = "ed25519-" + "0" * 64
    assert any("is not derive_kid" in f for f in _findings(register))


def test_fingerprint_mismatch_fails(register: dict) -> None:
    _purpose(register, "KP-01")["keys"][0]["fingerprint_sha256_prefix"] = "deadbeefdeadbeef"
    assert any("fingerprint_sha256_prefix" in f for f in _findings(register))


def test_unknown_domain_tag_fails(register: dict) -> None:
    _purpose(register, "KP-02")["domain_tags"].append("REMORA/NOT-A-DOMAIN/v1")
    assert any("not a SignatureDomain value" in f for f in _findings(register))


def test_unregistered_domain_fails(register: dict) -> None:
    _purpose(register, "KP-07")["domain_tags"] = []
    assert any("REMORA/OPERATOR-STATEMENT/v1" in f and "not registered" in f
               for f in _findings(register))


def test_domain_registered_twice_fails(register: dict) -> None:
    _purpose(register, "KP-02")["domain_tags"].append("REMORA/EXECUTION-LEASE/v2")
    assert any("already registered" in f for f in _findings(register))


@pytest.mark.parametrize("field", ["private_key", "seed", "signing_secret"])
def test_private_field_name_refused(register: dict, field: str) -> None:
    _purpose(register, "KP-01")["keys"][0][field] = "x"
    assert any("private key material" in f for f in _findings(register))


def test_64_byte_value_refused(register: dict) -> None:
    _purpose(register, "KP-02")["note"] = "ab" * 64
    assert any("64 bytes" in f for f in _findings(register))


def test_pem_private_block_refused(register: dict) -> None:
    _purpose(register, "KP-02")["note"] = "-----BEGIN PRIVATE KEY-----\nMC4C\n"
    assert any("PEM private key" in f for f in _findings(register))


def test_symmetric_purpose_with_key_fails(register: dict) -> None:
    lease_key = copy.deepcopy(_purpose(register, "KP-01")["keys"][0])
    _purpose(register, "KP-14")["keys"] = [lease_key]
    assert any("symmetric purpose has no public material" in f for f in _findings(register))


def test_published_without_keys_fails(register: dict) -> None:
    _purpose(register, "KP-02")["publication"] = "published"
    assert any("requires keys" in f for f in _findings(register))


def test_wrong_length_key_fails(register: dict) -> None:
    _purpose(register, "KP-01")["keys"][0]["public_key"] = "ab" * 31
    assert any("Ed25519 public keys are 32" in f for f in _findings(register))


def test_key_absent_from_cited_evidence_fails(register: dict) -> None:
    key = _purpose(register, "KP-01")["keys"][0]
    other = bytes(range(32))
    key["public_key"] = other.hex()
    key["kid"] = "ed25519-" + hashlib.sha256(other).hexdigest()
    key.pop("fingerprint_sha256_prefix")
    findings = _findings(register)
    assert any("does not appear in" in f for f in findings)
    assert not any("is not derive_kid" in f for f in findings)


def test_undeclared_verifier_env_fails(register: dict) -> None:
    _purpose(register, "KP-02")["verifiers"][0]["env"] = "REMORA_UNDECLARED_KEYS"
    assert any("not declared in" in f for f in _findings(register))


def test_bad_status_and_window_fail(register: dict) -> None:
    key = _purpose(register, "KP-01")["keys"][0]
    key["status"] = "trusted"
    key["valid_from"] = "2026-09-01"
    key["valid_until"] = "2026-08-01"
    findings = _findings(register)
    assert any("status 'trusted'" in f for f in findings)
    assert any("valid_from must be before valid_until" in f for f in findings)


def test_base64_encoding_accepted(register: dict) -> None:
    import base64

    key = _purpose(register, "KP-01")["keys"][0]
    raw = bytes.fromhex(key["public_key"])
    key["public_key"] = base64.b64encode(raw).decode()
    key["encoding"] = "base64"
    # Only the evidence binding fails: the evidence publishes the hex form.
    findings = _findings(register)
    assert findings and all("does not appear in" in f for f in findings)
