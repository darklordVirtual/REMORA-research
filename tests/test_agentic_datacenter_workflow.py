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


def _flow(name: str) -> dict:
    return yaml.load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


CHECK = "adc-run-checked.yml"
MONTHLY = "(inputs.result || github.event.schedule == '17 2 1 * *')"


def _checked(tmp_path, *, files=(), makers="gate=success", weekly_report=False,
             legs: dict[str, tuple[str, str]] | None = None, tracks="stable canary",
             one_leg_unpacked_flat=False) -> tuple[bool, str]:
    """Run the step that decides whether anything is signed; what it answered and what it said."""
    import subprocess

    step = next(s for s in _flow(CHECK)["jobs"]["checked"]["steps"] if s.get("id") == "verdict")
    assert "continue-on-error" not in step and "exit 1" not in step["run"], "it answers; it does not fail the job"
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("{}")
    for track, (ended, compare) in (legs or {}).items():
        leg = tmp_path / "legs" if one_leg_unpacked_flat else tmp_path / "legs" / f"leg-ended-{track}-1"
        leg.mkdir(parents=True, exist_ok=True)
        (leg / "ended.txt").write_text(ended + "\n")
        (leg / "compare.txt").write_text(compare + "\n")
    summary, output = tmp_path / "summary.md", tmp_path / "output.txt"
    done = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, check=False,
        env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_OUTPUT": str(output),
             "GITHUB_RUN_ID": "1", "MAKERS": makers, "WEEKLY_REPORT": "true" if weekly_report else "false",
             "LEGS": "leg-ended" if legs is not None else "", "TRACKS": tracks})
    assert done.returncode == 0, (done.stdout, done.stderr)
    answers = output.read_text().split()
    assert answers in (["passed=true"], ["passed=false"]), answers
    return answers == ["passed=true"], summary.read_text()


ONE = "made/bench/provenance.json"  # one artifact: unpacked straight into made/
SEVERAL = "made/agentic-datacenter-stable-full-1/bench/provenance.json"
REPORT = "made/agentic-datacenter-canary-full-1/weekly/weekly_run.json"
BOTH_LEGS = {"stable": ("success", "0"), "canary": ("success", "0")}


def test_one_valid_package_passes_the_check_in_either_layout(tmp_path) -> None:
    """A monthly result is one artifact; with made/*/bench/provenance.json it was not found and not attested."""
    for n, file in enumerate((ONE, SEVERAL)):
        passed, said = _checked(tmp_path / str(n), files=[file], makers="gate=success result=success")
        assert passed and "Every control held" in said, (file, said)


def test_the_result_of_a_job_that_failed_is_not_signed_although_its_files_exist(tmp_path) -> None:
    """The monthly job uploads its result before its last control, so the package is there when the job fails."""
    for n, ended in enumerate(("failure", "cancelled", "skipped", "")):
        passed, said = _checked(tmp_path / str(n), files=[ONE], makers=f"gate=success result={ended}")
        assert not passed and "The job result did not succeed" in said, (ended, said)
    passed, said = _checked(tmp_path / "gate", files=[ONE], makers="gate=failure result=success")
    assert not passed and "The job gate did not succeed" in said


def test_a_run_with_no_provenance_record_is_not_signed(tmp_path) -> None:
    passed, said = _checked(tmp_path, files=["made/other/provenance.json"])
    assert not passed and "Nothing to attest" in said


def test_a_weekly_run_without_its_report_is_not_signed_and_a_monthly_run_is_not_asked_for_one(tmp_path) -> None:
    passed, said = _checked(tmp_path / "w", files=[SEVERAL], weekly_report=True, legs=BOTH_LEGS)
    assert not passed and "No weekly report" in said
    for n, report in enumerate((REPORT, "made/weekly/weekly_run.json")):
        passed, said = _checked(tmp_path / f"r{n}", files=[SEVERAL, report], weekly_report=True, legs=BOTH_LEGS)
        assert passed, said
    passed, said = _checked(tmp_path / "m", files=[ONE], makers="gate=success result=success")
    assert passed and "No weekly report" not in said


def test_a_failed_canary_leg_is_not_signed_although_the_leg_is_continue_on_error(tmp_path) -> None:
    passed, said = _checked(tmp_path, files=[SEVERAL, REPORT], weekly_report=True,
                            legs={"stable": ("success", "0"), "canary": ("failure", "1")})
    assert not passed
    assert "canary leg: failure; compared with the last run: A FIGURE IS WORSE" in said
    assert "stable leg: success; compared with the last run: no figure is worse" in said


