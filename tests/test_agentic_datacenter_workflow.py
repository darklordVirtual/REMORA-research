"""Checks for the monthly-only ADC producer; no scenarios are executed."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_monthly_dispatch_is_named_and_runs_only_the_stable_matrix() -> None:
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    monthly = "(inputs.result || github.event.schedule == '17 2 1 * *')"
    monthly_name = "agentic-datacenter monthly result"
    assert f"{monthly} && '{monthly_name}'" in workflow["run-name"]
    # Daily must win if both manual inputs are selected, just as the job guard does.
    assert workflow["run-name"].index("agentic-datacenter daily") < workflow["run-name"].index(
        monthly_name
    )
    jobs = workflow["jobs"]
    matrix = jobs["gate"]["strategy"]["matrix"]
    assert matrix["track"] == (
        "${{ fromJSON(" + monthly + """ && '["stable"]' || '["stable","canary"]') }}"""
    )
    assert matrix["part"] == "${{ fromJSON(" + monthly + " && '[1, 2, 3]' || '[1]') }}"
    weekly = next(
        step
        for step in jobs["gate"]["steps"]
        if "weekly run --gate" in step.get("run", "")
    )
    assert weekly["if"] == "matrix.track == 'canary' && env.ADC_SCOPE == 'full'"
