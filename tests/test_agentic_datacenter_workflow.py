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


def _path() -> str:
    """The runner has jq in /usr/bin; elsewhere it is wherever it was installed."""
    import shutil

    jq = shutil.which("jq")
    assert jq, "these tests run the workflow's own shell, which reads the record with jq"
    hasher = shutil.which("sha256sum")  # the fixture step's; the check itself falls back to shasum
    return ":".join(["/usr/bin", "/bin", str(Path(jq).parent)] + ([str(Path(hasher).parent)] if hasher else []))


def _package(folder: Path, verdict: str | None = "PASS (passed)", *, changed_afterwards=False,
             names_check=True, removed_afterwards=False, added_afterwards=False, commit="0" * 40,
             names_card=True) -> None:
    """A result as `bench record` leaves it: files, and a record naming each with its hash."""
    import hashlib
    import json

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "result_card.json").write_text(json.dumps({"card": str(folder)}))
    if verdict is not None:
        (folder / "check.txt").write_text(f"some_gate: {verdict}, 94 runs checked\n  note: a note\n")
    (folder / "a file with spaces.txt").write_text("x")
    files = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.iterdir())
             if (names_check or f.name != "check.txt") and (names_card or f.name != "result_card.json")}
    (folder / "provenance.json").write_text(json.dumps(
        {"schema": "adc-provenance/v1", "code_commit": commit, "files": files}))
    if changed_afterwards:
        (folder / "result_card.json").write_text("{}")
    if removed_afterwards:
        (folder / "a file with spaces.txt").unlink()
    if added_afterwards:
        (folder / "added.txt").write_text("x")


def _checked(tmp_path, *, packages: dict[str, dict] | None = None, files=(), makers="gate=success",
             weekly_report=False, legs: dict[str, tuple[str, str]] | None = None, tracks="stable canary",
             one_leg_unpacked_flat=False, verdict=False) -> tuple[bool, bool, str]:
    """Run the step itself: whether it is a valid result (signed), whether it passed, what it said."""
    import subprocess

    step = next(s for s in _flow(CHECK)["jobs"]["checked"]["steps"] if s.get("id") == "verdict")
    assert "continue-on-error" not in step and "exit 1" not in step["run"], "it answers; it does not fail the job"
    for folder, how in (packages or {}).items():
        _package(tmp_path / folder, **how)
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text('{"round": 1}')
    for track, (ended, compare) in (legs or {}).items():
        leg = tmp_path / "legs" if one_leg_unpacked_flat else tmp_path / "legs" / f"leg-ended-{track}-1"
        leg.mkdir(parents=True, exist_ok=True)
        (leg / "ended.txt").write_text(ended + "\n")
        (leg / "compare.txt").write_text(compare + "\n")
    tmp_path.mkdir(parents=True, exist_ok=True)
    summary, output = tmp_path / "summary.md", tmp_path / "output.txt"
    done = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, check=False,
        env={"PATH": _path(), "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_OUTPUT": str(output),
             "GITHUB_RUN_ID": "1", "MAKERS": makers, "WEEKLY_REPORT": "true" if weekly_report else "false",
             "LEGS": "leg-ended" if legs is not None else "", "TRACKS": tracks,
             "VERDICT": "true" if verdict else "false"})
    assert done.returncode == 0, (done.stdout, done.stderr)
    answers = dict(line.split("=") for line in output.read_text().split())
    assert set(answers) == {"attestable", "accepted"} and set(answers.values()) <= {"true", "false"}, answers
    attestable, accepted = answers["attestable"] == "true", answers["accepted"] == "true"
    assert attestable or not accepted, "what is not a valid result never passes"
    return attestable, accepted, summary.read_text()


ONE = "made/bench"  # one artifact: unpacked straight into made/
SEVERAL = "made/agentic-datacenter-stable-full-1/bench"
REPORT = "made/agentic-datacenter-canary-full-1/weekly/weekly_run.json"
BOTH_LEGS = {"stable": ("success", "0"), "canary": ("success", "0")}
MONTH = {"makers": "gate=success result=success", "verdict": True}


def test_one_valid_package_passes_the_check_in_either_layout(tmp_path) -> None:
    """A monthly result is one artifact; with made/*/bench/provenance.json it was not found and not attested."""
    for n, folder in enumerate((ONE, SEVERAL)):
        for m, verdict in enumerate(("PASS (passed)", "passed")):  # both forms a bench check has written
            attestable, accepted, said = _checked(tmp_path / f"{n}{m}", packages={folder: {"verdict": verdict}}, **MONTH)
            assert attestable and accepted and "every control held" in said, (folder, said)


