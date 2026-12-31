# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The PyPI attestation record must agree with the adoption ledger (offline)."""

from __future__ import annotations

import copy
import importlib.util
import json

import pytest
import yaml


def _load(repo_root):
    path = repo_root / "scripts/verify_external_attestations.py"
    spec = importlib.util.spec_from_file_location("verify_external_attestations", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    record = json.loads((repo_root / module.RECORD).read_text(encoding="utf-8"))
    ledger = yaml.safe_load((repo_root / module.LEDGER).read_text(encoding="utf-8"))
    return module, record, ledger


@pytest.mark.docgate
def test_committed_record_matches_ledger(repo_root):
    module, record, ledger = _load(repo_root)
    assert record["entries"], "record must not be empty"
    assert module.offline_errors(record, ledger) == []
    assert module.main(["--root", str(repo_root)]) == 0


@pytest.mark.docgate
@pytest.mark.parametrize("field", ["sha256", "source_commit", "rekor_log_index"])
def test_note_must_repeat_recorded_value(repo_root, field):
    module, record, ledger = _load(repo_root)
    record = copy.deepcopy(record)
    value = record["entries"][0][field]
    record["entries"][0][field] = (
        987654321098 if isinstance(value, int) else ("f" * len(value))
    )
    assert any(
        "ledger note does not repeat" in e
        for e in module.offline_errors(record, ledger)
    )


@pytest.mark.docgate
def test_unknown_event_fails(repo_root):
    module, record, ledger = _load(repo_root)
    record = copy.deepcopy(record)
    record["entries"][0]["ext_id"] = "EXT-9999"
    assert any(
        "no such EXTERNAL_ADOPTION event" in e
        for e in module.offline_errors(record, ledger)
    )


@pytest.mark.docgate
def test_pinned_source_must_be_the_attested_commit(repo_root):
    module, record, ledger = _load(repo_root)
    ledger = copy.deepcopy(ledger)
    target = next(e for e in ledger["events"] if e["id"] == "EXT-0018")
    target["source"]["commit"] = "8c0cdc7b543d8879dc965491f95f1413aa018fc1"
    assert any(
        "is not the attested commit" in e for e in module.offline_errors(record, ledger)
    )


@pytest.mark.docgate
def test_duplicate_entry_fails(repo_root):
    module, record, ledger = _load(repo_root)
    record = copy.deepcopy(record)
    record["entries"].append(copy.deepcopy(record["entries"][0]))
    assert any("duplicate entry" in e for e in module.offline_errors(record, ledger))


def test_der_utf8_rejects_other_encodings(repo_root):
    module, _, _ = _load(repo_root)
    assert module._der_utf8(b"\x0c\x03abc") == "abc"
    with pytest.raises(ValueError):
        module._der_utf8(b"\x04\x03abc")
