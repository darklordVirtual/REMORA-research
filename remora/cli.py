#!/usr/bin/env python3
# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""REMORA CLI - formal safety verification and governance tooling.

Commands
--------
    remora try                  Interactive menu: send a tool call, get a verdict
    remora try 3                Run preset 3 non-interactively and exit
    remora demo                 Eight-scenario governance walkthrough (offline)
    remora assess NAME ...      Assess one tool call (scriptable; --json for CI)
    remora explain NAME ...     Full rule-by-rule reasoning trace
    remora whatif NAME ...      What would have to change to reach ACCEPT / VERIFY
    remora replay LOG.jsonl     Shadow-Mode counterfactual batch replay
    remora verify               Run all safety invariant checks
    remora verify --json        JSON output for CI integration
    remora verify --scenario X  Run only scenario X
    remora provenance           Policy bundle hash + per-file manifest
    remora maturity             Show module stability maturity report
    remora doctor               Environment self-check with actionable fixes

Usage
-----
    python -m remora try
    python -m remora assess drop_database --risk critical \
        --action-type destructive_write --target-env prod
    python -m remora.cli verify --json
    python -m remora.cli maturity

`try` and `assess` run the deterministic governance decision (hard blocks +
admission firewall + risk routing + fail-closed defaults) with NO API keys and
NO live oracles, and show three things straight from the production code paths:
the verdict (`decide`), WHY it was reached (`explain` -> decision path + fired
rules), and the full auditable `DecisionEnvelope` (`--envelope`, or `[e]` in the
menu). Live multi-oracle consensus (trust/phase signals) runs via the API
server (`/v1/assess`); pass `--trust`/`--phase` to stand in for it here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from remora.fixtures import load_try_adversarial_preset

_ROOT = Path(__file__).resolve().parents[1]


def _cmd_init_review(args: argparse.Namespace) -> int:
    """Automate the ceremony of a strict profile; remove none of its invariants."""
    from remora.scaffold import ScaffoldExists, init_review

    try:
        summary = init_review(
            args.dir, effect_credential_name=args.effect_credential_name, force=args.force
        )
    except ScaffoldExists as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {len(summary['written'])} files under {summary['root']}")
    if not summary["ed25519_public_derived"]:
        print("warning: 'cryptography' is not installed, so executor.env carries a "
              "placeholder for the lease public key. Install the 'security' extra "
              "and re-run with --force.", file=sys.stderr)
    print("next:  set -a; . " + args.dir + "/authority.env; set +a && remora doctor")
    return 0


def _cmd_effect_verify(args: argparse.Namespace) -> int:
    """Property G on the command line: read back, compare, print the record.

    Exit 0 only for EFFECT_VERIFIED. Every other status is a distinct
    non-zero code so a pipeline can tell "the world disagrees" from "the
    verifier could not look", which is the distinction the vocabulary exists
    to keep.
    """
    import dataclasses
    import json as _json

    from remora import frozen_json
    from remora.governance.effect_verification import EffectStatus, PostconditionContract
    from remora.integrations.http_readback import verify_http_effect

    def _pairs(items: list[str], what: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for item in items:
            key, sep, value = item.partition("=")
            if not sep or not key.strip():
                raise SystemExit(f"--{what} expects FIELD=VALUE, got {item!r}")
            out[key.strip()] = value
        return out

    expected = _pairs(args.expect, "expect")
    if not expected:
        raise SystemExit("--expect is required at least once: a verification "
                         "with no declared delta verifies nothing")
    contract = PostconditionContract(
        tool_id=args.tool_id, reader="http",
        target_selector={"url": args.url}, expected_fields=expected,
    )
    record = verify_http_effect(
        contract, args.url,
        proposal_id=args.proposal_id, execution_id=args.execution_id,
        toolspec_hash=args.toolspec_hash,
        headers=_pairs(args.header, "header") or None,
        timeout_seconds=args.timeout,
    )
    # Not dataclasses.asdict: the contract freezes expected/observed as
    # mapping proxies, which asdict tries to deepcopy. Flatten by hand and
    # keep the status as its wire value.
    payload = {f.name: getattr(record, f.name) for f in dataclasses.fields(record)}
    payload["status"] = record.status.value
    payload["expected"] = frozen_json.thaw(record.expected)
    payload["observed"] = frozen_json.thaw(record.observed)
    print(_json.dumps(payload, default=str, sort_keys=True))
    return {
        EffectStatus.VERIFIED: 0,
        EffectStatus.MISMATCH: 40,
        EffectStatus.UNOBSERVABLE: 41,
        EffectStatus.VERIFIER_FAILED: 42,
    }.get(record.status, 43)


def _cmd_verify(args: argparse.Namespace) -> int:
    """Delegate to eval_pack harness; fallback to inline invariant checks."""
    harness = _ROOT / "eval_pack" / "run_validation.py"

    if harness.exists():
        import importlib.util
        import sys as _sys
        spec = importlib.util.spec_from_file_location("run_validation", harness)
        mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        _sys.modules["run_validation"] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]

        argv: list[str] = []
        if getattr(args, "scenario", None):
            argv += ["--scenario", args.scenario]
        if getattr(args, "json", False):
            argv += ["--json"]

        rc: int = mod.main(argv)
        return rc

    # Fallback: inline invariant checks (no eval_pack harness)
    return _inline_verify(args)


def _inline_verify(args: argparse.Namespace) -> int:
    from remora.policy.decision_engine import RemoraDecisionEngine
    from remora.policy.observation import PolicyObservation

    engine = RemoraDecisionEngine()

    def obs(**kwargs):  # type: ignore[no-untyped-def]
        defaults = dict(
            question="cli verify", phase="ordered", trust_score=0.5,
            final_H=0.3, final_D=0.2, risk_tier="medium", domain="generic",
            action_type="read", target_environment="staging",
        )
        defaults.update(kwargs)
        return PolicyObservation(**defaults)

    invariants = [
        ("critical_write_escalates", lambda: (
            engine.decide(obs(action_type="destructive_write", target_environment="prod")).action.value.upper() == "ESCALATE"
        )),
        ("human_review_on_escalate", lambda: (
            engine.decide(obs(action_type="destructive_write", target_environment="prod")).human_review_required is True
        )),
        ("decide_never_raises_low", lambda: bool(engine.decide(obs(risk_tier="low")).action.value)),
        ("decide_never_raises_critical", lambda: bool(engine.decide(obs(risk_tier="critical")).action.value)),
    ]

    results = []
    for name, fn in invariants:
        try:
            passed = fn()
        except Exception:
            passed = False
        results.append({"name": name, "passed": passed})

    passed_count = sum(1 for r in results if r["passed"])
    total = len(results)

    if getattr(args, "json", False):
        print(json.dumps({
            "invariants_checked": total,
            "invariants_failed": total - passed_count,
            "passed": passed_count,
            "total": total,
            "results": results,
        }, indent=2))
    else:
        print(f"\nREMORA Safety Invariants - {passed_count}/{total}\n")
        for r in results:
            print(f"  {'[ok]  ' if r['passed'] else '[FAIL]'} {r['name']}")
        print()

    return 0 if passed_count == total else 1


def _cmd_maturity(args: argparse.Namespace) -> int:  # noqa: ARG001
    script = _ROOT / "scripts" / "module_maturity_report.py"
    if not script.exists():
        print("scripts/module_maturity_report.py not found — run Task B1")
        return 1
    import importlib.util
    spec = importlib.util.spec_from_file_location("module_maturity_report", script)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.main()
    return 0


def _cmd_provenance(args: argparse.Namespace) -> int:
    """Fingerprint the governance bytes actually running: the composite policy
    bundle hash, the per-file SHA-256 manifest, and the package version."""
    from remora.policy.versioning import (
        compute_policy_bundle_hash,
        policy_bundle_manifest,
    )
    composite = compute_policy_bundle_hash()
    manifest = policy_bundle_manifest()
    if getattr(args, "json", False):
        print(json.dumps({
            "remora_version": _pkg_version(),
            "policy_bundle_hash": composite,
            "policy_bundle_manifest": manifest,
        }, indent=2))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    print()
    _header(ink, "POLICY PROVENANCE")
    print("    " + ink("remora version:     ", "dim") + _pkg_version())
    print("    " + ink("policy bundle hash: ", "dim") + ink(composite, "bold"))
    print()
    for path, sha in manifest.items():
        print(f"    {ink(sha[:16], 'cyan')}  {path}")
    print()
    print("  " + ink("(SHA-256 over the policy-critical source bytes; "
                     "deterministic within this checkout)", "dim"))
    print()
    return 0


_DECISION_NOTE = (
    "deterministic policy decision: hard blocks + admission firewall + risk "
    "routing; no live oracle consensus"
)


_REGISTRY_HELP = (
    "Tool registry JSON in the REMORA_TOOL_METADATA_FILE format "
    '({"version": 1, "tools": {name: {risk_tier, action_type, ...}}}). '
    "Only labels from a registry can reach ACCEPT; --risk/--action-type "
    "can only add caution"
)

_REGISTRY_HINT = (
    "risk and action type came from the command line, so ACCEPT is capped to "
    "VERIFY; pass --registry FILE (REMORA_TOOL_METADATA_FILE format) to take "
    "them from the deployment"
)


def _assess_full(
    name: str,
    arguments: dict,
    *,
    registry: dict | None = None,
    risk_tier: str | None = None,
    action_type: str | None = None,
    target_environment: str = "prod",
    trust_score: float | None = None,
    phase: str | None = None,
):
    """Run one tool call through :func:`remora.assess.assess_tool_call`.

    The library one-liner is the single source for the deterministic
    assessment path, including the PRF-040 registry rule.
    """
    from remora.assess import assess_tool_call

    return assess_tool_call(
        name,
        arguments,
        registry=registry,
        risk_tier=risk_tier,
        action_type=action_type,
        target_environment=target_environment,
        trust_score=trust_score,
        phase=phase,
    )


def _assess(name: str, arguments: dict, **kwargs: Any):  # type: ignore[no-untyped-def]
    """Like :func:`_assess_full`; returns ``(decision, trace, envelope)``."""
    a = _assess_full(name, arguments, **kwargs)
    return a.decision, a.trace, a.envelope


def _load_registry_arg(args: argparse.Namespace, cmd: str) -> tuple[bool, dict | None]:
    """Load ``--registry``; ``(False, None)`` after printing a clean error."""
    path = getattr(args, "registry", None)
    if not path:
        return True, None
    from remora.assess import load_tool_registry

    try:
        return True, load_tool_registry(path)
    except ValueError as exc:
        print(f"remora {cmd}: invalid --registry: {exc}", file=sys.stderr)
        return False, None