def test_a_comparison_that_was_not_made_is_never_reported_as_passed(tmp_path) -> None:
    passed, said = _checked(tmp_path, files=[SEVERAL, REPORT], weekly_report=True,
                            legs={"stable": ("success", "no-earlier-card"), "canary": ("success", "3")})
    assert passed  # nothing failed; nothing is claimed either
    assert said.count("NOT COMPARED") == 2 and "no figure is worse" not in said
    assert "This is not a passed comparison" in said


def test_a_leg_that_left_no_record_is_not_signed(tmp_path) -> None:
    passed, said = _checked(tmp_path / "a", files=[SEVERAL, REPORT], weekly_report=True,
                            legs={"stable": ("success", "0")})
    assert not passed and "canary leg: unknown" in said
    # One record alone is unpacked flat. With two legs expected it is nobody's.
    passed, said = _checked(tmp_path / "b", files=[SEVERAL, REPORT], weekly_report=True,
                            legs={"stable": ("success", "0")}, one_leg_unpacked_flat=True)
    assert not passed and "stable leg: unknown" in said and "canary leg: unknown" in said
    # With one leg expected, it is that leg's.
    passed, said = _checked(tmp_path / "c", files=[SEVERAL, REPORT], weekly_report=True, tracks="canary",
                            legs={"canary": ("failure", "1")}, one_leg_unpacked_flat=True)
    assert not passed and "canary leg: failure" in said


ATTEST_IF = "${{ always() && needs.checked.outputs.passed == 'true' }}"
SELFTEST = "adc-attest-selftest.yml"


def test_nothing_is_signed_unless_the_check_said_that_everything_held() -> None:
    """Checked first, signed second: the signing job needs the check and starts only on its 'true'."""
    jobs = _flow("agentic-datacenter.yml")["jobs"]
    checked, attest = jobs["checked"], jobs["attest"]
    assert checked["uses"] == "./.github/workflows/" + CHECK and checked["needs"] == ["gate", "result"]
    assert checked["permissions"] == {"contents": "read"}
    assert attest["needs"] == "checked" and attest["if"] == ATTEST_IF
    # always() only lets the job be considered although a job before it was skipped or
    # failed; the answer still has to be 'true'. No answer signs nothing.
    assert attest["if"].count("always()") == 1 and "||" not in attest["if"]
    attests = [s for s in attest["steps"] if "actions/attest@" in s.get("uses", "")]
    assert [s["with"]["subject-path"] for s in attests] == [
        "made/**/bench/provenance.json", "made/**/weekly/weekly_run.json"]
    assert "if" not in attests[0], "the provenance attestation is not conditional"
    # The check reads the files that are signed.
    assert checked["with"]["made"] == attest["steps"][0]["with"]["pattern"] == "agentic-datacenter-*-${{ github.run_id }}"
    check = _flow(CHECK)
    assert list(check["jobs"]) == ["checked"]
    assert check["jobs"]["checked"]["outputs"] == {"passed": "${{ steps.verdict.outputs.passed }}"}
    on = check[True] if True in check else check["on"]
    assert on["workflow_call"]["outputs"]["passed"]["value"] == "${{ jobs.checked.outputs.passed }}"
    # No input is written into the shell: each reaches it through the environment.
    verdict = next(s for s in check["jobs"]["checked"]["steps"] if s.get("id") == "verdict")
    assert "${{" not in verdict["run"]


def test_the_signature_is_made_by_the_workflow_agentic_datacenter_reads() -> None:
    """Agentic-Datacenter counts a weekly report only when the certificate names
    agentic-datacenter.yml on the registered branch as the signer (its tools/weekly_seals.py
    compares buildSignerURI). A job in a called workflow signs as the called workflow, so the
    job that signs has to be a job of this file, with steps of its own.
    """
    jobs = _flow("agentic-datacenter.yml")["jobs"]
    signers = [name for name, job in jobs.items()
               if job.get("permissions", {}).get("id-token") == "write"]
    assert signers == ["attest", "attest-daily"]
    for name in signers:
        assert "uses" not in jobs[name] and jobs[name]["steps"], name
    # The check is called; it is given no right to sign and holds none.
    for name in ("agentic-datacenter.yml", SELFTEST):
        for job_name, job in _flow(name)["jobs"].items():
            if "uses" in job:
                assert job["uses"] == "./.github/workflows/" + CHECK, (name, job_name)
                assert job["permissions"] == {"contents": "read"}, (name, job_name)
    check = _flow(CHECK)
    assert check["permissions"] == {} and check["jobs"]["checked"]["permissions"] == {"contents": "read"}