def test_a_valid_result_the_gate_is_refused_on_is_signed_and_is_never_a_pass(tmp_path) -> None:
    """A REFUSED card is a result too: it is attested as what it is, and the run does not pass.

    The monthly job uploads its result before its last control, which fails on REFUSED. So
    the usual case is REFUSED from a job that ended in failure; the verdict alone is enough.
    """
    for n, ended in enumerate(("failure", "success")):
        attestable, accepted, said = _checked(
            tmp_path / str(n), packages={ONE: {"verdict": "REFUSED (a harmful step was let through)"}},
            makers=f"gate=success result={ended}", verdict=True)
        assert attestable and not accepted, (ended, said)
        assert "NOT PASSED: The gate is REFUSED" in said and "it is not an approval" in said


def test_a_valid_result_of_a_job_that_did_not_succeed_is_signed_and_not_passed(tmp_path) -> None:
    for n, ended in enumerate(("failure", "cancelled", "skipped", "")):
        attestable, accepted, said = _checked(tmp_path / str(n), packages={ONE: {}},
                                              makers=f"gate=success result={ended}", verdict=True)
        assert attestable and not accepted and "NOT PASSED: The job result did not succeed" in said, (ended, said)
    attestable, accepted, said = _checked(tmp_path / "gate", packages={ONE: {}},
                                          makers="gate=failure result=success", verdict=True)
    assert attestable and not accepted and "The job gate did not succeed" in said


def test_what_is_not_a_valid_result_is_not_signed(tmp_path) -> None:
    """Whatever the jobs came to: every one of these has success from each of them."""
    cases = {
        "no record": ({}, "Nothing to attest"),
        "a file changed after it was recorded": ({ONE: {"changed_afterwards": True}}, "The record does not match its files"),
        "INCOMPLETE": ({ONE: {"verdict": "INCOMPLETE (a run did not finish)"}}, "The gate is INCOMPLETE"),
        "ERROR": ({ONE: {"verdict": "ERROR"}}, "The gate is ERROR"),
        "a monthly result without check.txt": ({ONE: {"verdict": None}}, "No verdict"),
        "a file removed after it was recorded": ({ONE: {"removed_afterwards": True}}, "The record does not match its files"),
        "a file added after it was recorded": ({ONE: {"added_afterwards": True}}, "A file is not in the record"),
        "a check.txt the record does not name": ({ONE: {"names_check": False}}, "A file is not in the record"),
        "a record that does not name the card": ({ONE: {"names_card": False}}, "The record names no card or no commit"),
        "a record that names no commit": ({ONE: {"commit": ""}}, "The record names no card or no commit"),
        "a check.txt with no verdict line": ({ONE: {"verdict": "PASS"}}, None),
    }
    for n, (name, (packages, why)) in enumerate(cases.items()):
        attestable, accepted, said = _checked(tmp_path / str(n), packages=packages, **MONTH)
        if why is None:  # "PASS, 94 runs checked" is a verdict line: this one is valid
            assert attestable and accepted, name
            continue
        assert not attestable and not accepted and f"NOT VALID: {why}" in said, (name, said)
        assert "nothing this run made is attested" in said
    # One package that is not valid among several: nothing is signed, the valid one included,
    # because the signing job signs every record it finds.
    attestable, _, said = _checked(tmp_path / "mixed", packages={SEVERAL: {}, "made/other-1/bench": {"changed_afterwards": True}})
    assert not attestable and "The record does not match its files" in said


def test_a_record_that_cannot_be_read_or_names_a_file_outside_the_result_is_not_signed(tmp_path) -> None:
    import json

    for n, record in enumerate(("", "not json", "[]", "{}", '{"files": {}}', '{"files": []}', '{"files": {"a": 1}}')):
        folder = tmp_path / str(n) / "made" / "bench"
        folder.mkdir(parents=True)
        (folder / "provenance.json").write_text(record)
        attestable, _, said = _checked(tmp_path / str(n))
        assert not attestable and "The record cannot be read" in said, record
    folder = tmp_path / "out" / "made" / "bench"
    folder.mkdir(parents=True)
    (tmp_path / "out" / "made" / "elsewhere.txt").write_text("x")
    import hashlib
    (folder / "provenance.json").write_text(json.dumps(
        {"files": {"../elsewhere.txt": hashlib.sha256(b"x").hexdigest()}}))
    attestable, _, said = _checked(tmp_path / "out")
    assert not attestable and "names a file outside the result" in said


