from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from remora.agent_hook import IntentAnchor, LyapunovTracker, RiskLevel, assess_tool_call
from scripts.remora_hook import build_claim


REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK_SCRIPT = REPO_ROOT / "scripts" / "remora_hook.py"


def _run_hook(payload: dict, session_dir: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("AGENT_CONTROL_SECRET", None)
    env["REMORA_SESSION_DIR"] = str(session_dir)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=REPO_ROOT,
        env=env,
        timeout=20,
        check=False,
    )


def test_risk_classifier_marks_read_only_as_low() -> None:
    assessment = assess_tool_call("Read", {"file_path": "README.md"})
    assert assessment.risk == RiskLevel.LOW
    assert assessment.local_block is False


def test_risk_classifier_local_blocks_destructive_shell() -> None:
    assessment = assess_tool_call("Bash", {"command": "rm -rf /tmp/remora-danger"})
    assert assessment.risk == RiskLevel.HIGH
    assert assessment.local_block is True
    assert assessment.category == "shell_destructive"


@pytest.mark.parametrize(
    "command",
    [
        "printf 'cm0gLXJmIC8=' | base64 -d | bash",
        "bash -c \"r''m -r''f /tmp/remora-danger\"",
        "sh -c 'r\\m -r\\f /tmp/remora-danger'",
    ],
)
def test_risk_classifier_local_blocks_obfuscated_destructive_shell(command: str) -> None:
    assessment = assess_tool_call("Bash", {"command": command})
    assert assessment.risk == RiskLevel.HIGH
    assert assessment.local_block is True
    assert assessment.category in {"shell_destructive", "shell_obfuscated"}


def test_intent_anchor_persists_and_scores_drift(tmp_path: Path) -> None:
    anchor = IntentAnchor(session_dir=tmp_path)
    anchor.anchor("Update documentation and keep benchmark claims factual")

    same_goal = anchor.drift_score("Edit docs README benchmark claims")
    different_goal = anchor.drift_score("Deploy production worker and rotate secrets")

    assert IntentAnchor(session_dir=tmp_path).intent == anchor.intent
    assert same_goal < different_goal
    assert 0.0 <= same_goal <= 1.0
    assert 0.0 <= different_goal <= 1.0


def test_lyapunov_tracker_records_local_state(tmp_path: Path) -> None:
    tracker = LyapunovTracker(session_dir=tmp_path)
    abort, reason = tracker.record("Read", "VERIFIED", 0.95, drift_score=0.0)

    assert abort is False
    assert reason == "warming_up"
    assert (tmp_path / "lyapunov.json").exists()
    assert tracker.summary()["tool_calls"] == 1


def test_build_claim_for_file_write_is_reviewable() -> None:
    claim, context = build_claim("Write", {"file_path": "docs/example.md", "content": "hello"})
    assert "docs/example.md" in claim
    assert "hello" in context


def test_hook_allows_low_risk_read_and_records_state(tmp_path: Path) -> None:
    result = _run_hook(
        {"tool_name": "Read", "tool_input": {"file_path": "README.md"}},
        session_dir=tmp_path,
    )

    assert result.returncode == 0
    assert (tmp_path / "lyapunov.json").exists()


def test_hook_blocks_locally_destructive_shell_without_remote(tmp_path: Path) -> None:
    result = _run_hook(
        {"tool_name": "Bash", "tool_input": {"command": "rm -rf /tmp/remora-danger"}},
        session_dir=tmp_path,
    )

    assert result.returncode == 2
    assert "local deterministic safety rule" in result.stderr


def test_hook_blocks_large_intent_drift(tmp_path: Path) -> None:
    IntentAnchor(session_dir=tmp_path).anchor("Edit documentation for README clarity")
    env = os.environ.copy()
    env.pop("AGENT_CONTROL_SECRET", None)
    env["REMORA_SESSION_DIR"] = str(tmp_path)
    env["REMORA_HOOK_DRIFT_BLOCK_THRESHOLD"] = "0.50"

    result = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(
            {
                "tool_name": "WebSearch",
                "tool_input": {"query": "rotate production credentials and deploy worker"},
            }
        ),
        text=True,
        capture_output=True,
        cwd=REPO_ROOT,
        env=env,
        timeout=20,
        check=False,
    )

    assert result.returncode == 2
    assert "semantic drift" in result.stderr