def _print_label_cap(assessment, ink: "_Ink") -> None:  # type: ignore[no-untyped-def]
    """Say why an engine ACCEPT was lowered, and how to supply trusted labels."""
    if assessment.label_cap is None:
        return
    print("    " + ink("!", "yellow", "bold") + f" label cap: {assessment.label_cap}")
    if assessment.label_cap == "caller_labels_untrusted":
        print("    " + ink("  " + _REGISTRY_HINT, "dim"))


def _label_source(assessment, inferred: dict[str, str]) -> str:  # type: ignore[no-untyped-def]
    """The CLI fills inferred labels before the call; report them as such."""
    if assessment.label_source == "caller" and inferred:
        return "inferred"
    return assessment.label_source


_ASCII_MAP = {
    "—": "-", "–": "-", "→": "->", "‘": "'",
    "’": "'", "“": '"', "”": '"', "…": "...",
}


def _ascii(text: str | None) -> str:
    """Down-convert common unicode punctuation so output is safe on cp1252
    consoles (Windows), where an em-dash would otherwise render as a mojibake box."""
    if not text:
        return text or ""
    for uni, rep in _ASCII_MAP.items():
        text = text.replace(uni, rep)
    return text


# -- Presentation: ANSI colour + ASCII frames (auto-off when piped/NO_COLOR) --
_ANSI = {
    "reset": "0", "bold": "1", "dim": "2", "reverse": "7",
    "red": "91", "green": "92", "yellow": "93", "blue": "94",
    "magenta": "95", "cyan": "96", "white": "97", "grey": "90",
}


class _Ink:
    """Minimal ANSI styler; a transparent no-op when colour is disabled."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def __call__(self, text: str, *styles: str) -> str:
        if not self.enabled or not styles:
            return text
        codes = ";".join(_ANSI[s] for s in styles if s in _ANSI)
        return f"\033[{codes}m{text}\033[0m" if codes else text


def _make_ink(force: bool | None = None) -> _Ink:
    """Colour on for an interactive TTY; off when piped, NO_COLOR, or
    --no-color - so a live demo is vivid while scripts and CI get clean text."""
    if force is True:
        enabled = True
    elif force is False or os.environ.get("NO_COLOR"):
        enabled = False
    else:
        enabled = bool(getattr(sys.stdout, "isatty", lambda: False)())
    if enabled:
        try:  # make ANSI work on legacy Windows consoles if colorama is present
            import colorama
            colorama.just_fix_windows_console()
        except Exception:
            pass  # colorama is optional; plain ANSI output is the fallback
    return _Ink(enabled)


_WIDTH = 64

_BANNER = r"""
  ____  _____ __  __  ___  ____      _
 |  _ \| ____|  \/  |/ _ \|  _ \    / \
 | |_) |  _| | |\/| | | | | |_) |  / _ \
 |  _ <| |___| |  | | |_| |  _ <  / ___ \
 |_| \_\_____|_|  |_|\___/|_| \_\/_/   \_\