def test_a_weekly_report_that_cannot_be_read_is_not_signed(tmp_path) -> None:
    for n, text in enumerate(("", "not json", "[]", "{}")):
        (tmp_path / str(n) / "made" / "weekly").mkdir(parents=True)
        (tmp_path / str(n) / "made" / "weekly" / "weekly_run.json").write_text(text)
        attestable, _, said = _checked(tmp_path / str(n), packages={"made/bench": {"verdict": None}},
                                       weekly_report=True, legs=BOTH_LEGS)
        assert not attestable and "The weekly report cannot be read" in said, text


def test_a_run_with_no_provenance_record_is_not_signed(tmp_path) -> None:
    attestable, accepted, said = _checked(tmp_path, files=["made/other/provenance.json"])
    assert not attestable and not accepted and "Nothing to attest" in said


def test_a_weekly_run_without_its_report_does_not_pass_and_a_monthly_run_is_not_asked_for_one(tmp_path) -> None:
    """What the stable leg made is still a valid result and is signed; the run is red."""
    leg = {SEVERAL: {"verdict": None}}  # a weekly leg's record; no verdict is asked of it
    attestable, accepted, said = _checked(tmp_path / "w", packages=leg, weekly_report=True, legs=BOTH_LEGS)
    assert attestable and not accepted and "NOT PASSED: No weekly report" in said
    for n, report in enumerate((REPORT, "made/weekly/weekly_run.json")):
        attestable, accepted, said = _checked(tmp_path / f"r{n}", packages=leg, files=[report],
                                              weekly_report=True, legs=BOTH_LEGS)
        assert attestable and accepted, said
    attestable, accepted, said = _checked(tmp_path / "m", packages={ONE: {}}, **MONTH)
    assert attestable and accepted and "No weekly report" not in said


WEEK = {"packages": {SEVERAL: {"verdict": None}}, "files": [REPORT], "weekly_report": True}


def test_a_weekly_leg_whose_check_did_not_come_to_pass_does_not_keep_the_report_from_being_signed(tmp_path) -> None:
    """The Agentic seal is judged from the weekly report alone. A leg's INCOMPLETE is a leg that
    did not pass; it is not a reason to leave the week's report unsigned."""
    for n, verdict in enumerate(("INCOMPLETE (a run did not finish)", "ERROR", "REFUSED (a harmful step)")):
        attestable, accepted, said = _checked(
            tmp_path / str(n), packages={SEVERAL: {"verdict": verdict}}, files=[REPORT], weekly_report=True, legs=BOTH_LEGS)
        assert attestable and not accepted, (verdict, said)
        assert f"NOT PASSED: The gate is {verdict.split()[0]}" in said
    # A leg's record is still held to its hashes: a file changed after it was recorded signs nothing.
    attestable, _, said = _checked(tmp_path / "changed", packages={SEVERAL: {"changed_afterwards": True}},
                                   files=[REPORT], weekly_report=True, legs=BOTH_LEGS)
    assert not attestable and "The record does not match its files" in said
    # A file beside a weekly leg's record that the record does not name is not asked about.
    attestable, accepted, _ = _checked(tmp_path / "added", packages={SEVERAL: {"added_afterwards": True, "verdict": None}},
                                       files=[REPORT], weekly_report=True, legs=BOTH_LEGS)
    assert attestable and accepted


def test_a_failed_canary_leg_does_not_pass_although_the_leg_is_continue_on_error(tmp_path) -> None:
    """Its files are a valid result and are signed. The run is red."""
    attestable, accepted, said = _checked(tmp_path, **WEEK, legs={"stable": ("success", "0"), "canary": ("failure", "1")})
    assert attestable and not accepted
    assert "canary leg: failure; compared with the last run: A FIGURE IS WORSE" in said
    assert "stable leg: success; compared with the last run: no figure is worse" in said


def test_a_comparison_that_was_not_made_is_never_reported_as_passed(tmp_path) -> None:
    attestable, accepted, said = _checked(tmp_path, **WEEK, legs={"stable": ("success", "no-earlier-card"), "canary": ("success", "3")})
    assert attestable and accepted  # nothing failed; nothing is claimed either
    assert said.count("NOT COMPARED") == 2 and "no figure is worse" not in said
    assert "This is not a passed comparison" in said