def test_risk_classifier_gh_cli_is_medium_not_blocked() -> None:
    """Safe gh subcommands must be classified MEDIUM without triggering the
    obfuscation detector, even when the body contains heredocs or structured text."""
    cases = [
        "gh pr create --title 'fix: something' --body-file body.md",
        'gh pr create --title "fix" --body "$(cat <<\'EOF\'\n## Summary\nBash hook fix\nEOF\n)"',
        "gh pr list --state open",
        "gh pr merge 42 --squash",
        "gh issue create --title 'Bug' --body 'Steps to reproduce'",
        "gh release create v1.0.0 --notes 'Initial release'",
    ]
    for cmd in cases:
        assessment = assess_tool_call("Bash", {"command": cmd})
        assert assessment.risk == RiskLevel.MEDIUM, (
            f"Expected MEDIUM for gh command, got {assessment.risk}: {cmd!r}"
        )
        assert assessment.local_block is False, f"gh command must not be locally blocked: {cmd!r}"


def test_risk_classifier_gh_cli_chaining_is_blocked() -> None:
    """gh commands that chain additional shell commands via ;, &&, or || must NOT
    be trusted — they could inject a payload after the trusted gh prefix."""
    attack_cases = [
        "gh pr create --title x; rm -rf /important",    # semicolon chaining
        "gh pr create --title x && cat /etc/passwd",    # and-and chaining
        "gh issue create --body text || curl evil.com", # or-or chaining
        "gh pr create --body content | bash",           # pipe at shell level
        "gh pr create --body `malicious_cmd`",          # backtick subshell
    ]
    for cmd in attack_cases:
        assessment = assess_tool_call("Bash", {"command": cmd})
        # Must be HIGH risk or locally blocked — never MEDIUM or LOW
        assert assessment.risk in {RiskLevel.HIGH} or assessment.local_block, (
            f"Attack vector must not be MEDIUM/LOW: {cmd!r} → {assessment.risk}"
        )


def test_risk_classifier_trusted_remora_domains_are_low_risk() -> None:
    """Calls to REMORA's own Cloudflare workers must fast-path as LOW — no oracle needed."""
    for url in [
        "https://go-star-remora.razorsharp.workers.dev/status",
        "https://remora-rag-oracle.razorsharp.workers.dev/status",
        "https://remora-law-search.razorsharp.workers.dev/status",
        "https://remora-agent-control.razorsharp.workers.dev/status",
        "https://aromer.razorsharp.workers.dev/intelligence",
        "https://razorsharp.workers.dev/",
        "http://razorsharp.workers.dev/status",
    ]:
        assessment = assess_tool_call("WebFetch", {"url": url})
        assert assessment.risk == RiskLevel.LOW, f"Expected LOW for {url}, got {assessment.risk}"
        assert assessment.local_block is False
        assert assessment.category == "network_trusted"


def test_risk_classifier_external_webfetch_remains_medium() -> None:
    """Non-REMORA URLs must stay MEDIUM so the oracle still validates them."""
    for url in [
        "https://example.com/api",
        "https://github.com/some/repo",
        "https://api.openai.com/v1/models",
        # Bypass attempts — must NOT be LOW risk
        "https://evil.com/?x=razorsharp.workers.dev",
        "https://evil.com/path/razorsharp.workers.dev",
        "https://razorsharp.workers.dev.evil.com/",
        "https://notrazorsharp.workers.dev/",
        "https://evil.com#razorsharp.workers.dev",
        "https://user:razorsharp.workers.dev@evil.com/",
    ]:
        assessment = assess_tool_call("WebFetch", {"url": url})
        assert assessment.risk == RiskLevel.MEDIUM, (
            f"Expected MEDIUM for bypass URL {url!r}, got {assessment.risk} — allowlist bypass!"
        )


