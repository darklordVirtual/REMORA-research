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
    steps = jobs["judge"]["steps"]
    names = [step.get("name") for step in steps]
    made = steps[names.index("The week's report was made")]
    # First thing judged, once the artifacts are there.
    assert names.index("The week's report was made") == 1 and "download-artifact" in steps[0]["uses"]
    assert "exit 1" in made["run"] and "*/weekly/weekly_run.json" in made["run"]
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


def _judge(tmp_path, legs: dict[str, tuple[str, str]]) -> tuple[int, str]:
    """Run the attest job's last step on recorded leg endings: {track: (ended, compare)}."""
    import subprocess

    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    steps = workflow["jobs"]["judge"]["steps"]
    step = next(s for s in steps if s.get("name") == "No leg failed, and what each comparison came to")
    assert steps[-1] is step and "attest" in workflow["jobs"]["judge"]["needs"], "judged after the attestations"
    assert "continue-on-error" not in step
    for track, (ended, compare) in legs.items():
        leg = tmp_path / "legs" / f"leg-ended-{track}-1"
        leg.mkdir(parents=True)
        (leg / "ended.txt").write_text(ended + "\n")
        (leg / "compare.txt").write_text(compare + "\n")
    summary = tmp_path / "summary.md"
    done = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"].replace("${{ github.run_id }}", "1")],
        cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(summary)},
        capture_output=True, text=True, check=False)
    return done.returncode, summary.read_text()


def test_a_failed_canary_leg_fails_the_run_although_the_leg_is_continue_on_error(tmp_path) -> None:
    status, said = _judge(tmp_path, {"stable": ("success", "0"), "canary": ("failure", "1")})
    assert status == 1
    assert "canary leg: failure; compared with the last run: A FIGURE IS WORSE" in said
    assert "stable leg: success; compared with the last run: no figure is worse" in said


def test_a_comparison_that_was_not_made_is_never_reported_as_passed(tmp_path) -> None:
    status, said = _judge(tmp_path, {"stable": ("success", "no-earlier-card"), "canary": ("success", "3")})
    assert status == 0  # nothing failed; nothing is claimed either
    assert said.count("NOT COMPARED") == 2 and "no figure is worse" not in said
    assert "This is not a passed comparison" in said


def test_a_leg_that_left_no_record_fails_the_run(tmp_path) -> None:
    status, said = _judge(tmp_path, {"stable": ("success", "0")})
    assert status == 1 and "canary leg: unknown" in said


def test_every_leg_records_how_it_ended_last_and_always() -> None:
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    steps = workflow["jobs"]["gate"]["steps"]
    record, upload = steps[-2], steps[-1]
    assert record["name"] == "How this leg ended, for the run to judge" and "always()" in record["if"]
    assert "${{ job.status }}" in record["run"]
    assert "upload-artifact" in upload["uses"] and "always()" in upload["if"]
    assert upload["with"]["name"] == "leg-ended-${{ matrix.track }}-${{ github.run_id }}"


def _attest_step(name: str) -> dict:
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    return next(s for s in workflow["jobs"]["judge"]["steps"] if s.get("name") == name)


def test_the_attestation_finds_the_record_whether_one_artifact_was_downloaded_or_several(tmp_path) -> None:
    """One matching artifact is unpacked straight into made/, several into a folder each.

    The monthly result run has one. With made/*/bench/provenance.json nothing matched, the
    attestation was skipped, the run was green and the result was refused for want of it.
    """
    import subprocess

    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    attests = [s for s in workflow["jobs"]["attest"]["steps"] if "actions/attest@" in s.get("uses", "")]
    assert [s["with"]["subject-path"] for s in attests] == [
        "made/**/bench/provenance.json", "made/**/weekly/weekly_run.json"]
    assert "if" not in attests[0], "the provenance attestation is not conditional: the step before it fails instead"
    step = _attest_step("There is a provenance record to attest")
    for layout, expect in (("made/bench", 0), ("made/agentic-datacenter-stable-full-1/bench", 0), ("made/other", 1)):
        work = tmp_path / layout.replace("/", "_")
        (work / layout).mkdir(parents=True)
        (work / layout / "provenance.json").write_text("{}")
        done = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=work,
                              env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=False)
        assert done.returncode == expect, (layout, done.stdout, done.stderr)


def test_a_weekly_report_is_found_in_either_layout(tmp_path) -> None:
    import subprocess

    step = _attest_step("The week's report was made")
    for layout, expect in (("made/weekly", 0), ("made/agentic-datacenter-canary-full-1/weekly", 0), ("made/bench", 1)):
        work = tmp_path / layout.replace("/", "_")
        (work / layout).mkdir(parents=True)
        (work / layout / "weekly_run.json").write_text("{}")
        done = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=work,
                              env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=False)
        assert done.returncode == expect, (layout, done.stdout, done.stderr)


def test_the_job_that_signs_runs_no_code_and_the_job_that_judges_cannot_sign() -> None:
    """A job with id-token: write only downloads and attests (as Agentic-Datacenter's own example is held to)."""
    workflow = yaml.load(
        (ROOT / ".github/workflows/agentic-datacenter.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    for name, job in workflow["jobs"].items():
        allowed = job.get("permissions", {})
        if allowed.get("id-token") == "write" or allowed.get("attestations") == "write":
            for step in job["steps"]:
                assert "run" not in step, (name, step.get("name"))
                assert step["uses"].startswith(("actions/download-artifact@", "actions/attest@")), (name, step["uses"])
    judge = workflow["jobs"]["judge"]
    assert judge["permissions"] == {"contents": "read"}
    assert judge["needs"] == ["gate", "result", "attest"] and judge["if"] == workflow["jobs"]["attest"]["if"]
    attested = next(s for s in judge["steps"] if s.get("name") == "What was made was attested")
    assert attested["if"] == "${{ needs.attest.result != 'success' }}" and "exit 1" in attested["run"]
