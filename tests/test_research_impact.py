# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The research impact register validates and its Markdown is current."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest


@pytest.mark.docgate
def test_register_validates_and_rendering_is_current(repo_root) -> None:
    run = subprocess.run([sys.executable, "scripts/build_research_impact.py", "--check"],
                         cwd=repo_root, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.docgate
def test_every_record_has_a_remora_link(repo_root) -> None:
    data = json.loads((repo_root / "provenance/RESEARCH_IMPACT.json").read_text(encoding="utf-8"))
    assert all("REMORA" in record["portfolio"] for record in data["records"])