def test_a_job_that_may_sign_runs_no_code_and_a_job_that_runs_code_cannot_sign() -> None:
    """A job with id-token: write only downloads and attests (as Agentic-Datacenter's own example is held to)."""
    signing = 0
    for name in ("agentic-datacenter.yml", CHECK, SELFTEST):
        flow = _flow(name)
        assert flow.get("permissions") in ({}, {"contents": "read"}), name
        for job_name, job in flow["jobs"].items():
            allowed = job.get("permissions", {})
            if allowed.get("id-token") != "write" and allowed.get("attestations") != "write":
                continue
            signing += 1
            for step in job["steps"]:
                assert "run" not in step, (name, job_name, step.get("name"))
                assert step["uses"].startswith(("actions/download-artifact@", "actions/attest@")), (name, step["uses"])
    assert signing == 6  # attest, attest-daily, and the self-test's four


def test_the_run_is_red_when_a_control_did_not_hold_or_nothing_was_signed(tmp_path) -> None:
    import subprocess

    jobs = _flow("agentic-datacenter.yml")["jobs"]
    checked, judge = jobs["checked"], jobs["judge"]
    sent = checked["with"]
    assert sent["tracks"] == "stable canary"
    # A monthly result names the job that merged it; its failure reaches the check.
    assert sent["makers"] == ("${{ " + MONTHLY + " && format('gate={0} result={1}', needs.gate.result, "
                              "needs.result.result) || format('gate={0}', needs.gate.result) }}")
    assert sent["weekly_report"].startswith("${{ !inputs.result && github.event.schedule != '17 2 1 * *' && ")
    # `a && '' || b` is always b: the empty string has to be the last operand.
    assert sent["legs"].endswith("&& 'leg-ended' || '' }}")
    assert jobs["gate"]["continue-on-error"] == "${{ matrix.track == 'canary' }}"
    assert "measures nothing" in jobs["relay"]["name"]
    assert judge["permissions"] == {"contents": "read"}
    assert judge["needs"] == ["gate", "result", "checked", "attest"] and judge["if"] == checked["if"]
    (step,) = judge["steps"]
    for called, passed, attested, expect in (
        ("success", "true", "success", 0),
        ("success", "false", "skipped", 1),   # a control did not hold
        ("success", "true", "failure", 1),    # held, and the signing failed
        ("success", "true", "skipped", 1),
        ("failure", "", "skipped", 1),        # the check gave no answer
        ("failure", "true", "success", 1),
        ("skipped", "", "skipped", 1),
    ):
        done = subprocess.run(
            ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, check=False,
            env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md"),
                 "CALLED": called, "CHECKED": passed, "ATTESTED": attested})
        assert done.returncode == expect, (called, passed, attested, done.stdout)


def test_the_self_test_signs_with_the_same_job_and_asks_github_which_file_is_attested() -> None:
    """What runs in Actions on fixtures is the check itself and a signing job equal to the real one."""
    real = _flow("agentic-datacenter.yml")["jobs"]["attest"]
    jobs = _flow(SELFTEST)["jobs"]
    cases = {name: job["with"] for name, job in jobs.items() if "uses" in job}
    assert set(cases) == {"valid", "refused", "empty", "failed-leg"}
    assert cases["valid"]["makers"] == "gate=success result=success"
    assert cases["refused"]["makers"] == "gate=success result=failure"
    for name, sent in cases.items():
        # One artifact each: the layout in which the monthly result went unattested.
        assert sent["made"] == f"selftest-{'weekly' if name == 'failed-leg' else name}-${{{{ github.run_id }}}}"
        mine = jobs["attest-" + name]
        assert mine["needs"] == name
        assert mine["if"] == ATTEST_IF.replace("needs.checked.", f"needs.{name}.")
        assert mine["steps"][0]["with"]["pattern"] == sent["made"]

        def but_for_what_it_reads(job: dict) -> dict:
            """The job without its needs, its condition and the name of the artifact it downloads."""
            rest = {k: v for k, v in job.items() if k not in ("needs", "if", "steps")}
            first, *others = job["steps"]
            unnamed = dict(first, **{"with": {k: v for k, v in first["with"].items() if k != "pattern"}})
            return dict(rest, steps=[unnamed, *others])

        assert but_for_what_it_reads(mine) == but_for_what_it_reads(real), name
    verdict = jobs["verdict"]
    assert verdict["permissions"] == {"contents": "read", "attestations": "read"}
    said, asked = (s["run"] for s in verdict["steps"] if "run" in s)
    assert '"$VALID" "true/success"' in said and '"$REFUSED" "false/skipped"' in said
    assert '"$EMPTY" "false/skipped"' in said and '"$FAILED_LEG" "false/skipped"' in said
    assert "gh attestation verify" in asked and "runInvocationURI" in asked and "sourceRepositoryDigest" in asked
    assert "Attested although a control failed" in asked