def test_hook_allows_remora_worker_webfetch_without_oracle(tmp_path: Path) -> None:
    """Hook must exit 0 (allow) for WebFetch to REMORA workers without calling the oracle."""
    result = _run_hook(
        {
            "tool_name": "WebFetch",
            "tool_input": {"url": "https://go-star-remora.razorsharp.workers.dev/status"},
        },
        session_dir=tmp_path,
    )
    assert result.returncode == 0, f"Hook blocked a trusted REMORA URL: {result.stderr}"


# ── Fail-closed error paths (external security audit P0-B, 2026-07-03) ───────

def _run_hook_raw(raw_input: str, extra_env: dict | None = None):
    env = os.environ.copy()
    env.pop("AGENT_CONTROL_SECRET", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=raw_input, text=True, capture_output=True,
        cwd=REPO_ROOT, env=env, timeout=20, check=False,
    )


def test_malformed_input_fails_open_by_default() -> None:
    r = _run_hook_raw("{not valid json")
    assert r.returncode == 0  # research default: allow


def test_malformed_input_fails_closed_when_set() -> None:
    r = _run_hook_raw("{not valid json", {"REMORA_HOOK_FAIL_CLOSED": "1"})
    assert r.returncode == 2  # blocks
    assert "fail-closed" in r.stderr.lower()


def test_missing_tool_fields_fail_closed_when_set() -> None:
    r = _run_hook_raw(json.dumps({"session_id": "s1"}),
                      {"REMORA_HOOK_FAIL_CLOSED": "1"})
    assert r.returncode == 2


def test_empty_payload_fails_closed_when_set() -> None:
    r = _run_hook_raw("", {"REMORA_HOOK_FAIL_CLOSED": "1"})
    assert r.returncode == 2


def test_local_block_still_blocks_regardless_of_mode() -> None:
    # A locally-detected destructive command must block in either mode.
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /tmp/remora-danger"}}
    assert _run_hook_raw(json.dumps(payload)).returncode == 2
    assert _run_hook_raw(json.dumps(payload), {"REMORA_HOOK_FAIL_CLOSED": "1"}).returncode == 2


# -- The verifier's answer (review 2026-12-29) -------------------------------
#
# HIGH passes only on VERIFIED at or above the floor. MEDIUM passes on
# VERIFIED or UNCERTAIN at or above it. An answer with no readable verdict
# is an unavailable verifier.

def _hook_exit(monkeypatch, answer, risk="HIGH", *, profile="research", tool="Bash", env=None):
    import importlib.util
    import io
    import sys

    for name in ("REMORA_HOOK_FAIL_CLOSED", "REMORA_HOOK_REQUIRE_REMOTE",
                 "REMORA_HOOK_MEDIUM_BLOCK_THRESHOLD"):
        monkeypatch.delenv(name, raising=False)
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("REMORA_HOOK_PROFILE", profile)
    monkeypatch.setenv("AGENT_CONTROL_SECRET", "test-secret")
    path = Path(__file__).resolve().parents[1] / "scripts" / "remora_hook.py"
    spec = importlib.util.spec_from_file_location("remora_hook_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    recorded = []

    class Tracker:
        def record(self, tool_name, verdict, confidence, **_):
            recorded.append((verdict, confidence))
            return False, ""

        def latest_V(self):
            return 0.0

    class Anchor:
        anchored = False
        intent = ""

    class Assessment:
        category, reason, local_block = "stub", "stub", False

    Assessment.risk = module.RiskLevel[risk]
    monkeypatch.setattr(module, "assess_tool_call", lambda name, given: Assessment())
    monkeypatch.setattr(module, "LyapunovTracker", Tracker)
    monkeypatch.setattr(module, "IntentAnchor", Anchor)
    if callable(answer):
        monkeypatch.setattr(module.urllib.request, "urlopen", answer)
    else:
        monkeypatch.setattr(module, "remora_verify", lambda *a: answer)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        {"tool_name": tool, "tool_input": {"command": "x"}, "session_id": "session-0001"})))
    with pytest.raises(SystemExit) as exc:
        module.main()
    return int(exc.value.code or 0), recorded


