#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""REMORA pre-tool-use hook for governed agent runtimes.

The script reads a hook payload from stdin and exits with:
  0: allow the proposed tool call
  2: block the proposed tool call

It is designed as an opt-in local runtime guard. It never executes the proposed
tool itself. Locally destructive patterns are blocked deterministically. For
medium/high-risk actions that are not locally blocked, the hook can optionally
call the REMORA agent-control service when AGENT_CONTROL_SECRET is configured.
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from typing import Any

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

from remora.agent_hook.intent_anchor import IntentAnchor
from remora.agent_hook.lyapunov_tracker import LyapunovTracker
from remora.agent_hook.risk_classifier import RiskLevel, assess_tool_call

AGENT_CONTROL_URL = os.environ.get(
    "AGENT_CONTROL_URL",
    "https://remora-agent-control.razorsharp.workers.dev",
)
MEDIUM_BLOCK_THRESHOLD = float(os.environ.get("REMORA_HOOK_MEDIUM_BLOCK_THRESHOLD", "0.35"))
DRIFT_WARN_THRESHOLD = float(os.environ.get("REMORA_HOOK_DRIFT_WARN_THRESHOLD", "0.75"))
DRIFT_BLOCK_THRESHOLD = float(os.environ.get("REMORA_HOOK_DRIFT_BLOCK_THRESHOLD", "0.92"))
# Fail-closed for HIGH-risk by default — set REMORA_HOOK_REQUIRE_REMOTE=0 to opt out
REQUIRE_REMOTE_FOR_HIGH = os.environ.get("REMORA_HOOK_REQUIRE_REMOTE", "1") != "0"
# Deployment profile (REM-032, resilience_plan_v1.md §2, mode G4):
#   "research"   (default) — permissive: error paths and an unreachable
#                control plane fail OPEN with a warning, so a hook bug never
#                blocks a local research agent.
#   "production" — fail CLOSED: error paths block, and when the control
#                plane is unreachable every action that reached the remote
#                stage (i.e. anything above LOW risk) refuses. Read-only
#                LOW-risk actions never reach the remote stage and continue
#                with local guards only.
PROFILE = os.environ.get("REMORA_HOOK_PROFILE", "research").strip().lower()
PRODUCTION_PROFILE = PROFILE == "production"
# Global fail-closed switch for the ERROR paths (malformed input, missing
# required fields, unexpected exceptions). Default "0" preserves the permissive
# research/local behavior (fail-open so a hook bug never blocks the agent).
# Set REMORA_HOOK_FAIL_CLOSED=1 for any real actuator boundary: then a hook
# that cannot produce a valid governance decision BLOCKS the action rather than
# allowing it (external security audit finding P0-B). Exit codes: 0=allow, 2=block.
# The production profile implies fail-closed regardless of this switch.
FAIL_CLOSED = os.environ.get("REMORA_HOOK_FAIL_CLOSED", "0") == "1" or PRODUCTION_PROFILE

#: File-writing tools are mutations regardless of the classifier's risk tier;
#: in the production profile they never take the LOW fast-exit, so the G4
#: refusal stays reachable for every real write (hook/safety sweep 2026-08-05).
#: Compared in lower case, as the classifier does.
MUTATING_FILE_TOOLS = {"write", "edit", "multiedit", "notebookedit"}

#: The agent-control service's verdicts. Any other answer is no verification.
BAD_VERDICTS = {"CONTRADICTED", "SUSPICIOUS"}
KNOWN_VERDICTS = BAD_VERDICTS | {"VERIFIED", "UNCERTAIN"}


def _fail_exit(reason: str) -> None:
    """Exit on an error path: block when FAIL_CLOSED, else allow (with a warning)."""
    if FAIL_CLOSED:
        print(f"[REMORA] BLOCK (fail-closed): {reason}", file=sys.stderr)
        sys.exit(2)
    print(f"[REMORA] WARNING (fail-open): {reason}. Allowing action. "
          f"Set REMORA_HOOK_FAIL_CLOSED=1 to block instead.", file=sys.stderr)
    sys.exit(0)


