"""A check's last line must describe what it compared, not what its name promises.

Four checks passed with a message that claimed more than the run had done:
the prose gate named a comparison it had skipped, the status-block check
named a file it does not read, the signature gate was green while unarmed,
and the provenance manifest was compared with its own snapshot only. None of
these tests loosens a threshold; each pins the wording to the fact.
"""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_prose_gate_says_when_the_base_comparison_was_skipped(monkeypatch, capsys):
    prose = _load("check_prose_style")
    monkeypatch.setattr(prose, "load_base_baseline", lambda: None)
    monkeypatch.setattr(prose, "is_gated_ci", lambda: False)
    assert prose.main([]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert "SKIPPED" in last and "working tree only" in last


def test_the_status_block_check_names_the_file_it_reads(capsys):
    status = _load("generate_readme_status")
    assert status.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert str(status.README.relative_to(ROOT)) in out
    assert "README status block" not in out


def test_manifest_distance_counts_recorded_files_that_differ_from_the_tree(tmp_path, monkeypatch):
    manifest_mod = _load("build_provenance_manifest")
    same, changed = tmp_path / "same.yaml", tmp_path / "changed.yaml"
    same.write_text("a\n")
    changed.write_text("now\n")
    monkeypatch.setattr(manifest_mod, "ROOT", tmp_path)
    monkeypatch.setattr(manifest_mod, "_git", lambda *args: "7")
    manifest = {"registers": {"same.yaml": {"sha256": hashlib.sha256(b"a\n").hexdigest()},
                              "changed.yaml": {"sha256": hashlib.sha256(b"then\n").hexdigest()},
                              "gone.yaml": {"sha256": "0" * 64}},
                "concept_records": {}}
    assert manifest_mod.distance_from_head(manifest, "abc") == (7, 2, 3)


def test_an_unarmed_signature_gate_raises_a_workflow_warning():
    source = (ROOT / "scripts" / "check_provenance_signatures.py").read_text(encoding="utf-8")
    report = source[source.index("if not enforcing:"):source.index("if failures:")]
    assert "::warning title=Provenance signature gate is not armed::" in report
    assert "return 0" in report  # the exit code is the policy's to change, not this message's


def test_a_manifest_behind_head_with_no_recorded_file_changed_is_not_called_stale(tmp_path, monkeypatch, capsys):
    """A manifest is committed after its snapshot; being behind is not staleness, a changed file is."""
    manifest_mod = _load("build_provenance_manifest")
    (tmp_path / "same.yaml").write_text("a\n")
    monkeypatch.setattr(manifest_mod, "ROOT", tmp_path)
    monkeypatch.setattr(manifest_mod, "_git", lambda *args: "3")
    same = {"registers": {"same.yaml": {"sha256": hashlib.sha256(b"a\n").hexdigest()}}, "concept_records": {}}
    manifest_mod._report_distance_from_head(same, "abc")
    out = capsys.readouterr().out
    assert "[OK]" in out and "3 commit(s) behind HEAD" in out and "[STALE]" not in out and "::warning" not in out
    changed = {"registers": {"same.yaml": {"sha256": "0" * 64}}, "concept_records": {}}
    manifest_mod._report_distance_from_head(changed, "abc")
    out = capsys.readouterr().out
    assert "[STALE]" in out and "::warning" in out and "1 of 1" in out