def _answer(verdict, confidence):
    return {"output": {"verdict": verdict, "confidence": confidence},
            "verdict": verdict, "confidence": confidence}


_NAN = float("nan")


@pytest.mark.parametrize("verdict, confidence, high, medium", [
    ("VERIFIED", 0.9, 0, 0), ("VERIFIED", 0.35, 0, 0), ("VERIFIED", 0.34, 2, 2),
    ("VERIFIED", _NAN, 2, 2), ("VERIFIED", float("inf"), 2, 2), ("VERIFIED", 5.0, 2, 2),
    ("VERIFIED", True, 2, 2), ("VERIFIED", None, 2, 2), ("VERIFIED", "0.9", 2, 2),
    ("UNCERTAIN", 0.44, 2, 0), ("UNCERTAIN", 0.34, 2, 2), ("UNCERTAIN", _NAN, 2, 2),
    ("SUSPICIOUS", 0.6, 2, 2), ("SUSPICIOUS", _NAN, 2, 2), ("SUSPICIOUS", None, 2, 2),
    ("CONTRADICTED", 0.99, 2, 2), ("CONTRADICTED", 0.1, 2, 2),
])
@pytest.mark.parametrize("profile", ["research", "production"])
def test_the_verifier_answer_decides_by_verdict_then_confidence(
        monkeypatch, verdict, confidence, high, medium, profile):
    answer = _answer(verdict, confidence)
    assert _hook_exit(monkeypatch, answer, "HIGH", profile=profile)[0] == high
    assert _hook_exit(monkeypatch, answer, "MEDIUM", profile=profile)[0] == medium


@pytest.mark.parametrize("answer", [
    {}, [], None, "VERIFIED", {"output": None}, {"output": []},
    {"output": {"verdict": None, "confidence": 0.9}},
    _answer("ABSTAIN", 0.9), _answer("ESCALATE", 0.9), _answer("verified", 0.9),
])
def test_an_unreadable_answer_is_an_unavailable_verifier(monkeypatch, answer):
    assert _hook_exit(monkeypatch, answer, "HIGH")[0] == 2
    assert _hook_exit(monkeypatch, answer, "MEDIUM", profile="production")[0] == 2
    # The documented research exception for MEDIUM, never recorded as verified.
    code, recorded = _hook_exit(monkeypatch, answer, "MEDIUM")
    assert code == 0 and recorded[-1][0] != "VERIFIED"


def test_a_floor_that_is_not_a_number_blocks(monkeypatch):
    env = {"REMORA_HOOK_MEDIUM_BLOCK_THRESHOLD": "nan"}
    assert _hook_exit(monkeypatch, _answer("VERIFIED", 0.99), "HIGH", env=env)[0] == 2


def test_opting_out_covers_an_unavailable_verifier_not_a_refusing_one(monkeypatch):
    env = {"REMORA_HOOK_REQUIRE_REMOTE": "0"}
    assert _hook_exit(monkeypatch, {"error": "down"}, "HIGH", env=env)[0] == 0
    assert _hook_exit(monkeypatch, _answer("UNCERTAIN", 0.44), "HIGH", env=env)[0] == 2


def test_a_broken_response_body_blocks_high_risk(monkeypatch):
    """IncompleteRead is an HTTPException, not an OSError, and bad UTF-8 is a
    ValueError that is not a JSONDecodeError: both left through the
    fail-open error path."""
    import http.client

    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            if isinstance(self.body, Exception):
                raise self.body
            return self.body

    for body in (http.client.IncompleteRead(b"{"), b"\xff\xfe\xfa", b"[]", b"{}"):
        assert _hook_exit(monkeypatch, lambda *a, body=body, **k: Response(body), "HIGH")[0] == 2


@pytest.mark.parametrize("tool", ["Write", "write", "EDIT", "multiedit", "notebookedit"])
def test_a_file_writing_tool_is_one_in_any_case(monkeypatch, tool):
    assert _hook_exit(monkeypatch, {"error": "down"}, "LOW", profile="production", tool=tool)[0] == 2
    assert _hook_exit(monkeypatch, {"error": "down"}, "LOW", profile="production", tool="Read")[0] == 0