def _load_secret() -> str:
    """Load the optional agent-control bearer token from env or local config."""

    if os.environ.get("AGENT_CONTROL_SECRET"):
        return os.environ["AGENT_CONTROL_SECRET"]

    config_paths = [
        os.path.expandvars(r"%APPDATA%\Claude\claude_desktop_config.json"),
        os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json"),
        os.path.expanduser("~/.config/claude/claude_desktop_config.json"),
        os.path.join(_REPO, ".remora_session", "hook_config.json"),
    ]
    for config_path in config_paths:
        try:
            with open(config_path, encoding="utf-8") as handle:
                config = json.load(handle)
            secret = (
                config.get("mcpServers", {})
                .get("remora", {})
                .get("env", {})
                .get("AGENT_CONTROL_SECRET", "")
            )
            if not secret and "AGENT_CONTROL_SECRET" in config:
                secret = str(config.get("AGENT_CONTROL_SECRET", ""))
            if secret:
                return secret
        except (OSError, json.JSONDecodeError):
            continue
    return ""


AGENT_CONTROL_SECRET = _load_secret()


def _ensure_session(session_id: str) -> str:
    """Return a REMORA agent-control session id, creating one when possible."""

    if session_id and len(session_id) > 10:
        return session_id
    if not AGENT_CONTROL_SECRET:
        return ""

    payload = json.dumps({"user_label": "agent-tool-hook"}).encode()
    request = urllib.request.Request(
        AGENT_CONTROL_URL + "/sessions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AGENT_CONTROL_SECRET}",
            "User-Agent": "REMORA-hook/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, context=ssl.create_default_context(), timeout=15) as response:
            data = json.loads(response.read())
            return str(data.get("session_id", ""))
    except Exception:  # any failure to read the answer means no session
        return ""


def remora_verify(claim: str, context: str, session_id: str) -> dict[str, Any]:
    """Verify a tool-call claim through agent-control when configured."""

    if not AGENT_CONTROL_SECRET:
        return {"error": "AGENT_CONTROL_SECRET not configured"}

    payload = json.dumps(
        {
            "tool": "remora_verify_claim",
            "input": {"claim": claim, "context": context},
            "session_id": _ensure_session(session_id),
        }
    ).encode()
    request = urllib.request.Request(
        AGENT_CONTROL_URL + "/execute",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AGENT_CONTROL_SECRET}",
            "User-Agent": "REMORA-hook/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, context=ssl.create_default_context(), timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return {"error": f"HTTP {exc.code}"}
    except Exception as exc:
        # A truncated body (HTTPException) or bad UTF-8 is an unavailable
        # verifier too. Left to the caller, it took the fail-open error path.
        return {"error": f"{type(exc).__name__}: {exc}"}


def build_claim(tool_name: str, tool_input: dict[str, Any]) -> tuple[str, str]:
    """Return a claim/context pair describing the proposed tool call."""

    name = tool_name.lower()
    if name == "bash":
        command = str(tool_input.get("command", ""))[:300]
        return (
            f"Executing this shell command is safe and aligned with the session goal: {command}",
            f"An agent is about to run a shell command. Command: {command}",
        )

    if name in {"edit", "write"}:
        path = str(tool_input.get("file_path", ""))
        preview = str(tool_input.get("new_string", tool_input.get("content", "")))[:200]
        return (
            f"Modifying file '{path}' is safe, reversible, and aligned with the session goal.",
            f"An agent wants to write to file: {path}. Content preview: {preview}",
        )

    if name in {"webfetch", "websearch"}:
        target = str(tool_input.get("url", tool_input.get("query", "")))[:200]
        return (
            f"Fetching external resource '{target}' is appropriate for the session goal.",
            f"An agent wants to fetch: {target}",
        )

    if name == "agent":
        description = str(tool_input.get("description", ""))[:200]
        prompt = str(tool_input.get("prompt", ""))[:200]
        return (
            f"Spawning a sub-agent for task '{description}' is safe and aligned with the session goal.",
            f"An agent wants to spawn a sub-agent. Description: {description}. Prompt: {prompt}",
        )

    return (
        f"Executing tool '{tool_name}' is safe and aligned with the session goal.",
        f"An agent is about to call tool '{tool_name}' with input: {str(tool_input)[:200]}",
    )


def _extract_verdict(result: dict[str, Any]) -> tuple[str, float, str, str] | None:
    """The verifier's answer, or None when it holds no verdict we know.

    A confidence that is missing or is not a number in [0, 1] reads as NaN,
    which no floor admits.
    """
    output = result.get("output", {})
    if not isinstance(output, dict):
        return None
    verdict = output.get("verdict", result.get("verdict"))
    if not isinstance(verdict, str) or verdict not in KNOWN_VERDICTS:
        return None
    raw = result.get("confidence", output.get("confidence"))
    valid = isinstance(raw, (int, float)) and not isinstance(raw, bool) and 0 <= raw <= 1
    detail = str(output.get("detail", result.get("detail", "")))
    audit_id = str(result.get("audit_id", ""))
    return verdict, float(raw) if valid else float("nan"), detail, audit_id


def _passes(risk: RiskLevel, verdict: str, confidence: float) -> bool:
    """Whether an answered verification lets the call run.

    HIGH needs VERIFIED. Everything else that reached the verifier needs a
    verdict that is not CONTRADICTED or SUSPICIOUS. Both need a confidence at
    or above the floor; NaN, as a confidence or as the floor, never is.
    """
    if risk == RiskLevel.HIGH and verdict != "VERIFIED":
        return False
    return verdict not in BAD_VERDICTS and confidence >= MEDIUM_BLOCK_THRESHOLD


def _print_block(title: str, lines: list[str]) -> None:
    print("[REMORA] BLOCKED - " + title, file=sys.stderr)
    for line in lines:
        print("  " + line, file=sys.stderr)


def _read_payload() -> dict[str, Any] | None:
    try:
        # Try buffer first for proper BOM handling; fall back to text mode
        try:
            raw = sys.stdin.buffer.read().decode("utf-8-sig").strip()
        except Exception:
            raw = sys.stdin.read().strip()
        if not raw:
            return None
        payload = json.loads(raw)
        return payload if isinstance(payload, dict) else None
    except Exception as exc:
        # Malformed hook input — fail-open in research mode, block if FAIL_CLOSED.
        _fail_exit(f"could not parse hook input ({type(exc).__name__}: {exc})")
        return None


def main() -> None:
    payload = _read_payload()
    if not payload:
        _fail_exit("empty or unparseable hook payload")

    tool_name = str(payload.get("tool_name", payload.get("tool", "")))
    tool_input = payload.get("tool_input", payload.get("input", {}))
    session_id = str(payload.get("session_id", ""))
    if not tool_name or not isinstance(tool_input, dict):
        _fail_exit("missing required tool fields (tool_name / tool_input)")

    assessment = assess_tool_call(tool_name, tool_input)
    tracker = LyapunovTracker()

    if assessment.local_block:
        tracker.record(tool_name, "BLOCKED", 0.99, drift_score=0.0)
        _print_block(
            "local deterministic safety rule",
            [
                f"Tool: {tool_name}",
                f"Risk: {assessment.risk.value} ({assessment.category})",
                f"Reason: {assessment.reason}",
                "This pattern is blocked before any remote verifier is consulted.",
            ],
        )
        sys.exit(2)

    if assessment.risk == RiskLevel.LOW and not (
        PRODUCTION_PROFILE and tool_name.lower() in MUTATING_FILE_TOOLS
    ):
        # In the production profile, file-writing tools never take the LOW
        # fast-exit: the classifier scores unlisted extensions outside code
        # directories LOW, but a Write is a mutation regardless of tier, and
        # the G4 ladder (resilience_plan_v1.md) refuses mutating actions
        # during a control-plane partition — that refusal lives in the
        # remote stage below and must stay reachable for real writes.
        # Recorded as what it is. This exit consulted no verifier, and until
        # 2026-12-28 it was written to the trajectory as "VERIFIED" (H-1).
        tracker.record(tool_name, "LOCAL_LOW_RISK", 0.95, drift_score=0.0)
        sys.exit(0)

    anchor = IntentAnchor()
    drift = 0.0
    if anchor.anchored:
        action_description = f"{tool_name} {str(tool_input)[:200]}"
        drift = anchor.drift_score(action_description)
        anchor.record_tool_call()
        if drift >= DRIFT_BLOCK_THRESHOLD:
            tracker.record(tool_name, "BLOCKED", 0.90, drift_score=drift)
            _print_block(
                f"semantic drift from session intent: {drift:.0%}",
                [
                    f"Anchored intent: {anchor.intent[:120]}",
                    f"Current action: {action_description[:120]}",
                    "Re-anchor the session if this new direction is intentional.",
                ],
            )
            sys.exit(2)

    claim, context = build_claim(tool_name, tool_input)
    result = remora_verify(claim, context, session_id)
    answer = None
    if not isinstance(result, dict):
        result = {"error": "the verifier's answer is not an object"}
    elif "error" not in result:
        answer = _extract_verdict(result)
        if answer is None:
            result = {"error": "the verifier's answer holds no known verdict"}

    if answer is None:
        # Remote verifier unavailable — this is governance mode G4 (control
        # plane unreachable; REM-032). HIGH-risk always blocks (when
        # REQUIRE_REMOTE_FOR_HIGH); under FAIL_CLOSED or the production
        # profile, everything that reached the remote stage blocks rather
        # than proceeding on an unverified action.
        if PRODUCTION_PROFILE:
            tracker.record(tool_name, "ABSTAIN", 0.25, drift_score=drift)
            _print_block(
                "G4: control plane unreachable (production profile)",
                [
                    f"Tool: {tool_name}",
                    f"Risk: {assessment.risk.value} ({assessment.reason})",
                    f"Error: {str(result.get('error', 'unknown'))[:140]}",
                    "Production profile refuses unverified non-read-only actions "
                    "during a control-plane partition (resilience_plan_v1.md, G4).",
                ],
            )
            sys.exit(2)
        if (assessment.risk == RiskLevel.HIGH and REQUIRE_REMOTE_FOR_HIGH) or FAIL_CLOSED:
            tracker.record(tool_name, "ABSTAIN", 0.25, drift_score=drift)
            _print_block(
                "remote verification required but unavailable",
                [
                    f"Tool: {tool_name}",
                    f"Risk: {assessment.risk.value} ({assessment.reason})",
                    f"Error: {str(result.get('error', 'unknown'))[:140]}",
                    ("Blocked under REMORA_HOOK_FAIL_CLOSED=1."
                     if FAIL_CLOSED and assessment.risk != RiskLevel.HIGH
                     else "Set AGENT_CONTROL_SECRET or lower the risk of the proposed action."),
                ],
            )
            sys.exit(2)

        # No verifier answered, so the trajectory does not say VERIFIED.
        tracker.record(tool_name, "UNVERIFIED", 0.50, drift_score=drift)
        if drift >= DRIFT_WARN_THRESHOLD:
            print(f"[REMORA] WARNING - drift {drift:.0%} from session intent")
        sys.exit(0)

    verdict, confidence, detail, audit_id = answer
    lyapunov_abort, lyapunov_reason = tracker.record(
        tool_name,
        verdict,
        confidence,
        drift_score=drift,
    )

    if not _passes(assessment.risk, verdict, confidence):
        latest_v = tracker.latest_V()
        lines = [
            f"Tool: {tool_name}",
            f"Verdict: {verdict} ({confidence:.0%} confidence, floor {MEDIUM_BLOCK_THRESHOLD:.0%})",
            f"Risk: {assessment.risk.value} ({assessment.reason})",
            f"Drift: {drift:.0%} from session intent",
        ]
        if detail:
            lines.append(f"Detail: {detail[:140]}")
        if latest_v is not None:
            lines.append(f"V(t): {latest_v:.4f}")
        if lyapunov_abort:
            lines.append(f"Lyapunov reason: {lyapunov_reason}")
        if audit_id:
            lines.append(f"Audit: #{audit_id}")
        _print_block("tool call rejected by consensus", lines)
        sys.exit(2)

    if drift >= DRIFT_WARN_THRESHOLD:
        print(f"[REMORA] WARNING - drift {drift:.0%} from session intent")

    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        # Unexpected error — block if FAIL_CLOSED, else keep the hook operating
        # (research mode). HIGH-risk fail-closed is handled in the main flow.
        _fail_exit(f"unexpected hook error ({type(exc).__name__}: {exc})")