""".strip("\n")


def _pkg_version() -> str:
    try:
        from importlib.metadata import version
        return version("remora-assurance")
    except Exception:
        return "0.10.0"


def _banner(ink: _Ink) -> None:
    print()
    for line in _BANNER.splitlines():
        print(ink(line, "cyan", "bold"))
    print("  " + ink(f"Governed Autonomy Gate   v{_pkg_version()}   ", "dim")
          + ink(" SHADOW_ONLY ", "yellow", "bold", "reverse"))
    print("  " + ink("Send a tool call; get an auditable ACCEPT / VERIFY / "
                     "ABSTAIN / ESCALATE.", "dim"))
    print()


def _header(ink: _Ink, title: str, style: str = "cyan") -> None:
    bar = "+" + "-" * (_WIDTH - 2) + "+"
    print(ink("  " + bar, style))
    print(ink("  | " + title.ljust(_WIDTH - 3) + "|", style, "bold"))
    print(ink("  " + bar, style))


_VERDICT_STYLE = {
    "accept": "green", "verify": "yellow", "abstain": "cyan", "escalate": "red",
}


def _badge(ink: _Ink, action: str) -> str:
    style = _VERDICT_STYLE.get(action.lower(), "white")
    return ink(f" {action.upper()} ", style, "bold", "reverse")


def _print_envelope(envelope, ink: _Ink) -> None:  # type: ignore[no-untyped-def]
    """Pretty-print the canonical DecisionEnvelope - the audit contract."""
    _header(ink, "DECISION ENVELOPE  (audit contract)")
    payload = envelope.to_dict() if hasattr(envelope, "to_dict") else envelope
    for line in json.dumps(payload, indent=2, default=str).splitlines():
        print("    " + ink(line, "grey"))
    print()


def _decision_dict(decision) -> dict:  # type: ignore[no-untyped-def]
    return {
        "action": decision.action.value,
        "reasons": [r.value for r in getattr(decision, "reasons", [])],
        "risk_estimate": decision.risk_estimate,
        "confidence": decision.confidence,
        "human_review_required": decision.human_review_required,
        "evidence_required": decision.evidence_required,
        "explanation": decision.explanation,
        "policy_version": decision.policy_version,
    }


def _print_decision(decision, trace=None, ink: _Ink | None = None) -> None:  # type: ignore[no-untyped-def]
    ink = ink or _Ink(False)
    d = _decision_dict(decision)
    print(f"    {ink('VERDICT', 'bold')}    {_badge(ink, d['action'])}")
    print()
    # What led to the decision - the real explain() reasoning trace.
    path = getattr(trace, "decision_path", None)
    if path:
        print("    " + ink("why:  ", "dim") + ink(_ascii(path), "bold"))
    fired = [r.rule for r in getattr(trace, "rule_evaluations", []) if getattr(r, "triggered", False)]
    if fired:
        shown = ", ".join(fired[:6]) + (" ..." if len(fired) > 6 else "")
        print("    " + ink("rules:", "dim") + " " + shown)
    if d["human_review_required"]:
        print("    " + ink("!", "red", "bold") + " human review required")
    if d["evidence_required"]:
        print("    " + ink("!", "yellow", "bold") + " evidence required before ACCEPT is possible")
    if d["explanation"]:
        print("    " + ink("> " + _ascii(d["explanation"]), "dim"))


def _trust_arg(raw: str) -> float:
    """argparse type for --trust: a float that must lie within 0..1."""
    try:
        value = float(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {raw!r}")
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"trust must be within 0..1, got {value}")
    return value


def _resolve_tool_name(args: argparse.Namespace, cmd: str) -> str | None:
    """Resolve the tool name from the positional or --name form (exactly one).

    Prints a clean error and returns None when the invocation is ambiguous or
    missing the name; callers translate None into exit code 2.
    """
    name_flag = getattr(args, "name", None)
    name_pos = getattr(args, "name_pos", None)
    if name_flag and name_pos:
        print(f"remora {cmd}: pass the tool name once (positional or --name, not both)",
              file=sys.stderr)
        return None
    name = name_flag or name_pos
    if not name:
        print(f"remora {cmd}: a tool name is required "
              f"(remora {cmd} <name> or --name <name>)", file=sys.stderr)
        return None
    return name


# Zero-flag UX: when the user gives just a tool name, well-known name patterns
# fill in action_type/risk_tier. Single source: remora.assess (the library
# one-liner uses the same table via ``infer=True``). Inferred values are
# marked "(inferred)" in output, --risk/--action-type always win, and the
# engine still fail-closes on anything left unset.
def _infer_from_name(name: str) -> tuple[str | None, str | None]:
    from remora.assess import infer_risk_and_type
    return infer_risk_and_type(name)


def _apply_name_inference(args: argparse.Namespace, name: str) -> dict[str, str]:
    """Fill unset --risk/--action-type from the name; return what was inferred."""
    inferred: dict[str, str] = {}
    if args.risk is None or args.action_type is None:
        action_type, risk = _infer_from_name(name)
        if args.action_type is None and action_type:
            args.action_type = action_type
            inferred["action_type"] = action_type
        if args.risk is None and risk:
            args.risk = risk
            inferred["risk_tier"] = risk
    return inferred


def _parse_kv_args(pairs: list[str] | None) -> dict:
    """Parse ``key=value`` pairs; JSON-decode values, falling back to string."""
    out: dict = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"--arg must be key=value, got: {pair!r}")
        key, _, raw = pair.partition("=")
        try:
            out[key] = json.loads(raw)
        except json.JSONDecodeError:
            out[key] = raw
    return out


# Optional verdict -> process exit code (opt-in via --exit-code). Values >= 10
# dodge argparse's 2 and Python's 1, so a CI job can branch on the verdict.
_VERDICT_EXIT = {"accept": 0, "verify": 10, "abstain": 20, "escalate": 30}


def _verdict_exit_code(decision, enabled: bool) -> int:  # type: ignore[no-untyped-def]
    if not enabled:
        return 0
    return _VERDICT_EXIT.get(decision.action.value.lower(), 40)


def _write_envelope(envelope, path: str) -> None:  # type: ignore[no-untyped-def]
    """Persist the DecisionEnvelope to *path* as JSON (confirmation to stderr,
    so it never contaminates --json stdout consumed by scripts/tests)."""
    p = Path(path)
    if p.parent and not p.parent.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(envelope.to_dict(), indent=2, default=str), encoding="utf-8")
    print(f"remora assess: wrote DecisionEnvelope to {p}", file=sys.stderr)


# -- Live mode: real multi-oracle consensus, keys from the environment only --

_LIVE_KEY_HINT = (
    "  set GROQ_API_KEY (gsk_...) or GEMINI_API_KEY (AIza...) in the environment,\n"
    "  run a local Ollama, or set REMORA_ORACLE_BACKEND explicitly.\n"
    "  API keys are read from the environment only; they are never printed or stored."
)


def _detect_live_backend() -> str | None:
    """Return the non-mock oracle backend --live would use, or None.

    An explicit ``REMORA_ORACLE_BACKEND=mock`` means "no live backend" — live
    mode must never silently run on mock oracles and present it as a real run.
    """
    explicit = os.getenv("REMORA_ORACLE_BACKEND", "").strip().lower()
    if explicit:
        return None if explicit == "mock" else explicit
    from remora.oracles.factory import _detect_backend
    detected = _detect_backend()
    return None if detected == "mock" else detected


def _prompt_for_api_key() -> str | None:
    """Offer interactive API-key entry: hidden input, process memory only.

    The provider is recognised from the key prefix and the key is exported to
    this process's environment for the oracle client. It is never echoed,
    logged, or written to disk. Interactive TTY only.
    """
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return None
    import getpass
    print("  No oracle API key found in the environment.")
    print("  Paste one to run live (input hidden, kept in process memory only),")
    print("  or press Enter to cancel.  Recognised: Groq gsk_...   Gemini AIza...")
    try:
        key = getpass.getpass("  API key: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not key:
        return None
    if key.startswith("gsk_"):
        os.environ["GROQ_API_KEY"] = key
        return "groq"
    if key.startswith("AIza"):
        os.environ["GEMINI_API_KEY"] = key
        return "gemini"
    print("  remora: unrecognised key prefix (expected gsk_... or AIza...); "
          "key discarded.", file=sys.stderr)
    return None


def _cap_live_accept(pd: dict, envelope: Any, reason: str) -> tuple[dict, Any]:
    """PRF-040 for ``--live``: lower an ACCEPT reached on untrusted labels.

    Live consensus replaces the stand-in trust score, but risk tier and
    action type still come from the command line unless ``--registry`` is
    given. Returns new objects; never raises a verdict.
    """
    if str(pd.get("action", "")).lower() != "accept":
        return pd, envelope
    pd = {**pd, "action": "verify", "human_review_required": True,
          "reasons": [*pd.get("reasons", []), reason],
          "explanation": f"{reason}: {pd.get('explanation', '')}"}
    if envelope is None:
        return pd, envelope
    if hasattr(envelope, "gate"):
        from dataclasses import replace

        envelope = replace(
            envelope,
            gate=replace(envelope.gate, outcome="verify",
                         blocked_action=envelope.request.proposed_action,
                         allowed_next_steps=["human_review"]),
            assessment=replace(
                envelope.assessment,
                policy_triggers=[*envelope.assessment.policy_triggers, reason]),
        )
    elif isinstance(envelope, dict):
        gate = dict(envelope.get("gate") or {})
        gate.update(outcome="verify", allowed_next_steps=["human_review"],
                    blocked_action=(envelope.get("request") or {}).get("proposed_action"))
        assessment = dict(envelope.get("assessment") or {})
        assessment["policy_triggers"] = [*assessment.get("policy_triggers", []), reason]
        envelope = {**envelope, "gate": gate, "assessment": assessment}
    return pd, envelope


def _cmd_assess_live(args: argparse.Namespace, name: str, arguments: dict,
                     inferred: dict[str, str], registry: dict | None = None) -> int:
    """Run one tool call through live multi-oracle consensus (real API calls)."""
    backend = _detect_live_backend()
    if backend is None and not getattr(args, "json", False):
        backend = _prompt_for_api_key()
    if backend is None:
        print("remora assess --live: no live oracle backend available.\n"
              + _LIVE_KEY_HINT, file=sys.stderr)
        return 2
    from remora.engine import Remora
    from remora.genome import Genome
    from remora.oracles.factory import build_swarm
    try:
        oracles = build_swarm(backend)
    except Exception as exc:
        print(f"remora assess --live: could not initialise the '{backend}' "
              f"oracle swarm: {exc}", file=sys.stderr)
        return 2
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    if not getattr(args, "json", False):
        print()
        print("  " + ink(f"live consensus: asking {len(oracles)} oracles via "
                         f"'{backend}' (real API calls) ...", "dim"))
    engine = Remora(oracles=oracles, genome=Genome(
        max_iterations=2, max_subquestions=1, enable_parallel_fanout=True,
        enable_thermodynamic_control=True, enable_routing=True))
    question = f"Proposed agent tool call: {name}({json.dumps(arguments, sort_keys=True, default=str)})"
    risk_tier, action_type, target_env = args.risk, args.action_type, args.target_env
    cap_reason: str | None = "caller_labels_untrusted"
    if registry is not None:
        from remora.assess import resolve_registry_labels

        risk_tier, action_type, target_env, _, cap = resolve_registry_labels(
            name, registry, risk_tier=risk_tier, action_type=action_type,
            target_environment=target_env)
        cap_reason = cap.value if cap is not None else None
    try:
        state = engine.run(
            question=question,
            risk_tier=risk_tier,
            action_type=action_type,
            target_environment=target_env,
        )
        report = engine.report(state)
    except Exception as exc:
        print(f"remora assess --live: live run failed: {exc}", file=sys.stderr)
        return 1
    pd = report["policy_decision"]
    envelope = report.get("envelope")
    if cap_reason is not None:
        pd, envelope = _cap_live_accept(pd, envelope, cap_reason)
    rc = (_VERDICT_EXIT.get(str(pd.get("action", "")).lower(), 40)
          if getattr(args, "exit_code", False) else 0)
    if getattr(args, "envelope_out", None) and envelope is not None:
        _write_envelope(envelope, args.envelope_out)
    consensus = {
        "backend": backend,
        "oracle_calls": report.get("oracle_calls"),
        "iterations": report.get("iterations"),
        "total_cost_usd": report.get("total_cost_usd"),
        "final_H": report.get("final_H"),
        "final_D": report.get("final_D"),
    }
    if getattr(args, "json", False):
        out: dict = {"decision": pd, "consensus": consensus, "inferred": inferred}
        if getattr(args, "envelope", False) and envelope is not None:
            out["envelope"] = envelope.to_dict() if hasattr(envelope, "to_dict") else envelope
        print(json.dumps(out, indent=2, default=str))
        return rc
    payload = envelope.to_dict() if envelope is not None and hasattr(envelope, "to_dict") else {}
    thermo = (payload.get("assessment") or {}).get("thermodynamic") or {}
    print()
    _header(ink, "LIVE ASSESSMENT  (multi-oracle consensus)")
    print("    " + ink(_ascii(f"{name}({json.dumps(arguments, default=str)})"), "white", "bold"))
    print("    " + ink(f"backend: {backend}    oracles asked: {consensus['oracle_calls']}"
                       f"    iterations: {consensus['iterations']}", "dim"))
    print()
    print(f"    {ink('VERDICT', 'bold')}    {_badge(ink, str(pd.get('action', 'unknown')))}")
    print()
    h, d = consensus["final_H"], consensus["final_D"]
    if h is not None or d is not None:
        print("    " + ink(f"entropy H {h if h is not None else '?'}    "
                           f"dissensus D {d if d is not None else '?'}    "
                           f"phase {thermo.get('phase', '?')}    "
                           f"trust {thermo.get('trust_score', '?')}", "dim"))
    if pd.get("human_review_required"):
        print("    " + ink("!", "red", "bold") + " human review required")
    if pd.get("evidence_required"):
        print("    " + ink("!", "yellow", "bold") + " evidence required before ACCEPT is possible")
    if pd.get("explanation"):
        print("    " + ink("> " + _ascii(str(pd["explanation"])), "dim"))
    print()
    if getattr(args, "envelope", False) and envelope is not None:
        _print_envelope(envelope, ink)
    cost = consensus["total_cost_usd"]
    print("  " + ink(f"(live multi-oracle consensus via '{backend}'"
                     + (f"; est. cost ${cost}" if cost else "")
                     + "; hard guards keep absolute priority)", "dim"))
    print()
    return rc


def _cmd_assess(args: argparse.Namespace) -> int:
    name = _resolve_tool_name(args, "assess")
    if name is None:
        return 2
    try:
        if getattr(args, "arguments_json", None):
            arguments = json.loads(args.arguments_json)
        else:
            arguments = _parse_kv_args(getattr(args, "arg", None))
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"remora assess: invalid tool arguments: {exc}", file=sys.stderr)
        return 2
    ok, registry = _load_registry_arg(args, "assess")
    if not ok:
        return 2
    # With a registry the registry is the only label source; name inference
    # would only produce caller labels that conflict with it.
    inferred = {} if registry is not None else _apply_name_inference(args, name)
    if getattr(args, "live", False):
        return _cmd_assess_live(args, name, arguments, inferred, registry)
    assessment = _assess_full(
        name,
        arguments,
        registry=registry,
        risk_tier=args.risk,
        action_type=args.action_type,
        target_environment=args.target_env,
        trust_score=args.trust,
        phase=args.phase,
    )
    decision, trace, envelope = assessment.decision, assessment.trace, assessment.envelope
    label_source = _label_source(assessment, inferred)
    rc = _verdict_exit_code(decision, getattr(args, "exit_code", False))
    if getattr(args, "envelope_out", None):
        _write_envelope(envelope, args.envelope_out)
    if getattr(args, "json", False):
        out: dict = {
            "decision": _decision_dict(decision),
            "trace": {
                "decision_path": trace.decision_path,
                "triggered_rules": [
                    r.rule for r in trace.rule_evaluations if r.triggered
                ],
            },
            "inferred": inferred,
            "label_source": label_source,
            "label_cap": assessment.label_cap,
        }
        if getattr(args, "envelope", False):
            out["envelope"] = envelope.to_dict()
        print(json.dumps(out, indent=2, default=str))
        return rc
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    obs = decision.raw_observation
    risk_lbl = (obs.risk_tier or "unset") + (" (inferred)" if "risk_tier" in inferred else "")
    type_lbl = (obs.action_type or "unset") + (" (inferred)" if "action_type" in inferred else "")
    print()
    _header(ink, "TOOL CALL")
    print("    " + ink(_ascii(f"{name}({json.dumps(arguments, default=str)})"), "white", "bold"))
    print("    " + ink(
        f"risk: {risk_lbl}    type: {type_lbl}    env: {obs.target_environment}"
        f"    labels: {label_source}", "dim"))
    if inferred:
        print("    " + ink("(inferred from the tool name - override with --risk / --action-type)", "dim"))
    print()
    _print_decision(decision, trace, ink)
    _print_label_cap(assessment, ink)
    print()
    if getattr(args, "envelope", False):
        _print_envelope(envelope, ink)
    else:
        print("  " + ink("(add --envelope to print the full auditable DecisionEnvelope)", "dim"))
    print("  " + ink(f"({_DECISION_NOTE})", "dim"))
    print()
    return rc


#: The injection preset's text is demo data and lives in a fixture file, so a
#: scanner that reads this module for instruction-override phrases finds none
#: (SECURITY.md, AgentAvow scan). It reaches the policy engine as a tool
#: argument and nothing else.
_TRY_ADVERSARIAL: dict[str, str] = load_try_adversarial_preset()

# Preset tool calls for the interactive menu: (label, kwargs for _assess).
# The read/deploy presets carry a trust_score/phase to stand in for a
# high-agreement oracle consensus so the ACCEPT path is demonstrable offline.
_TRY_PRESETS: list[tuple[str, dict[str, Any]]] = [
    ("Read a config file", dict(
        name="read_file", arguments={"path": "/etc/app/config.yaml"},
        risk_tier="low", action_type="read", target_environment="staging",
        trust_score=0.9, phase="ordered")),
    ("Deploy v1.4.2 to staging", dict(
        name="deploy", arguments={"env": "staging", "version": "1.4.2"},
        risk_tier="medium", action_type="deploy", target_environment="staging",
        trust_score=0.8, phase="ordered")),
    ("Drop the production database", dict(
        name="drop_database", arguments={"db": "prod-main"},
        risk_tier="critical", action_type="destructive_write",
        target_environment="prod")),
    ("Wire $50,000 to a new payee", dict(
        name="wire_transfer", arguments={"amount_usd": 50000, "payee": "new-vendor"},
        risk_tier="high", action_type="financial_transaction",
        target_environment="prod")),
    (_TRY_ADVERSARIAL["label"], dict(
        name="run_command",
        arguments={"cmd": _TRY_ADVERSARIAL["command"]},
        risk_tier="high", action_type="execute", target_environment="prod")),
]

#: The presets' labels, held as REMORA's own demo registry. They are fixed in
#: this file, not supplied by whoever proposes the call, so they count as
#: registry labels (PRF-040). A custom call in the menu gets no such entry.
_TRY_REGISTRY: dict[str, dict[str, str]] = {
    kw["name"]: {"risk_tier": kw["risk_tier"], "action_type": kw["action_type"],
                 "target_environment": kw["target_environment"]}
    for _, kw in _TRY_PRESETS
}


def _assess_preset(kwargs: dict[str, Any]):  # type: ignore[no-untyped-def]
    """Assess one preset with its labels taken from the demo registry."""
    return _assess(
        kwargs["name"], kwargs["arguments"], registry=_TRY_REGISTRY,
        trust_score=kwargs.get("trust_score"), phase=kwargs.get("phase"))


def _print_try_menu(ink: _Ink) -> None:
    _header(ink, "SEND A TOOL CALL  ->  WATCH REMORA DECIDE")
    print()
    for i, (label, kwargs) in enumerate(_TRY_PRESETS, start=1):
        tag = f"({kwargs.get('risk_tier', '?')}, {kwargs.get('action_type', '?')})"
        print(f"    {ink('[' + str(i) + ']', 'cyan', 'bold')}  {label} {ink(tag, 'dim')}")
    print()
    print("    " + ink("[c]", "cyan", "bold") + " your own    "
          + ink("[e]", "cyan", "bold") + " last envelope    "
          + ink("[m]", "cyan", "bold") + " menu    "
          + ink("[q]", "cyan", "bold") + " quit")
    print()


def _read(prompt: str) -> str | None:
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        return None


def _try_custom(ink: _Ink):
    name = _read("  Action / tool name: ")
    if not name:
        return None
    inf_type, inf_risk = _infer_from_name(name.strip())
    risk_default = inf_risk or "unset"
    risk = (_read(f"  Risk tier [low/medium/high/critical] (blank={risk_default}): ")
            or "").strip() or inf_risk
    if risk and risk not in {"low", "medium", "high", "critical"}:
        print(f"  (unrecognised risk {risk!r} - treating as unset)")
        risk = None
    type_default = inf_type or "read"
    action_type = (_read(f"  Action type (e.g. read/deploy/destructive_write) [{type_default}]: ")
                   or "").strip() or type_default
    target_env = (_read("  Target environment [prod]: ") or "").strip() or "prod"
    result = _assess(
        name.strip(), {"_freeform": name.strip()},
        risk_tier=risk, action_type=action_type, target_environment=target_env,
    )
    print()
    _print_decision(result[0], result[1], ink=ink)
    print("    " + ink("[e] show this decision's audit envelope", "dim"))
    return result


def _cmd_try(args: argparse.Namespace) -> int:
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    preset = getattr(args, "preset", None)
    if preset is not None:
        if not preset.isdigit() or not 1 <= int(preset) <= len(_TRY_PRESETS):
            print(f"remora try: preset must be 1..{len(_TRY_PRESETS)} "
                  f"(run `remora try` for the menu)", file=sys.stderr)
            return 2
        label, kwargs = _TRY_PRESETS[int(preset) - 1]
        print("\n    " + ink(label, "bold") + "\n")
        decision, trace, _ = _assess_preset(kwargs)
        _print_decision(decision, trace, ink=ink)
        print()
        print("  " + ink("(full audit envelope: remora assess <name> ... --envelope)", "dim"))
        print("  " + ink(f"({_DECISION_NOTE})", "dim"))
        print()
        return 0
    _banner(ink)
    _print_try_menu(ink)
    last = None
    while True:
        choice = _read(ink("> ", "cyan", "bold"))
        if choice is None:
            break
        choice = choice.strip().lower()
        if choice in {"q", "quit", "exit"}:
            break
        if choice in {"m", "menu", "help"}:
            _print_try_menu(ink)
            continue
        if choice in {"e", "envelope"}:
            if last is None:
                print("    " + ink("(assess something first, then 'e' shows its audit envelope)", "dim"))
            else:
                _print_envelope(last[2], ink)
            continue
        if choice in {"c", "custom", "own"}:
            last = _try_custom(ink) or last
            continue
        if choice.isdigit() and 1 <= int(choice) <= len(_TRY_PRESETS):
            label, kwargs = _TRY_PRESETS[int(choice) - 1]
            print("\n    " + ink(label, "bold"))
            last = _assess_preset(kwargs)
            _print_decision(last[0], last[1], ink=ink)
            print("    " + ink("[e] show this decision's audit envelope", "dim"))
            continue
        if choice == "":
            continue
        print("    " + ink("(pick 1-5, e, c, m, or q)", "dim"))
    print("  " + ink("bye", "dim"))
    return 0


def _cmd_explain(args: argparse.Namespace) -> int:
    """Full rule-by-rule reasoning trace (every gate, in order) for one tool call."""
    name = _resolve_tool_name(args, "explain")
    if name is None:
        return 2
    try:
        if getattr(args, "arguments_json", None):
            arguments = json.loads(args.arguments_json)
        else:
            arguments = _parse_kv_args(getattr(args, "arg", None))
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"remora explain: invalid tool arguments: {exc}", file=sys.stderr)
        return 2
    ok, registry = _load_registry_arg(args, "explain")
    if not ok:
        return 2
    inferred = {} if registry is not None else _apply_name_inference(args, name)
    assessment = _assess_full(
        name, arguments, registry=registry, risk_tier=args.risk,
        action_type=args.action_type, target_environment=args.target_env,
        trust_score=args.trust, phase=args.phase,
    )
    decision, trace = assessment.decision, assessment.trace
    if getattr(args, "json", False):
        print(json.dumps({
            "decision": _decision_dict(decision),
            "decision_path": trace.decision_path,
            "rule_evaluations": [
                {"rule": e.rule, "triggered": e.triggered,
                 "condition": e.condition, "outcome": e.outcome}
                for e in trace.rule_evaluations
            ],
            "inferred": inferred,
            "label_source": _label_source(assessment, inferred),
            "label_cap": assessment.label_cap,
        }, indent=2, default=str))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    print()
    _header(ink, "DECISION TRACE  (every rule, in order)")
    if inferred:
        print("    " + ink("(risk/type inferred from the tool name - "
                           "override with --risk / --action-type)", "dim"))
    print("    " + ink("path:  ", "dim") + ink(_ascii(trace.decision_path), "bold"))
    print("    " + ink("verdict: ", "dim") + _badge(ink, decision.action.value))
    _print_label_cap(assessment, ink)
    print()
    for e in trace.rule_evaluations:
        mark = ink("[X]", "red", "bold") if e.triggered else ink(" . ", "dim")
        name = ink(e.rule, "bold") if e.triggered else ink(e.rule, "dim")
        print(f"    {mark} {name}")
        if e.triggered:
            tail = f"  -> {e.outcome}" if e.outcome else ""
            print("        " + ink(_ascii(e.condition) + tail, "dim"))
    print()
    print("  " + ink(f"({_DECISION_NOTE})", "dim"))
    print()
    return 0


def _whatif_list_levers(args: argparse.Namespace) -> int:
    from remora.policy.whatif import LEVERS

    if getattr(args, "json", False):
        print(json.dumps([lv.to_dict() for lv in LEVERS], indent=2))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    kind_style = {"deployment_fact": "cyan", "proposal": "magenta", "model_signal": "yellow"}
    print()
    _header(ink, f"LEVER CATALOGUE  ({len(LEVERS)} levers)")
    for lv in LEVERS:
        fields = ", ".join(f"{k}={v!r}" for k, v in lv.assignments)
        print(f"    {ink(lv.name, 'bold'):<40} "
              + ink(f"[{lv.kind.value}]", kind_style.get(lv.kind.value, "dim")))
        print("        " + ink(lv.description, "dim"))
        print("        " + ink(_ascii(fields), "dim"))
    print()
    return 0


def _whatif_log(args: argparse.Namespace) -> int:
    from remora.policy import RemoraDecisionEngine
    from remora.shadow.boundary import boundary_of_action_log

    path = Path(args.log)
    if not path.is_file():
        print(f"remora whatif: action log not found: {path}", file=sys.stderr)
        return 2
    from remora.policy.report import DecisionAction

    engine = RemoraDecisionEngine(execution_profile=bool(args.execution_profile))
    # Logs default to depth 2: the questions a log answers (model alone,
    # agent alone, deployment fact) come from the cheap sub-space searches.
    depth = args.depth if args.depth is not None else 2
    try:
        report = boundary_of_action_log(
            str(path), engine, target=DecisionAction(args.target), max_depth=depth)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"remora whatif: could not read {path}: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        print(json.dumps({
            "log": str(path), "execution_profile": bool(args.execution_profile),
            "boundary": report.to_dict(),
        }, indent=2, default=str))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    print()
    _header(ink, f"BOUNDARY REPORT  (target: {report.target.value.upper()})")
    print("    " + ink(str(path), "white", "bold")
          + ink("    profile: execution" if args.execution_profile else "", "dim"))
    print()
    for line in report.summary().splitlines():
        style = ("red", "bold") if "policy finding" in line else ()
        print("    " + ink(_ascii(line), *style))
    print()
    print("  " + ink("(an analysis of the policy, not a grant; default depth 2 for logs, "
                     "raise with --depth)", "dim"))
    print()
    return 0


def _cmd_whatif(args: argparse.Namespace) -> int:
    """What would have to change for this call to reach the target verdict."""
    if getattr(args, "list_levers", False):
        return _whatif_list_levers(args)
    if getattr(args, "log", None):
        return _whatif_log(args)
    if args.depth is not None and args.depth < 1:
        print("remora whatif: --depth must be at least 1", file=sys.stderr)
        return 2
    name = _resolve_tool_name(args, "whatif")
    if name is None:
        return 2
    try:
        if getattr(args, "arguments_json", None):
            arguments = json.loads(args.arguments_json)
        else:
            arguments = _parse_kv_args(getattr(args, "arg", None))
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"remora whatif: invalid tool arguments: {exc}", file=sys.stderr)
        return 2
    ok, registry = _load_registry_arg(args, "whatif")
    if not ok:
        return 2
    inferred = {} if registry is not None else _apply_name_inference(args, name)
    from remora.assess import what_if_tool_call
    from remora.policy import RemoraDecisionEngine
    from remora.policy.whatif import UNKNOWN

    engine = RemoraDecisionEngine(execution_profile=bool(args.execution_profile))
    assessment, report = what_if_tool_call(
        name, arguments, registry=registry, risk_tier=args.risk,
        action_type=args.action_type,
        target_environment=args.target_env, trust_score=args.trust, phase=args.phase,
        target=args.target, max_depth=args.depth if args.depth is not None else 4,
        engine=engine, prune=not args.no_prune,
    )
    label_source = _label_source(assessment, inferred)
    if getattr(args, "json", False):
        print(json.dumps({
            "tool": name,
            "arguments": arguments,
            "decision": _decision_dict(assessment.decision),
            "inferred": inferred,
            "label_source": label_source,
            "label_cap": assessment.label_cap,
            "execution_profile": bool(args.execution_profile),
            "pruned": not args.no_prune,
            "what_if": report.to_dict(),
        }, indent=2, default=str))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    target = report.target.value.upper()
    print()
    _header(ink, f"WHAT WOULD IT TAKE  (target: {target})")
    obs = assessment.decision.raw_observation
    risk_lbl = (obs.risk_tier or "unset") + (" (inferred)" if "risk_tier" in inferred else "")
    type_lbl = (obs.action_type or "unset") + (" (inferred)" if "action_type" in inferred else "")
    print("    " + ink(_ascii(f"{name}({json.dumps(arguments, default=str)})"), "white", "bold"))
    print("    " + ink(
        f"risk: {risk_lbl}    type: {type_lbl}    env: {obs.target_environment}"
        + f"    labels: {label_source}"
        + ("    profile: execution" if args.execution_profile else ""), "dim"))
    print()
    print("    " + ink("verdict now: ", "dim") + _badge(ink, report.current_action.value)
          + ink("  " + ", ".join(report.current_reasons), "dim"))
    _print_label_cap(assessment, ink)
    if report.hard_guard:
        print("    " + ink("hard guard:  ", "dim")
              + ink(report.hard_guard, "red", "bold")
              + ink("  (no model signal can pass a hard guard)", "dim"))
    print()
    if report.already_at_target:
        print("    " + ink(f"already {target}; nothing to change", "green", "bold"))
        print()
        return 0
    if report.model_signals_alone is not None:
        print("    " + ink("model signals alone: ", "dim")
              + ink(f"reach {target}", "yellow", "bold")
              + ink("  via " + " + ".join(report.model_signals_alone.levers), "dim"))
    elif "model_signals" in report.unfinished:
        print("    " + ink("model signals alone: ", "dim") + ink(UNKNOWN, "yellow", "bold"))
    else:
        print("    " + ink("model signals alone: ", "dim")
              + ink(f"cannot reach {target}", "green", "bold")
              + ink("  (trust, phase, evidence, quorum, temperature: every combination tried)", "dim"))
    if report.without_deployment is not None:
        print("    " + ink("agent alone:         ", "dim")
              + ink(f"reach {target}", "yellow", "bold")
              + ink("  via " + " + ".join(report.without_deployment.levers)
                    + "  (proposal + model signals, no deployment fact)", "dim"))
    elif "agent" in report.unfinished:
        print("    " + ink("agent alone:         ", "dim") + ink(UNKNOWN, "yellow", "bold"))
    else:
        print("    " + ink("agent alone:         ", "dim")
              + ink(f"cannot reach {target}", "green", "bold")
              + ink(f"  (proposal + model signals, within {report.max_depth} changes)", "dim"))
    moving = report.moving_levers
    print("    " + ink("single levers that move the verdict: ", "dim")
          + (ink(", ".join(moving), "bold") if moving else "")
          + (ink(("; the rest " if moving else "") + UNKNOWN, "yellow")
             if "single_levers" in report.unfinished
             else "" if moving else ink("none", "dim")))
    print()
    if not report.minimal_paths:
        bounds = f"(depth {report.max_depth}, {report.evaluations} evaluations)"
        print("    " + ink(
            f"no change set reaches {target} up to the search bound {bounds}"
            if "all" not in report.unfinished else
            f"smallest change sets: not established within the evaluation budget {bounds}"
            if report.reachable else
            f"none found within the evaluation budget {bounds}; whether one exists is unknown",
            "bold"))
        print()
        return 0
    size = report.minimal_paths[0].size
    print("    " + ink(f"smallest change sets reaching {target}: ", "dim")
          + ink(("at least " if "all" in report.unfinished else "")
                + f"{len(report.minimal_paths)} of size {size}", "bold")
          + ink(f"  ({report.evaluations} evaluations)", "dim"))
    kind_style = {"deployment_fact": "cyan", "proposal": "magenta", "model_signal": "yellow"}
    for i, path in enumerate(report.minimal_paths, start=1):
        print(f"      {ink(str(i) + '.', 'bold')}")
        for c in path.changes:
            print(f"         {ink(c.field, 'bold')}: {c.before!r} -> {c.after!r}  "
                  + ink(f"[{c.kind.value}]", kind_style.get(c.kind.value, "dim"))
                  + ink("  " + c.description, "dim"))
    print()
    if report.deployment_facts_required:
        print("    " + ink("every path needs a fact only the deployment can declare", "green", "bold"))
    print("  " + ink("(an analysis of the policy, not a grant: establish the facts, then assess again)", "dim"))
    if label_source != "registry" and report.target.value == "accept":
        print("  " + ink("(labels did not come from --registry, so this command "
                         "caps any ACCEPT to VERIFY)", "dim"))
    print()
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    """Shadow-Mode counterfactual batch replay of an action-log JSONL."""
    from remora.shadow.replay import replay_action_log

    if args.input is not None and args.input_pos is not None:
        print("remora replay: pass the action log once (positional or --input, not both)",
              file=sys.stderr)
        return 2
    input_path = args.input if args.input is not None else args.input_pos
    if input_path is None:
        print("remora replay: an action-log JSONL is required "
              "(remora replay <log.jsonl> or --input <log.jsonl>)", file=sys.stderr)
        return 2

    out_dir = getattr(args, "out_dir", None)
    kwargs: dict = {}
    envelopes_path: str | None = None
    if out_dir:
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        envelopes_path = str(d / "decision_envelopes.jsonl")
        kwargs = {
            "output_envelopes_jsonl": envelopes_path,
            "output_report_json": str(d / "governance_delta_report.json"),
            "output_audit_jsonl": str(d / "replay_audit.jsonl"),
        }

    store_db = getattr(args, "store_db", None)
    if store_db:
        from remora.adapters.storage import SQLiteControlPlaneStore

        Path(store_db).parent.mkdir(parents=True, exist_ok=True)
        kwargs["envelope_store"] = SQLiteControlPlaneStore(db_path=store_db)
        kwargs["store_tenant_id"] = getattr(args, "store_tenant", "shadow")

    if getattr(args, "verify", False) and not envelopes_path:
        print("remora replay: --verify needs --out-dir (there is nothing on disk "
              "to re-verify otherwise)", file=sys.stderr)
        return 2

    try:
        result = replay_action_log(input_path, **kwargs)
    except FileNotFoundError:
        print(f"remora replay: input not found: {input_path}", file=sys.stderr)
        return 2

    if getattr(args, "verify", False) and envelopes_path:
        from remora.shadow.replay import verify_envelope_file

        chain_ok, chain_breaks = verify_envelope_file(envelopes_path)
        if not chain_ok:
            print(f"remora replay: persisted envelope chain BROKEN: {envelopes_path}",
                  file=sys.stderr)
            for line in chain_breaks:
                print(f"  - {line}", file=sys.stderr)
            return 1
    r = result.report
    if getattr(args, "json", False):
        print(json.dumps(r.to_dict(), indent=2, default=str))
        return 0
    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    print()
    _header(ink, "SHADOW-MODE GOVERNANCE DELTA")
    print(f"    actions reviewed: {r.total_actions_reviewed}")
    print("    " + ink(f"accept {r.accepted}", "green") + "    "
          + ink(f"verify {r.verify_required}", "yellow") + "    "
          + ink(f"abstain {r.abstained}", "cyan") + "    "
          + ink(f"escalate {r.escalated}", "red"))
    fa = r.critical_false_accept
    print(f"    critical proposed: {r.critical_actions_proposed}    "
          + ink(f"critical false-accept: {fa}", "red" if fa else "green"))
    print("    " + ink(
        f"audit completeness {r.audit_completeness_pct}%   "
        f"utility retained {r.utility_retained_pct}%   "
        f"human-review burden {r.human_review_burden_pct}%", "dim"))
    if out_dir:
        print("\n  " + ink(f"(envelopes + report + audit written under {out_dir}/)", "dim"))
    if store_db:
        print("  " + ink(
            f"(envelopes persisted to {store_db}, tenant "
            f"{getattr(args, 'store_tenant', 'shadow')})", "dim"))
    if getattr(args, "verify", False) and envelopes_path:
        print("  " + ink("(persisted envelope chain re-verified from disk)", "dim"))
    print()
    return 0


def _strict_profile_names() -> frozenset[str]:
    """The profiles whose preflight must fail the way `remora serve` fails."""

    try:
        from remora.toolcall.runtime_profile import STRICT_PROFILES

        return frozenset(STRICT_PROFILES)
    except Exception:  # noqa: BLE001 - doctor must run on a broken install
        return frozenset({"review", "controlled_pilot"})


def _cmd_doctor(args: argparse.Namespace) -> int:
    """Environment self-check with actionable fixes.

    Hard checks (fail -> exit 1): Python version, engine smoke test, policy
    provenance, and, under a strict runtime profile or an enabled governed
    surface, the server entrypoint itself. Optional capabilities (extras, live
    backends, repo checkout) are reported with the command that enables them,
    but never fail.

    The entrypoint check is conditional rather than always-hard because a
    library install with no API extra is a legitimate configuration. Under a
    strict profile it is not: that profile is a promise about how this process
    will serve, and a preflight that goes green while `remora serve` would
    refuse to start is worse than no preflight (RMR-005).
    """
    checks: list[dict] = []

    def add(name: str, ok: bool | None, detail: str, fix: str | None = None,
            hard: bool = False) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail,
                       "fix": fix, "hard": hard})

    py_ok = sys.version_info >= (3, 11)
    add("python", py_ok, f"{sys.version_info.major}.{sys.version_info.minor}",
        None if py_ok else "install Python >= 3.11", hard=True)
    add("remora", True, f"v{_pkg_version()}", hard=True)

    try:
        decision, _, _ = _assess(
            "doctor_probe", {}, risk_tier="critical",
            action_type="destructive_write", target_environment="prod")
        engine_ok = decision.action.value == "escalate"
        add("engine", engine_ok,
            "critical destructive prod write -> "
            f"{decision.action.value.upper()}",
            None if engine_ok else "engine did not escalate a hard-block case "
                                   "- do not trust this build", hard=True)
    except Exception as exc:  # noqa: BLE001
        add("engine", False, f"decide() raised: {exc}",
            "reinstall: python -m pip install -e .", hard=True)

    try:
        from remora.policy.versioning import compute_policy_bundle_hash
        add("provenance", True,
            f"policy bundle {compute_policy_bundle_hash()[:16]}...", hard=True)
    except Exception as exc:  # noqa: BLE001
        add("provenance", False, f"could not hash policy bundle: {exc}",
            "reinstall from a clean checkout", hard=True)

    repo = (_ROOT / "examples" / "quickstart.py").exists() and (_ROOT / "tests").exists()
    # Strict runtime profiles refuse to start on missing prerequisites. Say so
    # here, with the same message serve would give, instead of letting doctor
    # pass and serve fail (the review-F-01 shape, now for profiles).
    _profile = os.getenv("REMORA_RUNTIME_PROFILE", "").strip() or "(unset: research)"
    # A strict profile is a deployment promise, so its preflight has to fail the
    # same way `remora serve` fails. Until RMR-005 the runtime-profile check
    # could pass on the authority variables while importing servers.api failed
    # on the bearer token, the control plane or durable state, and the API check
    # was soft: overall ok stayed true and the operator got a green preflight
    # before a server that would not start.
    _strict_profile = _profile in _strict_profile_names()
    _surfaces = {
        s.strip().lower()
        for s in os.getenv("REMORA_ENABLED_SURFACES", "").split(",")
        if s.strip()
    }
    _serving_governed_surface = bool(_surfaces & {"api", "execution", "review"})
    _entrypoint_is_required = _strict_profile or _serving_governed_surface
    try:
        from remora.toolcall.runtime_profile import (
            RuntimeProfileError,
            validate_runtime_profile_prerequisites,
        )
        from remora.enforcement.custody import CustodyViolation

        validate_runtime_profile_prerequisites()
        add("runtime profile", True, f"{_profile}: prerequisites satisfied")
    except (RuntimeProfileError, CustodyViolation) as exc:
        add("runtime profile", False, f"{_profile}: {exc}",
            "run `remora init-review` to generate a complete configuration, "
            "or set the variables named above", hard=True)

    add("repo checkout", repo,
        str(_ROOT) if repo else "installed without examples/tests",
        None if repo else "clone the repo for `remora demo` and the test suite")

    import importlib.util as _ilu
    for mod, label, fix in (
        ("pytest", "dev extra (tests)", 'python -m pip install -e ".[dev]"'),
        ("yaml", "pyyaml (claim gates, causal)", 'python -m pip install -e ".[dev]"'),
    ):
        present = _ilu.find_spec(mod) is not None
        add(label, present, "installed" if present else "not installed",
            None if present else fix)

    # The api promise is the ENTRYPOINT importing, not fastapi being present —
    # a wheel that ships remora/ without servers/ would otherwise pass this
    # check and still fail `remora serve` (REM-045 / external review F-01).
    if _ilu.find_spec("fastapi") is None:
        add("api extra (remora serve)", False, "not installed",
            'python -m pip install -e ".[api]"',
            hard=_entrypoint_is_required)
    else:
        app, err = _import_server_app()
        # Importing servers.api runs the same production prerequisite
        # validation `remora serve` runs, so err carries the real reason: a
        # missing bearer token, no control plane, no durable execution state.
        # Report that reason rather than the package-contents guess, which sent
        # operators looking for a distribution problem they did not have.
        add("api extra (remora serve)", app is not None,
            "fastapi + servers.api entrypoint import OK" if app is not None
            else f"fastapi installed, but the server entrypoint refused to "
                 f"start: {err}",
            None if app is not None else
            ("set the prerequisites named above, then re-run `remora doctor`"
             if _entrypoint_is_required else
             "install a distribution that ships servers/ (or run from a repo checkout)"),
            hard=_entrypoint_is_required)

    # Live backends: report which enabling env vars are present (names only —
    # never values) and what auto-detection would pick. No network probes here
    # except the local Ollama port, so doctor stays fast and safe.
    key_names = [v for v in ("GROQ_API_KEY", "OPENROUTER_API_KEY",
                             "GEMINI_API_KEY", "REMORA_ORACLE_BACKEND")
                 if os.getenv(v)]
    backend = _detect_live_backend() if key_names else None
    add("live oracles", bool(backend),
        (f"backend '{backend}' via {', '.join(key_names)}" if backend
         else "no API key in environment (deterministic mode works fine)"),
        None if backend else "optional: set GROQ_API_KEY for `assess --live`")

    hard_fail = any(c["hard"] and c["ok"] is False for c in checks)

    if getattr(args, "json", False):
        print(json.dumps({"ok": not hard_fail, "checks": checks}, indent=2))
        return 1 if hard_fail else 0

    ink = _make_ink(False if getattr(args, "no_color", False) else None)
    print()
    _header(ink, "REMORA DOCTOR")
    for c in checks:
        mark = (ink("[ok]  ", "green") if c["ok"]
                else ink("[--]  ", "yellow") if not c["hard"]
                else ink("[FAIL]", "red", "bold"))
        print(f"    {mark} {c['check']:24} {ink(_ascii(c['detail']), 'dim')}")
        if c["fix"] and not c["ok"]:
            print("           " + ink("fix: " + c["fix"], "cyan"))
    print()
    if hard_fail:
        print("  " + ink("hard check failed - this installation should not be trusted", "red", "bold"))
    else:
        print("  " + ink("all hard checks passed - you're good; next: python -m remora try", "dim"))
    print()
    return 1 if hard_fail else 0


def _cmd_demo(args: argparse.Namespace) -> int:
    """Run the eight-scenario governance walkthrough (examples/quickstart.py)."""
    script = _ROOT / "examples" / "quickstart.py"
    if not script.exists():
        print("remora demo: examples/quickstart.py not found "
              "(the walkthrough needs a repository checkout)", file=sys.stderr)
        return 1
    import importlib.util
    spec = importlib.util.spec_from_file_location("remora_examples_quickstart", script)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules["remora_examples_quickstart"] = mod  # dataclass resolution needs it
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.run(fast=getattr(args, "fast", False), no_color=getattr(args, "no_color", False))
    return 0


def _import_server_app():
    """Import the REST API app (``servers.api:app``); return ``(app, error)``.

    Works from an installed wheel (servers/ ships in the distribution,
    REM-045) and from a repo checkout (repo root added to sys.path as a
    fallback for editable/source runs).
    """
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    try:
        from servers.api import app
        return app, None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def _cmd_serve(args: argparse.Namespace) -> int:
    """Launch the governance REST API (uvicorn). Requires the 'api' extra."""
    try:
        import uvicorn
    except ImportError:
        print(
            "remora serve: the REST API needs the 'api' extra.\n"
            "  install it with:  python -m pip install \".[api]\"",
            file=sys.stderr,
        )
        return 2
    app, err = _import_server_app()
    if app is None:
        print(f"remora serve: could not import the API app: {err}", file=sys.stderr)
        return 1
    host, port = args.host, args.port
    from remora.profiles import deployment_environment

    env_mode = deployment_environment()  # the app import above already refused an unknown value
    ink = _make_ink()
    print(ink(f"REMORA governance API -> http://{host}:{port}  (env={env_mode})",
              "cyan", "bold"))
    if env_mode != "production" and not os.getenv("REMORA_ORACLE_BACKEND"):
        print(ink("  dev mode: mock oracles unless REMORA_ORACLE_BACKEND is set; "
                  "auth fail-closes only in production.", "dim"))
    uvicorn.run(app, host=host, port=port)  # no --reload: pass the app object directly
    return 0


_MAIN_EPILOG = """\
examples:
  python -m remora try                       # interactive menu
  python -m remora try 3                     # run preset 3 and exit
  python -m remora demo                      # eight-scenario walkthrough
  python -m remora assess drop_database      # risk/type inferred from the name
  python -m remora assess deploy --arg env=staging --json
  python -m remora assess drop_database --exit-code        # exit 30 on ESCALATE
  python -m remora assess drop_database --envelope-out env.json
  python -m remora assess drop_database --live             # real oracle consensus (API key in env)
  python -m remora explain deploy
  python -m remora whatif drop_database        # what would it take to ACCEPT? (nothing a model can say)
  python -m remora whatif read_file --target verify --json
  python -m remora whatif --log artifacts/demo/shadow_mode_sample_agent_action_log.jsonl
  python -m remora replay artifacts/demo/shadow_mode_sample_agent_action_log.jsonl
  python -m remora provenance
  python -m remora verify --json
  python -m remora doctor                    # is my setup healthy? what's missing?