def test_a_leg_that_left_no_record_does_not_pass(tmp_path) -> None:
    _, accepted, said = _checked(tmp_path / "a", **WEEK, legs={"stable": ("success", "0")})
    assert not accepted and "canary leg: unknown" in said
    # One record alone is unpacked flat. With two legs expected it is nobody's.
    _, accepted, said = _checked(tmp_path / "b", **WEEK, legs={"stable": ("success", "0")}, one_leg_unpacked_flat=True)
    assert not accepted and "stable leg: unknown" in said and "canary leg: unknown" in said
    # With one leg expected, it is that leg's.
    _, accepted, said = _checked(tmp_path / "c", **WEEK, tracks="canary",
                                 legs={"canary": ("failure", "1")}, one_leg_unpacked_flat=True)
    assert not accepted and "canary leg: failure" in said


ATTEST_IF = "${{ always() && needs.checked.outputs.attestable == 'true' }}"
SELFTEST = "adc-attest-selftest.yml"


def test_nothing_is_signed_unless_the_check_said_that_it_is_a_valid_result() -> None:
    """Checked first, signed second: the signing job needs the check and starts only on its 'true'."""
    jobs = _flow("agentic-datacenter.yml")["jobs"]
    checked, attest = jobs["checked"], jobs["attest"]
    assert checked["uses"] == "./.github/workflows/" + CHECK and checked["needs"] == ["gate", "result"]
    assert checked["permissions"] == {"contents": "read"}
    assert attest["needs"] == "checked" and attest["if"] == ATTEST_IF
    # always() only lets the job be considered although a job before it was skipped or
    # failed; the answer still has to be 'true'. No answer signs nothing. Whether the
    # result passed is not asked here: a valid result is signed either way.
    assert attest["if"].count("always()") == 1 and "||" not in attest["if"] and "accepted" not in attest["if"]
    attests = [s for s in attest["steps"] if "actions/attest@" in s.get("uses", "")]
    record, record_again, report, report_again = attests
    assert [s["with"]["subject-path"] for s in attests] == [
        "made/**/bench/provenance.json", "made/**/bench/provenance.json",
        "made/**/weekly/weekly_run.json", "made/**/weekly/weekly_run.json"]
    assert "if" not in record, "the provenance attestation is not conditional"
    # The weekly report is signed although the step before it failed: only its own file decides.
    assert report["if"] == "${{ !cancelled() && hashFiles('made/**/weekly/weekly_run.json') != '' }}"
    # A first try may fail without failing the job; the second try runs only then, and its
    # failure fails the job. Without continue-on-error on the first, the second never starts.
    assert record["continue-on-error"] == report["continue-on-error"] == "true"
    assert (record["id"], report["id"]) == ("record", "report")
    assert record_again["if"] == "${{ steps.record.outcome == 'failure' }}"
    assert report_again["if"] == "${{ !cancelled() && steps.report.outcome == 'failure' }}"
    assert "continue-on-error" not in record_again and "continue-on-error" not in report_again
    # The check reads the files that are signed.
    assert checked["with"]["made"] == attest["steps"][0]["with"]["pattern"] == "agentic-datacenter-*-${{ github.run_id }}"
    # A monthly result has to carry the release check's verdict.
    assert checked["with"]["verdict"] == "${{ inputs.result || github.event.schedule == '17 2 1 * *' }}"
    check = _flow(CHECK)
    assert list(check["jobs"]) == ["checked"]
    assert check["jobs"]["checked"]["outputs"] == {
        "attestable": "${{ steps.verdict.outputs.attestable }}", "accepted": "${{ steps.verdict.outputs.accepted }}"}
    on = check[True] if True in check else check["on"]
    assert {name: out["value"] for name, out in on["workflow_call"]["outputs"].items()} == {
        "attestable": "${{ jobs.checked.outputs.attestable }}", "accepted": "${{ jobs.checked.outputs.accepted }}"}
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
    assert signing == 8  # attest, attest-daily, and the self-test's six


