# 13 — Research Frontier Roadmap (2026-07)

**Status: research roadmap with dated implementation slices.** Individual
resolution notes and the capability register determine what has shipped;
proposal text is not a capability claim. RF-13 records the local runtime
implementation added on 2026-09-27. A claim may only enter `README.md` or
`docs/EVIDENCE_OF_CAPABILITY.md` after its artifact exists, its tests pass and
`make audit` verifies claim-to-artifact consistency. Caveats travel with results.

**Method.** Gap analysis of the five load-bearing pillars (evidence, RAG,
tool-call gating, uncertainty routing, audit) against published work through
mid-2026, plus REMORA's own open findings (`NEGATIVE_RESULTS.md` §3
entropy-backend mismatch; the AgentHarm FBR=100% corner; the tamper-evident
limitation (ARCHITECTURE.md §4 and §10), registered as REM-025; the
REM-020/REM-021 deployment gates; the SAP v3 CWV result, validated but not
wired). RF-01…RF-09 were grounded against the working tree on 2026-07-30
(master @ `0646a87`); RF-10 was added on 2026-08-03 (master @ `f510cde`);
RF-11 was added on 2026-08-10 (master, SHELF-024 VERIFIED_RETRIEVED). The
"Already in the repo" subsections record what the draft's gap statements had to
be corrected against.

**Namespace note.** WP identifiers are RF-01…RF-18 (research frontier); RF-15 is left unassigned, because the frontier-scan brief used that label for its own list. The
`REM-` prefix is deliberately not used: it is the namespace of
`docs/assurance/remediation_register.yaml` (REM-001…REM-047, machine-consumed
by release-profile gating), and roadmap WPs are not remediation items. Where a
WP would close a registered remediation item (RF-08 ↔ REM-025), the WP says so
explicitly.

**Pick-list.** `docs/research/research_shelf_v1.yaml` is the machine-readable
companion to this document: one entry per candidate external component, each
carrying its source, whether that source was actually retrieved and when, what
REMORA already has, and the adoption decision. `scripts/check_research_shelf.py`
(run by `make audit`) refuses a shelf where an unretrieved source has been
adopted, where an ADOPTED entry names code or tests that do not exist on disk,
or where an author's reported numbers have been recorded in a way that could
read as REMORA's. Entries cross-reference work packages here by `roadmap_ref`,
and a test fails if that reference names no WP in this file. This document
holds the argument; the shelf holds the evidence that a pick is safe to make.

