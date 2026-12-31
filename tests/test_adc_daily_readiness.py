"""Local regressions for dispatch gating; this never calls GitHub."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-09"
SHA = "1" * 40


@pytest.mark.parametrize(
    "patch,ready",
    [
        ({}, True),
        ({"verification_level": "recount+attestation"}, True),
        ({"status": "INCOMPLETE"}, False),
        ({"pack": {"date_utc": "2026-12-08", "lane": "public"}}, False),
        ({"pack": {"date_utc": DAY, "lane": "development"}}, False),
        ({"pack": None}, False),
        ({"verification_level": "authenticity"}, False),
        ({"source_commit": "1" * 39}, False),
    ],
)
def test_ready_only_for_recounted_same_day_public_pack(tmp_path, patch, ready):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "status": "PASS",
                "source_commit": SHA,
                "verification_level": "recount",
                "pack": {"date_utc": DAY, "lane": "public"},
                **patch,
            }
        )
    )
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/adc_daily_readiness.py"),
            DAY,
            str(manifest),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert run.stdout.strip() == (SHA if ready else "")


def load(name):
    return yaml.load(
        (ROOT / ".github/workflows" / name).read_text(), Loader=yaml.BaseLoader
    )


def test_dispatch_is_separate_and_requires_successful_verification():
    consuming = load("agentic-datacenter.yml")
    assert {i["cron"] for i in consuming["on"]["schedule"]} == {
        "17 4 * * 1",
        "17 2 1 * *",
    }
    assert {"daily_day", "daily_registry"} <= consuming["on"]["workflow_dispatch"][
        "inputs"
    ].keys()
    ready = load("adc-daily-readiness.yml")
    assert ready["permissions"] == {}
    assert ready["jobs"]["verify"]["permissions"] == {
        "contents": "read",
        "actions": "read",
    }
    assert ready["jobs"]["relay"]["needs"] == "verify"
    assert ready["jobs"]["relay"]["permissions"] == {"actions": "write"}
    assert any(
        "daily verify --manifest" in s.get("run", "")
        for s in ready["jobs"]["verify"]["steps"]
    )


@pytest.mark.parametrize(
    "day,hour,existing,should_dispatch",
    [
        (DAY, "15", "", True),
        (DAY, "15", "12345", False),
        (DAY, "23", "", False),
        ("2026-12-10", "00", "", False),
    ],
)
def test_actual_relay_shell_checks_current_date_and_existing_run(
    tmp_path, day, hour, existing, should_dispatch
):
    relay = load("adc-daily-readiness.yml")["jobs"]["relay"]["steps"][0]["run"]
    log = tmp_path / "calls"
    date_stub = tmp_path / "date"
    date_stub.write_text(
        '#!/bin/bash\ncase "$2" in +%F) echo "$NOW_DAY";; +%H) echo "$NOW_HOUR";; *) exit 1;; esac\n'
    )
    date_stub.chmod(0o755)
    gh_stub = tmp_path / "gh"
    gh_stub.write_text(
        '#!/bin/bash\ncase "$1 $2" in "run list") echo "$EXISTING";; '
        '"workflow run") printf "%s\\n" "$@" > "$CALL_LOG";; *) exit 1;; esac\n'
    )
    gh_stub.chmod(0o755)
    env = dict(
        os.environ,
        PATH=f"{tmp_path}:{os.environ['PATH']}",
        NOW_DAY=day,
        NOW_HOUR=hour,
        DAY=DAY,
        EXISTING=existing,
        REGISTRY=SHA,
        CALL_LOG=str(log),
        GITHUB_REPOSITORY="owner/repository",
    )
    subprocess.run(["bash", "-e", "-o", "pipefail", "-c", relay], env=env, check=True)
    assert log.exists() == should_dispatch
    if should_dispatch:
        args = log.read_text().splitlines()
        assert "daily=true" in args
        assert f"daily_day={DAY}" in args
        assert f"daily_registry={SHA}" in args


@pytest.mark.parametrize("published_day,accepted", [(DAY, True), ("2026-12-08", False)])
def test_consumer_reads_pinned_registry_revision_and_rejects_wrong_day(
    tmp_path, published_day, accepted
):
    step = next(
        candidate
        for candidate in load("agentic-datacenter.yml")["jobs"]["daily"]["steps"]
        if candidate.get("env", {}).get("ADC_PINNED_REGISTRY")
    )
    adc = tmp_path / "adc"
    adc.mkdir()
    stub = tmp_path / "git"
    stub.write_text(
        '#!/bin/bash\nprintf "%s\\n" "$*" >> "$GIT_LOG"\n'
        'if [[ "$1" == show ]]; then cat "$FIXTURE"; fi\n'
    )
    stub.chmod(0o755)
    uv = tmp_path / "uv"
    uv.write_text("#!/bin/bash\nexit 0\n")
    uv.chmod(0o755)
    data = tmp_path / "fixture.json"
    data.write_text(
        json.dumps({"source_commit": SHA, "pack": {"date_utc": published_day}})
    )
    log = tmp_path / "commands"
    registry = "2" * 40
    env = dict(
        os.environ,
        PATH=f"{tmp_path}:{os.environ['PATH']}",
        ADC_PINNED_DAY=DAY,
        ADC_PINNED_REGISTRY=registry,
        FIXTURE=str(data),
        GIT_LOG=str(log),
        GITHUB_ENV=str(tmp_path / "github-env"),
    )
    proc = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", step["run"]],
        cwd=adc,
        env=env,
        capture_output=True,
        text=True,
    )
    assert (proc.returncode == 0) == accepted
    assert f"merge-base --is-ancestor {registry} FETCH_HEAD" in log.read_text()
    assert f"show {registry}:days/{DAY}/public.json" in log.read_text()
    assert (tmp_path / "daily" / "source_commit").exists() == accepted