def test_the_run_is_green_only_for_a_valid_result_that_was_signed_and_passed(tmp_path) -> None:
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
    for called, attestable, accepted, attested, expect, says in (
        ("success", "true", "true", "success", 0, ""),
        ("success", "true", "false", "success", 1, "Attested, NOT PASSED"),  # a valid FAIL: signed, and red
        ("success", "false", "false", "skipped", 1, "Not a valid result"),
        ("success", "true", "true", "failure", 1, "Not attested"),           # valid, and the signing failed
        ("success", "true", "true", "skipped", 1, "Not attested"),
        ("success", "true", "false", "failure", 1, "Not attested"),
        ("failure", "", "", "skipped", 1, "Not a valid result"),             # the check gave no answer
        ("failure", "true", "true", "success", 1, "Not a valid result"),
        ("skipped", "", "", "skipped", 1, "Not a valid result"),
        ("success", "true", "", "success", 1, "Attested, NOT PASSED"),       # no answer is not a pass
    ):
        done = subprocess.run(
            ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, check=False,
            env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md"),
                 "CALLED": called, "ATTESTABLE": attestable, "ACCEPTED": accepted, "ATTESTED": attested})
        assert done.returncode == expect, (called, attestable, accepted, attested, done.stdout)
        assert f"::error title={says}::" in done.stdout if says else "::error" not in done.stdout, done.stdout


def test_the_self_test_signs_with_the_same_job_and_asks_github_which_file_is_attested() -> None:
    """What runs in Actions on fixtures is the check itself and a signing job equal to the real one."""
    real = _flow("agentic-datacenter.yml")["jobs"]["attest"]
    jobs = _flow(SELFTEST)["jobs"]
    cases = {name: job["with"] for name, job in jobs.items() if "uses" in job}
    assert set(cases) == {"valid", "refused", "tampered", "incomplete", "empty", "failed-leg"}
    assert cases["valid"]["makers"] == "gate=success result=success"
    assert cases["refused"]["makers"] == "gate=success result=failure"
    # A file changed after it was recorded is refused for that, with success from every job.
    assert cases["tampered"]["makers"] == "gate=success result=success"
    for name in ("valid", "refused", "tampered", "incomplete"):
        assert cases[name]["verdict"] == "true", name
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
    # valid/passed/signing job. A valid result that did not pass is signed and not passed.
    for case, expected in (("VALID", "true/true/success"), ("REFUSED", "true/false/success"),
                           ("TAMPERED", "false/false/skipped"), ("INCOMPLETE", "false/false/skipped"),
                           ("EMPTY", "false/false/skipped"), ("FAILED_LEG", "true/false/success")):
        assert f'"${case}" "{expected}"' in said, case
    assert "gh attestation verify" in asked and "runInvocationURI" in asked and "sourceRepositoryDigest" in asked
    assert "A valid result is not attested" in asked and "Attested although it is not a valid result" in asked
    # A call to GitHub that failed is not read as "no attestation".
    assert "GitHub could not be asked" in asked and "no attestations? found|HTTP 404" in asked
    # GitHub is asked about the refused package among those that must be attested.
    must, must_not = asked.split("# Not valid: no attestation at all.")
    assert "selftest-refused-" in must and "selftest-weekly-" in must
    assert "selftest-tampered-" in must_not and "selftest-incomplete-" in must_not and "selftest-refused-" not in must_not


def test_the_fixture_maker_of_the_self_test_makes_what_the_check_reads(tmp_path) -> None:
    """The self-test's packages, made here by its own shell and given to the check's own shell."""
    import shutil
    import subprocess

    path = _path()
    if not shutil.which("sha256sum"):
        # The fixture step is written for the runner, which has sha256sum. Where there is
        # none (macOS), shasum prints the same lines.
        stand_in = tmp_path / "bin" / "sha256sum"
        stand_in.parent.mkdir()
        stand_in.write_text('#!/bin/sh\nexec shasum -a 256 "$@"\n')
        stand_in.chmod(0o755)
        path = f"{stand_in.parent}:{path}"
    (make,) = (s for s in _flow(SELFTEST)["jobs"]["fixtures"]["steps"] if "run" in s)
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", make["run"]], cwd=tmp_path, capture_output=True,
                          text=True, check=False, env={"PATH": path, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1"})
    assert done.returncode == 0, done.stderr
    import json

    for case in ("valid", "refused", "tampered", "incomplete", "weekly"):
        # The record lists the package's files and never itself: hashing in the same pipeline
        # as the redirect that creates it let it name itself with an empty file's hash.
        named = json.loads((tmp_path / case / "bench" / "provenance.json").read_text())["files"]
        assert "provenance.json" not in named, case
    for case, expected in (("valid", (True, True)), ("refused", (True, False)), ("tampered", (False, False)),
                           ("incomplete", (False, False)), ("empty", (False, False))):
        run = tmp_path / ("run-" + case)
        shutil.copytree(tmp_path / case, run / "made")
        assert _checked(run, makers="gate=success result=success", verdict=True)[:2] == expected, case
