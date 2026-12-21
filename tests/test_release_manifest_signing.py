# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Research-key signatures over release/provenance manifests (S10).

Every key is generated inside the test under tmp_path; no private key is
committed. The CLI is exercised in a subprocess so the exit codes the
verifier documents are the ones a release operator sees.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._security_extra import require_security_extra

require_security_extra()

ROOT = Path(__file__).resolve().parents[1]
SIGNER = ROOT / "scripts" / "sign_release_manifest.py"
VERIFIER = ROOT / "scripts" / "verify_release_manifest.py"


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


signer = _load(SIGNER)
verifier = _load(VERIFIER)


def _run(script: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    full_env = {**os.environ, "PYTHONPATH": str(ROOT), **(env or {})}
    return subprocess.run([sys.executable, str(script), *args], capture_output=True,
                          text=True, env=full_env, check=False)


@pytest.fixture()
def keyed(tmp_path: Path) -> dict[str, Path | str]:
    key_path = tmp_path / "keys" / "research.seed"
    key_path.parent.mkdir()
    made = _run(SIGNER, "--new-key", str(key_path))
    assert made.returncode == 0, made.stderr
    info = json.loads(made.stdout)
    assert (key_path.stat().st_mode & 0o777) == 0o600
    manifest = tmp_path / "dist" / "SHA256SUMS.txt"
    manifest.parent.mkdir()
    manifest.write_bytes(b"aa" * 32 + b"  remora_assurance-0.0.0-py3-none-any.whl\n")
    sig = tmp_path / "dist" / "SHA256SUMS.txt.research-sig.json"
    signed = _run(SIGNER, str(manifest), "--key-file", str(key_path), "--out", str(sig))
    assert signed.returncode == 0, signed.stderr
    return {"key": key_path, "pub": info["public_key"], "kid": info["kid"],
            "manifest": manifest, "sig": sig}


def test_signature_record_has_the_documented_fields(keyed: dict) -> None:
    record = json.loads(Path(keyed["sig"]).read_text())
    assert set(record) == {"domain", "alg", "kid", "manifest_path", "manifest_sha256",
                           "signed_at", "signature"}
    assert record["domain"] == "REMORA/PROVENANCE-MANIFEST/v1"
    assert record["alg"] == "Ed25519"
    assert record["kid"] == keyed["kid"]
    assert record["manifest_sha256"] == signer.sha256_file(Path(keyed["manifest"]))


def test_verifies_and_states_what_it_did_not_check(keyed: dict) -> None:
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key", keyed["pub"])
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.startswith("verified:")
    assert "NOT verified" in out.stdout and "reproduction" in out.stdout


def test_public_key_file_option(keyed: dict, tmp_path: Path) -> None:
    pub = tmp_path / "research.pub"
    pub.write_text(str(keyed["pub"]) + "\n")
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key-file", str(pub))
    assert out.returncode == 0, out.stdout


def test_changed_manifest_is_a_digest_mismatch(keyed: dict) -> None:
    Path(keyed["manifest"]).write_bytes(Path(keyed["manifest"]).read_bytes() + b"extra\n")
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key", keyed["pub"])
    assert out.returncode == verifier.EXIT_DIGEST_MISMATCH == 4
    assert "digest mismatch" in out.stdout


def test_altered_signed_field_is_a_bad_signature(keyed: dict) -> None:
    record = json.loads(Path(keyed["sig"]).read_text())
    record["manifest_sha256"] = "0" * 64
    Path(keyed["sig"]).write_text(json.dumps(record))
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key", keyed["pub"])
    assert out.returncode == verifier.EXIT_BAD_SIGNATURE == 3


def test_wrong_domain(keyed: dict) -> None:
    record = json.loads(Path(keyed["sig"]).read_text())
    record["domain"] = "REMORA/EVIDENCE/v1"
    Path(keyed["sig"]).write_text(json.dumps(record))
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key", keyed["pub"])
    assert out.returncode == verifier.EXIT_WRONG_DOMAIN == 5


def test_other_key_is_unknown_kid(keyed: dict, tmp_path: Path) -> None:
    other = tmp_path / "keys" / "other.seed"
    info = json.loads(_run(SIGNER, "--new-key", str(other)).stdout)
    out = _run(VERIFIER, str(keyed["manifest"]), str(keyed["sig"]), "--public-key", info["public_key"])
    assert out.returncode == verifier.EXIT_UNKNOWN_KID == 6


def test_signature_from_another_domain_does_not_verify(keyed: dict) -> None:
    """Same key bytes, same payload, different domain: the preimage differs."""
    from remora.crypto import SignatureDomain, SigningKey, sign

    seed = Path(keyed["key"]).read_text().strip()
    record = json.loads(Path(keyed["sig"]).read_text())
    foreign = sign(SignatureDomain.EVIDENCE, signer.statement_bytes(record),
                   SigningKey.from_text(seed, {SignatureDomain.EVIDENCE}))
    record["signature"] = foreign.value
    code, _ = verifier.verify_files(Path(keyed["manifest"]), record, str(keyed["pub"]))
    assert code == verifier.EXIT_BAD_SIGNATURE


def test_key_from_environment_variable(keyed: dict, tmp_path: Path) -> None:
    seed = Path(keyed["key"]).read_text().strip()
    sig = tmp_path / "env.sig.json"
    out = _run(SIGNER, str(keyed["manifest"]), "--key-env", "TEST_RESEARCH_SEED",
               "--out", str(sig), env={"TEST_RESEARCH_SEED": seed})
    assert out.returncode == 0, out.stderr
    ok = _run(VERIFIER, str(keyed["manifest"]), str(sig), "--public-key", keyed["pub"])
    assert ok.returncode == 0


def test_empty_environment_variable_is_refused(keyed: dict, tmp_path: Path) -> None:
    out = _run(SIGNER, str(keyed["manifest"]), "--key-env", "TEST_RESEARCH_SEED_UNSET",
               "--out", str(tmp_path / "x.json"), env={"TEST_RESEARCH_SEED_UNSET": ""})
    assert out.returncode == 2
    assert not (tmp_path / "x.json").exists()


def test_signer_refuses_a_key_path_inside_the_repository(keyed: dict, tmp_path: Path) -> None:
    inside = ROOT / "tests" / "research-key-that-must-not-exist.seed"
    assert not inside.exists()
    out = _run(SIGNER, str(keyed["manifest"]), "--key-file", str(inside),
               "--out", str(tmp_path / "x.json"))
    assert out.returncode == 2
    assert "inside the git work tree" in out.stderr
    assert not (tmp_path / "x.json").exists()
    with pytest.raises(signer.KeyLocationRefused):
        signer.check_key_location(inside)
    made = _run(SIGNER, "--new-key", str(inside))
    assert made.returncode == 2 and not inside.exists()


def test_signer_refuses_a_key_inside_any_git_work_tree(tmp_path: Path) -> None:
    other_repo = tmp_path / "other"
    other_repo.mkdir()
    subprocess.run(["git", "init", "-q", str(other_repo)], check=True)
    with pytest.raises(signer.KeyLocationRefused):
        signer.check_key_location(other_repo / "sub" / "k.seed")


def test_signer_requires_an_explicit_key_source(keyed: dict) -> None:
    out = _run(SIGNER, str(keyed["manifest"]))
    assert out.returncode == 2
