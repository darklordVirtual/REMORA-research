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


def test_a_weekly_run_without_its_report_fails_and_a_monthly_run_is_not_asked_for_one() -> None:
    """The seal is judged from weekly_run.json; the leg that makes it may fail without failing the run."""
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    jobs = workflow["jobs"]
    assert jobs["gate"]["continue-on-error"] == "${{ matrix.track == 'canary' }}"
    steps = jobs["attest"]["steps"]
    names = [step.get("name") for step in steps]
    made = steps[names.index("The week's report was made")]
    # Before either attestation, and after the artifacts are there.
    assert names.index("The week's report was made") == 1 and "download-artifact" in steps[0]["uses"]
    assert "exit 1" in made["run"] and "made/*/weekly/weekly_run.json" in made["run"]
    assert "!inputs.result" in made["if"] and "github.event.schedule != '17 2 1 * *'" in made["if"]
    assert "continue-on-error" not in made
    # The job that only dispatches says that it measures nothing.
    assert "measures nothing" in jobs["relay"]["name"]


def test_a_comparison_that_compared_nothing_warns_and_a_worse_figure_still_fails() -> None:
    """bench compare exits 3 when the cards are from different benchmark versions; that is not "worse"."""
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    compares = [step for job in workflow["jobs"].values() for step in job.get("steps", [])
                if step.get("name") == "Where the gate did worse than last time"]
    assert len(compares) == 2
    for compare in compares:
        run = " ".join(compare["run"].split())
        assert '[ "$status" -eq 3 ]' in run and "::warning title=Not compared with the last run::" in run
        # Every other non-zero status (1 a figure is worse, 2 a card cannot be read) fails the step.
        assert 'elif [ "$status" -ne 0 ]; then exit "$status" fi' in run
        assert "|| true" not in run and "continue-on-error" not in compare