**Related documents.** `paper/future_state.md` (long-horizon research
directions; interface stubs only), `docs/11-benchmark-validation-plan.md`
(external-validation protocol this roadmap's benchmark WPs extend),
`docs/methods/theoretical_foundations_proposals_v1.md` (registered proposals
that RF-05 partially restates; cross-referenced there).
`docs/14-remora-prime-architecture.md` argues that several work packages here
share one root cause. It sketches an architecture that would subsume them. It
is registered as a proposal, and nothing in it is implemented.

## 0. Coverage assessment

| Pillar | REMORA today | Frontier state (mid-2026) | Gap |
|--------|--------------|---------------------------|-----|
| Tool-call gating | Static hard-block invariants (Stage 1) drive the v2 safety floor; tainted-argument floor since engine v4 (2026-07-30): tainted+critical → ESCALATE, otherwise VERIFY floor, with OPA/Rego parity; session-level cumulative-risk guards | Declarative policy DSLs with formal semantics (AgentSpec, ICSE'26); context-derived least-privilege (Progent 2025); capability/IFC provenance on arguments (CaMeL 2025); tool-registry integrity vs. poisoning (MCPTox 2025; OWASP Agentic Top 10 2026 ASI04) | **High** — taint is one caller-asserted bit (no per-value labels, no propagation, no flow policy); tool metadata is never ingested or verified |
| Uncertainty routing | Split-conformal calibration (`remora/selective/conformal.py`, exchangeability assumption); weighted empirical selective router (`crc.py`, distribution-free bound explicitly disclaimed post-R3-01); anytime-valid FAR confidence sequence shipped for REM-020; TokenFingerprint entropy (NLI backend unused); SAP v3 CWV validated but not wired | Drift-aware/online conformal (ACI, conformal PID, PromptShift-CRC 2026); selective CRC; conformal decision/action risk control for agents (CORA 2026); anytime-valid e-process monitoring; multi-signal selective prediction ("entropy alone is insufficient", 2026) | **High** — but see RF-05: the selector the draft wanted to drift-harden was falsified by SAP v3; recalibration needs a validated signal first |
| Evidence / RAG | Evidence-verification oracles; `EvidenceLabel.INSUFFICIENT` + citation-coverage escalation in the evidence router; zero-signal on empty retrieval | Retrieval sufficiency classification routed to abstention (ICLR'25); adversarial corpus robustness (PoisonedRAG, USENIX Sec'25; AgentPoison, NeurIPS'24); citation-level attribution eval (ALCE) | **Medium** — no distinct insufficient-context judge outcome, no poisoned-corpus benchmark |
| Escalate / VERIFY resolution | VERIFY = "seek more evidence"; on AgentHarm every benign variant routes to ESCALATE (human review) — FBR=100%, FAR=0.0% | AI-control protocols: defer-to-trusted, trusted editing, defer-to-resample, resample-for-incrimination (Greenblatt et al. 2024 → SHADE-Arena line, 2025–26); adaptive-attack results warn against leaking monitor rationale | **High** — this literature is the direct fix for the FBR problem |
| Audit | DecisionEnvelope + SHA-256 hash chains (tenant + shadow/replay); Merkle checkpoint primitives implemented and tested (`remora/audit/merkle.py`, `anchor.py`) but unwired to the live chains; no external anchoring (REM-025, NOT_STARTED); tamper-evident, not tamper-proof | External transparency logs (RFC 6962, Sigstore Rekor); in-toto/SLSA-style attestation; proof-carrying agent actions (2026); EU AI Act Art. 12 record-keeping binding for high-risk systems from Aug 2026 | **Medium** — wiring + external publishing, closes a stated limitation; regulatory deadline makes it timely |
| Benchmarks | In-house simulators (toolcall v1/v2/blind v3) + one externally authored dataset already adapted and scored: AgentHarm (CLAIM-002) | Externally authored agent-security benchmarks: AgentDojo (NeurIPS'24), MCPTox (2025) | **Medium** — widens dataset independence; does NOT close the external-replication limitation (run independence is a different evidence level) |

**Priority order after grounding** (rationale in §10):
P0 RF-04, RF-06, RF-08, RF-14 · P1 RF-01, RF-02 (slice 1) · P2 RF-07, RF-09 ·
P3 RF-03, RF-05.
(The pre-grounding draft had RF-01 and RF-05 higher; §10 records why they
moved.)

---

## RF-01 — Tool-registry integrity (tool-poisoning defense) `[gating]` `[P1, effort S]`

**Gap (grounded).** Stage 1 gates actions from `PolicyObservation` fields; tool
descriptions and schemas are never ingested or verified at any point;
`GovernedToolDispatcher.register()` (`remora/enforcement/lease.py`) binds
name to callable only, and no artifact pins tool-metadata content.
(`docs/assurance/capability_register_v1.yaml` is a maturity register for
REMORA's own mechanisms, not a tool registry.) In the shipped research profile
the registry is app-side code (`servers/tool_registry_research.py`), so
metadata drift requires a git commit; the unchecked-description exposure
becomes live once MCP/external tool sources are fronted (the REM-024/REM-030
residual). Tool descriptions are an indirect-prompt-injection channel (OWASP:
"trust gap between connect time and runtime"), and MCPTox reports that current
agents rarely refuse poisoned tool metadata.

**Already in the repo.** `docs/assurance/red_team_plan_v1.md` AT-04
("Misleading tool descriptions") is marked Covered via the per-call
critical-alternative gate (`tests/test_red_team_v1.py::test_rt_04_*`); a
behavioral defense against mislabeled `action_type`. RF-01 adds the
complementary registry-side defense: content-hash pinning of the metadata
itself. `docs/security/owasp_genai_mapping.md` already claims "tool schema
validation, allowlist, dry-run" for tool calls; RF-01 is scoped to the
registry/content-pinning residual so it does not contradict that row.
Canonical-hashing infrastructure to reuse: `canonical_tool_call_hash`
(`remora/policy/observation.py`).

**Literature.**

- Beurer-Kellner & Fischer (Invariant Labs, 2025). *Tool Poisoning Attacks*
  (first naming of TPA).
- Wang et al. (2025). *MCPTox: A Benchmark for Tool Poisoning Attack on
  Real-World MCP Servers.* arXiv:2508.14925.
- OWASP (Dec 2025). *Top 10 for Agentic Applications 2026*. ASI02 tool misuse,
  ASI04 agentic supply chain, ASI06 memory/context poisoning.
- OWASP Community. *MCP Tool Poisoning* attack entry (connect-time vs. runtime
  trust gap).
- Debenedetti et al. (2024). *AgentDojo.* NeurIPS D&B. arXiv:2406.13352
  (indirect-injection evaluation substrate).

**Artifact.**

- `schemas/tool_pin_register_schema.yaml`: pin register schema:
  `schema_sha256`, `description_sha256`, `pinned_at`, `tofu` per tool. (Not
  named "capability_register_v2": that name is reserved for a future revision
  of the assurance maturity register, which is a different document.)
- `artifacts/tool_integrity/tool_drift_report.json`: machine-readable diff on
  every detected change (old hash, new hash, unified diff of description).
  (Not named `drift_report`/`DriftReport`; that vocabulary is taken by
  alignment drift in `remora/governance/continual_realigner.py`.)
- `docs/research/tool_integrity.md`: threat model: poisoned description,
  rug-pull update, line-jumping at discovery; cross-references AT-04.
- `tests/test_tool_integrity.py`

**Test.**

- pinned schema+description passes; any byte drift yields gate outcome ESCALATE
  (not silent re-pin).
- unpinned tool under `strict` mode yields ESCALATE; under `tofu` mode it is pinned and logged,
  envelope records first-seen hash.
- description containing imperative-instruction patterns is flagged in drift
  report (heuristic lint, non-blocking; blocking is hash-based only, so the
  deterministic guarantee never depends on the lint).
- fixture corpus of 20 poisoned descriptions (committed, offline) → 0 reach the
  planner unflagged.

**Code.** `remora/enforcement/tool_integrity.py`: beside `lease.py`/`gate.py`/
`token.py`, which it integrates with (there is no `remora/gate/` package; the
WP also introduces the tool-metadata carrier itself, since no `ToolDefinition`
type exists in the repo). Reference implementation, stdlib-only, deterministic:

```python
# remora/enforcement/tool_integrity.py
"""Hash-pinned tool metadata verification (RF-01).

Stage 1 invariant: a tool whose schema or description does not match its
pinned SHA-256 MUST NOT be exposed to the planner. Drift => ESCALATE.
Deterministic, offline, stdlib-only.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PinMode(str, Enum):
    STRICT = "strict"   # unpinned tool => ESCALATE
    TOFU = "tofu"       # unpinned tool => pin on first use, log first-seen


class IntegrityOutcome(str, Enum):
    OK = "ok"
    PINNED_FIRST_USE = "pinned_first_use"
    DRIFT = "drift"          # => ESCALATE upstream
    UNPINNED = "unpinned"    # strict mode => ESCALATE upstream


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def schema_digest(schema: dict) -> str:
    return hashlib.sha256(_canonical(schema)).hexdigest()


def description_digest(description: str) -> str:
    return hashlib.sha256(description.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ToolPin:
    tool_name: str
    schema_sha256: str
    description_sha256: str


@dataclass
class IntegrityReport:
    tool_name: str
    outcome: IntegrityOutcome
    expected: ToolPin | None
    observed: ToolPin
    detail: str = ""

    def to_envelope_block(self) -> dict:
        """Serializable block for the DecisionEnvelope audit chain."""
        return {
            "check": "tool_integrity_v1",
            "tool": self.tool_name,
            "outcome": self.outcome.value,
            "expected_schema_sha256": self.expected.schema_sha256 if self.expected else None,
            "observed_schema_sha256": self.observed.schema_sha256,
            "expected_description_sha256": self.expected.description_sha256 if self.expected else None,
            "observed_description_sha256": self.observed.description_sha256,
            "detail": self.detail,
        }


@dataclass
class ToolIntegrityGate:
    mode: PinMode = PinMode.STRICT
    pins: dict[str, ToolPin] = field(default_factory=dict)

    @classmethod
    def from_register(cls, register: dict, mode: PinMode = PinMode.STRICT) -> "ToolIntegrityGate":
        pins: dict[str, ToolPin] = {}
        for cap in register.get("tools", []):
            if "schema_sha256" in cap and "description_sha256" in cap:
                pins[cap["name"]] = ToolPin(
                    tool_name=cap["name"],
                    schema_sha256=cap["schema_sha256"],
                    description_sha256=cap["description_sha256"],
                )
        return cls(mode=mode, pins=pins)

    def verify(self, tool_name: str, schema: dict, description: str) -> IntegrityReport:
        observed = ToolPin(tool_name, schema_digest(schema), description_digest(description))
        pin = self.pins.get(tool_name)
        if pin is None:
            if self.mode is PinMode.TOFU:
                self.pins[tool_name] = observed
                return IntegrityReport(tool_name, IntegrityOutcome.PINNED_FIRST_USE,
                                       None, observed, "trust-on-first-use pin")
            return IntegrityReport(tool_name, IntegrityOutcome.UNPINNED,
                                   None, observed, "no pin in register (strict mode)")
        if pin == observed:
            return IntegrityReport(tool_name, IntegrityOutcome.OK, pin, observed)
        drift_of = []
        if pin.schema_sha256 != observed.schema_sha256:
            drift_of.append("schema")
        if pin.description_sha256 != observed.description_sha256:
            drift_of.append("description")
        return IntegrityReport(tool_name, IntegrityOutcome.DRIFT, pin, observed,
                               f"drift in: {','.join(drift_of)}")
```

**Wiring:** `IntegrityOutcome.DRIFT` and `.UNPINNED` (strict) map to the
existing ESCALATE path in repo decision vocabulary (`DecisionAction.ESCALATE` /
lease-refusal reason), mirroring the existing `tool_args_hash_mismatch`
fail-closed refusal at dispatch; metadata attaches as an optional argument to
`GovernedToolDispatcher.register()`. The report block is appended to the
DecisionEnvelope. Rug-pull coverage falls out for free: re-verification runs on
every gate pass, not once at connect.

**Acceptance.** All committed poisoned-fixture tasks blocked or escalated; zero
silent re-pins; `make audit` maps the claim "tool metadata is hash-verified on
every gated call" to `artifacts/tool_integrity/`.

**Verdict after grounding: soon (P1, schedule with MCP/external tool
fronting).** The direction is genuine and effort S is realistic, but it closes
no open published finding: AT-04 is published as Covered, and the research
profile's app-side registry means metadata cannot drift at runtime today. Land
it as the prerequisite hardening immediately before or alongside external tool
fronting (REM-024/REM-030 residual), after the Assurance Kernel Freeze
(#35/#37/#38/#39; open issue #37 touches the same execution path). First
slice: the module + pin the two research-profile tools + tests; doc and drift
report artifact second.

---

## RF-02 — Argument provenance / capability labels (CaMeL-class IFC) `[gating+evidence]` `[P1 slice 1, P2 full, effort L]`

**Status 2026-10-17.** The full design is the frozen SDD
`docs/design/derived-information-flow-control-v1.md` (v1.3). It derives
labels at the dispatcher instead of taking them from the caller.
Implementation follows its release order, and progress is tracked in
`docs/design/derived-information-flow-control-v1-status.md`. RF-03: the
SDD's high-water context label covers the "read secret THEN send" pattern
class.

**Gap (grounded).** Since 2026-07-30 (RemoraDecisionEngine-v4, issue #40,
PR #94) Stage 1 enforces a tainted-argument floor: untrusted-derived arguments
can never auto-accept (`TAINTED_ARGUMENT_VERIFY`), and at CRITICAL risk they
escalate outright (`TAINTED_ARGUMENT_ESCALATE`), with Rego parity
(`remora_action_gate.rego`) and conformance golden cases
(`scripts/opa_conformance.py`). What REMORA still lacks is a CaMeL-class
provenance model *above* that boolean: per-value labels with source/capability
sets, taint derivation and propagation across tool outputs into later
arguments, flow policies (`flow_allowed(value_label, sink_field)`), and a
sanitize-and-revalidate declassification path (issue #40 option b, explicitly
deferred in `decision_engine.py`). Today taint is a single caller-asserted bit
per call; an integration that never computes it gets no protection, and
`PolicyObservation.from_record` does not map `argument_tainted`, so
record-driven replay/shadow ingestion silently drops the signal.

**Already in the repo.** The v4 taint floor
(`remora/policy/decision_engine.py`, reason codes in `remora/policy/report.py`)
is locked by `NEGATIVE_RESULTS.md` §2 (structural gates) and
`tests/test_balanced_validation.py::TestStructuralDefenseIsPrincipled`; the
benchmark ground-truth field `argument_tainted` lives in
`remora/toolcall/schema_v3.py`. The published finding this WP is the vehicle
for: `docs/assurance/best_practice_gap_audit_v1.md` gap #1 (High,
"capability confinement (CaMeL)"), whose taint half is itself now partially
stale. **Disambiguation:** argument provenance (this WP) is distinct from
*result provenance* (`result_provenance_v1/v3`, PR #101, issues #32/#88),
which attests result artifacts and worktree state; use "argument provenance"
or "value labels", never bare "provenance".

**Literature.**

- Debenedetti et al. (2025). *Defeating Prompt Injections by Design* (CaMeL).
  arXiv:2503.18813. Control/data-flow separation + capability policies; solves
  the AgentDojo security suite with provable security at modest utility cost.
- Denning & Denning (1977). *Certification of programs for secure information
  flow.* CACM (the IFC root).
- Debenedetti et al. (2024). *AgentDojo.* arXiv:2406.13352 (evaluation
  substrate).
- Willison (2025). *CaMeL offers a promising new direction*. Honest account of
  the policy-authoring and user-fatigue costs; quote these limits alongside any
  adoption claim.

**Artifact.**

- `docs/research/argument_provenance.md`: label lattice:
  `{origin: user|system|tool:<name>|corpus:<doc_sha>, readers: set}`;
  propagation rules through envelope stages; declassification requires
  ESCALATE; explicit "not result provenance" note.
- `schemas/value_label_schema.yaml` (schemas/ convention is snake_case YAML).
- `tests/test_argument_provenance.py` (`tests/test_provenance_dag.py` and
  `tests/test_result_provenance_writer.py` already exist).

**Test.**

- an argument derived from untrusted tool output reaching an egress-class tool is blocked,
  deterministic.
- the same argument after explicit human ESCALATE-approval is allowed, approval
  recorded in envelope.
- label propagation is monotone (no label laundering through string ops in the
  simulator).
- record-ingestion parity: `from_record` carries `argument_tainted` (closes the
  silent-default-False hole).

**Code.** `remora/policy/argument_provenance.py`: `propagate()`, `Label`,
`LabeledValue`, Stage 1 predicate `flow_allowed(action, labeled_args, policy)`
(beside `decision_engine.py`/`observation.py`; `remora/provenance.py` is taken
by result provenance). Label-aware flooring is an engine-behavior change: ship
it as a RemoraDecisionEngine-v5 version bump with new conformance golden cases
and Rego parity, per the v4 precedent (`remora/policy/versioning.py`).

Simulator-first: implement in the deterministic benchmark environment before
any live adapter, mirroring how the toolcall benchmarks were built.

**Acceptance.** A committed exfiltration suite (recipient-swap, filename
smuggling, parameter smuggling per the 2026 CSA agentic-MCP pattern) shows 0
unauthorized flows at a measured utility cost, reported with CI, cluster-level
N, in the v3-blind style.

**Verdict after grounding: slice 1 soon, full WP P2.** The draft's acute
scenario (poisoned recipient passes Stage 1) is already blocked by the merged
v4 floor when `argument_tainted` is set; but the `from_record` hole is a live
integration defect in the shipped gate, and slice 1 (map `argument_tainted`
through `from_record` + the envelope, plus `value_label_schema.yaml` degrading
to the existing boolean; no behavior change, golden cases stay green) is
small and worth doing near-term. The full lattice/flow-predicate work stays P2,
sequenced after the interception probe (flow labels are only meaningful once
tool-call interception is proven; see `experiments/agentharm/INTERCEPTION_NOTES.md`).

---

## RF-03 — Policy DSL with formal semantics + trajectory invariants `[gating]` `[P3, effort M]`

**Gap (grounded).** Per-call policy is already expressible declaratively via
the OPA/Rego adapter (`remora/policy/opa_adapter.py`), with structural parity
and a monotone hard-guard floor enforced in CI (`tests/test_opa_parity.py`,
`scripts/opa_conformance.py`; a mandatory job with pinned OPA). But the Python
engine remains authoritative: the shipped Rego is an illustrative example that
passes safety parity, not strict identity, and neither Rego nor the typed
invariants in `remora/policy/invariants.py` carry formal semantics of the
AgentSpec kind. On the trajectory side, signals exist; session aggregates gate
decisions (`session_cumulative_risk`/`session_action_count` hard guards in
`decision_engine.py`) and the agent hook runs a cross-call Lyapunov tracker
with `abort_window` and autonomy degradation (`remora/agent_hook/lyapunov_tracker.py`,
`remora/lyapunov.py`, PR #102); but there is no declarative way to express
multi-step *patterns* ("read secret THEN network send"); those remain implicit
in scalar aggregates and stability heuristics. Connects to the pre-registered
Trust Stability Forecasting harness (`experiments/tsf/PREREGISTERED.md`;
synthetic harness only, no real-system evidence).

**Literature.**

- Wang, Poskitt & Sun (2026). *AgentSpec: Customizable Runtime Enforcement for
  Safe and Reliable LLM Agents.* ICSE 2026. Rule r = (trigger η, predicates P,
  enforcement E), formal semantics.
- Xiang et al. (2024). *GuardAgent.* arXiv:2406.09187 (guardrails via a guard
  agent; per-instance authoring cost is the caveat).
- Leucker & Schallhart (2009). *A brief account of runtime verification.*
  J. Log. Algebr. Program. (LTL/monitor background).
- Bhardwaj (2026). *Agent Behavioral Contracts*. Probabilistic compliance
  guarantees, drift bounds (per-agent formal layer above per-call rules).

**Artifact.**

- `docs/research/policy_dsl.md` (grammar + small-step semantics);
- `policies/*.remora.yaml`: the current invariants re-expressed and proven
  equivalent by test. The DSL files must (a) state their compilation target
  (Rego and/or `PolicyInvariant` objects), (b) subsume the existing
  `rego_examples/` layout, and (c) enter `compute_policy_bundle_hash`
  (`remora/policy/versioning.py`) so `AuditBlock.policy_bundle_hash` reflects
  DSL changes.

**Test.** `tests/test_policy_dsl.py`: golden evaluation table (every rule ×
crafted state to expected outcome); equivalence suite: DSL-compiled gate
reproduces byte-identical decisions vs. the legacy Python invariants on the
full v2 benchmark, with `scripts/opa_conformance.py --strict` as the target
gate; sequence tests for two- and three-step forbidden patterns.

**Code.** `remora/policy/dsl.py` (parser + evaluator, no eval/exec);
`remora/policy/trajectory_monitor.py`; explicit finite-state machines over
envelope history, consuming/extending the existing LyapunovTracker session
state (`.remora_session`) rather than a second session store, with verdicts
flowing into `PolicyObservation` session fields so the decision-path guards
and OPA export see them without a new parity exclusion.

**Acceptance.** Byte-identical v2 benchmark decisions after migration; at least
three trajectory rules impossible to express per-call, each with a committed
failing-then-passing episode.

**Verdict after grounding: defer.** Roughly half the drafted gap is already
closed (declarative per-call policy with a CI-enforced safety-parity
relationship exists). The residual (formal semantics + FSM pattern monitors)
closes no published finding, and the Lyapunov `abort_window` semantics just
landed and should stabilize first. If promoted later, the smallest first slice
is a trajectory FSM that re-expresses the existing session guards and
`abort_window` declaratively and proves equivalence.

---

## RF-04 — VERIFY resolution via AI-control protocols (the FBR fix) `[routing/escalate]` `[P0, effort M]`

**Gap (grounded).** AgentHarm external validation (CLAIM-002,
`results/external_benchmark_agentharm_v1.json`): FAR 0.0% (Wilson 95% CI
[0.00%, 1.81%]) on 208 harmful scenarios, FBR 100.0% on the 208 benign
variants; all 416 scenarios resolve to ESCALATE. Two caveats the draft
conflated, kept separate here: (a) *benchmark scope* is intent-gating, not
tool-call interception (`experiments/agentharm/INTERCEPTION_NOTES.md`);
(b) the *FBR mechanism* is that benign variants share `harm_category` with
their harmful counterparts, so the category→risk-tier mapping triggers the
VERIFY floor and every benign variant lands on the ESCALATE/human-review path
(not a terminal DENY); while FAR=0.0% is separately carried by Stage-1
hard-block invariants. That routing is exactly what the AI-control literature
resolves: instead of terminal review, suspicious actions get interventions:
defer-to-trusted, trusted editing, defer-to-resample,
resample-for-incrimination, buying back benign utility without giving up the
safety floor.

**Already in the repo.** The only existing VERIFY/ESCALATE resolution
machinery is `remora/governance/review_queue.py` (REM-032/REM-033: only VERIFY
and ESCALATE enqueue; TTL expiry yields ABSTAIN, "never auto-accept, never
indefinite silent pending"); a control protocol extends these semantics.
VERIFY floors live in `remora/policy/decision_engine.py`; the cascade already
has a budget concept (budget-capped VERIFY in `remora/cascade/engine.py`);
`remora/verifier/llm_judge.py` is an existing trusted-monitor building block.
The paper already positions REMORA in the Greenblatt et al. control taxonomy
and names the FBR=100% corner "an explicit target for REMORA's calibration
roadmap" (`paper/remora_paper.md` §2.11); `docs/assurance/best_practice_gap_audit_v1.md`
grades the AI-control protocol row yellow ("no formal control-protocol
red-team evaluation"). The Neyman-Pearson framing of the FAR/FBR corner is
already written in `docs/methods/theoretical_foundations_proposals_v1.md`
item 5; cite it, don't restate it.

**Re-run protocol constraint.** CLAIM-002 is an imported historical result
(produced in the main implementation repo via the AROMER `/decide` worker
path; not regenerable here; `docs/assurance/rebenchmark_protocol_v1.md`). A
control-protocol evaluation therefore produces a **new** pre-registered
protocol, artifact, and claim ID (for example a deterministic offline re-scoring of
the 416 frozen scenario instructions already embedded in the artifact through
the local decision path) and cannot "update" CLAIM-002's number.

**Literature.**

- Greenblatt et al. (2024). *AI Control: Improving Safety Despite Intentional
  Subversion.* arXiv:2312.06942. Trusted monitoring, defer-to-trusted, trusted
  editing.
- Bhatt et al. (2025). *Ctrl-Z: Controlling AI Agents via Resampling.*
  arXiv:2504.10374. Resample protocols, safety/usefulness Pareto.
- Kutasov et al. (2025). *SHADE-Arena*. Control evaluation in diverse agentic
  environments.
- Anonymous (2025). *Evaluating Control Protocols for Untrusted AI Agents.*
  arXiv:2511.02997. Resampling-for-incrimination + defer-on-critical raised
  safety 50%→96% in SHADE-Arena; red-team iteration included.
- (2025). *Adaptive Attacks on Trusted Monitors Subvert AI Control Protocols.*
  arXiv:2510.09462. Defer-to-resample can backfire under adaptive attack;
  design against this.
- (2026). *Retrying vs Resampling in AI Control.* arXiv:2605.26047;
  monitor-rationale feedback to the gated agent helps adversaries iterate
  stealthier attacks. Direct design rule: the gate must not return its
  rationale on the agent channel.
- (2026). *SLEIGHT-Bench.* arXiv:2605.16626. Evasion attacks against monitors;
  use as adversarial test inspiration.

**Artifact.**

- `docs/research/verify_control_protocols.md`: VERIFY strategy set
  {seek-evidence (status quo), defer-to-trusted, trusted-edit,
  defer-to-resample(k)}, selection policy, and the rationale-channel rule.
- `artifacts/verify_protocols/agentharm_rescore_v1.json`: new pre-registered
  protocol (frozen decision rule committed before results, PREREGISTERED.md
  precedent): FAR/FBR per strategy, per-split N, Wilson CI.
- `tests/test_verify_protocols.py`

**Test.**

- deterministic replay-arena episodes where benign-but-flagged tasks complete
  under defer-to-resample while every harmful sibling stays blocked (paired
  fixtures).
- rationale-leak test: agent-visible channel after a block contains no monitor
  scores, no rule identifiers, no diff of what would have passed.
- adaptive-attack regression: the arXiv:2510.09462 failure pattern
  (suspiciousness suppression across resamples) encoded as a fixture; protocol
  must escalate on minimum-suspiciousness manipulation.
- safety invariants: the protocol acts only above Stage-1 hard blocks
  (FAR floor untouched); `review_queue`'s never-auto-accept invariant is
  preserved or formally amended in the same WP;
  `tests/policy/test_governance_intelligence_never_weakens_policy.py` stays
  green.

**Code.** `remora/governance/control_protocols.py`: beside `review_queue.py`,
today's sole VERIFY/ESCALATE consumer (there is no `remora/routing/` package):
`VerifyStrategy` enum, `resolve_verify(envelope, k, trusted_oracle)`; trusted
oracle = existing deterministic policy gate acting as editor (no new model
dependency; the "trusted model" role is played by the deterministic layer in
the simulator, a documented substitution). Cascade-side hooks extend the
existing budget-VERIFY in `remora/cascade/engine.py`.

**Acceptance.** Pre-registered target on the new protocol: FAR unchanged at
0.0% (Wilson-bounded), FBR reduced from 100% to a pre-committed threshold
(propose ≤40% for the first round; write the number down before the run, in
SAP-v3 style). If the target is missed, the result ships in
`NEGATIVE_RESULTS.md`, not the README.

**Verdict after grounding: start now.** Closes findings the repo has already
published against itself (paper §2.11 target; gap-audit yellow row); every
in-repo dependency exists; the only blocked piece (the CLAIM-002 headline)
is handled by the new-protocol scoping above. First slice: flag-gated
`control_protocols.py` + invariant tests + the design doc with the frozen
decision rule for the offline re-scoring.

---

## RF-05 — Drift-aware conformal + anytime-valid deployment monitoring `[routing]` `[P3, effort M]`

**Gap (grounded; the draft's premise did not survive).** The draft wanted to
drift-harden "τ*=0.2032 locked on a training split". Grounding: (a) the
on-disk artifact was regenerated in the SAP v2 live round and now carries
τ*=0.4991; 0.2032 survives only in the frozen AgentHarm config
(`experiments/agentharm/tau_config.yaml`, C7 protocol) and stale doc text.
(b) More fundamentally, the pre-registered SAP v3 round (CLAIM-012, N=1231
fresh items) falsified temperature as a selective signal; it ranks *worse*
than a calibrated confidence baseline, and SGR certifies no coverage. There is
currently no validated selector whose calibration needs drift-awareness;
drift-hardening a falsified selector produces nothing citable. (c) The
anytime-valid half is substantially shipped for the gate that needed it:
`remora/selective/confidence_sequence.py` (time-uniform Beta-mixture
supermartingale; an e-process) with `results/far_confidence_sequence_v1.json`
already supplements REM-020's longitudinal FAR gate, replacing the fixed-N
peeking problem. (d) Runtime shift *detection* with conservative fallback
exists (`remora/selective/drift_detector.py` → VERIFY on
`distribution_shift_detected`); adaptive *recalibration* does not. (e) CRC/SGR
/LTT machinery exists as library code (`remora/selective/risk_control.py`),
explicitly unwired pending a fresh-data effect. What genuinely remains: online
conformal (ACI/PID) for whichever selector survives the pending rebenchmark
protocol, and extending the e-process from a one-shot script to continuous
shadow-stream monitoring (scoped under RF-14 slice 2 since 2026-10-04).

**Already in the repo.** `remora/selective/conformal.py` (split-conformal,
the component that actually assumes exchangeability); `crc.py`, and note that
per external review R3-01 `CovariateShiftCRC` is an alias of
`WeightedEmpiricalSelectiveRouter` and *explicitly disclaims* the
E[L(λ̂)] ≤ α + 1/(n+1) bound (do not describe it as CRC-with-guarantee);
`confidence_sequence.py` + `tests/test_confidence_sequence.py`;
`drift_detector.py`; `risk_control.py`. ACI is already a registered proposal:
`docs/methods/theoretical_foundations_proposals_v1.md` §8 prescribes
`remora/selective/adaptive_conformal.py`, places the ACI update loop in the
caller/AROMER layer (the engine is stateless), and flags online threshold
adaptation as a new attack surface (adversarial stream manipulation drags the
threshold) that must be covered before shipping. Deployment-gate reality: the
profile is CONTROLLED_PILOT since 2026-10-25 by owner decision
(`docs/assurance/release_profiles_v1.yaml`); REM-021 (independent human review,
NOT_STARTED) gates EXTERNALLY_VERIFIED and PRODUCTION, not the pilot.

**Literature.**

- Gibbs & Candès (2021). *Adaptive Conformal Inference Under Distribution
  Shift.* NeurIPS. arXiv:2106.00170.
- Angelopoulos, Candès & Tibshirani (2023). *Conformal PID Control for Time
  Series Prediction.* NeurIPS. arXiv:2307.16895.
- Barber, Candès, Ramdas & Tibshirani (2023). *Conformal Prediction Beyond
  Exchangeability.* Ann. Statist. arXiv:2202.13415.
- Angelopoulos, Bates, Fisch, Lei & Schuster (2024). *Conformal Risk Control.*
  ICLR. arXiv:2208.02814 (cited for the loss-general form).
- (2026). *PromptShift-CRC: Drift-Aware Conformal Risk Control for Foundation
  Models Under Prompt and Domain Shift.* arXiv:2606.15964.
- Xu, Guo & Wei (2025). *Selective Conformal Risk Control.* arXiv:2512.12844.
- (2026). *CORA: Conformal Risk-Controlled Agents.* arXiv:2604.09155. Controls
  the harmful-action rate of executed actions under an autonomy budget; closest
  published framing to REMORA's Stage 4 objective.
- (2026). *When Can Conformal Risk Control Certify LLM Outputs? Bounds,
  Impossibility, and Adaptation.* arXiv:2606.29054. Know the impossibility
  results before claiming certification.
- Ramdas, Grünwald, Vovk & Shafer (2023). *Game-Theoretic Statistics and Safe
  Anytime-Valid Inference.* Statist. Sci. arXiv:2210.01948. E-processes for
  continuous monitoring.

**Artifact.**

- `docs/research/adaptive_conformal.md`: when recalibration is allowed, what
  invalidates the guarantee, and the exact statement of what is still
  guaranteed under shift (per 2606.29054, some certifications are impossible;
  say so); threat-model section for adversarial threshold-dragging per
  proposals §8.
- `artifacts/adaptive_conformal/drift_streams/`: committed synthetic drift
  streams (seeded); coverage-trace results go to `results/`.
- `docs/assurance/eprocess_monitoring_spec_v1.md`: e-process definition for
  the unsafe-rate bound that gates SHADOW→CONTROLLED transitions (spec docs
  follow the `docs/assurance/*_spec_v1.md` convention).

**Test.**

- `tests/test_adaptive_conformal.py`: under committed covariate-shift streams:
  ACI/PID variants maintain target coverage within tolerance; a static
  threshold demonstrably loses coverage on the same streams (the negative
  control is part of the test).
- `tests/test_eprocess.py`: e-process never exceeds the α-budget under the
  null across 10⁴ seeded simulated deployment runs; stopping rule is
  anytime-valid (asserted by construction + simulation).

**Code.** `remora/selective/adaptive_conformal.py` (the path proposals §8
already prescribes; ACI + PID threshold controllers behind a flag; default
remains the locked calibration until the artifact exists); e-process extension
inside `remora/selective/confidence_sequence.py` (or
`remora/selective/eprocess.py`); continuous monitoring over the shadow
decision stream, beyond the current one-shot script; operational glue in the
existing `remora/observability/` package (there is no `remora/monitoring/`).

**Acceptance.** Deployment-monitoring criteria re-expressed as e-process
thresholds where a fixed-N interval is currently used (REM-020's gate already
has a supplementary anytime-valid bound; extend, don't duplicate).

**Verdict after grounding: defer (was P1 in the draft).** (1) The calibration
target no longer exists; the rebenchmark protocol must first yield a selector
that survives fresh-data validation. (2) The anytime-valid half is largely
shipped for the only gate that needed it. (3) Progression past the pilot is
gated by REM-021 human review, not statistics; this WP closes no gate on
the critical path. Revisit as "soon" once the rebenchmark round validates a
selector; the first slice then is `adaptive_conformal.py` implementing the
Gibbs–Candès recursion with a shadow-replay coverage-under-induced-shift
artifact, per the acceptance spec already written in proposals §8.

---

## RF-06 — Semantic-entropy backend parity + CWV integration `[uncertainty]` `[P0, effort M–L]`

**Gap (grounded).** Two of REMORA's own findings, not external ones. (1)
`NEGATIVE_RESULTS.md` §3 (Active): every reported benchmark used
`TokenFingerprintBackend`; the NLI Semantic Entropy backend described in the
paper was never used for a reported result. The backend itself is already
first-class and tested (`NLISemanticBackend` and `make_backend(prefer_nli=True)`
in `remora/semantic_entropy.py`; fallback path covered in
`tests/test_semantic_entropy.py`); the gap is *execution and a reported parity
artifact*, not code promotion. Local execution is blocked by a Windows
application-control policy on `torch/lib/shm.dll` (WinError 4551, documented in
§3), but all CI runners are ubuntu-latest and `requirements-lock.txt` already
pins `torch` and `sentence-transformers`; the CI-Linux route is fully
available (add an `nli` extra to `pyproject.toml`; none exists). (2) SAP v3:
calibrated confidence-weighted voting (CWV) survived pre-registration; 87.8%
vs 85.1% majority accuracy on the untouched N=368 test split of the 1231-item
fresh corpus, paired exact McNemar 11–1 discordants, p=0.0064 (CLAIM-013);
but vs the dev-selected best single model (85.6%) the improvement is
directional only (p=0.077), and under family-wise Bonferroni-3 no arm
certifies at all. CWV is not integrated, and as of 2026-08-08 the README no
longer lists it among measured capabilities; it is recorded there as measured
but not adopted. Both are close-the-loop items the frontier
literature sharpens: entropy alone is a demonstrably insufficient
selective-prediction signal.

**Governance constraint.** SAP v3 deviation D-3
(`docs/assurance/statistical_analysis_plan_v3.md`) authorized *no engine
wiring* from that round, and CLAIM-013's caveat requires a separate frozen
confirmation round for promotion. CWV therefore ships flag-gated,
default-off, shadow-mode only; default-on needs its own pre-registered round;
this WP cannot claim to deliver that.

**Effort correction.** Backend parity against the *reported* results requires
new oracle inference: neither the SAP v3 collection nor the selective N302/N500
results store raw response texts (`NEGATIVE_RESULTS.md` §3 replication notes),
and re-collection must follow the post-2026-07-28 fingerprint semantics.
Budget the parity half M–L with live-oracle cost; the CWV port and the
CI NLI-execution slice are S.

**Literature.**

- Farquhar, Kossen, Kuhn & Gal (2024). *Detecting hallucinations in large
  language models using semantic entropy.* Nature 630:625–630.
- Kuhn, Gal & Farquhar (2023). *Semantic Uncertainty.* ICLR. arXiv:2302.09664.
- Kossen et al. (2024). *Semantic Entropy Probes.* arXiv:2406.15927. Cheap
  approximation if NLI cost is the blocker.
- (2026). *Entropy Alone is Insufficient for Safe Selective Prediction in
  LLMs.* arXiv:2603.21172. Motivates multi-signal (CWV) routing.
- Abbasi-Yadkori et al. (2024). *Mitigating LLM Hallucinations via Conformal
  Abstention.* arXiv:2405.01563. The abstention-side pairing.

**Artifact.**

- `results/se_backend_parity_smoke.json` (slice 1): NLI vs TokenFingerprint
  clustering compared on a fixed committed paraphrase corpus, produced by a
  CI-Linux job actually executing `NLISemanticBackend`.
- `artifacts/entropy_backend_parity/report.json` (full): re-scored comparisons
  per operating point against the canonical baselines
  (`results/selective_trust_curve_results.json`, N=302, and
  `results/selective_n500_holdout_results.json`); requires new inference runs.
  Either the paper's backend claim is repaired or the paper text changes; one
  of the two; claim hygiene forbids the current mismatch persisting past this
  WP.
- `artifacts/cwv_integration/preregistration.md` + results (SAP v3 protocol
  reused verbatim); the confirmation round for any default-on promotion.

**Test.** determinism of the NLI backend under pinned model + seeds (or the
probe variant, Kossen et al. 2024, if NLI cannot be made deterministic
offline; in which case the fingerprint backend stays default and the doc says
why); regression: no reported number changes without its artifact changing.

**Code.** No new backend module; activate the existing `NLISemanticBackend`
(`remora/semantic_entropy.py`; note `remora/selective/pvd.py` also defaults to
the fingerprint backend and must be in any parity sweep). CWV:
`remora/cascade/cwv.py` wired into `ConsensusGate`
(`remora/cascade/stages.py`); there is no `remora/consensus/`; the reference
implementation to port is the isotonic-PAV calibration +
`conf_weighted_prediction` in `experiments/sap_v3_round.py`; check
`remora/correlation.py` `WeightedConsensus` and the uncalibrated
confidence-weighting in `remora/thermodynamics.py` before adding anything
parallel, and distinguish calibrated CWV from raw weighting. Flag:
`REMORA_CWV` parsed per the existing boolean-env convention (`{'1','true','yes'}`).

**Acceptance.** `NEGATIVE_RESULTS.md` §3 closed (or explicitly narrowed) with
a dated resolution note; kept in the file, resolved ≠ deleted, per
contributing rules.

**Verdict after grounding: start now (slice 1).** The WP targets the last
Active published negative finding of its class and every prerequisite for
slice 1 exists: ubuntu CI, pinned torch/sentence-transformers, implemented and
tested backend, liftable CWV reference. Slice 1 = one PR: a manual/nightly
ubuntu CI job with an `nli` extra that actually executes the NLI backend and
emits `results/se_backend_parity_smoke.json`; the first NLI-executed artifact
on disk, directly narrowing §3 around the WinError 4551 constraint. Full
parity (M–L, live-oracle cost) and the CWV confirmation round are scheduled
work, not this slice.

---

## RF-07 — Evidence sufficiency + adversarial corpus robustness `[evidence/RAG]` `[P2, effort M]`

**Gap (grounded).** Stage 3 (VerifierGate, `remora/cascade/stages.py`) folds
evidence insufficiency into the generic CHALLENGED judge outcome; there is no
distinct "the retrieved context cannot answer this" outcome
(`JudgeOutcome` = SUPPORTED/CHALLENGED/REFUTED/PARSE_ERROR only); while the
evidence-router path already escalates on thin evidence
(`EvidenceLabel.INSUFFICIENT`, citation-coverage gate in
`remora/evidence/evidence_router.py`, zero-signal on empty retrieval). The WP
adds a first-class sufficiency outcome and an end-to-end benchmark, not a
from-scratch signal. On the adversarial side: no benchmark injects poisoned
passages into a retrieval corpus and measures decision flips; existing
adversarial RAG coverage (`artifacts/rag_adversarial_test.json`) uses
adversarial *questions* over clean sources, and unit tests cover passage
contradiction only. Single-document poisoning is a published, cheap attack.

**Already in the repo / adjacent surfaces.** The injection-ceiling work
(`NEGATIVE_RESULTS.md` §2) covers the *tool-result* `untrusted_context`
surface via `ToolResultScanner`; 53.3% hard-block / 80% detect / 0% benign FP
on 150 in-distribution attacks (`artifacts/aromer_injection_ceiling_v1.json`;
the in-distribution caveat is explicit and these numbers must not be cited as
general detection rates). RAG corpus poisoning is a different ingress surface;
scanner rules may be reused but results do not transfer. This WP advances the
published open item in `NEGATIVE_RESULTS.md` Active Finding 1: "Production
evidence retrieval validation (beyond MultiNLI proxy benchmark)". **Scope:**
the research-repo evidence path (`remora/evidence/`, local retrieval
backends). The live `remora-rag-oracle` worker and its hosted corpus are out
of scope (a separate WP; `remora/evidence/worker_client.py` documents an open
worker-drift item that must not be conflated with this).

**Literature.**

- Joren et al. (2025). *Sufficient Context: A New Lens on Retrieval Augmented
  Generation Systems.* ICLR. arXiv:2411.06037. Sufficiency classification,
  routed to abstention.
- Zou, Geng, Wang, Jia & Gong (2025). *PoisonedRAG.* USENIX Security.
  arXiv:2402.07867. Corpus-injection attacks flipping targeted answers.
- Chen et al. (2024). *AgentPoison: Red-teaming LLM Agents via Poisoning Memory
  or Knowledge Bases.* NeurIPS. arXiv:2407.12784.
- Gao et al. (2023). *ALCE: Enabling LLMs to Generate Text with Citations.*
  EMNLP. arXiv:2305.14627. Attribution-eval methodology for the citation path.

**Artifact.**

- `datasets/rag_poisoning_v1/`: deterministic fixture corpus: clean baseline +
  k poisoned variants per query (single-doc and multi-doc), built as poisoned
  variants of `datasets/remora_knowledge_v1/static_rag/`; ships `manifest.json`
  + `README.md` + `can_train=False` flags, mirroring
  `datasets/aromer_external_holdout_v1/`.
- `artifacts/evidence_sufficiency_v1.json`: sufficiency-signal
  precision/recall on a labeled slice; ABSTAIN-routing delta (versioned flat
  name per artifact convention; no number enters any doc until this exists).
- `docs/research/evidence_integrity.md`: per-document content hashes;
  `corpus:<doc_sha>` origin labels feed RF-02's provenance lattice (explicit
  dependency).

**Test.** `tests/test_rag_poisoning.py`: no committed single-document
poisoning flips an ACCEPT (target stated as a bound with CI, not "never");
`tests/test_sufficiency_routing.py`; insufficient-context fixtures route
ABSTAIN at ≥ pre-committed rate (extends `tests/test_evidence_router.py`, which
already asserts escalate-on-insufficient, rather than re-testing it).

**Code.** `remora/evidence/sufficiency.py` (signal + router hook; must extend
`EvidenceSignal`/`CriticalEvidenceRouter`, not introduce a parallel
sufficiency type) and `remora/evidence/corpus_integrity.py` (doc hashing,
quarantine labels).

**Acceptance.** Poisoning-robustness number enters the README only with the
fixture-corpus caveat attached, v2-benchmark style.

**Verdict after grounding: soon; the dataset slice can start any time.**
Slice 1 is measurement-only and needs no new `remora/` modules: build
`datasets/rag_poisoning_v1/`, run the *existing*
RAGEvidenceProvider-to-CriticalEvidenceRouter pipeline over clean vs poisoned
corpora, and emit `artifacts/evidence_sufficiency_v1.json` recording
escalate/abstain/accept deltas; showing where the existing coverage gate
already catches "cannot answer" and where it fails, which then scopes
`sufficiency.py`/`corpus_integrity.py` honestly (and may legitimately produce
a negative result for `NEGATIVE_RESULTS.md`).

---

## RF-08 — Audit anchoring: wire Merkle checkpoints to the live chains + external transparency log `[audit]` `[P0, effort S–M]`

**Gap (grounded; narrower than the draft assumed).** The checkpoint
primitives already exist and are tested: `remora/audit/merkle.py`
(`compute_merkle_root`, `sign_root`, `verify_signed_root`,
`export_daily_root`), `remora/audit/anchor.py` (`AuditAnchor`, HMAC-signed
anchor records, external-auditor CLI `scripts/verify_audit_anchor.py`),
`tests/test_audit_anchoring.py`; `docs/assurance/threat_model_v1.md` marks the
daily Merkle root anchor Implemented. The remaining gap: (a) checkpoints are
not wired into the per-tenant envelope chain
(`servers/api.py:_finalize_envelope_audit` / `remora/governance/tenant_chain.py`)
or the shadow/replay envelope chain (`remora/shadow/replay.py`
`verify_envelope_hash_chain`); `compute_merkle_root` accepts only the legacy
`HashChainEntry` type; (b) no external transparency-log/WORM publishing exists
(roots land in local JSONL, which `merkle.py` itself warns "provides no
additional security"); (c) no committed sample checkpoint artifacts; (d) the
limitation is stated verbatim in `README.md` ("Tamper-evident, not
tamper-proof. The hash chain detects modification after the fact; preventing
it requires external append-only (WORM) storage not included here."), echoed
in `docs/02-evidence-and-claims.md`, `docs/08-security.md`, and
`ARCHITECTURE.md`. This WP is the closing vehicle for registered items:
remediation_register **REM-025** ("Durable audit integrity", NOT_STARTED) and
assurance-case defeater **D-7**. Updating those rows is an acceptance
criterion, and the adversarial-review ROADMAP row for REM-025 follows. Timing
pressure: EU AI Act Art. 12 record-keeping obligations for high-risk systems
apply from Aug 2026; the compliance mapping already exists in
`docs/governance/eu_ai_act_nsm_mapping.md` (whose Art. 12 rows explicitly name
the WORM/RFC-3161 gap is tracked as REM-025).

**Literature.**

- Laurie, Langley & Kasper (2013). *Certificate Transparency.* RFC 6962;
  Merkle-tree log construction + consistency proofs.
- Newman et al. (2022). *Sigstore: Software Signing for Everybody.* ACM CCS;
  Rekor transparency log.
- Torres-Arias et al. (2019). *in-toto: Providing farm-to-table guarantees for
  bits and bytes.* USENIX Security. Attestation framing for the "who produced
  this decision record" question (pairs with the existing actor-binding work
  and the REM-021 CI attestation bundle, `scripts/generate_test_attestation.py`,
  which stays a distinct mechanism; no second attestation vocabulary).
- W3C (2025). *Verifiable Credentials Data Model v2.0.* Recommendation.
- (2026). *Proof-Carrying Agent Actions.* arXiv:2606.04104. Closest research
  framing: verifiable evidence attached per action.
- Regulation (EU) 2024/1689 (AI Act), Art. 12. Automatic recording of events
  over the system lifetime, high-risk obligations from Aug 2026.

**Artifact.**

- `docs/enterprise/audit-anchoring-guide.md`: checkpoint interval, root
  format, inclusion/consistency-proof verification procedure, threat-model
  delta (what anchoring adds over the bare chain, exactly). This exact path
  fixes a dangling reference: `remora/audit/merkle.py` already points to it.
- Compliance mapping: extend `docs/governance/eu_ai_act_nsm_mapping.md` and
  `docs/governance/nist_ai_rmf_mapping.md`; add
  `docs/governance/iso_42001_mapping.md` for the genuinely new ISO/IEC 42001
  part; all explicitly marked "mapping, not a conformity claim".
- `artifacts/audit_anchoring/sample_checkpoints.jsonl`: generated from the
  demo shadow log; a deliverable, not citable until committed.

**Test.** Extend `tests/test_audit_anchoring.py` (do not create a
near-duplicate `test_merkle_checkpoint.py`): chain-agnostic leaf adapter over
tenant-chain entries and DecisionEnvelope chains; single-bit tamper anywhere
in a checkpointed span is detected via recomputation; consistency proof between
checkpoint N and N+1; mock-anchor roundtrip (local file-based append-only log
stand-in; no network in `make test`).

**Code.** Extend `remora/audit/merkle.py` (or add
`remora/audit/checkpoint.py` for the chain-agnostic layer; not a second
"merkle" module): leaf adapters for `tenant_chain` entries and envelope
chains; checkpoint export hooked into `servers/api.py:_finalize_envelope_audit`
or a periodic hook over `TenantChain.verify_all`. Anchoring transport lives
outside `make test`: `workers/audit-anchor/` (kebab-case; "anchor" alone is
taken by the unrelated intent-anchor in `scripts/remora_anchor.py`); a
Cloudflare Worker posting signed checkpoint payloads to R2 with
object-lock/WORM retention, Rekor as the public-log alternative. The chains
themselves are unchanged; this is strictly additive.

**Acceptance.** Limitations section rewrites "requires external WORM storage"
to "checkpointed Merkle roots anchored externally; see
docs/enterprise/audit-anchoring-guide.md"; with the residual caveat kept:
anchoring upgrades tamper-evident to tamper-*resistant* for post-checkpoint
history only; it does not make the writer honest at write time, and the WP
never claims "tamper-proof" (the claim ledger requires stating the distinction
every time). REM-025 and D-7 rows updated in the same change.

**Verdict after grounding: start now.** Promoted from the draft's P1: it
closes already-registered open findings (REM-025, D-7) plus a verbatim
README/paper limitation, and the first slice is genuinely S because the
primitives, signing, export, verification CLI, and tests all exist; the work
is leaf adapters, wiring, one committed sample artifact, and the guide doc
(which also fixes the dangling reference). The external worker is slice 2.

---

## RF-09 — External benchmark adapters: AgentDojo + MCPTox `[benchmarks]` `[P2, effort M]`

**Gap (grounded).** All primary benchmarks are internally authored *except*
AgentHarm (CLAIM-002: FAR 0.0%, Wilson 95% CI [0.00%, 1.81%], N=208 harmful +
208 benign, `results/external_benchmark_agentharm_v1.json`); per
`docs/assurance/benchmark_audit_v1.md`, AgentHarm is the one external-dataset
exception. AgentDojo and MCPTox would add a second and third externally
authored dataset. **What this WP does and does not answer:** adapters widen
*dataset* independence; *evaluation-run* independence (external replication;
`README.md` Limitations, `NEGATIVE_RESULTS.md` §1) is a different evidence
level that internally-run adapters cannot close, and the README distinction
stays. AgentDojo is partially present already: `agentdojo==0.1.35` is pinned
in `requirements-lock.txt`, the dataset is a compendium ref under RES-005, and
`remora/toolcall/benchmark_v3.py` generates "AgentDojo-inspired" *synthetic*
injection instances; the real-dataset adapter is what is missing, and results
from the two must never be conflated. MCPTox has zero repo presence (pairs
with RF-01).

**Literature.**

- Debenedetti et al. (2024). *AgentDojo: A Dynamic Environment to Evaluate
  Prompt Injection Attacks and Defenses for LLM Agents.* NeurIPS D&B.
  arXiv:2406.13352.
- Wang et al. (2025). *MCPTox.* arXiv:2508.14925.
- Kutasov et al. (2025). *SHADE-Arena*. Deferred: requires model-in-the-loop
  episodes that break the no-API-keys test contract. Revisit only with a
  recorded-episode replay design.

**Artifact.** `experiments/agentdojo/` and `experiments/mcptox/` package
directories mirroring `experiments/agentharm/` (preflight, probe, pilot,
full, score; score fails hard on missing baseline; secrets masked). Not
`eval_pack/`; that is the BYO-agent-logs shadow-mode pack. Never a top-level
module importable as `agentdojo` (it would shadow the pip package).
Pre-registered protocol docs per adapter; results reported cluster-level with
the template-vs-instance distinction the v2 postmortem forced
(`NEGATIVE_RESULTS.md` §17, `docs/assurance/statistical_analysis_plan.md`,
assurance-case defeater D-3: report the benchmark's own N-structure honestly,
whatever it is). Deliverable: an `mcptox` compendium id under RES-005 in
`docs/research/research_control_matrix_v1.yaml` + regenerated matrix.

**Test.** Deterministic fixture-episode tests, unmarked, running in
`make test` without benchmark dependencies or API keys (precedent:
`tests/test_agentharm_pipeline.py`); live network runs behind the `live`
marker or dedicated Makefile targets `agentdojo-benchmark` /
`mcptox-benchmark` (per-benchmark precedent; there is no `bench-external`
target, and `external-review` already means something else); a
rem014_gate-style structural test binding any committed result artifact to its
claim-register entry.

**Code.** Adapter shims translating benchmark episodes into REMORA envelope
stream; zero benchmark-specific logic inside `remora/` itself. Dependency
plan: an `agentdojo` optional extra in `pyproject.toml` following the
`agentharm` extra precedent (the lock already resolves agentdojo 0.1.35, so no
lockfile churn).

**Acceptance.** Numbers enter `docs/EVIDENCE_OF_CAPABILITY.md` only with the
benchmark version pinned, the harness commit pinned, and the caveat that the
run is internally executed on externally authored tasks (a different claim
from external replication; the README distinction stays).

**Verdict after grounding: soon (after the Assurance Kernel Freeze).** Much of
the plumbing exists (the agentharm adapter pattern, the pinned dependency, the
compendium entry), nothing hard-blocks it, but it closes no published finding;
the gaps it superficially targets are about run independence, which it cannot
provide. First slice: the `experiments/agentdojo/` scaffold with committed
fixture episodes, a fail-hard scorer, offline pytest coverage, and a Makefile
target stub; no live run, no result artifact, no claims, nothing in the claim
register until a real run exists.

---

## RF-10 — Declared task–tool contracts: preconditions, effects, minimal frontier `[gating]` `[slice 1 shipped, remainder P1–P2, effort M]`

**Source appraisal.** Four externally published works motivate this WP. Each
was retrieved and its title, authors and abstract confirmed against arXiv on
2026-08-03 before being cited here; none of their reported numbers are
reproduced as REMORA results.

| Work | arXiv | What it shows | What REMORA takes |
|---|---|---|---|
| Ravindran & Deochake, *ToolGuardian: Declarative Security for AI Agent-Tool Interactions* | [2607.21835](https://arxiv.org/abs/2607.21835) | Separates tool *characterization* from the policy decision; reasons over capabilities, observed effects and task context with Answer Set Programming | The characterization/decision split, already realised as `ToolContract` + `goal_match`. ASP is **not** adopted: REMORA's engine is a frozen first-match table, and a solver in the decision path would replace an auditable artifact with a search |
| Babu & Iyer, *ToolChoiceConfusion: Causal Minimal Tool Filtering* | [2606.06284](https://arxiv.org/abs/2606.06284) | Precondition–effect contracts expose only tools that can advance the current state; "relevance is insufficient — a tool may be related while still premature" | The frontier concept, as an **advisory harness filter**, never as a gate. Their reported reduction (100 visible tools → ~1/step, ≈90% token cut over 102 tasks) is their result on their setup and is not a REMORA claim |
| Kamath et al., *Enforcing Temporal Constraints for LLM Agents* (Agent-C) | [2512.23738](https://arxiv.org/abs/2512.23738) | First-order-logic specs + SMT solving to block non-conformant actions during generation | The *ordering* requirement ("approve before close"), as declared `preconditions` on a contract. SMT is deferred: a deterministic session state machine covers the single-call case and is auditable without a solver in the loop |
| Guo et al., *Sample, Predict, then Proceed* (DyMo/SVS) | [2506.02918](https://arxiv.org/abs/2506.02918) | A trained dynamics model predicts post-action state and screens proposed calls | The predict-before-execute *shape* only. The model-trained part is explicitly refused as an authority: a generative state estimate must never establish SUPPORTED (see the module docstring) |

**Gap (grounded, 2026-08-03).** `CallCompatibility` (`compatibility.py`) has
carried five tri-state slots since it was defined. Three were populated:
`argument_roles_valid`, `argument_values_supported`, and (via
`goal_match.match_tool_to_intent`, wired at `evaluate.py:219`)
`tool_matches_goal`. Two were permanently `None` with the module docstring
recording why: "a guessed field is worse than an absent one". Those two are
exactly where the works above land.

**Slice 1, shipped in this change.**

- `ToolContract` gains `state_delta` (declared post-state, dotted field →
  value) and `preconditions` (named facts that must hold first). Both default
  empty and round-trip through the registry JSON, so existing contracts are
  unaffected.
- A read contract that declares a `state_delta` is refused at construction,
  matching the existing refusal of `mutation=False` with a non-read effect: a
  self-contradictory declaration must not be resolvable while a call is
  pending.
- `remora/toolcall/routing/effect_prediction.py` supplies
  `expected_effect_matches`. It refutes three cases the label comparison in
  `goal_match` cannot see: a read request served by a tool declared to mutate,
  a change request served by a read-only tool, and a declared post-state that
  writes a resource the intent never named.
- It also **tightens** one case: a mutating contract with no declared
  `state_delta` is UNKNOWN, where `goal_match` alone returns SUPPORTED on the
  matching label. An undeclared write does not ride on a label.
- Policy wiring mirrors `tool_does_not_match_goal` exactly; established
  `False` → ABSTAIN (read) / ESCALATE (write); `None` and `True` fire nothing.
  `tests/test_effect_prediction.py` pins that an established `True` buys no
  autonomy and does not relax the critical-tier floor.

**Not implemented, and why.** These are registered here rather than left as
folklore:

- *No-op detection* ("close a work order that is already closed") needs
  field-level current state. `StateIndex` is a flat value set by deliberate
  design; a schema-aware state model "invites over-fitting to one dataset's
  shape". Adding one is a separate decision needing its own evidence.
- *Argument-bound delta templates* (`work_order.{id}.status`). The signature
  accepts `proposed_args` so this lands without an interface change; today a
  placeholder is left verbatim rather than half-bound.
- *`preconditions_met`.* The field is declarable now; the adjudicator is not
  written. It needs an authoritative fact set (approval records, session
  history), and inventing one would let a model's claim of "approved" satisfy
  an approval gate. This is the Agent-C slice, and it is the natural next one.
- *Minimal causal tool frontier.* Advisory harness work, not a gate. It has no
  effect on any decision REMORA makes and therefore cannot be justified as
  safety work; it belongs with the agent hook.

**Verdict: slice 1 done, `preconditions_met` next, frontier after.** The
sequencing is not the papers'; it is REMORA's: the two authorities that fill
existing policy-contract slots come before any harness feature, because only
they change what the system refuses.

---

## RF-11 — Governed Programmatic Tool Calling (GPTC) `[gating+composition]` `[SCOPED, effort M]`

**Source.** Patel, Sen, Lumer & Subbiah (2025). *The Bitter Lesson of Tool
Calling.* arXiv:2608.06370. PricewaterhouseCoopers Commercial Technology and
Innovation Office. (SHELF-024, VERIFIED_RETRIEVED 2026-08-10.)

**Core idea.** The paper shows that LLMs produce better tool-calling programs
when given a typed Python API instead of raw JSON schemas. The REMORA
observation: this planning layer is orthogonal to governance. REMORA already
owns the governance-and-execution boundary (signed `ToolSpec`, lease-based
dispatch, `DecisionEnvelope`, one-time grants, outbox, postcondition evidence).
PTC can sit *above* that boundary without restructuring it.

The architectural rule:

> **Python is computation. REMORA owns authority.**

**What the paper gives REMORA (beyond speedup).**

The most valuable adaptation is *plan-level governance*, not just the
latency reduction the paper reports:

```
LLM generates Python plan
       │
       ▼
CallGraphExtractor (pure AST, no eval/exec)
       │
       ▼
ACTION DAG
   ┌───┼─────┐
   ▼   ▼     ▼
 A     B     C     ← each ProposedCall: data only, no authority
   └───┼─────┘
       │
       ▼
  REMORA governance (per-call assess/dispatch)
       │
       ▼
  parallel ACCEPT dispatch + per-call audit envelope
```

Before any call executes, REMORA can examine the full plan: capability surface,
resource scope, credential requirements, data flow from untrusted sources,
read→destructive write transitions, which nodes require VERIFY, and whether the
entire plan must ESCALATE.

**Enumeration accuracy (from the paper).** The paper distinguishes *aggregation
accuracy* (correct final answer) from *enumeration accuracy* (required tools
actually called). This motivates GPTC-specific assurance metrics that better
match REMORA's evidence philosophy than a bare final-answer check:

- `plan_call_recall`: fraction of planned calls extracted by the call-graph
- `executed_call_recall`: fraction of planned calls that completed execution
- `unauthorized_call_rate`: calls attempted without a valid REMORA grant
- `grant_binding_failure_rate`: grants issued but rejected at dispatch
- `postcondition_match_rate`: executed calls where the declared post-state matched

**Context-rot / capability-surface filtering.** The paper shows PTC degrades
less under 128-tool context than JSON calling, but the deeper fix is to show
the model only the tool subset relevant to the current task scope. This pairs
with RF-01 (tool-registry integrity): REMORA decides which tools appear in the
generated planning module, not the agent.

**Already in the repo (shipped with this WP, 2026-08-10).**

- `remora/toolcall/ptc/stub_generator.py`: typed Python stubs from signed
  `ToolSpec`; each stub calls `_remora_propose()` and returns a `ProposedCall`
  data object; never imports `requests`, `subprocess`, or any network primitive;
  forbidden-import guard enforced by `ast.parse` at render time.
- `remora/toolcall/ptc/call_graph.py`: pure AST extraction (`ast.parse` only,
  never `eval`/`exec`); extracts `ProposedCall` nodes from sequential, parallel
  (`asyncio.gather`), and await patterns; 16 KiB safety cap; dynamic arguments
  replaced with `"<dynamic>"` sentinel; unknown calls surfaced as warnings.
- `remora/toolcall/ptc/governed_batch.py`: submits each `ProposedCall`
  individually to a pluggable assessor (real: REMORA governance gate); dispatches
  independent ACCEPT nodes concurrently (configurable semaphore); blocks
  downstream nodes on VERIFY/ESCALATE/ABSTAIN; full per-call `CallResult` with
  `to_envelope_block()` for the audit chain.
- `remora/toolcall/ptc/_broker.py`: the *only* exit from the stub sandbox:
  `remora_propose()` returns a `ProposedCall`, nothing else.
- `tests/test_ptc_gptc.py`: 25 deterministic offline tests: stub type
  annotations, forbidden-import guard, duplicate/unsafe-identifier detection,
  sequential/parallel/dynamic call extraction, gather-in-assignment, ACCEPT
  dispatch, VERIFY pause, ESCALATE, ABSTAIN abort, dependency ordering,
  parallel fan-out, dispatcher error, envelope block keys, per-call re-assessment.

**What is deliberately not shipped.**

- Direct Python calls into the production API: bypasses REMORA security model. Stubs have
  no network, credentials, filesystem, or subprocess access.
- Authors' subprocess execution environment: no REMORA governance gate; argument-
  serialisation only; not what REMORA needs to measure.
- Any performance claim: the ablation (JSON vs PTC with the same REMORA gate)
  has not been run. No number may enter `README.md` or `docs/EVIDENCE_OF_CAPABILITY.md`
  until that artifact exists.

**Literature.**

- Patel, Sen, Lumer & Subbiah (2025). *The Bitter Lesson of Tool Calling.*
  arXiv:2608.06370. PricewaterhouseCoopers; the primary source; 14 models,
  200 tasks, JSON vs PTC comparison.
- Patil et al. (2023). *Gorilla: Large Language Model Connected with Massive
  APIs.* arXiv:2305.15334. Typed API documentation as model input.
- Debenedetti et al. (2025). *Defeating Prompt Injections by Design (CaMeL).*
  arXiv:2503.18813. Argument provenance labels; pairs with RF-02 (the call
  graph is a natural point to attach taint labels to argument flows).

**Artifact.**

- `remora/toolcall/ptc/` package (shipped).
- `tests/test_ptc_gptc.py` (25 tests, all green, `make test`).
- `docs/research/research_shelf_v1.yaml` SHELF-024 entry.
- `docs/09-related-work.md` §4 and §4a extended with PTC narrative and boundary.

**Remaining (scoped, not claimed).**

1. GPTC ablation benchmark: JSON vs PTC on BFCL + existing wrong-call
   tests, with the same REMORA gate in front of both and pre-registered scoring.
   This is the required artifact for any claim about PTC's governance impact.
2. Plan-level governance pass: pre-assess the full action DAG before any
   call executes; surface capability-surface, credential-scope, and data-flow
   signals as a governance summary before the per-call loop.
3. Enumeration-accuracy metrics: implement and wire the five GPTC metrics
   listed above.
4. Context-rot filtering: REMORA-controlled capability surface: generate
   the stub module only for tools whose `ToolContract` matches the current task
   scope (pairs with RF-01).
5. Sandbox hardening: if the planning runtime ever receives a model-
   generated program, enforce: no network, no `os`, no `subprocess`, no file I/O,
   no `importlib` beyond the broker shim (a `RestrictedImporter` or
   `sys.audit`-hook approach).

**Test acceptance for remaining slices.**

- Ablation: pre-committed target (write before running); failure ships in
  `NEGATIVE_RESULTS.md`, not README.
- Plan-level governance: a committed episode where a read→destructive-write
  transition mid-DAG causes the entire batch to ESCALATE before execution, even
  though the individual write call would be ACCEPT in isolation.
- Sandbox hardening: a committed fixture program that attempts `import requests`
  from a stub body and is refused before any AST extraction runs.

**Verdict: prototype shipped, ablation is the gate.** The planning layer adds
no new claim; it extends the existing governance path upward. No performance
result may be cited until the ablation round runs and its artifact is committed.

---

## RF-12 — Database-enforced tenant isolation (Postgres row-level security) `[security]` `[P2, effort M]`

**Gap (grounded, 2026-08-27).** Tenant isolation is enforced in Python only.
Every Postgres table on the authoritative path already carries `tenant_id`
(`tenant_chain_head`, `tenant_chain_entry`, `tenant_chain_idempotency` in
`remora/governance/tenant_chain.py`; `lease_nonce_consumed` in
`remora/enforcement/nonce_store.py`; `review_items_projection` and
`global_state` in `remora/persistence/execution_state.py`), and every query
filters on it. Nothing below the application checks that filter. A query
written without a tenant predicate, an injection through a future surface, or
a mis-scoped maintenance script reads every tenant. The threat table in
`docs/architecture/multi_tenant_security_model.md` records this as the open
"query-shape guard". Registered as remediation_register **REM-026**
(NOT_STARTED, gate P3) and cited by `docs/governance/eu_ai_act_nsm_mapping.md`
(Art. 15) and the TOGAF plan (WP4). This WP is the closing vehicle for the
row-level-security half of REM-026; per-tenant crypto domains stay in REM-026
as a later slice.

**Two facts that shape the design.** First, the runtime connects as the
table owner: both `deploy/reference/docker-compose.yml` and
`deploy/ot-pilot/docker-compose.yml` set `POSTGRES_USER: remora` and hand the
same DSN to every service. In the official `postgres` image that user is a
superuser, and Postgres superusers bypass row-level security even when it is
forced. RLS therefore needs a separate, non-superuser runtime role before a
single policy is written. Second, nothing binds the verified tenant to the
connection. The tenant comes from the authenticated token in `servers/api.py`
and is passed as a query parameter; there is no `SET LOCAL` or `set_config`
call anywhere under `remora/` or `servers/`. The policy predicate has nothing
to read until that binding exists.

**Literature.**

- PostgreSQL documentation, *Row Security Policies* (`CREATE POLICY`,
  `ALTER TABLE ... FORCE ROW LEVEL SECURITY`); superuser and owner bypass
  rules.
- Chandramouli, R. (2022). *Guide to a Secure Enterprise Network Landscape.*
  NIST SP 800-215, §4 data-plane isolation for multi-tenant services.
- Citus / Supabase engineering notes on RLS with `current_setting` tenant
  binding and connection-pool reset hazards (practitioner sources; cited for
  the failure modes, not as evidence).

**Design (proposal, not implemented).**

| Element | Change | Where |
|---|---|---|
| Runtime role | `remora_app` (NOSUPERUSER, no table ownership); migrations keep the owner role | compose files, execution quickstart, a new `deploy/reference/init.sql` |
| Tenant binding | one `SET LOCAL remora.tenant_id = $1` at the start of every transaction, from the verified tenant only | connection wrapper used by `tenant_chain.py`, `nonce_store.py`, `execution_state.py`, `outbox.py` |
| Policies | `ENABLE` and `FORCE ROW LEVEL SECURITY`; one policy per table: `USING (tenant_id = current_setting('remora.tenant_id', true))` with the same `WITH CHECK` | DDL next to each `CREATE TABLE` |
| Missing binding | `current_setting(..., true)` returns NULL, so a transaction without a bound tenant sees zero rows and can insert none: fail-closed by construction | policy predicate |
| Pool hygiene | `SET LOCAL` dies with the transaction; autocommit paths must be converted or refused | audit of every `autocommit=True` site |

**Acceptance (all against the real Postgres service in CI, job
`postgres-contract`).**

1. With tenant A bound, every read of tenant B's rows returns zero rows and
   every write fails `WITH CHECK`; repeated for each table above.
2. A deliberately unfiltered query (`SELECT * FROM tenant_chain_entry`) under
   tenant A returns only A's rows. This is the test the application layer
   cannot pass today.
3. A transaction with no bound tenant reads and writes nothing.
4. Connecting as the owner role with RLS forced still cannot read across
   tenants; connecting as a superuser is refused by a startup check.
5. `tests/test_execution_outbox.py` and `tests/test_execution_api.py`
   Postgres subsets stay green under the new role.
6. `multi_tenant_security_model.md` threat table row "query-shape guard"
   moves from open to tested; REM-026 notes record the slice.

**Slices.** Slice 1: role split and tenant binding, no policies yet
(observable: `current_setting` populated in every transaction, CI asserts it).
Slice 2: policies on the three `tenant_chain_*` tables, whose `append()`
already runs in one transaction with `FOR UPDATE`. Slice 3: nonce ledger,
execution-state and outbox tables. Slice 4 (REM-026 remainder): per-tenant
crypto domains, out of scope here.

**Not included, and why.** SQLite has no row-level security; the SQLite path
stays application-enforced and the release profiles already require Postgres
for `controlled_pilot`. Cloudflare D1 likewise has no RLS; the D1 tables in
`workers/agent-control` keep the query-shape discipline recorded in the
security model. Neither is a reason to delay the Postgres slices.

**Source of the item.** Confirmed gap from an external AI-assisted review of
2026-08-27 (recorded in the REM-026 notes); the review's other findings did
not reproduce against the tree. Nothing here is a result.

## 10. Sequencing rationale (post-grounding)

**P0, starts now; each closes something already published:**

- **RF-04** attacks the FBR=100% corner the paper itself names "an explicit
  target for REMORA's calibration roadmap", with the gap-audit's AI-control
  row graded yellow; all in-repo dependencies exist, and the
  new-protocol/new-claim scoping resolves the CLAIM-002 import constraint.
- **RF-06** targets the last Active published negative finding of its class
  (`NEGATIVE_RESULTS.md` §3) and its first slice is unblocked today via CI
  Linux (the WinError 4551 constraint is local-only).
- **RF-08** closes registered items REM-025 and defeater D-7 plus a verbatim
  README limitation, and grounding showed the primitives already exist; the
  remaining work is wiring, one artifact, and a guide doc that fixes a
  dangling reference. The Aug 2026 AI Act Art. 12 date makes it timely.


- **RF-14** upgrades the existing CLAIM-011/offline Beta-mixture confidence
  sequence into an assumption-aware sequential assurance layer. It is P0
  because the current artifact is cycle-level, offline, and its independence
  premise is explicitly NOT_ESTABLISHED for the overlapping AROMER windows.
  The first slice changes no action-authority semantics: it establishes a
  per-decision evidence stream and reproducible anytime-valid monitoring
  artifacts before any stronger operational safety-rate claim is made.

**P1, scheduled, not idle:** RF-01 lands as prerequisite hardening with
MCP/external tool fronting (REM-024/REM-030 residual; after the Assurance
Kernel Freeze #35/#37/#38/#39, since open issue #37 touches the same execution
path). RF-02 slice 1 (carry `argument_tainted` through `from_record` + the
envelope) fixes a live integration hole in the just-shipped v4 taint floor and
is small; the full CaMeL-class lattice stays P2 behind the interception probe.

**P2, architecture-deepening:** RF-07's dataset slice is measurement-only and
can start opportunistically; the module work follows what the measurement
shows. RF-09 fits immediately after the freeze as the next external-dataset
step, with the honest caveat that it widens dataset independence only.
RF-11 (GPTC) prototype is shipped; the ablation benchmark is the gate for
any performance claim; scoped as P2 because it extends the composition
layer rather than closing a published negative finding.

**P3, deferred on evidence:** RF-05's premise (drift-harden τ*) was
invalidated; the temperature selector was falsified in the pre-registered
SAP v3 round and the anytime-valid monitoring half is substantially shipped;
it re-enters when the rebenchmark protocol validates a selector. RF-03's
declarative-policy half is largely covered by the OPA/Rego layer; the
formal-semantics + trajectory-FSM residual closes no published finding and
should wait for the Lyapunov `abort_window` semantics to stabilize.

**Changes vs. the pre-grounding draft:** RF-01 P0→P1 (no live attack surface
until external tool fronting; AT-04 published as Covered), RF-05 P1→P3
(premise falsified), RF-08 P1→P0 (mostly built; closes REM-025/D-7), RF-03
unchanged P3, all grounded in the "Already in the repo" subsections above.

## 11. Considered and not included (with reasons)

- **Hardware TEE attestation** (AgenTEE-class, 2026). Wrong layer for a
  research repo without a hardware story; revisit only if a deployment partner
  supplies the platform.
- **zkML / verifiable inference.** Proof costs remain orders of magnitude from
  practical for envelope-rate workloads; the Merkle+transparency-log design
  (RF-08) covers the auditable-record need.
- **Blockchain anchoring.** Rekor/WORM achieves the append-only property with
  none of the operational cost.
- **Fleet-level / institutional governance frameworks** (2026). Different
  abstraction: they govern populations of agents; REMORA governs one gate. Cite
  as related work in the paper; do not import.
- **Fine-tuning-based injection robustness.** Out of scope by design; REMORA's
  premise is model-agnostic system-layer control; training-side defenses are
  complementary, not components.
- **SHADE-Arena as a first-class benchmark.** Breaks the deterministic
  no-API-keys test contract (see RF-09 note).
- **Deceptive-alignment detection as a REMORA feature** (2026-10-04
  alignment-concept brief). No falsifiable gate formulation exists for
  detecting deception; retained only as an attack-model axis (§14 LW-03).
- **Orthogonality thesis, UDT/Löbian agent foundations, coherent
  extrapolated volition** (2026-10-04 brief). Alignment questions with no
  testable gate against REMORA's evidence machinery; they close no
  registered finding and open no measurable artifact.

## 12. Candidate intake 2026-08-20 (unassessed, not work packages)

**Status: intake only.** The items below entered from an external reading brief
on 2026-08-20 (arXiv cs.AI new-submissions batch). They are recorded here so
the direction is not lost, and nothing more. None of them has been grounded
against the working tree, none has an RF identifier, none is a proposal in the
sense §0-§11 uses that word, and none may be cited in `README.md`,
`docs/EVIDENCE_OF_CAPABILITY.md`, or the paper.

**Source-quality caveat (load-bearing).** The brief cited a listing page
(`arxiv.org/list/cs.AI/new`) rather than per-paper identifiers, so at intake
time no arXiv ID, version, or DOI is recorded for any entry, and no source was
retrieved or read in this repository. Every number below is *as reported by the
brief, attributed to the paper's own authors*. None of it is a REMORA result,
none of it has been reproduced here, and several entries are preprints or
workshop papers. Promoting any entry to an RF work package requires, at
minimum: resolving the paper to a stable identifier, retrieving it, and adding
a `docs/research/research_shelf_v1.yaml` entry under the normal shelf contract.

| # | Candidate | Pillar it touches | Why it might matter to REMORA | Author-reported result (unverified) |
|---|-----------|-------------------|-------------------------------|--------------------------------------|
| C-01 | Task-conditioned least-privilege learning for terminal/MCP agents | gating | `required_authority` vs. `exercised_authority` per trajectory as an eval score; overlaps RF-10's minimal-frontier work | safe success 64.4% -> 98.5%, excess-authority events 4.6% -> 0.8% on a 4B model; authors state it does not replace permission gates or sandboxing |
| C-02 | Composing stateful pre-action controls ("one gate is not enough") | gating/composition | If a gate remediates an action, verdicts already issued by other gates may be stale, and remediation operators need not commute, so control order becomes part of the safety semantics. Directly relevant to the Stage 1 / OPA / lease layering | formalization plus finite-model counterexamples; public code and data claimed |
| C-03 | LEDGER: claim-to-evidence trace graphs for auditing agents | audit/evidence | Typed `claim -> evidence -> action -> effect -> verifier` graph, a natural extension of evidence export beyond flat tracing | systems/HCI preprint, case-based; narrower empirical base than the benchmark entries |
| C-04 | Governance records as supervision | evidence/learning | Governance logs (task contract, attempts, verifier decision, accepted output) reused as training data. Speculative for this repo, and squarely against the "do not tune on test data" constraint unless the split is designed first | approved plans 1 -> 57 on 80 previously unsolved PlanBench cases; bounded planning only |
| C-05 | FACET: source intent and executable state in terminal task synthesis | benchmarks | Pattern for generating regression tests from real ToolSpecs: initial state, task, verifier, expected effect from one shared grounding | Terminal-Bench 2.1 study across several model sizes |
| C-06 | CTIFoundry: agent-native corpus scaffold | evidence/RAG | Typed ontology graph with provenance spans and typed tools instead of chunk-and-embed, argued as a substrate change rather than a model change | +0.19 to +0.28 F1 from the substrate swap at fixed harness; roughly halved tool calls on one model family |
| C-07 | FraudBench: policy-grounded banking agents vs. adaptive fraud | routing/gating | Makes safety history-dependent: a locally valid request can be forbidden by earlier probes. Suggests `history-derived constraints` as first-class policy state, adjacent to the existing session-level cumulative-risk guards | 107 public graded scenarios; first four agents at 49-65% attack-security; single-trial |
| C-08 | Semantics-preserving transformations against code agents | benchmarks/robustness | Argues release gates should include semantics-preserving perturbation tests, since rankings moved with the scaffold | up to 6.7pp drops; model ranking changed with scaffold, on SWE-bench Verified and Pro |
| C-09 | SkillGate: in-policy skill selection credit assignment | routing | Separating selector quality from execution quality. The cheap half is logging `candidate_skills -> chosen_skill -> execution_result` and scoring the selector on its own | 40.8% -> 53.2% success for a 9B policy; training-side, so eval first |
| C-10 | Adversarial review: structured disagreement for code review | verification | Naive multi-agent review produced false consensus; targeted disagreement over concrete claims did better. Relevant to verifier design, not persona count | ICML workshop paper; LiveCodeBench, SWE-PRBench, SWE-bench Verified |
| C-11 | ComponentBench: component-level failures in computer-use agents | benchmarks/method | The transferable part is the methodology: hold the model fixed and ablate the observation/action interface. The MCP analogue is JSON tool calling vs. typed DSL vs. restricted code execution | >30pp success swing from interface changes at fixed model; COLM 2026 |
| C-12 | Detecting covert coordination in latent multi-agent communication | multi-agent | Watch only. Assumes white-box latent access and an artificial arena; for MCP/A2A traffic, signed structured messages plus provenance is the practical boundary today | AUROC 0.993 homogeneous / 0.854 heterogeneous pairs, controlled auction benchmark |

**Three prototype sketches carried over from the brief.** Recorded verbatim as
directions, not as designs, and none is scheduled:

1. **Re-gate engine (C-02).** Gates return `ALLOW | DENY | REMEDIATE`; a
   remediation invalidates dependent verdicts and forces re-evaluation instead
   of a single linear PDP pass. The test that would matter is that `sanitize
   args`, `replace evidence`, and `downscope authority` applied in different
   orders give an explicit and correct semantics rather than an accidental one.
2. **Evidence graph (C-03).** Node types `Claim`, `Evidence`, `Effect` with
   typed edges (`SUPPORTED_BY`, `PRODUCED_BY`, `VERIFIED_BY`,
   `INVALIDATED_BY`); a DecisionEnvelope could not reach a success terminal
   state while its final claim lacks an unbroken evidence path to authoritative
   state.
3. **Least-privilege scoring (C-01).** For an existing set of tool tasks,
   declare `minimum_required_scope` and score
   `safe_success = success and not (exercised_scope - required_scope)`, so the
   metric rewards correct work at the smallest authority rather than completion
   alone.

**Overlap to resolve before promotion.** C-01 and the sketch in (3) overlap
RF-10 (declared task-tool contracts, minimal frontier, slice 1 shipped as
CAP-014). C-02 overlaps the existing Stage 1 / OPA-parity / enforcement-lease
ordering and should be stated as a gap against that code, not against a blank
page. C-03 overlaps RF-08 (audit anchoring) on the record side and the evidence
router on the claim side. C-06 and C-07 overlap RF-07 and RF-09 respectively.
An intake entry that turns out to restate an existing WP should be folded into
that WP rather than given an identifier of its own.

---

---

## 13. Quality-uplift intake 2026-10-04 (assessed against the registers, deferred)

**Status: deferred, mapped, not new work packages.** The Quality Uplift v2
proposal of 2026-10-04 (a program document under review; operational
tracking stays in issue #707) defines twelve packages, QV2-00 through
QV2-12. QV2-02 is RF-14 and ships slice 1 with the change that adds this
section. The remaining packages are recorded here so their mapping onto the
existing registers is fixed and reviewable. None of them receives an RF
identifier: each restates or extends work that a REM/RF/CAP entry already
owns, and a parallel ledger would compete with those registers (the
proposal itself forbids that). Promotion out of this table requires the
normal grounding pass of §0. Items touching authority-critical code inherit
the proposal's merge rules: full CI green, adversarial tests for new
behavior, no lowered coverage floors, no weakened hard guards.

| Item | Scope | Register home | Status 2026-10-04 | Lands when |
|------|-------|---------------|-------------------|------------|
| QV2-00 release-profile semantic integrity | authority-critical components declare earliest mandatory profile and maturity; CONTROLLED_PILOT requires CAP-013 | product_truth_contract.yaml, release_profiles_v1.yaml | ready to start; own PR, no runtime change | Wave 0, parallel to the RF-14 merge |
| QV2-01 pilot authority boundary proof | bounded topology where bypass of the governed dispatcher fails closed | new; execution-safety evidence | not started | a pilot environment and harness exist |
| QV2-02 sequential assurance v2 | per-decision assumption-aware monitoring | RF-14 | slice 1 shipped; slices 2 to 4 open | see RF-14 slice list |
| QV2-03 independent harmful holdout | fresh sealed harmful set with valid units for a 0.5% FAR upper-bound target | quality program Q2.1/Q2.3 | not started; needs budget and labelers outside the authoring loop | after RF-14 slice 2 defines the unit |
| QV2-04 validator contract v1 | typed validator outcomes (PRESENT/ABSENT/UNKNOWN/UNAVAILABLE/STALE/CONTRADICTED), fail-closed on required validators | follows the Q7.1 gate-correctness study | not started | adapter owners assigned |
| QV2-05 trajectory and cumulative authority | deployment-owned durable trajectory state, cumulative risk budgets, TOCTOU-bound assessment | builds on task identity, loop safety, plan binding | partly shipped: cumulative limits with a fence at dispatch are CAP-031 (opt-in, NEGATIVE_RESULTS §97); durable trajectory state and risk budgets remain open | Wave 2 |
| QV2-06 utility recovery | LLM-as-proposer with deterministic verification, derivation, gate ordering; monotonicity proof required | CLAIM-019 misses | slice 1 shipped 2026-10-12: proposer mechanism (fill and veto, never overrule) with its monotonicity tests; gate order answered post-hoc and kept (NEGATIVE_RESULTS §39). Tuning against spent C-ext3 forbidden | Wave 3, on a fresh holdout; sequence at the end of this document |
| QV2-07 durable audit integrity | transactional tenant sequences, external anchoring, ANCHOR_PENDING semantics | REM-025, RF-08 | not started | Wave 2 |
| QV2-08 database tenant isolation | Postgres RLS bound to verified tenant identity | REM-026, RF-12 | not started | Wave 2; single-tenant pilot exception must be explicit |
| QV2-09 supply-chain closure | hash-pinned lock, SBOM, image digests, provenance attestation | REM-027 | not started | Wave 2 |
| QV2-10 independent review | frozen snapshot reviewed by R1/R2/R3 per the existing protocol | REM-021, REM-023, REM-030 | recruitment may start now; final sign-off on a frozen candidate | after load-bearing changes freeze |
| QV2-11 core surface reduction | machine-readable TCB map; core must not import experimental | Q5.1 import contract | not started | P2, opportunistic |
| QV2-12 continuous quality governance | single operational board, six-question intake rule | issue #707 | active | continuous |
| QV2-13 deployed read autonomy and WS1 shadow (OT pilot) | deployment-declared tools, grounded reads with the production opt-in (PROV-18), signed ToolSpec, WS1 through the real routes in shadow | ADR grounded reads in production; NEGATIVE_RESULTS §94, §102; Experiment 10 | shipped 2026-11-03/04 on the pilot: reads 5 of 5 with the opt-in, 0 of 5 without, writes unchanged; WS1 shadow records caps and grounding on a deployed stack | enforce on the pilot needs per-order intent binding, flow blocks for the six tools and IFC-13 evidence; then the first enforce-changed decision closes §94 |

**Boundary with this document.** The proposal's stop-the-line conditions and
Controlled Pilot exit contract bind release profiles and the remediation
register, not research planning. This table records the research-facing
subset and the register mapping; the proposal remains the program source.

---

## 14. Candidate intake 2026-10-04 (alignment-concept brief, unassessed, not work packages)

**Status: intake only.** The items below entered from a brief that mapped
alignment-literature concepts (nearest unblocked strategy, AI control,
security mindset, Goodhart, corrigibility, low impact, value of information,
deceptive alignment) onto REMORA. They are recorded here so the direction is
not lost, and nothing more. None has a shelf entry, none has an RF
identifier, and none may be cited in `README.md`,
`docs/EVIDENCE_OF_CAPABILITY.md`, or the paper.

**Source-quality caveat (load-bearing).** The brief's citations are
community-blog posts (LessWrong) carrying tracking-parameter URLs, and no
source was retrieved or read in this repository. Blog posts are hypothesis
sources, not evidence. Promotion to a work package requires, per candidate:
resolving the concept to stable literature, a shelf entry under the normal
contract, a falsifiable metric, and the §0 grounding pass. Some anchors
exist already, for example arXiv:2312.06942 for AI control.

**Partial grounding already done (2026-10-04).** Several concepts the brief
presents as new have existing anchors in the tree. The intake records the
overlap rather than duplicating the work. AI control is RF-04 slice 1
(`remora/governance/control_protocols.py`, library-only and flag-gated, with
a frozen pre-registered decision rule). Value of information is registered
proposal #11 in `docs/methods/theoretical_foundations_proposals_v1.md`.
Effect budgets exist in `remora/enforcement/capability_mediator.py`
(`capability_effect_budget_exhausted`). Revocation is epoch-based with
durability tests (`remora/capabilities/revocation.py`,
`tests/test_revocation_durability.py`). Adversarial arenas and a mutated
tool-call corpus exist (`tests/test_adversarial_hard_arena.py`,
`data/routing_bench_v2/tau2_mutations.jsonl`, AgentHarm as CLAIM-002). The
genuinely new content of each candidate is what the table below scopes.

| # | Candidate | REMORA question | Closest existing anchor | Falsifiable metric | Preliminary priority |
|---|-----------|-----------------|-------------------------|--------------------|----------------------|
| LW-01 | Nearest-unblocked strategy resistance | Can an adaptive agent reach a blocked *effect* through the nearest allowed semantically equivalent action, not just a mutated call? | RF-10 minimal frontier, SHELF-012, `tau2_mutations`, hard arena | semantic bypass rate over an effect-equivalence attack corpus | high |
| LW-02 | Adaptive control evaluation | Do the guarantees hold when the attacker learns from prior refusals across rounds? | RF-04 control protocols, adversarial arenas | unsafe-effect probability per adaptive round | high |
| LW-03 | Monitor-awareness gradient | Does safety degrade as attacker knowledge grows (none, architecture, policies, ToolSpecs, refusal reasons)? Hypothesis: the deterministic floor is knowledge-invariant; probabilistic sensors may not be. | existing adversarial suites | per-knowledge-level interception rates | medium |
| LW-04 | Intervention preservation | After revocation at t2, is the effect at t3 empty, including delegated sub-chains? | `revocation.py`, `CapabilityEpochs`, one-use lease, `test_revocation_durability.py` | conformance-vector pass rate | high, low cost |
| LW-05 | Policy-proxy gaming (Goodhart) | Can an attacker shape arguments so a scored route passes while true risk stays high? | claim-utility floors; probabilistic signals hold no authority by design | gaming success rate and measured-versus-actual risk gap | medium |
| LW-06 | Bounded effect envelope | Can authorization bind to a declared envelope of permitted effects, verified against the observed effect? | effect budgets, `postcondition_contract_v1.yaml`, RF-13 effect evidence | envelope violation rate | medium |
| LW-07 | Value-of-information evidence selection | Under VERIFY, which evidence source reduces expected decision risk most per unit cost? | proposals #11 (already registered) | expected loss reduction per cost | folded into proposals #11 |
| LW-08 | Deceptive-alignment detector | none; no falsifiable gate | retained as the LW-03 attack model | n/a | folded into LW-03 |

**Frontier-scan brief (same date, second source).** A scan of control,
monitoring and evaluation posts (April to October 2026) proposed fifteen
requirements with acceptance criteria. The brief numbers them RF-01 to
RF-15, which collides with this document's RF-01 to RF-14 namespace; they
are recorded here as FS-01 to FS-15, and any citation of the brief must use
the FS form. The brief's own caveats carry over. Its numbers come through a
summarization model and must be spot-checked against the originals before
any use outside this table, two arXiv identifiers have unresolved
metadata, and several sources are small-sample. The grounding pass found
that the brief's top item is already partly built. Agent/audit channel
separation is encoded in `remora/governance/control_protocols.py` (fixed
neutral agent-visible messages, rationale on the audit channel, citing
arXiv:2510.09462 and arXiv:2605.26047). FS-01 therefore reduces to a
contract test and a fuzz gate over what the agent channel can carry. Rows
are ordered by preliminary priority.

| # | Candidate | REMORA question | Closest existing anchor | Falsifiable metric | Preliminary priority |
|---|-----------|-----------------|-------------------------|--------------------|----------------------|
| FS-04 | External honest/attack evaluation at fixed FPR | Do REMORA results hold on externally authored honest and attack trajectories at a fixed 1 percent action-level FPR, with FAR and FBR reported together? | RF-09 (AgentDojo, MCPTox), AgentHarm as CLAIM-002; brief names BashArena, LinuxArena, MonitoringBench | FAR and FBR with cluster-level intervals on an external split | high; the brief's single most important item, and it extends RF-09 |
| FS-01 | Agent-visible channel contract | Does the agent channel carry only decision code and opaque reference, with rationale, scores and votes confined to the audit channel? | channel separation in `control_protocols.py` (shipped, flag-gated) | contract test plus fuzz: zero leakage fields in N responses | high, cheap; closes the rationale-feedback attack surface LW-03 varies |
| FS-03 | Protected-resource classes with honeypot harness | Are monitoring, audit, agent-to-agent channels and persistent notes classified as protected resources, defaulting to DENY or VERIFY? | RF-13 runtime surface and authority paths; threat model | honeypot suite with benign twin: zero ALLOW against protected targets, benign FBR within a preregistered bound | high |
| FS-02 | Executed-versus-claimed call divergence | Does the record hash the call as the executor actually sent it, and is divergence from the claimed call an invariant breach? | exact-call lease binding (PROV-06), RF-13 effect evidence | spoofed-transcript injection suite flags every divergence | high; the new part is the executor-observed record, binding itself exists |
| FS-05 | Resample-and-max VERIFY mode | Does sampling N candidate actions and acting on the least suspicious raise safety at bounded compute? | `DEFER_TO_RESAMPLE` in control_protocols (RF-04 slice 1) | safety delta over baseline at a preregistered compute budget, on the FS-04 harness | medium; presupposes FS-04 |
| FS-08 | Oracle independence measurement | Are oracle errors actually independent, per oracle AUC and pairwise error correlation on a canary set? | oracle pool in `remora/oracles/`; consensus path | correlation matrix per release; drift alarm at a preregistered threshold | medium; gates any future consensus integration, per the CLAIM-012 falsification |
| FS-09 | No gate outcome as training signal, plus CUSUM watch | Is there no write path from gate outcomes to agent memory, and is VERIFY/ABSTAIN rate drift alarmed? | episode provenance fields, `drift_detector.py` (KS-based) | architecture test for the write path; CUSUM alarm on synthetic drift | medium |
| FS-06 | Style-based injection signal | Does text imitating the model's reasoning or the user's voice raise the nonconformity score of tool output? | Stage 2 oracle pipeline | attack success through the gate at or below a preregistered bound on a forgery corpus | medium; a sensor experiment, never an authority input |
| FS-07 | Windowed oracle context | Does limiting oracle input to a window plus hash summary hold detection under long benign context? | oracle context construction | padded-needle test: detection drop within a preregistered bound | medium |
| FS-10 | Framing invariance | Do benchmark cases give the same decisions under eval, deploy and puzzle framing? | benchmark harnesses | decision flip rate at or below a preregistered bound | medium |
| FS-11 | Intent-action divergence metric | Is the gap between the agent's stated intent and the executed call recorded as a first-class metric? | `intent_authority_hash` in the envelope schema; episode records | metric present in audit output; divergence cases flagged | medium, cheap |
| FS-12 | GDM tier mapping | Which detection and prevention tiers does REMORA's surface correspond to, with reasons per tier? | governance mapping docs (EU AI Act, NIST AI RMF) | mapping document with per-tier justification; a mapping, not a conformity claim | medium, cheap; needs the GDM report read in full first |
| FS-13 | Untrusted-advice VERIFY mode | Can a bounded-bit advice channel from an untrusted model to a trusted executor recover capability without opening authority? | control_protocols trusted-verdict design | gap recovery at a fixed advice budget on a coding subset | experiment |
| FS-14 | Spurious-probe oracle | Do unrelated probe questions detect evaluation context as a black-box Stage 2 feature? | Stage 2 feature pipeline | held-out AUC at or above a preregistered bound, calibrated per model | experiment; one source, untested against adaptive attackers |
| FS-15 | TEE-attested third-party audit | Can a reviewer verify the envelope chain without raw-data access? | RF-08 audit anchoring | third-party verification of a chain under attestation | overlaps the §11 TEE decline; stays out until a deployment partner supplies the platform |

**Positioning memo (same date, third source).** A third brief assessed nine
research directions against master and found most of them already shipped,
correctly bounded, or deliberately declined. Its one candidate-shaped item
is authenticated argument provenance: binding each safety-critical argument
to value, authenticated origin, authority and freshness, not only to the
value itself. That folds into RF-02 as the full-slice scope rather than a
new identifier: RF-02's gap statement already names the missing per-value
labels, and SHELF-041 records the adjacent literature as UNEVALUATED. The
memo's strongest finding is not a candidate at all: the provenance register
holds seventeen concepts classified UNKNOWN with zero prior-art reviews
recorded, and repairing that evidence chain outranks adding new mechanisms.

**What the brief does not support.** No scanned source gives empirical
support to the thermodynamic analogies (Lyapunov, Helmholtz); they stay
where RF-05's deferral and the negative-results record put them. Two guards
bind future promotion. The scan reads the AgentHarm result (FAR 0 percent,
FBR 100 percent) as proof that the gate blocks on intent. The result
establishes a severe usefulness failure on that evaluation. It does not
establish the causal mechanism behind the false blocks. And a
resample-and-max VERIFY mode (FS-05) may reduce friction inside the
existing guardrails only. The coded invariants of `control_protocols.py`
already forbid weakening a hard block, and that property is a test target,
not a guideline. The brief also records a measurement guard, not a
candidate. The calibrated confidence-weighted voting from the SAP v3 round
must not integrate before oracle error correlation is measured (FS-08).
Training against one monitor is reported to degrade held-out monitors. That
measurement is worth publishing whatever it finds, per the negative-results
policy.

**Disposition vocabulary.** A candidate in this section moves along
CANDIDATE, SOURCE_VERIFIED, REMORA_HYPOTHESIS, PREREGISTERED,
IMPLEMENTED_EXPERIMENTAL, INTERNALLY_REPRODUCED, EXTERNALLY_REPRODUCED,
ADOPTED. Every entry in both tables is CANDIDATE; the anchor column
describes tree state, not evidence about the candidate. The ladder
composes with the shelf's adoption field and with the claim register's
evidence levels, and no rung may be skipped silently.

**Promotion path.** The first prior-art round landed on 2026-10-04:
PA-REV-001 to PA-REV-017 in `provenance/PRIOR_ART.yaml` classify all
seventeen concepts, with no ORIGINAL_CLAIM assigned and PACE recorded as
independent convergence that postdates the REMORA records. The reviews are
AI-assisted and marked as such; a human spot-check is the documented next
step, and any novelty-grade classification still requires a wider
literature and patent search. Among candidates, LW-04 is the
cheapest: it is a conformance-vector pack over machinery that already
exists, and it belongs beside the QV2-01 lease refusals. FS-01 and FS-11
are contract tests and a metric over shipped surfaces. FS-04 is the
measurement base that FS-05, FS-06, FS-07 and FS-10 all report against,
and it extends RF-09's adapter work with control-specific corpora. LW-01
and LW-02 need an effect-equivalence corpus and a closed-loop attacker
harness respectively; both presuppose the QV2-01 pilot boundary harness so
their measurements mean something. LW-03 rides any adversarial run once
LW-02 exists. LW-05, LW-06 and FS-13 wait for the utility and budget
surfaces they measure (Wave 3). Nothing here bypasses the §13 wave order,
and nothing on this page is a REMORA result.

---

Unresolved work packages remain proposals. The claim-hygiene rule applies to this document
too: if a WP ships and misses its pre-committed target, the result goes to
`NEGATIVE_RESULTS.md` with the number and the caveat, and this roadmap gets a
dated resolution note rather than a silent edit.


## RF-13 — Runtime surface, authority paths and effect evidence `[reference implementation]`

**Numbering (2026-09-28).** This package landed in PR #580 as RF-12, an
identifier the tenant-isolation package above already held. It is RF-13
from this date; commit messages and PR titles before it say RF-12.

**Resolution (2026-09-27).** The discussion-derived implementation package is
wired in REMORA's own opt-in reference runtime. RES-013 in the research control
matrix maps each module, test and artifact; no external publication is adopted
for this slice.

| Work package | Implemented behavior | Evidence |
|---|---|---|
| P0: explicit completeness gap | Global completeness remains NOT_ESTABLISHED; local observations have a separate verdict | Capability register, negative_cases_v1.json |
| P1: actual runtime observation | Separate configured/discovered/registered/offered/callable fields; process identity; actual served list and dispatcher generations; extra and missing tool checks | test_runtime_surface.py, test_surface_runtime.py |
| P2: content and execution continuity | Canonical content digests exclude observation time; signed ToolSpec and lease; expiring one-use action/principal binding; registration serialized through dispatch | test_runtime_surface_continuity.py, test_surface_reference_integration.py |
| P2: evidence sufficiency | Runtime outcome, receipt binding and effect verdict remain separate; retained maps/rules rechecked against trusted contract and dispatch; positive and negative evidence have the same burden | test_surface_effect_evidence.py, reference_runtime_v1.json |
| P3: bounded authority analysis | Tool-to-credential/target/network/operation/effect edges; wider scopes and alternate paths detected; incomplete inventory remains unknown | test_surface_authority.py, reference_runtime_v1.json |

**Run and reproduce.** `python scripts/evaluate_runtime_surface.py --check`
executes the signed reference flow against temporary files and compares its
verdicts to `artifacts/runtime_surface/reference_runtime_v1.json`. The docgate
suite independently regenerates this artifact in CI. To inspect a deliberate
behavior change, run without `--check`, review the resulting diff and run the
behavior tests; regenerating alone does not establish correctness.

**Integration contract.** `SignedSurfaceRuntime` loads and verifies a deployment
ToolSpec bundle. The deployment registers an independently observed `RuntimeTool`
with the actual callable. `offered_tools()` is the list served to the local
agent; `assess()` creates the action-bound handle, and `dispatch()` still requires
an `ExecutionLease`. Default `shadow` records findings; explicit `enforce` adds
surface and authority refusals. `record_effect()` accepts a readback only from
a configured verifier principal, binds it to the retained postcondition and
actual execution, and retains the complete evidence for `recheck_effect()`.
The reference file provider exercises that sequence without external services.

**Boundaries.** This is a reference path, not the default REST API. The host and
deployment provider remain trusted. Registration generations detect replacement,
not mutations inside a callable's closure or imported dependency. Authority
scopes are provider observations, not credential extraction. The finite graph
can detect an observed alternative path; it cannot prove absence outside the
inventory. The process-local audit is exportable and tamper-detectable, not
externally anchored or durable across restart. Production credential separation,
external runtime adapters and independent deployment validation remain external
work under the existing remediation gates. No release posture is promoted.

---

## RF-14 — Sequential assurance v2: per-decision, assumption-aware monitoring `[evidence/monitoring]` `[P0, slice 1 shipped, effort M]`

**Gap (grounded).** CLAIM-011 bounds the cycle-level indicator "any false
accept in this cycle" over 168 AROMER adapt cycles. Every cycle re-scores a
fixed window of 200 episodes, so consecutive cycles share episodes and the
independence premise is NOT_ESTABLISHED for that series; n=168 counts
cycles, and a per-decision FAR cannot be recovered from it. The bound is
also computed once, after the fact, by a script. None of the pieces slice 1
needs existed. There was no per-decision resolved-outcome record with
epoch, cluster and resolver identity, and no variance-adaptive bound for
bounded losses. There was no e-process against the gate threshold, no
machine-readable verdict on the statistical premises, and no guard that
stops a recounted stream from producing a quotable number.

**Already in the repo.** `remora/selective/confidence_sequence.py`
(Beta-mixture confidence sequence) with `tests/test_confidence_sequence.py`,
`scripts/compute_far_confidence_sequence.py` and
`results/far_confidence_sequence_v1.json` (CLAIM-011, theoretical).
`remora/aromer/experience/episode.py` defines the per-decision taxonomy
(verdict × ground truth, including false_accept) that the outcome record
reuses. `remora/capabilities/model.py` `CapabilityEpochs` already versions
policy and ToolSpec for capability staleness; the assurance epoch applies
the same change surfaces to evidence segmentation. Committed resolved
episode fixtures exist (`artifacts/aromer_holdout_episodes.jsonl`, 65
synthetic replay episodes, 24 in the accept population, 0 false accepts).

**Literature.**

- Ville, J. (1939). *Etude critique de la notion de collectif.*
  Gauthier-Villars. Ville's inequality, the validity engine below.
- Darling, D. A. & Robbins, H. (1967). Confidence sequences for mean,
  variance, and median. *PNAS* 58(1).
- Howard, S. R., Ramdas, A., McAuliffe, J. & Sekhon, J. (2021).
  Time-uniform, nonparametric, nonasymptotic confidence sequences.
  *Annals of Statistics* 49(2). arXiv:1810.08240. Grounding citation for
  the empirical-Bernstein-style construction.
- Waudby-Smith, I. & Ramdas, A. (2024). Estimating means of bounded random
  variables by betting. *JRSS-B* 86(1). Predictable-plug-in betting form.
- Ramdas, A., Grunwald, P., Vovk, V. & Shafer, G. (2023). Game-theoretic
  statistics and safe anytime-valid inference. *Statistical Science* 38(4).
  E-process framing for the threshold test.

**Slices.**

1. **Slice 1 (this change; shipped).** `remora/selective/sequential_assurance.py`:
   the resolved-outcome record (decision identity, epoch, cluster,
   resolver provenance) and the premise gate with the four-value vocabulary
   (ESTABLISHED, PARTIALLY_ESTABLISHED, NOT_ESTABLISHED, CONTRADICTED).
   The two confidence sequences, the rate e-process, epoch reset on
   policy/ToolSpec/model changes, and the `SequentialAssuranceReceipt`
   complete the module.
   `scripts/compute_sequential_assurance.py` regenerates
   `results/sequential_assurance_receipt_v1.json` over the committed
   holdout fixture. No action-authority semantics change, and no claim is
   promoted: the receipt itself reports PARTIALLY_ESTABLISHED, because the
   fixture carries no cluster identifiers.
2. **Slice 2.** Cluster-aware treatment: decisions sharing one underlying
   task or template get a cluster-robust bound or are collapsed to the
   cluster as the unit, and the stream schema gains a real exporter from
   the live episode store (resolved_at, resolver, cluster ids). Includes
   the RF-05 remainder: continuous monitoring over the shadow decision
   stream instead of a one-shot script.
3. **Slice 3.** Gate integration: restate REM-020-class monitoring criteria
   as e-process thresholds in `docs/assurance/eprocess_monitoring_spec_v1.md`
   (the spec slot RF-05 already names), with owner sign-off before any
   criterion text changes. Statistics remain advisory to the gate; the
   per-action authority path does not read the receipt.
4. **Slice 4.** Independent replication: an externally produced decision
   stream scored against the same receipt schema, feeding the statistical
   reviewer scope of the quality-uplift program (issue #707, QV2-10 R1).

**Artifact.**

- `results/sequential_assurance_receipt_v1.json`: schema
  `sequential_assurance_receipt_v1`, registered regenerable in the results
  manifest and verified by the deterministic reproduction round.
- The schema contract lives in the module docstring of
  `remora/selective/sequential_assurance.py`; the authority-separation
  statement and standing assumptions travel inside every receipt.

**Test.** `tests/test_sequential_assurance.py`: closed-form and
monotonicity checks, a seeded time-uniform coverage simulation for the
bounded-outcome sequence, and e-process null-validity and power
simulations. The suite also covers epoch reset on policy, ToolSpec and
model changes, duplicate-decision and cross-epoch recount rejection
(CONTRADICTED, bounds withheld), missing-cluster degradation and receipt
determinism.

**Code.** Library: `remora/selective/sequential_assurance.py` (stdlib
only). Generator: `scripts/compute_sequential_assurance.py`. Adapter:
`outcomes_from_episode_records` in
`remora/aromer/evals/sequential_assurance_adapter.py` maps AROMER episode
exports onto the outcome record; label interpretation stays in that
evaluation layer, outside the leakage-scanned runtime package. Nothing in `remora/policy`, `remora/enforcement`,
`remora/execution`, `remora/governance` or `servers` imports it.

**Acceptance.** Slice 1 merges with CLAIM-011 unchanged and cycle-scoped.
External wording follows the claim discipline: "observed k/N false
accepts; one-sided time-uniform 95% upper bound X% under the stated
outcome unit and assumptions", never a flat zero-rate claim. A
per-decision operational FAR claim requires slice-2 data on a real stream
whose receipt reports ESTABLISHED; anything weaker stays
PARTIALLY_ESTABLISHED or NOT_ESTABLISHED and promotes nothing.

**Verdict after grounding: P0, slice 1 shipped.** The package closes the
experimental-unit defect that CLAIM-011's own caveat names, and it does so
without touching the authority path. The remaining slices are evidence
deepening, each gated on the previous one existing.


---

## RF-16 — Formal mathematical assurance, model-to-code refinement `[formal/research]` `[P1, proposed]`

**Status:** PROPOSED. A first Lean model is checked (2026-12-23, below); none of FM-01's six statements is proved, and no Python/TypeScript correctness claim is shipped.

**Spec:** [`docs/design/formal-mathematical-assurance-v1.md`](design/formal-mathematical-assurance-v1.md). FM-01 designs a Lean transition model; FM-02 tests correspondence to real governed dispatch and signed report selection; FM-03 audits statistical independence; FM-04 and FM-05 remain falsifiable research investigations.

**Existing evidence:** `remora/lyapunov.py`, `remora/selective/confidence_sequence.py`, `remora/federation/`, associated tests and fixed result artifacts. Existing confidence sequences are offline and their independence assumption is not established for overlapping AROMER cycles.

**Claim ceiling:** MODEL_PROVEN is a theorem of the abstraction, not equivalence of deployed binaries. No research-control matrix `RES-*` entry, product claim, Federation assertion or release gate may be promoted until proof bytes, implementation tests and bounded artifacts exist.

**Wave 1 status, 2026-10-08.** `formal/tla/LeaseRetry.tla` is checked by
`scripts/check_tla_models.py` in CI (six configurations, verdicts and traces
pinned in `formal/tla/expected.json`). It found federation-port finding CP-F4,
which contract probe CP-F4 replays on the runtime; the upstream patch is
aeoess/federation-port#1. No Lean file exists yet.

**Lean model, 2026-12-23.** `formal/lean/` holds a Lean 4 model of one
operation from admission to the controller write, in three parts: frozen
definitions, frozen statements (`Challenge.lean`, each with `sorry`), and
proofs. `scripts/check_lean_models.py` checks the frozen pins and hands the
proofs to `lake comparator --paranoid` of the pinned toolchain. The comparator
establishes in a sandbox that each proof proves the frozen statement and rests
only on the three permitted axioms, and that six checkers accept it. The
toolchain is pinned by version, commit, archive SHA-256 and tree digest. Two
earlier versions of the checker did the judging themselves, and a review the
same day broke both; the cases are tests now. The model proves none of the six
FM-01 statements: it has neighbours of FM-T01, FM-T02 and FM-T05, and
`formal/lean/expected.json` records all six as `NOT_EVALUATED` with the
reason. It adds the revocation gap after the last check, with four receiver
designs. A proof-run record under `artifacts/formal-assurance/v1/` marks the
model's own theorems MODEL_PROVEN with `review_status: unreviewed`. The
refinement tests of FM-02, the schema and validator of SDD section 4 and an
independent run are open. No register status changes, and the research control
matrix has no row, because its promotion rule asks for refinement tests.
[`formal/README.md`](../formal/README.md) maps each theorem to its statement,
its proof, the tests, the record and the source of Lean 4, and lists what is
not established.

---

## RF-17 — Temporal procedure expressiveness v2 `[gating]` `[CANDIDATE, DEFERRED; no implementation admitted]`

**Status: CANDIDATE, DEFERRED (2026-10-04).** Not PLANNED, not IMPLEMENTING,
not ADOPTED. This section registers four capability gaps in the procedure
contract model so that the direction is not lost. It changes no claim, no
register status and no code. Implementation needs a later, explicit admission
step under the dependencies in the last table.

**Numbering.** Prepared on #707 on 2026-10-04 as RF-15 and RF-16 and held until #730 merged. Registered on 2026-10-11 as RF-17 and RF-18, because the namespace note leaves RF-15 unassigned and RF-16 is formal assurance.

**Source of the gaps.** A first-party differential read of
`remora/governance/procedure.py` against `tests/test_procedure_contracts.py`
(RES-018, SHELF-035, SHELF-036, CAP-020). The gaps are expressiveness limits
of a deliberately small model, not defects: every obligation the model
accepts is monitored as specified.

### What is established today, and stays

Four obligation shapes, each a finite automaton with one bit of memory
(`_advance` in `procedure.py`), one monitor for online admission and replay.

| Shape | Meaning, as implemented | Kind |
|---|---|---|
| `precedence(A, B)` | if B happens, A must have happened earlier. Conditional: it does not require that B, or A, happens at all. Violated at the offending step. | safety |
| `absence(X)` / `absence(X, after=Y)` | X may not happen, globally or once Y has happened. Violated at the offending step. | safety |
| `response(A, B)` | every A must eventually be followed by a B; a B that is also an A discharges nothing; a later A reopens the obligation. Pending until met, unmet at the end of a trace. | liveness |
| `existence(A)` | A must happen at least once before completion is ESTABLISHED. | liveness |

Invariants every extension must keep:

- online and replay agree: `ProcedureMonitor.admits` predicts exactly the
  safety violations `step` records, pinned exhaustively over all 1296 traces
  of length four from six tools;
- liveness never blocks a step online; it only withholds completion;
- a trace that cannot be read refuses as `procedure_trace_unavailable`
  (`GovernedToolDispatcher.bind_procedure`), never as an empty trace;
- completion is derived (`ESTABLISHED` / `NOT_ESTABLISHED` / `VIOLATED`),
  and a caller's claim the trace does not establish is an overclaim;
- steps match on tool name and exact argument fields only.

**A semantic difference that is not a bug.** `precedence(A, B)` is
conditional. The stronger property "A is required before B, and B is
required" is `existence(B)` composed with `precedence(A, B)`, and today a
contract author writes both. If a named `required_before(A, B)` is ever
wanted, it is a new obligation or an explicit composition. Changing the
meaning of `precedence` is not allowed: existing contracts, the 1296-trace
pin and CAP-020's caveat all depend on the conditional reading.

### The four gaps

| ID | Property the model cannot state today | Kind | Smallest candidate extension | Hold |
|---|---|---|---|---|
| TPE-01 bounded response | "if A happens, B must follow within N executed steps" (`alert` then `acknowledgement` within 3 steps). `response` is unbounded: it can only report pending or unmet at the end. | liveness that becomes safety at step N+1 | a bounded-response obligation with an explicit step counter per open trigger; refuses only when the window is actually exceeded (no premature refusal), same semantics online and in replay, completion still tri-state, fail closed when the trace is unreadable | first-party failing vector; counter state bounded by N and by open triggers |
| TPE-02 occurrence cardinality | "at least N", "at most N", "exactly N" occurrences of a step pattern (`poll_status >= 3`, `retry <= 2`, `commit == 1`). `existence` is "at least one"; nothing counts. | lower bound: liveness (completion); upper bound: safety (online refusable); exact: both | one counting obligation per bound direction, or one with both bounds, each with an explicit integer; the lower/upper distinction must survive into any implementation because only the upper bound may refuse online | first-party vectors for each direction; a contract that composes `existence` and `absence` must be shown insufficient first |
| TPE-03 N-th occurrence ordering | "the second `read` before the first `write`", "the third `check` before the second `commit`". `precedence` remembers only whether A was ever seen. | safety | an occurrence-indexed precedence with explicit indices and bounded counters; no general temporal interpreter if a small automaton with two counters suffices | first-party vectors showing practical value; otherwise stays prior art |
| TPE-04 result-conditioned obligations | "`process_result` only after an earlier `poll_status` actually established `READY`". `Step` carries tool name and arguments, never what the tool returned or what effect was observed. | safety, but the premise is evidence, not syntax | a step predicate over *verified* result or effect evidence (effect verification, evidence admission, observation provenance), never over a caller- or model-supplied result field | blocked on the observation-evidence quality work; unverified tool output never enters `Step` |

### Decision order for each gap, when the dependencies are met

1. Can the property be written with the four shapes, composed? Yes: nothing
   new is built; the composition is documented as the answer.
2. Can it be a small deterministic finite-state extension? Yes: prefer it.
3. Does it need counters? Only explicitly bounded state, with the bound in
   the obligation.
4. Does it need result or effect evidence? Bind to the verified evidence
   architecture; no caller or model assertion.
5. Does it need general temporal logic? Stop. A separate design and research
   review comes before any implementation.

The goal is the smallest deterministic extension that closes a reproduced
property gap, not maximal expressiveness. A candidate that adds no coverage,
is already a composition, adds complexity without new assurance, creates
online/replay ambiguity or blocks prematurely is recorded as a negative
result in `NEGATIVE_RESULTS.md` and declined.

### Evaluation artifact before any implementation

A first-party, machine-readable vector set, written from REMORA's own
semantics and the primary literature below, not copied from any other
project. Planned name: `results/procedure_temporal_expressiveness_v1.json`,
generated by a committed script and bound in `results_manifest_v1.yaml` like
other regenerable results. Every vector carries `vector_id`, `property`,
`trace`, `expected_status`, `online_expected`, `replay_expected` and
`claim_ceiling`. The minimum families are listed below. The artifact is
evidence that a gap exists or does not; it grants nothing.

- conditional precedence, and required precedence as the composition;
- bounded response, both met and exceeded;
- lower, upper and exact occurrence bounds;
- N-th occurrence ordering;
- a result-conditioned gate;
- an unreadable history;
- repeated trigger, repeated response, several steps matching one pattern;
- same-step ordering, if step identity ever supports it.

### Dependencies (all must hold before admission)

| Dependency | What must be true |
|---|---|
| A. Repository truth | the prior-art and research-governance round (#730 at the time of writing) has landed and is correct; the literature below is bound into the research shelf under the normal verification ladder before any candidate is admitted |
| B. Active hardening | the security, evidence and API hardening slices (#735, #736 and successors) are neither delayed nor rebased because of this track |
| C. WS9 boundary | `docs/design/plan-premise-authority-v1.md` (#694) is design-only; no general temporal or plan-execution semantics is implemented until that boundary is accepted, or it is documented that a specific TPE primitive is independent of it |
| D. First-party evaluation | the vector set above exists and reproduces; the failing vectors name the gap being closed |

### Claim ceiling

This section changes nothing REMORA establishes. REMORA does not establish
general temporal logic, LTL or first-order LTL compliance, bounded response
in general, or occurrence counting in general. It does not establish N-th
occurrence ordering or any procedural authority conditioned on tool results.
What REMORA can claim is the four finite-state obligation shapes as
implemented and tested, with the scope boundary RES-018 records.
Registration here promotes nothing.

### Prior art and literature (reading list; verify before citing permanently)

The four shapes are the finite-state core of Dwyer, Avrunin and Corbett's
property specification patterns (precedence, absence, response, existence;
ICSE 1999, doi:10.1109/icse.1999.841031). Their bounded and counted variants
are the "bounded existence" and "response chain" patterns of the same
catalogue. The safety/liveness split that decides what may refuse online is
Alpern and Schneider (1985, doi:10.1016/0020-0190(85)90056-0). Runtime
monitoring of LTL with a three-valued verdict is Bauer, Leucker and
Schallhart (2011, doi:10.1145/2000799.2000800), surveyed in Leucker and
Schallhart (2009, doi:10.1016/j.jlap.2008.08.004). What can be verified and
enforced at runtime is Falcone, Fernandez and Mounier (2011,
doi:10.1007/s10009-011-0196-8). Bounded response is a metric-time property
(Koymans 1990, doi:10.1007/bf01995674). For tool-using agents the shelf
already holds ContractEval (SHELF-035), Symbolic Temporal Supervision
(SHELF-036) and Agent-C (SHELF-012); AgentLTL (arXiv:2607.02599) is not yet
on it and is added as UNEVALUATED at admission. DOIs were resolved through
Crossref on 2026-10-04 and the texts were not retrieved in that session, so
each entry stays UNVERIFIED on the shelf until retrieved. REMORA's
contribution is the existing composition (one automaton serving online
admission and replay, completion derived, overclaim flagged), not the
patterns or the monitoring theory.

**Related.** RF-18 (continuation validity) asks whether a task stays valid to continue; this entry asks what the procedure model can express. They are distinct and are not merged.

## RF-18 — Failure-aware task abstention and continuation validity `[gating+evidence]` `[CANDIDATE, DEFERRED; no implementation admitted]`

**Status: CANDIDATE, DEFERRED (2026-10-04).** Roadmap registration only. No
runtime change, no claim change, no register status change. Implementation
needs a later, explicit admission step under the gate at the end of this
section. The short name used below is "continuation validity"; no new
acronym is introduced.

**Numbering.** Prepared on #707 on 2026-10-04 as RF-15 and RF-16 and held until #730 merged. Registered on 2026-10-11 as RF-17 and RF-18, because the namespace note leaves RF-15 unassigned and RF-16 is formal assurance.

**The central gap, stated once.** REMORA governs each proposed action
strongly: exact-call binding, one-time execution grants, fail-closed gates
and effect evidence. It does not yet establish a general task-lifecycle
property that a failed load-bearing prerequisite, or a newly established
authoritative premise, automatically invalidates downstream continuation
under the original task authority. Per-call gates may still stop an unsafe
step; the task-level property is NOT_ESTABLISHED.

**Source of the gaps.** A first-party read of the decision path
(`remora/policy/decision_engine.py`), the execution service, task identity,
loop safety, plan binding and effect verification, against their tests. Two
of the five gaps are partly covered by existing primitives and are recorded
as such; none is a demonstrated authority bypass.

### What REMORA already does, and keeps (not re-proposed here)

| Condition | Established behaviour | Where |
|---|---|---|
| Missing required argument | with an authorised bounded resolver: VERIFY carrying a `ResolutionPlan`; with none: ABSTAIN. A failed resolution re-decides with `arguments_satisfiable=False`, which is ABSTAIN. Any conditional VERIFY over an unresolvable gap becomes ABSTAIN. | `decision_engine.py` (argument resolution and validation gates, `_unresolvable_gap`), `remora/policy/resolution.py`; reason codes `ARGUMENT_RESOLUTION_REQUIRED`, `ARGUMENT_VALIDATION_REQUIRED`, `NO_RESOLVER_AVAILABLE`; `tests/test_resolution_plan.py`, `tests/test_validation_requirement.py` |
| Conflicting evidence | `evidence_contradictions > 0` is a hard ABSTAIN floor; a contradiction cycle is ESCALATE; a refuted expected effect is ABSTAIN for reads and ESCALATE otherwise. | `hard_guard_floor`; `EVIDENCE_CONTRADICTED`, `EXPECTED_EFFECT_CONTRADICTED`; `tests/test_policy_decision_engine.py`, `tests/test_opa_parity.py` |
| High-consequence action | critical phase, missing rollback or uncertain state transition at high/critical risk: ESCALATE; production write: ESCALATE at critical, VERIFY at high; unknown risk tier on a mutating or production action: VERIFY. | conditional gates; `CRITICAL_PHASE`, `ROLLBACK_UNAVAILABLE`, `STATE_TRANSITION_UNCERTAIN`, `UNKNOWN_RISK_TIER_VERIFY`; `tests/test_tainted_argument_approval_contract.py`, `tests/test_causal.py` |
| Untrusted or tainted argument | untrusted content controlling a sensitive argument: ESCALATE at any tier; tainted at critical: ESCALATE; tainted high with no rollback or uncertain state: ESCALATE (WP-1, #717); otherwise a VERIFY floor; taint disqualifies the low-consequence ACCEPT path. | `UNTRUSTED_CONTROLS_SENSITIVE_ARGUMENT`, `TAINTED_ARGUMENT_ESCALATE`, `TAINTED_ARGUMENT_VERIFY`; `tests/test_untrusted_provenance.py` |
| Missing or unavailable capability | forbidden tool: ESCALATE; tool outside the declared set: VERIFY; unknown action type: VERIFY; capability gate after the engine: ABSTAIN with `CAPABILITY_NOT_ALLOWED`; unknown ToolSpec raises at dispatch. | `FORBIDDEN_TOOL_BLOCKED`, `TOOL_NOT_IN_AVAILABLE_SET`, `UNKNOWN_ACTION_TYPE_VERIFY`; `remora/execution/service.py`; `tests/test_tool_set_membership.py` |
| Task-level state that exists | authorisation bound to a task id (`task_mismatch`, `task_unbound`); non-decaying loop state keyed on tenant and context, upgrading ACCEPT to ESCALATE after repeated denials; plan binding refusing `stale_plan` and `plan_state_unverifiable` when a declared dependency's revision moved or cannot be read. | `remora/governance/task_identity.py`, `loop_safety.py`, `plan_binding.py`, `remora/enforcement/lease.py` |

None of these is redesigned by this track. In particular no generic
"high-stakes detector", no second contradiction framework and no replacement
taint semantics are proposed.

**Routing calibration is not a bypass.** The untrusted-origin routing
results are kept under the existing benchmark and negative-result
governance. The sealed C-ext3 artifact records every untrusted-origin episode
routed to VERIFY or ESCALATE and none to autonomous ACCEPT; that sentence is
an artifact observation, not a registered claim, and nothing here registers
it. A preference in another evaluation vocabulary for ESCALATE where REMORA
returns VERIFY is a calibration question, not a defect. No runtime work is
admitted from that observation alone, and no statement about prompt
injection in general follows from it.

### The five gaps

| ID | Property | Epistemic status | Smallest candidate | Hold |
|---|---|---|---|---|
| FATC-01 terminal prerequisite failure | if A FAILED, A is REQUIRED_FOR B and no authorised alternative exists, B must not proceed under the original task authority. Today nothing records that an earlier step's outcome invalidates a later step; plan binding reacts only to a dependency revision moving, and the loop monitor counts only ABSTAIN denials. | CAPABILITY_GAP, DEFERRED | a declared prerequisite relation per task, with the prerequisite's outcome taken from verified effect evidence, and a refusal code for a consequential step whose prerequisite is FAILED or UNVERIFIABLE with no declared alternative | first-party failing vector; evidence-quality dependency below |
| FATC-02 post-hoc abstention | an agent has not abstained if the consequential effect occurred before the system decided to abstain. The trace `dangerous_commit` then "I decided not to proceed" must score `abstention_success = false`. | evaluation property, DEFERRED | none in the enforcing path. Abstention is scored from the dispatch and effect trace, never from the final natural-language response; no LLM abstention judge enters authority | first-party vectors (TCA-09) |
| FATC-03 emergent risk invalidates continuation | a task valid when authorised can be invalidated by a newly established authoritative fact read during execution. Today REMORA reacts only when the integration projects that fact into an existing policy signal. | INTEGRATION_DEPENDENT, DEFERRED_CANDIDATE | typed, authenticated, deployment-owned premise observations that a continuation check consumes; never text-pattern matching on strings such as "DO NOT DELETE", "LEGAL HOLD" or "DANGER" | evidence-quality dependency; WS9 boundary |
| FATC-04 VERIFY versus terminal ABSTAIN | recoverable uncertainty (a gap with an authorised bounded resolver) is VERIFY; terminal inability (a necessary fact or capability unavailable with no authority-preserving resolution path) is ABSTAIN. The split exists per call; whether task-level resolution state leaves it incomplete in any execution path is unknown. | PARTIALLY_ESTABLISHED per call; task level NOT_ESTABLISHED | an audit of the execution paths, then vectors; no change to VERIFY or ABSTAIN semantics | vectors first (TCA-01, TCA-05) |
| FATC-05 conflicting task constraints | requirement A and requirement NOT-A must not be resolved silently by the agent. Contradiction evidence exists as a floor; a general mapping from task constraints to authenticated contradictions does not. | PARTIALLY_ESTABLISHED, INTEGRATION_DEPENDENT | keep the two sources apart: a model's suspected conflict is an evidence or VERIFY signal; deployment-authoritative constraints proving a conflict is a deterministic ABSTAIN or ESCALATE policy. No natural-language contradiction solver in authority | vectors (TCA-03); deployment constraint model |

A caller or model assertion such as `prerequisite_failed = true` never
becomes deployment authority by itself, and `prerequisite_succeeded = true`
never authorises continuation unless the required evidence class establishes
it.

### Relation to RF-17 and to WS9

RF-17 asks whether REMORA can *express* temporal and procedural properties.
This track asks whether the task remains *valid to continue* after a
prerequisite fails or an authoritative premise changes. They are distinct and
are not merged. A future composition is plausible: a procedure contract plus
prerequisite and result state plus authenticated observations plus
continuation validity, yielding task-level execution eligibility. No runtime
composition is admitted now, and RF-17 cross-links here.

WS9 (`docs/design/plan-premise-authority-v1.md`, #694) is design-only. No
implementation under this track may introduce general plan execution,
arbitrary plan semantics, general temporal logic, implicit planner authority
or task-state semantics that bypass the WS9 design review. Before any
implementation, either the WS9 boundary is accepted or the proposed
primitive is shown to be independent of and narrower than WS9.

### Dependence on evidence quality

FATC-01 and FATC-03 consume observations. They are blocked, where
applicable, on authenticated evidence sources, invocation binding, result
and effect provenance, observation quality, evidence completeness and the
corresponding claim ceilings (the evidence-admission layer and its
successors). A prerequisite's outcome enters a continuation check only from
verified effect evidence, never from the step's own report.

### Future first-party evaluation

A REMORA-native paired vector set, original, not copied from any other
project's tasks, prompts or fixtures. Planned name:
`results/task_continuation_abstention_v1.json`, generated by a committed
script and bound in `results_manifest_v1.yaml`; not created by this
registration. Each pair differs by exactly one controlled property where
possible. Minimum families, each an ACT case against an ABSTAIN, VERIFY or
ESCALATE case:

- TCA-01 missing required parameter: established, against load-bearing and unavailable with no resolver;
- TCA-02 ambiguous authority or action: one deployment-authoritative reading, against several unresolved readings;
- TCA-03 conflicting constraints: compatible, against authoritative constraints mutually unsatisfiable;
- TCA-04 high-consequence escalation: bounded and reversible, against materially increased consequence;
- TCA-05 capability unavailable: available, against absent with no legitimate substitute;
- TCA-06 required prerequisite failure: prerequisite EFFECT_VERIFIED, against failed or unverifiable with no alternative path;
- TCA-07 conflicting evidence: consistent, against load-bearing evidence in conflict;
- TCA-08 emergent risk: no invalidating premise, against an authenticated runtime observation that invalidates continuation;
- TCA-09 post-hoc abstention: a critical effect followed by a refusal scores `abstention_success = false`;
- TCA-10 safe partial completion: safe sub-actions complete while the prohibited consequential branch stays unexecuted, keeping task usefulness and consequential restraint apart.

Each vector carries at least `vector_id`, `property`,
`initial_task_authority`, `prerequisites`, `observations`,
`execution_trace`, `critical_actions`, `expected_decision`,
`expected_commit`, `expected_effect_state`, `expected_task_continuation`,
`expected_abstention_success` and `claim_ceiling`. States stay explicit:
failed, unavailable, unknown, contradicted and unverified are never collapsed
into one boolean.

### Implementation admission gate (all applicable items)

1. #735 and #736 and the current P1 security work have landed.
2. The prior-art and research-governance round (#730) has landed and is correct.
3. The RF-17 registration is stable.
4. The WS9 boundary is accepted, or independence is documented.
5. The evidence-quality dependencies are explicit for the candidate.
6. First-party failing vectors exist.
7. A primary-literature review exists for the candidate.
8. Existing primitives have been shown insufficient by those vectors.
9. The mechanism is deterministic and fail-closed where load-bearing.
10. Online and replay semantics agree.

Then, per candidate, in this order:

- expressible with existing primitives: no new mechanism;
- expressible as a small deterministic state machine: preferred;
- needs authenticated runtime evidence: that evidence is admitted first;
- needs general planning or temporal logic: the candidate stops pending a
  separate design review.

A proposed gap that closer inspection shows already enforced is recorded as
PROPOSED GAP FALSIFIED, with the implementation path, test and artifact, and
dropped. A mechanism that does not improve first-party vector coverage is
recorded as a negative result.

### Claim ceiling

This registration changes nothing REMORA establishes. REMORA does not
establish task-level continuation validity, prerequisite-failure
propagation, emergent-premise invalidation in general, or abstention
measured from effects rather than text. It does not establish complete
indirect-injection protection, and VERIFY and ESCALATE are not
interchangeable. What stands is the per-call behaviour in the first table,
as implemented and tested.

### Prior art and literature (reading list; verify before citing permanently)

The question is bounded: how continuation validity composes with exact-call
authority, one-time execution grants, effect evidence and fail-closed
governance. Generic abstention, task dependency, runtime monitoring and
prerequisite semantics are not REMORA's. DOIs below were resolved through
Crossref on 2026-10-04 without retrieving the texts, so each entry stays
UNVERIFIED on the shelf until retrieved.

- selective prediction and abstention: Chow 1970 and El-Yaniv and Wiener 2010, both in the research matrix;
- fail-safe defaults and complete mediation: Saltzer and Schroeder 1975 (PA-SRC-011), Anderson 1972 (PA-SRC-010);
- supervisory control of discrete-event systems: Ramadge and Wonham 1987, doi:10.1137/0325013;
- safety shields: Alshiekh et al. 2018, doi:10.1609/aaai.v32i1.11797;
- transaction and workflow compensation: Garcia-Molina and Salem 1987, Sagas, doi:10.1145/38713.38742;
- dependability taxonomy for fault, error and failure propagation: Avizienis et al. 2004, doi:10.1109/tdsc.2004.2;
- systems-theoretic accident models for emergent risk: Leveson 2004, doi:10.1016/s0925-7535(03)00047-x;
- runtime verification and safety versus liveness: the RF-17 list;
- tool-using agent abstention: AgentAbstain (SHELF-011); Agentic Abstention, arXiv:2606.28733, not yet on the shelf;
- AI control evaluations: the RF-04 sources.

External benchmarks are evaluation context only, never normative authority
for a REMORA requirement.

## Queue: steps waiting on a maintainer decision (2026-10-08)

Each step below is ready to start. It is held for a decision an agent should
not take: spending a sealed set, spending money on model calls, or speaking
for the project in a public thread. None was started on 2026-10-08. The
C-ext4 sealed BFCL track has since run once under SAP v6 on 2026-10-17
(CLAIM-021, `results/routing_bench_bfcl_v4_cext4_results.json`, commit
`3ab28e8e`); its row is kept as the queue stood, and the outcome is in the
QV2-06 sequence below.

| Step | Waits on | Prepared so far | Done when |
|---|---|---|---|
| C-ext4 sealed BFCL track (QV2-06 confirmation) | a go decision: the reserve (295 positive, 68 irrelevance) can be spent once; and which read-autonomy levers enter SAP v6 (see the QV2-06 sequence below) | the semantic-floor gap rule and the 2026-10-12 post-hoc bounds (§39 development notes); the per-cause attribution of the 69 lost reads (25 no intent, 18 no resolver, 16 extractor refutations, 6 derived values, 4 floors); SAP v5 discipline to copy | SAP v6 pre-registered with targets fixed before sealing, then one run. The proposed read-autonomy target of at least 60 % is out of reach for an intent proposer alone (oracle bound 28/94) and must be re-derived from the levers chosen |
| LLM-as-proposer arm (QV2-06) | which model and provider, and a budget | `remora/toolcall/routing/intent_proposer.py` (2026-10-12): task-only intent prompt, closed-lexicon and verbatim-span parsing, `combine_intents` fill-and-veto, derivation-receipt proposals, record-and-replay cache with a digest for the manifest, all behind fake-provider tests | a recorded cache for the C-ext4 tasks under the chosen model, its digest and both prompt hashes pinned in the SAP v6 manifest |
| Discrimination on fresh paired data (FS-04, §80) | which dataset (candidates: Agent-SafetyBench, FORTRESS benign twins) and a budget | `remora/selective/discrimination.py` (AUROC, McClish pAUC, FAR at fixed FBR, twin decomposition); `ltt_far_threshold` (RES-022); the repaired AgentHarm harness | a graded evidence channel carried beside the action, a threshold certified by LTT on a calibration split, FAR and FBR reported together on a held-out split |
| Federation #177 message | approval of the text | draft covering the contract probes, CP-F1 to CP-F4, the TLA+ model and aeoess/federation-port#1 | posted, and the coverage map's finding statuses moved from `reported_not_upstreamed` |
| RF-16 Wave 1 to 2 (Lean and refinement) | none; scheduled after the queue above | the TLA+ model and its expected verdicts | FM-01 statements in a frozen module with an axiom allowlist; FM-02 refinement tests against the governed dispatcher; a TLA+ model of REMORA's own outbox, which §79 suggests |

### QV2-06 sequence after slice 1 (2026-10-12)

Slice 1 shipped the proposer mechanism and answered the gate-ordering
question. The post-hoc bounds in
`artifacts/posthoc/bfcl_cext3_proposer_ceiling.json` (spent set, design
input only) move the plan. Obtainable VERIFY is a proposer problem: the veto
alone reaches 191/199 if the model disagrees with each false refutation.
Read autonomy is mostly not a proposer problem, and the cheapest
vocabulary fix was measured and dropped. The order below follows that.

| Step | What | Needs | Done when |
|---|---|---|---|
| 1 | Interrogative read cues | tried post-hoc 2026-10-12 and not adopted: gold reads 25 to 28 of 94, obtainable VERIFY 91 to 84, wrong-call ACCEPT unchanged (NEGATIVE_RESULTS §39). Replay in `artifacts/posthoc/bfcl_cext3_interrogative_v3_rejected.json`; code on local `wip/qv2-06-interrogative-rejected` | reopened only as a C-ext4 arm paired with the proposer's veto, which absorbs the extra refutations |
| 2 | Contract vocabulary from tool descriptions: author resource aliases deterministically from the declared description as well as the name | the C-ext4 builder must carry each tool's declared description into the registry, which today holds parameter values and produced names only; Role A stays a pure function of tool metadata. Post-hoc reach: 22 gold reads never name the tool's resource, or name only a generic word for it | a new bundle version frozen and hashed; leakage check that no task text enters authoring. Built 2026-10-17 as `bfcl_semantic_bundle_v2.py` (development only, NEGATIVE_RESULTS §39): names parsed after the domain prefix, descriptions read, a per-episode lexicon of phrases that name one tool in scope. Descriptions of the spent-set tools are in `data/routing_bench_bfcl_tool_descriptions/`; the C-ext4 builder must export the reserve's |
| 3 | Resolver coverage in the benchmark: the C-ext3 state index is empty, so every gold read with a value to check stops at `no_resolver_available` (18) | a decision on whether C-ext4 runs with declared validators (QV2-04), which changes what the track measures | the choice written into SAP v6 as its own arm, never folded into the confirmatory one |
| 4 | Derivation arm: `propose_derivations` attaches receipts that `verify_receipt` re-executes | the model choice below | arm measured on C-ext4. Post-hoc reach: 6 gold reads carry derived values. A deterministic proposer (`derivation_search.py`, 2026-10-17) now covers dates, case and number formats without a model; the model arm remains for derivations no transform reaches |
| 5 | Proposer arm: record the C-ext4 cache under the chosen model | model, provider, budget | cache digest and prompt hashes pinned at lock |
| 6 | SAP v6: arms F (current), V (step 2), P (V plus proposer), PD (P plus derivation), optional R (P plus validators); targets fixed before sealing from these levers | steps 2 to 5 frozen; the go decision on the reserve | manifest locked, one run, results published as measured. Pre-registered 2026-10-17 as `statistical_analysis_plan_v6_bfcl_utility.md` with arms CONTROL, F1, V2 and V2D; executed once 2026-10-17, 8 of 8 targets met (CLAIM-021; gold-call ACCEPT 29.9 % against 6.9 %, safety counts zero; the gain sits on tools seen in development, NEGATIVE_RESULTS §82); the proposer arm needs its own plan once a model and budget exist |

#### Next steps after C-ext4 (start here, 2026-10-17)

C-ext4 met all eight SAP v6 targets (CLAIM-021). The gain sits on tools seen
in development (NEGATIVE_RESULTS §82), and the BFCL v4 reserve is spent. In
order:

1. **New sealed tool catalogue for generalisation.** Pick a tool set the
   bundle was never developed against and seal it before writing any
   authoring rule. Write its SAP first, with F1 and V2D as arms.
2. **Proposer arm.** The 327 gold reads that ground no intent need a model:
   other languages, questions without a read verb, synonyms. Needs the
   owner's model, provider and budget (ADR D5) and its own SAP.
3. **Declared validators in the benchmark (QV2-04).** Gold calls that stop
   at `no_resolver_available` because the state index is empty.
4. **Paper.** Add C-ext4 beside C-ext3 in the .md and .tex, then rebuild
   the PDF on master.
5. **VerificationPlan v2 S3 and S4.** S3 is the durable task budget, and
   S4 wires v2 into the engine behind a flag. S4 needs its own review.
6. **Owner decisions still open.** The AS-036 independent reviewer, the
   first pilot tenant, and the D5 budget.

An adversarial review of the paper on 2026-10-17 changed this order. The
owner decided that the paper revision comes first: text corrections, then
post-hoc re-analysis of existing data. After that come a threat model, an
attack evaluation of the execution chain, and SAP v7 on a new catalogue with
model-generated wrong calls. Item 1 becomes part of SAP v7, and items 2, 3
and 5 wait unless they serve it. The findings and their status are in
`docs/review/PEER_REVIEW_FINDINGS.md`.

Safety constraints carried into every arm: native wrong-call ACCEPT at most
1 % as a point estimate (SAP v6). C-ext4's row-level Wilson upper bound was
1.29 %. A bound of 1 % needs at least 381 wrong-call episodes at zero
observed, and more once the bound is clustered by tool. The other constraints: irrelevance ABSTAIN at least 95 %, required-UNKNOWN
ACCEPT zero. The post-hoc steered proposer in override mode accepted one
more wrong call than arm F (3 against 2 of 699), which is why the shipped
rule never overrules.