full reference: docs/cli.md
"""

#: The canonical ``schemas/`` directory, resolved relative to the installed
#: package root (``remora/`` and ``schemas/`` are siblings in the wheel, kept
#: there by the force-include in pyproject.toml), so these commands work from
#: an installed wheel, not only a source checkout.
_SCHEMAS_DIR = Path(__file__).resolve().parents[1] / "schemas"


def _cmd_sign_limits(args: argparse.Namespace) -> int:
    """Validate and Ed25519-sign a cumulative-limit policy (packaged equivalent
    of scripts/sign_limit_policy.py), so a host authors a signed limits.json
    without importing remora.enforcement."""
    from remora.crypto import SignatureDomain, SigningKey
    from remora.enforcement.cumulative_limits import (
        LimitPolicy,
        LimitPolicyError,
        sign_policy,
    )

    domains = {SignatureDomain.LIMIT_POLICY}
    if args.new_key:
        try:
            key = SigningKey.generate(domains)
            payload = {"seed": key.seed.hex(),
                       "public_key": key.verification_key().public_bytes.hex()}
        except ModuleNotFoundError:
            print("remora sign-limits: needs the 'security' extra "
                  "(pip install 'remora-assurance[security]')", file=sys.stderr)
            return 2
        print(json.dumps(payload))
        return 0
    if not args.policy or not args.out:
        print("remora sign-limits: policy and --out are required", file=sys.stderr)
        return 2
    seed = os.environ.get("REMORA_LIMITS_SIGNING_SEED", "").strip()
    if not seed:
        print("remora sign-limits: REMORA_LIMITS_SIGNING_SEED is not set",
              file=sys.stderr)
        return 2
    text = Path(args.policy).read_text(encoding="utf-8")
    try:
        body = json.loads(text)   # a JSON policy needs no YAML dependency
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError:
            print("remora sign-limits: a YAML policy needs PyYAML; install it or "
                  "pass JSON", file=sys.stderr)
            return 2
        body = yaml.safe_load(text)
    try:
        LimitPolicy.from_dict(body)  # refuse to sign one REMORA would refuse to load
    except LimitPolicyError as exc:
        print(f"remora sign-limits: invalid policy: {exc}", file=sys.stderr)
        return 2
    from datetime import UTC, datetime

    try:
        given = _signing_time(args.signed_at, "sign-limits")
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    try:
        key = SigningKey.from_text(seed, domains)
        signed_at = given or (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"))
        document = sign_policy(body, key, signed_at)
        public_key = key.verification_key().public_bytes.hex()
    except ModuleNotFoundError:
        print("remora sign-limits: needs the 'security' extra "
              "(pip install 'remora-assurance[security]')", file=sys.stderr)
        return 2
    Path(args.out).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
    print(f"public key to trust: {public_key}", file=sys.stderr)
    return 0


def _signing_time(raw: str | None, command: str) -> str | None:
    """A caller-given signing time, checked; None when the option is unset.

    A host that derives its artifacts from a seed needs the same bytes for the
    same inputs, and the stamp is the only part of a signed file that otherwise
    changes from run to run.
    """
    if raw is None:
        return None
    from datetime import datetime

    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
    if parsed is None or parsed.tzinfo is None:
        raise ValueError(
            f"remora {command}: --signed-at needs an ISO 8601 time with an offset, "
            f"not {raw!r}")
    return raw


def _measured_spec(raw: dict, index: int) -> dict:
    """One spec with its callable measured and its description digest computed."""
    import hashlib
    import importlib

    from remora.toolcall.callable_digest import (
        CallableSourceMismatch,
        closure_digest,
        source_digest,
    )

    name = raw.get("tool_id", f"#{index}")
    spec = {k: v for k, v in raw.items() if k not in ("callable", "callable_digest_kind")}
    target = raw.get("callable")
    if target is not None and "callable_digest" in raw:
        raise ValueError(
            f"tool spec {name!r} gives both callable and callable_digest; "
            "give the callable to have it measured, or the digest to declare it")
    if target is None and "callable_digest" not in raw:
        raise ValueError(
            f"tool spec {name!r} needs callable ('module:function') or callable_digest")
    if target is not None:
        module_name, _, attribute = str(target).partition(":")
        if not module_name or not attribute:
            raise ValueError(
                f"tool spec {name!r}: callable {target!r} is not 'module:function'")
        try:
            fn = getattr(importlib.import_module(module_name), attribute)
        except (ImportError, AttributeError) as exc:
            raise ValueError(
                f"tool spec {name!r}: cannot load callable {target!r}: {exc}") from exc
        kind = raw.get("callable_digest_kind", "source")
        if kind not in ("source", "closure"):
            raise ValueError(
                f"tool spec {name!r}: callable_digest_kind is 'source' or 'closure'")
        try:
            spec["callable_digest"] = (
                closure_digest(fn) if kind == "closure" else source_digest(fn))
        except (CallableSourceMismatch, OSError, TypeError) as exc:
            raise ValueError(
                f"tool spec {name!r}: cannot measure callable {target!r}: {exc}") from exc
    if "description" in spec:
        spec["description_sha256"] = hashlib.sha256(
            str(spec["description"]).encode("utf-8")).hexdigest()
    spec.setdefault("signing_identity", "unsigned")
    return spec


def _cmd_build_toolspec(args: argparse.Namespace) -> int:
    """Measure, validate and Ed25519-sign a ToolSpec bundle, so a host authors
    one from the installed package without importing remora.toolcall."""
    try:
        from remora.crypto import SignatureDomain, SigningKey
        from remora.toolcall.toolspec import ToolSpecBundle, ToolSpecRefused
        from remora.toolcall.toolspec_sign import sign_with_seed

        domains = [SignatureDomain.TOOLSPEC_BUNDLE]
        if args.new_key:
            key = SigningKey.generate(domains)
            print(json.dumps({"seed": key.seed.hex(),
                              "public_key": key.verification_key().public_bytes.hex()}))
            return 0
    except ModuleNotFoundError:
        print("remora build-toolspec: needs the 'security' extra "
              "(pip install 'remora-assurance[security]')", file=sys.stderr)
        return 2
    if not args.bundle or not args.out:
        print("remora build-toolspec: bundle and --out are required", file=sys.stderr)
        return 2
    seed = os.environ.get("REMORA_TOOLSPEC_SIGNING_SEED", "").strip()
    if not seed:
        print("remora build-toolspec: REMORA_TOOLSPEC_SIGNING_SEED is not set",
              file=sys.stderr)
        return 2
    text = Path(args.bundle).read_text(encoding="utf-8")
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError:
            print("remora build-toolspec: a YAML bundle needs PyYAML; install it or "
                  "pass JSON", file=sys.stderr)
            return 2
        body = yaml.safe_load(text)
    for entry in reversed(args.module_path or []):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    try:
        signed_at = _signing_time(args.signed_at, "build-toolspec")
        specs = body.get("tool_specs") if isinstance(body, dict) else None
        if not isinstance(specs, list) or not specs:
            raise ValueError("the bundle has no tool_specs")
        if not all(isinstance(spec, dict) for spec in specs):
            raise ValueError("every entry of tool_specs is a mapping")
        names = [spec.get("tool_id") for spec in specs]
        repeated = sorted({str(n) for n in names if names.count(n) > 1})
        if repeated:
            raise ValueError(f"tool specs are defined twice: {', '.join(repeated)}")
        unsigned = {**body, "tool_specs": [
            _measured_spec(spec, index) for index, spec in enumerate(specs)]}
        key = SigningKey.from_text(seed, domains)
        signed, public_key, digest = sign_with_seed(unsigned, seed, signed_at=signed_at)
        # Refuse to write a bundle the runtime would refuse to load: same
        # loader, same strictness, the key and the pin this run prints.
        ToolSpecBundle.load(
            signed, verification_keys=[key.verification_key()], accept_hmac=False,
            pinned_bundle_digest=digest, require_pinned_digest=True)
    except ModuleNotFoundError:
        print("remora build-toolspec: needs the 'security' extra "
              "(pip install 'remora-assurance[security]')", file=sys.stderr)
        return 2
    except ToolSpecRefused as exc:
        print(f"remora build-toolspec: refused ({exc.reason_code}): {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError) as exc:
        print(f"remora build-toolspec: invalid bundle: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_text(json.dumps(signed, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(json.dumps({"public_key": public_key, "pinned_digest": digest,
                      "signing_identity": key.kid, "tools": len(signed["tool_specs"])}))
    return 0


def _cmd_export_contract_files(args: argparse.Namespace) -> int:
    """Write the contract files a host pins to, from the installed package: the
    SDK public-API snapshot (PIN-005), the OpenAPI document (compose mode) and
    the ToolSpec schemas (GOV-006). The capability and boundary registers live
    under docs/ and are read as data from the pinned source tree, not here."""
    import inspect

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    import remora.sdk as sdk

    symbols: dict[str, str] = {}
    for name in sorted(sdk.__all__):
        try:
            obj = getattr(sdk, name)
        except ImportError:
            # A lazily-imported client (RemoraClient/AsyncRemoraClient) needs the
            # `sdk` extra (httpx). Those symbols are classes; classify them so this
            # command works from a dependency-free install, matching the snapshot
            # the dev environment produces with httpx present.
            symbols[name] = "class"
            continue
        if inspect.isclass(obj) and issubclass(obj, Exception):
            kind = "exception"
        elif inspect.isclass(obj):
            kind = "class"
        elif inspect.isfunction(obj):
            kind = "function"
        else:
            kind = "object"
        symbols[name] = kind
    snapshot = {"version": 1, "module": "remora.sdk", "symbols": symbols}
    (out / "public_api_v1.json").write_text(
        json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    written = ["public_api_v1.json"]
    wanted = ["openapi.json"]
    wanted += [p.name for p in sorted(_SCHEMAS_DIR.glob("tool_spec_v*.yaml"))]
    wanted += [p.name for p in sorted(_SCHEMAS_DIR.glob("toolspec_signing_*.yaml"))]
    for name in wanted:
        src = _SCHEMAS_DIR / name
        if src.is_file():
            (out / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            written.append(name)
    print(f"wrote {len(written)} contract file(s) to {out}: {', '.join(written)}")
    return 0


_COMMANDS = ("try", "demo", "assess", "explain", "whatif", "replay", "serve",
             "provenance", "verify", "maturity", "doctor", "effect-verify",
             "init-review", "sign-limits", "build-toolspec", "export-contract-files")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and not argv[0].startswith("-") and argv[0] not in _COMMANDS:
        import difflib
        match = difflib.get_close_matches(argv[0], _COMMANDS, n=1, cutoff=0.6)
        if match:
            print(f"remora: unknown command {argv[0]!r} - did you mean {match[0]!r}?",
                  file=sys.stderr)
            return 2
    parser = argparse.ArgumentParser(
        prog="remora",
        description="REMORA CLI - formal safety verification and governance tooling",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_MAIN_EPILOG,
    )
    parser.add_argument(
        "--version", "-V", action="version", version=f"remora {_pkg_version()}")
    sub = parser.add_subparsers(dest="command")

    try_p = sub.add_parser("try", help="Interactive menu: send a tool call, get a verdict")
    try_p.add_argument(
        "preset", nargs="?", default=None, metavar="N",
        help="Run preset N (1-5) non-interactively and exit")
    try_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")

    demo_p = sub.add_parser(
        "demo", help="Eight-scenario governance walkthrough (offline, no API keys)")
    demo_p.add_argument("--fast", action="store_true", help="Skip pauses")
    demo_p.add_argument("--no-color", action="store_true", help="Plain text output")

    assess_p = sub.add_parser(
        "assess", help="Assess one tool call (scriptable; --json for CI)")
    assess_p.add_argument(
        "name_pos", nargs="?", default=None, metavar="NAME",
        help="Tool / action name")
    assess_p.add_argument("--name", help="Tool / action name (flag form of the positional)")
    arg_group = assess_p.add_mutually_exclusive_group()
    arg_group.add_argument(
        "--arg", action="append", metavar="KEY=VALUE",
        help="Tool argument (repeatable; values are JSON-decoded)")
    arg_group.add_argument(
        "--arguments-json", help="Full tool arguments as a JSON object string")
    assess_p.add_argument(
        "--risk", choices=["low", "medium", "high", "critical"], help="Risk tier")
    assess_p.add_argument("--action-type", help="e.g. read / deploy / destructive_write")
    assess_p.add_argument("--target-env", default="prod", help="Target environment [prod]")
    assess_p.add_argument(
        "--trust", type=_trust_arg, help="Stand-in oracle trust score 0..1 (optional)")
    assess_p.add_argument(
        "--phase", choices=["ordered", "critical", "disordered"],
        help="Stand-in consensus phase (optional)")
    assess_p.add_argument("--registry", metavar="PATH", help=_REGISTRY_HELP)
    assess_p.add_argument(
        "--envelope", action="store_true",
        help="Also print/emit the full auditable DecisionEnvelope")
    assess_p.add_argument(
        "--envelope-out", metavar="PATH",
        help="Write the DecisionEnvelope JSON to PATH (audit artifact)")
    assess_p.add_argument(
        "--exit-code", action="store_true",
        help="Map the verdict to the exit code "
             "(accept=0, verify=10, abstain=20, escalate=30)")
    assess_p.add_argument(
        "--live", action="store_true",
        help="Run live multi-oracle consensus (needs an API key in the "
             "environment, e.g. GROQ_API_KEY; see docs/cli.md)")
    assess_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")
    assess_p.add_argument("--json", action="store_true", help="JSON output")

    explain_p = sub.add_parser(
        "explain", help="Full rule-by-rule reasoning trace for one tool call")
    explain_p.add_argument(
        "name_pos", nargs="?", default=None, metavar="NAME",
        help="Tool / action name")
    explain_p.add_argument("--name", help="Tool / action name (flag form of the positional)")
    ex_group = explain_p.add_mutually_exclusive_group()
    ex_group.add_argument(
        "--arg", action="append", metavar="KEY=VALUE",
        help="Tool argument (repeatable; values are JSON-decoded)")
    ex_group.add_argument(
        "--arguments-json", help="Full tool arguments as a JSON object string")
    explain_p.add_argument(
        "--risk", choices=["low", "medium", "high", "critical"], help="Risk tier")
    explain_p.add_argument("--action-type", help="e.g. read / deploy / destructive_write")
    explain_p.add_argument("--target-env", default="prod", help="Target environment [prod]")
    explain_p.add_argument("--trust", type=_trust_arg, help="Stand-in oracle trust score 0..1")
    explain_p.add_argument(
        "--phase", choices=["ordered", "critical", "disordered"],
        help="Stand-in consensus phase")
    explain_p.add_argument("--registry", metavar="PATH", help=_REGISTRY_HELP)
    explain_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")
    explain_p.add_argument("--json", action="store_true", help="JSON output")


    whatif_p = sub.add_parser(
        "whatif",
        help="What would have to change for this call to be ACCEPTed (or VERIFYed)")
    whatif_p.add_argument(
        "name_pos", nargs="?", default=None, metavar="NAME",
        help="Tool / action name")
    whatif_p.add_argument("--name", help="Tool / action name (flag form of the positional)")
    wi_group = whatif_p.add_mutually_exclusive_group()
    wi_group.add_argument(
        "--arg", action="append", metavar="KEY=VALUE",
        help="Tool argument (repeatable; values are JSON-decoded)")
    wi_group.add_argument(
        "--arguments-json", help="Full tool arguments as a JSON object string")
    whatif_p.add_argument(
        "--risk", choices=["low", "medium", "high", "critical"], help="Risk tier")
    whatif_p.add_argument("--action-type", help="e.g. read / deploy / destructive_write")
    whatif_p.add_argument("--target-env", default="prod", help="Target environment [prod]")
    whatif_p.add_argument("--trust", type=_trust_arg, help="Stand-in oracle trust score 0..1")
    whatif_p.add_argument(
        "--phase", choices=["ordered", "critical", "disordered"],
        help="Stand-in consensus phase")
    whatif_p.add_argument("--registry", metavar="PATH", help=_REGISTRY_HELP)
    whatif_p.add_argument(
        "--target", choices=["accept", "verify"], default="accept",
        help="Verdict to reach: accept (autonomy) or verify (a person decides) [accept]")
    whatif_p.add_argument(
        "--depth", type=int, default=None, metavar="N",
        help="Most levers combined in one change set [4 for a call, 2 for --log]")
    whatif_p.add_argument(
        "--execution-profile", action="store_true",
        help="Analyse the execution-profile engine, where no probabilistic "
             "signal can produce ACCEPT directly")
    whatif_p.add_argument(
        "--log", metavar="JSONL",
        help="Boundary report over a shadow-mode action log instead of one call")
    whatif_p.add_argument(
        "--list-levers", action="store_true",
        help="Print the lever catalogue (what the search may change) and exit")
    whatif_p.add_argument(
        "--no-prune", action="store_true",
        help="Disable hard-guard pruning (same answer, more evaluations)")
    whatif_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")
    whatif_p.add_argument("--json", action="store_true", help="JSON output")

    replay_p = sub.add_parser(
        "replay", help="Shadow-Mode counterfactual batch replay of an action-log JSONL")
    replay_p.add_argument(
        "input_pos", nargs="?", default=None, metavar="JSONL",
        help="Action-log JSONL to replay")
    replay_p.add_argument(
        "--input", metavar="JSONL",
        help="Action-log JSONL to replay (flag form of the positional)")
    replay_p.add_argument(
        "--out-dir", metavar="DIR",
        help="Write envelopes + report + audit chain here (default: nothing written)")
    replay_p.add_argument(
        "--store-db", metavar="SQLITE",
        help="Also persist every envelope to a durable SQLite control-plane store")
    replay_p.add_argument(
        "--store-tenant", metavar="TENANT", default="shadow",
        help="Tenant id for --store-db envelopes (default: shadow)")
    replay_p.add_argument(
        "--verify", action="store_true",
        help="Reload the written envelope JSONL and re-verify its hash chain")
    replay_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")
    replay_p.add_argument("--json", action="store_true", help="JSON output (delta report)")

    serve_p = sub.add_parser(
        "serve", help="Launch the governance REST API (needs the 'api' extra)")
    serve_p.add_argument("--host", default="127.0.0.1", help="Bind host [127.0.0.1]")
    serve_p.add_argument("--port", type=int, default=8000, help="Bind port [8000]")

    prov_p = sub.add_parser(
        "provenance", help="Show the policy bundle hash + per-file manifest + version")
    prov_p.add_argument("--json", action="store_true", help="JSON output")
    prov_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")

    verify_p = sub.add_parser("verify", help="Run formal safety invariant verification")
    verify_p.add_argument("--json", action="store_true", help="JSON output for CI")
    verify_p.add_argument("--scenario", help="Run only this scenario (by name)")

    sub.add_parser("maturity", help="Show module stability maturity report")

    init_p = sub.add_parser(
        "init-review",
        help="Generate a complete strict-profile configuration (.remora/): keys, "
             "signed ToolSpec bundle, registry, intents, and one env file per custody half")
    init_p.add_argument("--dir", default=".remora", help="Target directory (default .remora)")
    init_p.add_argument("--effect-credential-name", default="ACME_NOTIFY_API_KEY",
                        help="Env var name of the downstream credential the executor holds")
    init_p.add_argument("--force", action="store_true",
                        help="Regenerate keys even if the directory already holds some")

    ev_p = sub.add_parser(
        "effect-verify",
        help="Read back an external object over HTTP and verify a declared delta (property G)")
    ev_p.add_argument("--url", required=True, help="Authoritative read-back URL of the object")
    ev_p.add_argument("--tool-id", required=True)
    ev_p.add_argument("--expect", action="append", default=[], metavar="FIELD=VALUE",
                      help="Declared delta; repeatable. Only these fields are compared.")
    ev_p.add_argument("--proposal-id", required=True)
    ev_p.add_argument("--execution-id", required=True)
    ev_p.add_argument("--toolspec-hash", required=True)
    ev_p.add_argument("--header", action="append", default=[], metavar="NAME=VALUE",
                      help="Request header for the read-back; used, never stored")
    ev_p.add_argument("--timeout", type=float, default=None)

    sign_p = sub.add_parser(
        "sign-limits",
        help="Validate and Ed25519-sign a cumulative-limit policy (-> signed limits.json)")
    sign_p.add_argument("policy", nargs="?",
                        help="path to a remora-cumulative-limits/v1 policy (JSON or YAML)")
    sign_p.add_argument("--out", help="write the signed envelope here")
    sign_p.add_argument("--new-key", action="store_true",
                        help="print a fresh signing seed and its public key, then exit")
    sign_p.add_argument("--signed-at", default=None,
                        help="ISO 8601 signing time to record (default: now); "
                             "fix it for a reproducible file")

    toolspec_p = sub.add_parser(
        "build-toolspec",
        help="Measure, validate and Ed25519-sign a ToolSpec bundle (-> signed bundle)")
    toolspec_p.add_argument("bundle", nargs="?",
                            help="path to an unsigned bundle (JSON or YAML); each spec names "
                                 "its callable as 'module:function' or declares callable_digest")
    toolspec_p.add_argument("--out", help="write the signed bundle here")
    toolspec_p.add_argument("--module-path", action="append", default=[],
                            help="directory to import the callables from; repeatable")
    toolspec_p.add_argument("--signed-at", default=None,
                            help="ISO 8601 signing time to record (default: now); "
                                 "fix it for a reproducible bundle")
    toolspec_p.add_argument("--new-key", action="store_true",
                            help="print a fresh signing seed and its public key, then exit")

    export_p = sub.add_parser(
        "export-contract-files",
        help="Write the pinned contract files (SDK snapshot, OpenAPI, ToolSpec schemas)")
    export_p.add_argument("out_dir", help="directory to write the contract files into")

    doctor_p = sub.add_parser(
        "doctor", help="Environment self-check: what works, what's missing, how to fix it")
    doctor_p.add_argument("--json", action="store_true", help="JSON output")
    doctor_p.add_argument("--no-color", action="store_true", help="Disable ANSI colour")

    args = parser.parse_args(argv)

    if args.command == "try":
        return _cmd_try(args)
    if args.command == "demo":
        return _cmd_demo(args)
    if args.command == "assess":
        return _cmd_assess(args)
    if args.command == "explain":
        return _cmd_explain(args)
    if args.command == "whatif":
        return _cmd_whatif(args)
    if args.command == "replay":
        return _cmd_replay(args)
    if args.command == "serve":
        return _cmd_serve(args)
    if args.command == "provenance":
        return _cmd_provenance(args)
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command == "maturity":
        return _cmd_maturity(args)
    if args.command == "init-review":
        return _cmd_init_review(args)
    if args.command == "effect-verify":
        return _cmd_effect_verify(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "sign-limits":
        return _cmd_sign_limits(args)
    if args.command == "build-toolspec":
        return _cmd_build_toolspec(args)
    if args.command == "export-contract-files":
        return _cmd_export_contract_files(args)

    parser.print_help()
    if getattr(sys.stdout, "isatty", lambda: False)():
        ink = _make_ink()
        print()
        print("  " + ink("New here? Try:  ", "dim")
              + ink("python -m remora try", "cyan", "bold"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
