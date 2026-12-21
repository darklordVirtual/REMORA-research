# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The README findings-table gate catches a result with no registered claim.

scripts/check_readme_findings_registered.py was added after an external
research review found two findings-table rows (Agentic Datacenter, WS1 Study C)
whose numbers had no claim register entry. These tests seed each violation the
gate is meant to catch and confirm the committed README passes.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.docgate

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_readme_findings_registered.py"

_spec = importlib.util.spec_from_file_location("check_readme_findings_registered", SCRIPT)
gate = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(gate)

REGISTER = """claims:
  - id: CLAIM-001
    title: "x"
    status: active
  - id: CLAIM-002
    title: "y"
    status: superseded
"""
NEGATIVE = "# Negative results\n\n## §7 Something failed (2026-01-01)\n"


def _readme(*rows: str) -> str:
    body = "\n".join(rows)
    return (
        "# T\n\n## What we have found so far\n\nIntro.\n\n"
        "| Finding | In short | Read more |\n|---|---|---|\n"
        f"{body}\n\n## Next\n\n| a | 50% |\n"
    )


def _check(*rows: str) -> list[str]:
    return gate.check(_readme(*rows), REGISTER, NEGATIVE)


def test_the_committed_readme_passes() -> None:
    result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("shown", ["29.9% of calls", "32/33 reads", "0 of 705 steps"])
def test_a_result_without_any_citation_fails(shown: str) -> None:
    errors = _check(f"| F | {shown} | [link](x.md) |")
    assert len(errors) == 1 and "cites no registered claim" in errors[0]


def test_an_active_claim_or_an_existing_section_is_enough() -> None:
    assert _check("| F | 32/33 reads | CLAIM-001 |") == []
    assert _check("| F | 32/33 reads | NEGATIVE_RESULTS §7 |") == []


def test_prose_without_a_number_is_not_checked() -> None:
    assert _check("| F | the gate erased the signal | [x](y.md) |") == []


def test_a_superseded_or_unknown_claim_fails_even_beside_a_good_one() -> None:
    assert "superseded" in _check("| F | 5% | CLAIM-001, CLAIM-002 |")[0]
    assert "not in the claim register" in _check("| F | 5% | CLAIM-099 |")[0]


def test_a_section_that_does_not_exist_fails() -> None:
    assert "§8 is not a section" in _check("| F | 5% | §7, §8 |")[0]


def test_numbers_inside_link_targets_and_code_do_not_count_as_results() -> None:
    assert _check("| F | `v1/2` see [here](https://x/1/2) | none |") == []


def test_only_the_findings_table_is_checked() -> None:
    # The "| a | 50% |" row under "## Next" carries no citation and is ignored.
    assert _check("| F | no numbers | none |") == []


def test_hidden_claim_is_not_a_citation() -> None:
    assert _check("| F | 32/33 reads | <!-- CLAIM-001 --> |")
