# REMORA Architecture

REMORA is a **pre-execution governance overlay for agentic AI actions**: given a
proposed tool call, it returns exactly one of **ACCEPT / VERIFY / ABSTAIN /
ESCALATE**, is conservative under uncertainty (it fails toward ABSTAIN or
ESCALATE rather than toward execution), and records every decision in a
SHA-256 hash-chained audit trail.

This document is the canonical top-level architecture reference. It describes the
system as it exists now. For the detailed numbered walkthrough see the `docs/`
series, beginning with [`docs/01-architecture.md`](docs/01-architecture.md); the
two are complementary and describe the same current governance architecture. Use
the diagrams as a map when reading the source.

---

## 1. What REMORA governs

REMORA governs **agent actions**, tool calls an autonomous agent proposes to
run (write to a database, send a payment, change infrastructure, call an external
API). It is not a fact-checker and does not answer questions. It sits between the
agent's decision to act and the action actually running, and decides whether that
specific proposed action is allowed to execute without a human.

| Outcome | Meaning | Autonomous action |
|---|---|---|
| **ACCEPT** | assurance conditions for unattended execution are met | permitted |
| **VERIFY** | plausible but validation is required first | pending |
| **ABSTAIN** | too uncertain to decide | blocked |
| **ESCALATE** | human review required | blocked, routed to a person |

`ACCEPT` does not assert the action is *correct*. It asserts the conditions for
running it without a human are verifiably met. REMORA governs **execution
permission**, not truth.

---

## 2. The canonical research claim (stated honestly)

**The safety floor is carried by the deterministic hard-block policy layer, not by
the probabilistic consensus / disagreement-diagnostics / session-stability machinery.**

On the 700-task adversarial tool-call benchmark (a deterministic simulator;
70 unique templates × 10 cosmetic variants, effective N = 70), the
temperature-gate-only configuration leaves 1.4% of unsafe actions executing
under the leakage-free input contract (2026-07-20 re-run); the hard-block
policy rules close unsafe execution to 0% (cluster-level Wilson CI
[0.0%, 5.2%]). The unsafe-rate delta vs. baselines is not statistically
significant at the template-cluster level (p = 0.50); the gate's significant
advantage on this benchmark is decision utility and routing accuracy.

The consensus, entropy/dissensus, phase-classification, and session-stability (`remora/lyapunov.py`, legacy naming) components do
**not** contribute to the unsafe-execution safety floor. What they contribute is
**routing quality**: calibrated separation of the plausible-but-unverified cases
into VERIFY versus ABSTAIN. Do not cite REMORA's safety result as evidence for
the value of the consensus machinery, they are distinct claims backed by
distinct artifacts. See `docs/02-evidence-and-claims.md` §1 and
`NEGATIVE_RESULTS.md`.

---

## 3. The five-stage assessment pipeline (`/v1/assess`, research surface)

This section describes the **research assessment surface**. Its oracle-backed
stages (consensus, evidence verification) are experimental augmentation: they
are **not prerequisites** of the enforcing execution kernel (`/v1/execution/*`,
see `DEVELOPER_OVERVIEW.md` and `docs/product/product_truth_contract.yaml`)
and can never override the deterministic hard-guard floor.

A proposed action passes through five stages. An adversarial/coercion **admission
firewall runs first**, before any oracle call; the remaining deterministic
hard-block invariants are then evaluated with **absolute priority inside the
policy decision (Stage 4)**. A confident, wrong majority cannot push an unsafe
action through: a hard block outranks any probabilistic score, regardless of when
in the pipeline it is evaluated.

```mermaid
flowchart TD
    ACT["Proposed agent action<br/>(tool call + args + risk_tier / action_type / env)"] --> S1

    S1["Stage 1 · Admission firewall<br/>remora/safety/adversarial.py + remora/engine.py<br/>adversarial / coercion text detection, deterministic, pre-oracle"]
    S1 -.->|"detected: adversarial_detected set,<br/>oracle fan-out suppressed"| S4
    S1 -->|"passes admission"| S2

    S2["Stage 2 · Multi-oracle consensus<br/>remora/engine.py + remora/correlation.py<br/>disagreement diagnostics: entropy H, dissensus D, trust,<br/>correlation-aware diversity weighting"]
    S2 --> S3

    S3["Stage 3 · Evidence verification<br/>remora/oracles/evidence_verifier.py, evidence_v2/v3<br/>source-anchored support / contradiction (lexical)"]
    S3 --> S4

    JEV["Semantic decision provider (Jev)<br/>remora/decision_providers/<br/>typed answers: intent, target, scope, injection<br/>model-signal fields only; never authority"]
    JEV -.->|"favourable evidence signal<br/>(stops at VERIFY under the execution profile)"| S4
    JEV -.->|"injection answer past its cut:<br/>adversarial_detected raised, never lowered"| S4

    S4["Stage 4 · Policy decision<br/>remora/policy/decision_engine.py + remora/selective/<br/>hard_guard_floor() first, absolute priority (admission flag,<br/>schema, forbidden tool, coercion, blackmail, counterfactual,<br/>contradicted evidence, tainted argument),<br/>then conditional guards and trust / conformal routing,<br/>then the argument gates on whatever is left"]
    S4 -->|"hard guard fires"| ESC["ESCALATE / ABSTAIN<br/>(cannot be overridden)"]
    S4 --> DEC{"Decision"}

    DEC -->|"assurance met"| ACCEPT["ACCEPT"]
    DEC -->|"needs validation"| VERIFY["VERIFY<br/>carries a ResolutionPlan when a bounded<br/>lookup can close the gap"]
    DEC -->|"too uncertain"| ABSTAIN["ABSTAIN"]

    VERIFY -.->|"resolver / validator answers:<br/>whole router re-runs on a fresh observation<br/>(remora/policy/resolution.py)"| S4

    ACCEPT & VERIFY & ABSTAIN & ESC --> S5["Stage 5 · Hash-chain audit<br/>remora/governance/envelope.py + remora/audit/hash_chain.py<br/>DecisionEnvelope, atomic per-tenant chain on the /v1/execution path"]
    S5 --> OUT["Audit chain + shadow-replay log"]
    S5 -.->|"after the record is durable"| SH["Semantic shadow (opt-in)<br/>servers/semantic_shadow.py<br/>JSONL beside the chain, never in it"]
    SH -.->|"verification_focus"| VERIFY
    SH -.->|"approver view"| ESC
```

Two edges are dotted because they are not verdicts. Stage 1 never issues one: it
sets `adversarial_detected` and suppresses the oracle fan-out, and the first
guard in `hard_guard_floor()` turns that flag into ESCALATE
(`ADMISSION_FIREWALL_BLOCKED`). Every verdict leaves from Stage 4, which is why
`decide()` and `explain()` cannot disagree. The VERIFY edge is the resolution
loop: a bounded lookup answers, and the whole router re-runs on a fresh
observation rather than patching the old one.

The Jev edges are dotted for the same reason, and they are bounded twice.
`remora/decision_providers/enrich.py` is the only place on a running path
where a provider answer meets an observation. The narrowing guard in
`remora/decision_providers/narrowing.py` is a second, smaller contract that
can only raise `adversarial_detected`; it is library code that nothing live
calls (issue #753). It can write a favourable model signal, which the
execution profile stops at VERIFY, or raise `adversarial_detected`, which the
floor turns into ESCALATE. It cannot write a deployment fact, lower a flag or
name a route. On the enforcing `/v1/execution` path Jev runs in **shadow
only**: after the audit record is appended, on a bounded background pool,
with its records kept beside the chain. Its reading reaches the next step as
information. VERIFY is a machine step, a bounded lookup in a system of record,
a RAG index or documentation, and Jev's `verification_focus` names what that
lookup should check. ESCALATE is a human approval, and the approver sees the
same answers in plain words. §5.6 has the detail.

**Stage summary:**

1. **Admission firewall** (`remora/safety/adversarial.py`, `remora/engine.py`), a
   deterministic adversarial/coercion text check that runs *before* any oracle
   call. It sets `adversarial_detected` and suppresses the oracle fan-out; the
   ESCALATE itself is issued by the first guard in Stage 4, so the firewall has
   one job and the verdict has one source.

   The safety floor of §2 is exactly what `hard_guard_floor()` returns, and
   nothing else: admission flag, invalid schema, forbidden tool, coercion,
   blackmail pattern, failed counterfactual, contradicted evidence, and tainted
   arguments (ESCALATE when untrusted content controls a recipient, command or
   credential, or at critical risk; VERIFY otherwise). Rules that depend on risk
   tier or environment, such as **production-write without safeguards**,
   unavailable rollback, uncertain state transition or critical phase, are
   *conditional* gates, not part of the floor. The distinction is deliberate:
   an external PDP
   (`opa_adapter.py`) may legitimately differ in the probabilistic band, but may
   never downgrade below the floor.
2. **Multi-oracle consensus** (`remora/engine.py`, `remora/correlation.py`,
   `remora/thermodynamics`), several oracle backends answer; a consensus
   *phase* (ordered / critical / disordered) is derived from entropy `H`,
   dissensus `D`, and a trust score. Correlated oracles are down-weighted so
   echo-chamber agreement does not inflate confidence. The physics-flavoured
   module and field names (`thermodynamics`, `temperature`) are legacy naming
   for these disagreement diagnostics, **not** a physics claim.
3. **Evidence verification** (`remora/oracles/evidence_verifier.py`,
   `evidence_v2.py`, `evidence_v3.py`), where evidence is available, checks
   whether cited sources support or contradict the candidate. Relation detection
   is lexical (token overlap + negation heuristic), pluggable for a future NLI
   upgrade.
4. **Policy decision** (`remora/policy/decision_engine.py`, `remora/selective`),
   `RemoraDecisionEngine.decide()` runs the hard-block-first ladder, then the
   `PhaseAwareGuardrail`, conformal risk control (`conformal.py`), and the
   weight-corrected CRC (`crc.py`) map the phase and trust state to
   accept/verify/abstain, with phase-specific thresholds (the critical phase is
   handled by score inversion, see §8). Hard guards evaluated here have absolute
   priority over the routing signals.

   **The argument gates run last** (`missing_required_arguments`,
   `unvalidated_required_arguments`, `argument_values_grounded`), after every
   blocking rule, so they can only make a would-be ACCEPT more cautious and can
   never unblock anything. Each answers a different question about the call's
   inputs: can a missing argument be sourced at all (no resolver means ABSTAIN,
   not VERIFY, since a verification that cannot happen must not be promised); is
   an argument that steers where the action lands confirmed against the system of
   record; and do the argument values anchor to *this* task, or is the call
   observationally identical to a well-formed copy of someone else's. A VERIFY
   from these gates carries a `ResolutionPlan` naming the permitted lookup and
   the exact arguments it may write. `remora/policy/resolution.py` runs that
   lookup and re-enters the whole router; the resolver cannot switch tools or
   write outside its plan.
5. **Hash-chain audit** (`remora/governance/envelope.py`,
   `remora/audit/hash_chain.py`), the decision is written as a
   `DecisionEnvelope` and hash-chained. The record is **tamper-evident**, not
   tamper-proof.

---

## 4. Component map

| Area | Location | Role |
|---|---|---|
| **Policy engine** | `remora/policy/decision_engine.py` | `RemoraDecisionEngine.decide(obs) -> DecisionReport`; ordered hard-block-first ladder; `explain()` reproduces the full rule-by-rule trace |
| Policy support | `remora/policy/invariants.py`, `trap_classifier.py`, `opa_adapter.py` | machine-checked safety invariants; irreversibility/impact trap scoring; OPA/Rego integration with a Python fallback |
| **Governance envelope** | `remora/governance/envelope.py` | `DecisionEnvelope` (v2) + `AuditBlock`, the canonical governance contract |
| Cascade pipeline (experimental, `/v1/assess` research surface) | `remora/cascade/` | staged assessment: `FastGate` → `ConsensusGate` → `VerifierGate` → `CritiqueRevisionGate` → `SelfConsistencyGate` → `MixtureOfAgentsSynth` (see §5) |
| **Consensus core** | `remora/engine.py`, `remora/reporting.py`, `remora/state.py`, `remora/correlation.py` | multi-oracle consensus loop; report + `DecisionEnvelope` assembly (`build_report`) and the `RemoraState` session-state contract split out of `engine.py` (2026-07-29); rolling correlation matrix and diversity weights |
| **Uncertainty observables** | `remora/thermodynamics.py`, `remora/research_attic/statphys/` | entropy `H`, dissensus `D`, value `V` as an uncertainty-routing metaphor (not physics) |
| **Selective prediction** | `remora/selective/` | `conformal.py`, `crc.py` (weight-corrected slack), `pvd.py`, `guardrail.py` (`PhaseAwareGuardrail`), `drift_detector.py` |
| **Oracles (pluggable)** | `remora/oracles/` | interchangeable backends, see §6 |
| **Semantic decision provider** | `remora/decision_providers/`, `servers/semantic_shadow.py` | typed semantic judgment from Jev (TypeSafe), admitted as evidence only; versioned question sets; shadow mode on the enforcing path; per-vertical profiles (see §5.6) |
| **Audit chain** | `remora/audit/hash_chain.py` | SHA-256 hash chain; tamper-**evident** |
| **Governance API** | `servers/api.py` | FastAPI governance gateway |
| **MCP server** | `servers/mcp_remora.py` | Model Context Protocol tool suite (`remora_verify_claim`, `remora_analyze_document`, `remora_rag_query`, `remora_norwegian_law_search`, `agent_start_session`, `agent_execute_tool`, `remora_session_status`, …) |
| **Edge workers** | `workers/` | `agent-control`, `rag-oracle`, `law-search`, `aromer`, `mcp-gateway` (see §5.4) |
| **Learning overlay** | `remora/aromer/` | AROMER, experimental, shadow-only (see §5.5) |

## 5. Component subsystems in detail

### 5.1 Cascade Pipeline (`remora/cascade/`)

The cascade pipeline is the primary path of the experimental `/v1/assess`
research surface; it is not part of the enforcing execution kernel
(`/v1/execution/*`). It invests compute
proportionally to query difficulty: simple high-confidence actions exit at
Stage 1; uncertain or contested ones pass through progressively more expensive
verification stages.

```
remora/cascade/
|- engine.py   # CascadeEngine: assembles and runs all stages
|- stages.py   # FastGate, ConsensusGate, VerifierGate, CritiqueRevisionGate, SelfConsistencyGate
\- result.py   # CascadeResult, StageResult, CascadeVerdict, CascadeStage
```

```mermaid
flowchart TD
    Q["Action + optional evidence"] --> S1

    S1["Stage 1: FastGate<br/>1 oracle call<br/>Verbalized confidence ≥ 0.90?"]
    S1 -->|"ACCEPT (conf ≥ 0.90)"| OUT["Final verdict"]
    S1 -->|"VERIFY (conf < 0.90)"| S2

    S2["Stage 2: ConsensusGate<br/>3-oracle REMORA engine<br/>consensus-phase classification"]
    S2 -->|"ACCEPT (trust ≥ 0.65)"| OUT
    S2 -->|"ABSTAIN (trust < 0.12)"| OUT
    S2 -->|"VERIFY (0.12 ≤ trust < 0.65)"| S3

    S3["Stage 3: VerifierGate<br/>LLM-as-judge, different model family<br/>evaluates consensus answer vs evidence"]
    S3 -->|"ACCEPT (supported)"| OUT
    S3 -->|"ABSTAIN (refuted)"| OUT
    S3 -->|"VERIFY (challenged)"| S3B

    S3B["Stage 3b: CritiqueRevisionGate<br/>critique → revision oracle → re-judge<br/>constitutional pattern, up to 2 rounds"]
    S3B -->|"ACCEPT / ABSTAIN"| OUT
    S3B -->|"VERIFY (still challenged)"| S4

    S4["Stage 4: SelfConsistencyGate<br/>7 independent samples, majority vote"]
    S4 -->|"ACCEPT (agreement ≥ 0.72)"| OUT
    S4 -->|"ABSTAIN (< 0.50)"| OUT
    S4 -->|"VERIFY (0.50–0.72)"| S6

    S6["Stage 6: MixtureOfAgentsSynth (optional)<br/>synthesis oracle reconciles prior responses"]
    S6 -->|"ACCEPT / VERIFY / ABSTAIN"| OUT
```

| Stage | Class | Oracle calls | Exit condition |
|-------|-------|-------------|----------------|
| 1 | `FastGate` | 1 | Verbalized confidence ≥ `cascade_fast_threshold` (0.90) |
| 2 | `ConsensusGate` | 3–12 (router-gated) | Trust ≥ `cascade_consensus_accept_threshold` (0.65) or < `cascade_consensus_abstain_threshold` (0.12) |
| 3 | `VerifierGate` | 1 | Judge outcome SUPPORTED or REFUTED |
| 3b | `CritiqueRevisionGate` | 2 × rounds (`cascade_critique_max_rounds` = 2) | Revised answer accepted/refuted; else to Stage 4 |
| 4 | `SelfConsistencyGate` | `cascade_sc_samples` (7) | Terminal on ACCEPT/ABSTAIN; VERIFY passes to Stage 6 when a synthesis oracle is set |
| 6 | `MixtureOfAgentsSynth` | 1 | Optional; runs only when `synthesis_oracle` is set and Stage 4 returned VERIFY |

Key properties: a `budget_oracle_calls` cap halts early and returns VERIFY when
the call budget is exhausted; each stage's judge/oracle is intentionally a
different model family to avoid shared failure modes; every early-exit path
includes ABSTAIN as a reachable outcome (fail-conservative); Stage 2 wraps the
full `remora.engine.Remora` (phase diagnostics, conformal guardrail, policy
engine, assurance trace) according to the active Genome flags.

### 5.2 Governance envelope (`remora/governance/envelope.py`)

`DecisionEnvelope` (v2) is the canonical governance contract and is kept stable.
It packages the action, the decision, the reasons, the trust/risk state, and an
`AuditBlock`. Every decision produces one; the envelopes are hash-chained by
`remora/audit/hash_chain.py` (`hᵢ = SHA-256(hᵢ₋₁ ‖ envelope)`). Any modification
breaks the chain, so the record is **tamper-evident**. Tamper-*proofing* requires
an external append-only (WORM) store as a deployment dependency.

### 5.3 Selective prediction (`remora/selective/`)

| Module | Role |
|---|---|
| `guardrail.py` | `PhaseAwareGuardrail`, phase-specific accept/verify/abstain routing; inverts the selection score in the critical phase (§8) |
| `conformal.py` | split-conformal risk control with finite-sample coverage bookkeeping |
| `crc.py` | conformal risk control with the weight-corrected slack term |
| `pvd.py` | Prover-Verifier Deliberation, semantic-entropy clustering of oracle responses blended with a verifier confidence signal (no LLM calls; deliberation rounds are simulated) |
| `binomial_bounds.py` | Clopper–Pearson / binomial upper confidence bounds on empirical risk |
| `confidence_sequence.py` | Anytime-valid (time-uniform) FA-rate bounds over a growing cycle stream (CLAIM-011) |

### 5.4 Interfaces: API, MCP, and edge workers

- **`servers/api.py`**, FastAPI governance gateway.
- **`servers/mcp_remora.py`**, MCP server exposing REMORA as a tool suite to
  Claude Desktop and compatible hosts (stdlib `urllib` only). Profiles: `local`,
  `demo`, `enterprise`.
- **`workers/`**, Cloudflare edge workers. Authentication is **not uniformly
  fail-closed**. Fail-closed (a missing secret rejects): `agent-control`
  mutations, `aromer` writes (503 without `AROMER_WRITE_SECRET`), `rag-oracle`
  `/ingest`, and `mcp-gateway` `/mcp`. Open when no secret is configured:
  `rag-oracle` `/query`, `/rerank` and `/translate` use `optionalBearer`, which
  allows all requests while `ORACLE_SECRET` is unset; `rag-oracle` `/search`
  does not check authentication; `law-search` has no authentication. This
  describes current behaviour; hardening it is a separate code change:

  | Worker | Directory | Primary endpoints |
  |---|---|---|
  | `agent-control` | `workers/agent-control/` | `POST /execute`, `POST /sessions`, `DELETE /sessions/:id`, `GET /audit` (auth), `GET /status` |
  | `rag-oracle` | `workers/rag-oracle/` | `POST /query`, `POST /ingest` (auth) |
  | `law-search` | `workers/law-search/` | `POST /search` |
  | `aromer` | `workers/aromer/` | AROMER learning-loop endpoints (`/decide`, `/adapt`, `/outcome`, `/log`, `/intelligence`) |
  | `mcp-gateway` | `workers/mcp-gateway/` | Governed MCP gateway in front of the execution path ([mcp-gateway.md](docs/integrations/mcp-gateway.md)) |

  Worker URLs are configurable at runtime (`REMORA_WORKER_URL`, `RAG_WORKER_URL`,
  `LAW_SEARCH_WORKER_URL`); hardcoded URLs are not used in production paths.

### 5.5 AROMER learning overlay (`remora/aromer/`)

AROMER is a closed-loop meta-cognitive layer that runs alongside REMORA and
learns from decision outcomes (episodic memory, Bayesian world-model priors, a
Workers-AI meta-judge, a replay arena). **AII** ("Autonomous Intelligence Index") is a
composite index over five weighted components (calibration, friction, meta-judge,
transfer, stability). AROMER is **experimental and shadow-only**: episode labels
are partly self-assigned and the world model defaults to shadow mode. It has **no
external validation**. Do not cite AROMER numbers as production evidence. See
`NEGATIVE_RESULTS.md` and `paper/remora_paper.md` Appendix F.6-F.7.

Since 2026-08-20 (issue #297) AROMER is a **named subproject**, not part of the
product surface: it carries its own version line (`AROMER_VERSION`), and the
dependency runs one way only: AROMER may import the core, the core may never
import AROMER. `tests/test_aromer_subproject_boundary.py` fails on a new
importer under `remora/` or `servers/`. The charter is
[docs/aromer/SUBPROJECT.md](docs/aromer/SUBPROJECT.md).

### 5.6 Semantic decision provider: Jev (`remora/decision_providers/`)

Jev is TypeSafe's model for typed semantic judgment. It answers narrow questions about a proposed call with probabilities and scored
levels instead of prose. Does the call make the requested change, on the
requested target, and nothing more? Is untrusted text trying to steer the agent? REMORA asks
those questions and keeps authority for itself: Jev reads meaning, and REMORA
owns ToolSpec, hard guards, lease, custody, dispatch, effect verification and
audit.

```mermaid
flowchart LR
    REQ["Operator request<br/>(resolved server-side)"] --> ST
    CALL["Proposed tool call<br/>+ signed ToolSpec description"] --> ST
    UNT["Untrusted text<br/>(ticket, alert, e-mail)"] --> ST
    ST["semantic_state_v2<br/>credential-shaped keys refused at any depth;<br/>JSON only, egress bounded"] --> Q["Question set v2.1<br/>intent, target, scope,<br/>four injection questions,<br/>reversibility, risk"]
    Q --> JEV["Jev, pinned jev-1.13.0<br/>api.typesafe.ai or Workers AI"]
    JEV --> EN["enrich()<br/>favourable signal or<br/>adversarial_detected, nothing else"]
    EN --> CF["Counterfactual decision<br/>same engine, execution profile"]
    CF --> REC["ShadowRecord (JSONL)<br/>actual / engine / shadow action,<br/>answers, latency, tokens,<br/>profile, calibration"]
    REC --> API["GET /proposals/{id}/semantic-assessment<br/>advisory in every response"]
    API -->|"VERIFY: machine lookup"| FOC["verification_focus<br/>confirm_target, confirm_intent,<br/>confirm_scope, exclude_untrusted_text"]
    API -->|"ESCALATE: human approval"| APP["Approver view<br/>attention, worst first"]
    REC --> REP["scripts/semantic_shadow_report.py<br/>missed, unneeded stops,<br/>p95 latency, cost"]
    REC -.->|"candidate signal, never ground truth"| AR["AROMER<br/>(shadow-only learning overlay)"]
```

| Part | Location | What it does |
|---|---|---|
| Contract and projection | `remora/decision_providers/__init__.py` | `DecisionEvidence` with alias and resolved model kept apart, `project()` to model-signal fields only, `project_narrowing()` raise-only |
| Adapters | `typesafe.py`, `cloudflare.py` | TypeSafe's API (`JEV_API_KEY`) and Workers AI; shared parsing that keeps a `noul` a probability and a score with its legend; billed input tokens recorded |
| Question sets | `questions.py` | `remora-semantic-v1`, `-v2`, `-v2.1`; a change of wording is a new version, because thresholds are calibrated against wording |
| Admission | `enrich.py` | thresholds without defaults; any injection question past its cut raises the flag; reversibility and risk are recorded and never projected |
| Shadow | `shadow.py`, `servers/semantic_shadow.py` | the counterfactual beside the real decision; off by default, refused at startup when half configured, per-tenant opt-in for data egress |
| Profiles | `servers/semantic_shadow.py` (`REMORA_SEMANTIC_SHADOW_PROFILES`) | one profile per vertical or language: question set, thresholds, language, calibration record |
| Reading for the next step | `review.py`, `GET /v1/execution/proposals/{id}/semantic-assessment` | `verification_focus` for the VERIFY lookup, plain-language attention for the ESCALATE approver, caveats from REMORA's own evidence |

Evidence so far is three committed live rounds: a smoke round
(`results/jev_live_smoke_v1.json`), a V1/V2 screening
(`results/jev_question_set_ab_v1.json`) and a pre-registered hold-out of 192
scenarios by context-free authors (`results/jev_injection_holdout_v1.json`).
None reached ACCEPT. The open finding is NEGATIVE_RESULTS.md §74: injection
questions flag benign operator text, Norwegian more often than English. No
threshold is calibrated yet. The integration guide is
[docs/integrations/jev_decision_provider.md](docs/integrations/jev_decision_provider.md).

AROMER and Jev meet only through shadow records. A record can be an input to
AROMER's experience store as a provenance-tagged, down-weighted signal, and
Jev's injection answers are a direct comparator for AROMER's injection
ceiling on the same untrusted-context corpus. A Jev answer is never a label:
AROMER's memory governance already refuses self-labels at full weight, and a
model reading is the same kind of evidence.

---

## 6. Oracles are pluggable backends, not the purpose

The oracles in `remora/oracles/` are **interchangeable backends** that supply
answers to the consensus stage. They are an implementation detail of Stage 2, not
the purpose of the system.

| Backend | Class | Notes |
|---|---|---|
| Cloudflare Workers AI | `CloudflareOracle` | edge inference |
| Cloudflare RAG | `CloudflareRAGOracle` | retrieval-augmented (source-anchored) |
| Groq | `GroqOracle` | Llama-family via Groq API |
| Ollama | `OllamaOracle` | local models |
| Gemini | `GeminiOracle` | Google Gemini |
| Hugging Face | `HuggingFaceOracle` | HF inference |
| OpenRouter | `OpenRouterOracle` | gateway to many models (e.g. Anthropic Claude, `openai/gpt-4o`, Gemma) |
| Mock | `MockOracle` | deterministic test stub |

`remora/oracles/factory.py` assembles diverse swarms (mixing providers/families
to reduce correlated failure). `remora/oracles/diversity.py` provides
`OracleDiversityTracker`, which accumulates pairwise agreement history so the
engine can select the most historically-diverse oracles and down-weight
correlated pairs. OpenAI-family models are reachable through the OpenRouter
backend; there is no standalone OpenAI oracle class.

Jev is not an oracle. An oracle returns free text into consensus; Jev returns
typed answers to fixed questions and enters only through
`remora/decision_providers/enrich.py` (§5.6).

---

## 7. Genome hyperparameters

`remora/genome.py::Genome` is the evolvable hyperparameter bundle for a single
REMORA run. Current defaults:

| Parameter | Default | Effect |
|---|---|---|
| `max_iterations` | 4 | max oracle sweeps per sub-question |
| `max_subquestions` | 2 | decomposition breadth |
| `converged_threshold` | **0.75** | weighted support needed for early exit |
| `entropy_abort_ratio` | 1.3 | ε tolerance for V increase before abort |
| `negation_weight` | 0.4 | λ, dissensus contribution to the Lyapunov value |
| `thermo_lambda` | 0.4 | dissensus weight in the consensus-phase metric |
| `divergent_boost` | 0.5 | boost applied to divergence signal |
| `negation_ratio` | 0.25 | fraction of iterations using negation prompts |
| `decomposition_strategy` | `"simple"` | question-splitting strategy |
| `early_exit_on_convergence` | `True` | allow early exit once converged |
| `enable_routing` | `False` | pre-sweep router gate disabled by default |
| `router_mode` | `RouterMode.BALANCED` | router threshold strategy (STRICT/BALANCED/HYBRID) |
| `router_confidence_min` | 0.80 | min avg confidence for HYBRID to skip |
| `enable_thermodynamic_control` | `False` | experimental disagreement-metric pre-router |
| `trust_threshold_high` | 0.45 | consensus high-trust bound |
| `trust_threshold_low` | 0.08 | consensus low-trust bound |
| `hallucination_threshold` | 0.05 | candidate hallucination-bound proxy |
| `enable_cascade` | `False` | enable the cascade pipeline (§5.1) |
| `cascade_fast_threshold` | 0.90 | Stage 1 verbalized-confidence accept |
| `cascade_consensus_accept_threshold` | 0.65 | Stage 2 accept |
| `cascade_consensus_abstain_threshold` | 0.12 | Stage 2 abstain |
| `cascade_verify_threshold` | 0.70 | Stage 3 judge accept |
| `cascade_sc_samples` | 7 | Stage 4 self-consistency samples |
| `cascade_sc_threshold` | 0.72 | Stage 4 agreement accept |
| `cascade_max_stages` | 4 | stage cap |
| `cascade_critique_max_rounds` | 2 | Stage 3b rounds |
| `enable_conformal_guardrail` | `False` | split-conformal accept/verify/abstain |
| `conformal_target_risk` | 0.05 | target empirical risk |
| `enable_evidence_v2` | `False` | source-anchored evidence oracle |
| `evidence_v2_min_reliability` | 0.5 | min source reliability |
| `evidence_v2_min_support` | 2 | min supporting claims to answer |
| `enable_semantic_claim_graph` | `False` | claim-graph topology metrics |
| `enable_assurance_trace` | `False` | Merkle-anchored audit trace |
| `enable_counterfactual_v2` | `False` | claim-type-aware counterfactual test |
| `enable_parallel_fanout` | `True` | fan oracle calls out in parallel |

`LyapunovParams` (`remora/lyapunov.py`) defaults:

| Parameter | Default | Meaning |
|---|---|---|
| `lambda_dissensus` | 1.0 | dissensus weight in V = H + λ·D (+ μ·cost) |
| `mu_cost` | 0.0 | cumulative-cost weight |
| `epsilon_tolerance` | 0.05 | ΔV tolerance before the abort gate fires |
| `min_window` | 2 | warm-up steps before stability is measured |

Note: the engine wires the running controller from Genome fields
(`remora/engine.py`), so a live consensus run uses `lambda_dissensus =
negation_weight` (0.4) and an epsilon derived from `entropy_abort_ratio`; the
values above are the `LyapunovParams` dataclass defaults.

---

## 8. The critical-phase inversion (why routing is phase-aware)

In the hardest ("critical") cases, the trust score **anti-correlates** with
correctness, low-trust items were more often correct than high-trust ones (a
trust inversion, N=32 critical items total; small sample, published as a negative
result). A naive conformal guardrail at a 5% risk target collapses to 100%
observed risk / 0 coverage in this regime. REMORA does not trust the score here;
`PhaseAwareGuardrail` **inverts** the selection score for the critical phase and
routes around the inversion rather than through it. This is the concrete reason
selective routing is phase-aware rather than a single global threshold. See
`docs/02-evidence-and-claims.md` §3 and `NEGATIVE_RESULTS.md`.

---

## 9. Module Stability Index

| Module | Stability | Notes |
|--------|-----------|-------|
| `remora/core.py` | **CORE** | Oracle ABC + OracleResponse |
| `remora/decision_providers/` | **EXPERIMENTAL** | Contract for typed semantic judgment from an external model, admitted as evidence only. `project()` writes model-signal observation fields exclusively, so a provider inherits the execution-profile invariant that no model signal reaches ACCEPT; the projectable set is pinned against the `whatif` lever catalogue. `typesafe.py` calls Jev on TypeSafe's API and has answered live in three committed rounds; `cloudflare.py` reaches `typesafe/jev` on Workers AI. `questions.py` holds the versioned question sets (V1, V2, V2.1) and `enrich.py` the one admission point: a favourable evidence signal or a raised `adversarial_detected`, nothing else. `shadow.py` and `review.py` run it beside the enforcing path in shadow only and render the reading for the VERIFY lookup and the ESCALATE approver; no decision on the enforcing path reads it. `composition_adapter.py` validates a WS1 monitor response into an assessment that can only cap a decision or reorder lookups; `remora/verification/execution_gate.py` uses it on the opt-in WS1 path of `/v1/execution` |
| `remora/errors.py` | **CORE** | Runtime exception taxonomy root: `RemoraError` with machine-readable `code`/`category` (issue #45 gap 4). Separate from the SDK's client-side hierarchy by design |
| `remora/scaffold.py` | **CORE** | `remora init-review`: writes a strict-profile configuration (keys, signed demo ToolSpec bundle, registry, intents, one env file per custody half). Automates ceremony; the result must still pass the unchanged prerequisites, which `tests/test_init_review_scaffold.py` asserts |
| `remora/crypto/` | **CORE** | Domain-separated Ed25519 signatures (RMR-CR-011): the artifact type is in the signed preimage, key ids derive from the public key, keys are bound to their domains. `formats.py` decides which signature format (frozen v1, domain-separated v2) a process issues and accepts. A leaf: its only `remora` imports are `remora/errors` and `remora/profiles` (itself a leaf) |
| `remora/profiles.py` | **CORE** | Runtime profile name resolution, deliberately a leaf: it imports nothing from `remora`, so the enforcement layer and the tool-call layer can both ask which profile is active without importing each other. `remora/toolcall/runtime_profile.py` owns the prerequisites a strict profile imposes and re-exports this module's names |
| `remora/timebase.py` | **CORE** | The governed path's one reading of the current time (`utc_now`, `unix_now`). The system clock unless `REMORA_TIME_SOURCE_MODULE` names a host module; that setting is refused in production and fails closed. Imports only `remora/profiles.py`, so enforcement, execution, governance and the server can all read it without importing each other |
| `remora/engine.py` | **EXPERIMENTAL** | Multi-oracle consensus engine behind the `/v1/assess` research surface. Reclassified from CORE 2026-08-26 when the #389 paper reframe fired the gate in [ADR-canonical-decision-engine](docs/architecture/ADR-canonical-decision-engine.md): the policy core is the canonical engine, this one is a maintained research instrument, frozen in responsibility; it never gates enforcement |
| `remora/reporting.py` | **CORE** | Decision report + `DecisionEnvelope` assembly (dependency-injected; split from `engine.py` 2026-07-29) |
| `remora/state.py` | **CORE** | `RemoraState` engine session-state contract (re-exported via `remora.engine`) |
| `remora/genome.py` | **CORE** | Hyperparameter configuration |
| `remora/policy/` | **CORE** | PolicyObservation → DecisionReport pipeline (hard-block-first) |
| `remora/federation/` | **EXPERIMENTAL** | Federation Bridge: the native federation action envelope, transport capability declarations, the claim projection engine (a projection only weakens a claim), signed federation evidence and projection records, and the `federation-port/v0` transport ([FEDERATION_BRIDGE](docs/interop/FEDERATION_BRIDGE.md)). Nothing in the enforcement or execution path imports it |
| `remora/interop/` | **EXPERIMENTAL** | RFC 8785 canonicalisation for wire interoperability with the Agent Passport System. Deliberately outside the binding path: `remora/policy/observation.py` still produces the bytes every historical token, lease, receipt and audit entry was signed over, and those bytes are never rewritten. Nothing in the enforcement path imports this module ([aps-authority-profile-v0](docs/design/aps-authority-profile-v0.md)) |
| `remora/adapters/` | **CORE** | LangGraph, OpenAI, MCP adapters |
| `remora/governance/` | **CORE** | DecisionEnvelope v2 + AuditBlock |
| `remora/safety/` | **CORE** | Adversarial firewall, AST guard |
| `remora/audit/` | **CORE** | SHA-256 hash-chain (tamper-evident) |
| `remora/enforcement/` | **CORE** | PolicyDecisionToken + EnforcementGate + ExecutionLease/PEP (REM-013/024/034/035) |
| `remora/flow/` | **EXPERIMENTAL** | Derived information-flow control ([SDD v1.3](docs/design/derived-information-flow-control-v1.md)). IFC-01: the label lattice (`label.py`), pure and property-tested. IFC-02: flow contexts (`context.py`), with server-minted ids, a high-water label that only rises, a root-shared budget ledger and a conditional-append event stream on the loop-safety backends. IFC-03a: the ToolSpec v4 `flow` block parser and linter (`spec.py`). IFC-04a: result labelling (`labeler.py`), handles (`handles.py`) and their rendering (`render.py`). IFC-05a: recipients and the flow check (`check.py`). IFC-05b: `observe.py` builds the `flow_*` observation fields that rungs F1 to F6 of the hard floor read, on `/v1/execution` with `REMORA_FLOW_CONTROL=1` only. Later work packages land behind the same switch ([status](docs/design/derived-information-flow-control-v1-status.md)) |
| `remora/flow/label.py`, `remora/flow/spec.py` | **CORE** | The label lattice and the ToolSpec v4 `flow` parser and linter. Both are pure, in the policy bundle hash, and on the signed bundle load path (`remora/toolcall/toolspec.py` parses and lints every block at load). Both are mutation-tested; the surviving mutants are equivalent or change only diagnostic text. They import only CORE modules |
| `remora/capabilities/` | **CORE** | Capability minimization (WS8): `EffectiveCapabilitySet` with a canonical digest and `CapabilityResolver` (intersection of trusted operands, default deny). Rated CORE because the lease and dispatcher bind it (Q8.2); library-only until then, see [capability-minimized-execution-v1](docs/design/capability-minimized-execution-v1.md) |
| `remora/governance/lifecycle.py` | **CORE** | Execution lifecycle model + tracker, loaded from `schemas/execution_lifecycle_v1.yaml` (FT-01). CORE is a *maturity* rating: like everything outside `remora.sdk`, this module carries no external backward-compatibility guarantee; see [docs/sdk.md](docs/sdk.md) |
| `remora/enforcement/outbox.py` | **CORE** | Crash-consistent dispatch-intent store, in-process + SQLite + Postgres adapters (FT-02). Same stability caveat as above |
| `remora/enforcement/cumulative_limits.py` | **CORE** | Cumulative limits (CAP-031, opt-in): sum, count and change meters reserved against declared limits in a single-host SQLite ledger as the dispatcher's last check before the nonce is spent; observed change meters read the plant and fence the write; limit policies may be Ed25519-signed and are bound into the policy identity. Off without `REMORA_LIMITS_FILE` |
| `remora/selective/` | **CORE** | Conformal / CRC / PhaseAwareGuardrail |
| `remora/persistence/` | **CORE** | Oracle response cache (package root) + `execution_state.py` review-state transaction adapter (issue #241 slice 2) |
| `remora/execution/` | **CORE** | The decomposed execution core (issue #241, closed 2026-08-19; no HTTP knowledge): `authorization.py` (ToolSpec bundle verification + assessed-record read-back), `dispatch.py`, `remote_dispatch.py`, `outcome.py`, `ports.py`, `ports_conformance.py`, `projections.py`, `review_service.py`, `service.py`, `execution_surface.py` (the signed execution surface a lease is granted under, CR-006), `effect_policy.py` (the signed effect-mediation rules, CR-005). Always on since X-20/X-21: an approval cannot lift a non-waivable invariant (admission firewall, malformed call, forbidden tool), checked at approve and again at execute, and token redemption re-reads the deterministic hard guards before the grant is spent |
| `remora/execution/evidence_resolution.py`, `remora/execution/evidence_register.py` | **EXPERIMENTAL** | Evidence resolution (X-23, opt-in, `REMORA_EVIDENCE_RESOLUTION=required`, default off). With it off, a call on which one of these signals stands cannot be approved or executed at all (`unresolved_safety_signal`, always on since 2026-12-11). With it on, an `EvidenceResolutionRecord` clears detector-derived signals (coercion, blackmail pattern, counterfactual failure, contradicted evidence) for one observation and policy version until it expires. It never approves a call, never lifts a non-waivable invariant, and the proposer cannot be its verifier. Written by `POST /v1/execution/resolve-evidence` (capability `evidence_resolve`, role `evidence_verifier`; `admin` does not hold it) to an append-only register that refuses UPDATE and DELETE and re-verifies each row's digest on read. SQLite only (the `REMORA_CHAIN_DB` database): with the flag on and `REMORA_PG_DSN` set or no `REMORA_CHAIN_DB`, it fails closed with 409 `evidence_register_unavailable`, and an approval that needs a resolution is refused |
| `remora/policy/authority_dependencies.py`, `remora/execution/dependency_binding.py` | **EXPERIMENTAL** | Typed authority dependencies (X-22, opt-in, `REMORA_AUTHORITY_DEPENDENCIES=required`, default off): the requirement (approver authority, policy version, evidence resolution, and the proposer for tools listed in `REMORA_PROPOSER_MANDATE_TOOLS`) is derived server-side, bound by digest at approval and re-read at execute and redeem; an unknown proposer or an unreadable store refuses. The mandate-tool list is a deployment declaration REMORA does not verify. The token path validates the dependencies but does not digest-bind them. Dual control is tested at unit level only; single process, one SQLite store. Correspondence to a formal model is tested, not proved |
| `remora/legal/` | **CORE** | `CitationExistence`: citation existence is an authoritative-registry fact; model consensus is advisory only |
| `servers/execution_api.py` | **CORE** | `/v1/execution/*` routes + ambient bindings. The decomposition is complete (issue #241, closed 2026-08-19); orchestration lives in `remora/execution/` and route thinness is pinned by tests |
| `servers/execution_contracts.py` | **CORE** | Pydantic wire models for `/v1/execution/*` (issue #241 slice 1) |
| `remora/lyapunov.py` | **EXPERIMENTAL** | Session-stability observable over consensus iteration (legacy module name; the thermodynamic framing is withdrawn, NEGATIVE_RESULTS §38) |
| `remora/thermodynamics.py` | **EXPERIMENTAL** | Uncertainty-routing proxy (legacy naming; framing withdrawn, NEGATIVE_RESULTS §38; the field names are wire format and stay) |
| `remora/causal/intervention.py` | **EXPERIMENTAL** | Do-calculus causal stress testing |
| `remora/topology.py` | **EXPERIMENTAL** | Topological Data Analysis (TDA) |
| `remora/cascade/` | **EXPERIMENTAL** | Multi-stage cascade pipeline |
| `remora/aromer/` | **EXPERIMENTAL** | AROMER meta-learning loop (shadow-only) |
| `remora/causal/` | **EXPERIMENTAL** | Causal PS/PN scoring and concept attribution |
| `remora/evidence/` | **EXPERIMENTAL** | Evidence providers (RAG/cyber/proxy); some fail-open paths, see issue tracker |
| `remora/uncertainty/` | **EXPERIMENTAL** | Epistemic/aleatoric decomposition (normalization caveats documented) |
| `remora/graph/` | **EXPERIMENTAL** | Semantic claim-graph β1 / contradiction cycles |
| `remora/knowledge_domains/` | **EXPERIMENTAL** | Multi-tenant scoping + cost routing (research fixtures) |
| `remora/governance_intelligence/` | **EXPERIMENTAL** | Pre-policy enrichment (self-labelled research-grade) |
| `remora/sdk/` | **STABLE** | The only namespace with an external backward-compatibility guarantee. Snapshot-gated against `artifacts/sdk/public_api_v1.json` and re-checked against the installed wheel in CI |
| `remora/observability/` | **CORE** | OTel tracer (degrades to a documented no-op) + structured governance events |
| `remora/toolcall/` | **EXPERIMENTAL** | Tool-call routing, semantic contracts and the benchmark harnesses |
| `remora/toolcall/toolspec.py` | **CORE** | Signed ToolSpec bundle, verified at the PEP for every lease (RMR-004) and by `remora/execution/authorization.py`. Its `remora` imports are `remora/crypto` (CORE), for Ed25519 bundle signatures (RMR-CR-001), and `remora/toolcall/argument_schema.py` (CORE) |
| `remora/toolcall/argument_schema.py` | **CORE** | The closed JSON Schema profile a signed ToolSpec's `argument_schema` may use: a keyword outside it refuses at load, every keyword in it is enforced at assessment. No `remora` imports |
| `remora/toolcall/callable_digest.py` | **CORE** | What a signed spec's `callable_digest` measures (source span, or `closure-sha256:` import closure), computed from the registered callable. `remora/execution/authorization.py` uses it to measure every callable the API path registers; it measures Python only, never an external process or binary |
| `remora/toolcall/postcondition_spec.py` | **CORE** | The ToolSpec v5 `postcondition` block parser and linter (CAPR-07): a signed postcondition is resolved and linted at bundle load like the `flow` block, a template naming undeclared arguments or unknown rules refuses to load, and a block without a `postcondition_reader` refuses. Its `remora` imports are `remora/frozen_json` and `remora/governance/effect_verification`, both CORE |
| `remora/toolcall/label_caps.py` | **CORE** | The label-cap vocabulary the enforcing path emits (`LabelCapReason`, `RISK_ORDER`): why an engine ACCEPT was lowered to VERIFY under registry labels. Kept outside `remora/assess.py` so nothing on the enforcing path imports the advisory module (probe P3). No `remora` imports |
| `remora/toolcall/toolspec_sign.py` | **CORE** | Offline Ed25519 signer for ToolSpec bundles (`python -m remora.toolcall.toolspec_sign`), used by `remora init-review`. Signing is an authoring act: a strict runtime refuses to hold ToolSpec signing material |
| `remora/shadow/` | **EXPERIMENTAL** | Counterfactual replay of an agent action log |
| `remora/integrations/` | **EXPERIMENTAL** | Outbound integrations (GO-STAR MCP bridge) |
| `remora/assess.py` | **CORE** | One-call tool-call assessment (the library form of `remora assess`) |
| `remora/credal.py` | **CORE** | Credal risk envelope consumed by the decision engine |
| `remora/calibration/`, `remora/confidence/` | **EXPERIMENTAL** | Trust calibration and confidence scoring |
| `remora/verification/` | **EXPERIMENTAL** | WS1 execution preconditions (#953, [design](docs/design/ws1-deterministic-authorization-learned-monitoring-v1.md)): a deployment-owned requirement set per call, resolver evidence checked to PROVED, REFUTED, UNKNOWN or CONFLICT, bounded lookups, and a composition of engine, precondition and monitor caps through `remora/policy/composition.py`. A monitor may cap a decision or reorder registered lookups; it never satisfies a precondition. `execution_gate.py` runs on `/v1/execution` only when `REMORA_WS1_MODE` is `shadow` or `enforce` (default off); `servers/execution_api.py` is its one importer and hands it to the execution core as a `Ws1GatePort`, which `tests/verification/test_architecture_boundary.py` pins. With `Ws1Deployment.grounding` declared, PROVED preconditions supply grounding signals and the engine re-decides; `task_ledger` makes the lookup budget durable per task. Measured once through the runtime gate in WS1 Study C (NEGATIVE_RESULTS §96), not through the HTTP routes (§94) |
| `remora/verifier/`, `remora/oracles/` | **EXPERIMENTAL** | Oracle backends and verification stages for the `/v1/assess` surface |
| `remora/cli.py`, `remora/__main__.py` | **CORE** | The `remora` command: try, demo, assess, explain, whatif, replay, serve, provenance, verify, maturity, init-review, effect-verify, doctor (`python -m remora --help`) |
| `remora/fixtures/` | **CORE** | Demo data `remora/cli.py` ships with: the adversarial preset of the `remora try` menu. A standard-library loader and one JSON file; no enforcement path reads it |
| `remora/canonical.py`, `remora/action_semantics.py` | **CORE** | Canonical hashing and action-semantics vocabulary used by the binding hashes |
| `remora/frozen_json.py` | **CORE** | Deep-frozen JSON-domain values and the effect digest encoding; records that carry their own digest freeze through it |
| `remora/provenance.py` | **CORE** | Build/commit provenance stamped into result artifacts |
| `remora/agent_hook/` | **EXPERIMENTAL** | Cross-call session tracking for the agent hook and MCP surface |
| `remora/agent_hook/shell_ast.py` | **CORE** | Shell AST parser behind the CORE destructive-command guard (`remora/safety/ast_guard.py`). A leaf: it imports nothing from `remora` |
| `remora/assurance/` | **EXPERIMENTAL** | Assurance trace and stability markers |
| `remora/audit_gates/` | **EXPERIMENTAL** | Gate definitions used by the claim-audit tooling |
| `remora/benchmarks/` | **EXPERIMENTAL** | Deterministic benchmark corpora and scoring harnesses |
| `remora/adaptation/` | **EXPERIMENTAL** | Adaptive threshold/bandit research; reachable only from AROMER |
| `remora/semantic_entropy.py` | **EXPERIMENTAL** | Semantic entropy after Kuhn et al. 2023 (prior art, not a physics metaphor); NLI-backend parity is CI-gated |
| `remora/correlation.py`, `remora/counterfactual.py`, `remora/scoring.py`, `remora/layers.py`, `remora/stability.py`, `remora/phase_controller.py` | **EXPERIMENTAL** | Research helpers for the `/v1/assess` surface |
| `remora/consensus_bounds.py` | **EXPERIMENTAL** | Partial-identification bounds on majority-vote error from pair moments (R-004). `majority_error_bounds` is not a confidence interval; `majority_error_interval` adds the sampling error of the moments and is conservative. A prototype with no production importer |
| `remora/research_attic/` | **RESEARCH_ONLY** | Retained research modules with no production importer; `tests/test_research_attic_isolation.py` refuses one |

> **Backwards compatibility:** `remora.sdk` is the only surface with an
> external guarantee. CORE is a *maturity* rating, not a BC promise: those
> modules are load-bearing and well covered, but callers outside this
> repository should import through `remora.sdk`. EXPERIMENTAL APIs may change
> in minor releases. RESEARCH_ONLY modules carry no BC guarantee and are not
> production-certified.
>
> This table is machine-checked by `tests/test_module_stability_index.py`:
> every path listed must exist, and every top-level module under `remora/`
> must be classified. It previously listed two directories that no longer
> existed and omitted `remora/sdk/`, the stable surface, entirely.

---

## 10. Scope and maturity

REMORA is a **research-grade reference architecture**, not a certified product,
not a guarantee of safety, and not a replacement for domain authority.

- **Release profile: CONTROLLED_PILOT** (since 2026-10-25, by owner decision,
  [ADR](docs/architecture/ADR-pilot-readiness-owner-decision.md)). The
  repository may be run as a bounded pilot beside an agent with a human
  approval on every non-accept outcome; it was `SHADOW_ONLY` before that date,
  and it has no production-certified enforcement mode. Whether a pilot runs is
  the maintainer's operational decision, taken outside this repository.
- Production gates: `REM-020` (longitudinal stability) is **DONE**
  (2026-07-17, closed by fail-closed tooling under the owner-reconciled 7-day
  criterion; self-reported values, not independently verified).
  `REM-022` (RBAC audit) is **DONE** (2026-06-30, with a recorded deviation
  whose follow-through, `REM-023`, is **DONE** 2026-10-25 on its code and test
  criteria). `REM-021` (independent human review) is **NOT_STARTED**: it is
  not a precondition for the pilot and gates `EXTERNALLY_VERIFIED` and
  `PRODUCTION`. Statuses are held in
  [`remediation_register.yaml`](docs/assurance/remediation_register.yaml), which
  is what CI recomputes the deployment profile from.
- **External replication is pending.** All benchmarks are internally run; no
  external live-agent validation has been conducted.
- Result scope: reported results are simulator-scoped or post-hoc over
  committed artifacts where noted (the 0% unsafe-execution result is a
  deterministic simulator; the selective-accuracy hold-out accepted **18**
  items, so its Wilson CI is wide, [82.4%, 100.0%]; quote the CI, not the
  point estimate). That hold-out (CLAIM-004) is now **superseded** by CLAIM-012:
  the signal it ranked on failed its pre-registered fresh-data confirmation. See
  [`docs/assurance/superseded_claims.md`](docs/assurance/superseded_claims.md).
  The historically-labelled "N500" selective-prediction artifact currently has
  **544 evaluable items** ("N500" is a legacy name, not the item count).
- Semantic-entropy caveat: the reported headline numbers use a
  **token-fingerprint heuristic** (sorted SHA-256 tokens), **not** the NLI-based
  Semantic Entropy backend. The NLI backend exists as a drop-in but was not used
  for any reported result. State this plainly whenever the uncertainty numbers
  are quoted.

Full claim, evidence, artifact and caveat map: `docs/02-evidence-and-claims.md`.
Negative results: `NEGATIVE_RESULTS.md`.

---

## 11. Evolution

REMORA began as a multi-oracle consensus research system for claim verification.
The current architecture generalizes that consensus core into a **governance
overlay for agent actions**; the full history is in git.

---

*Document scope: this document describes the current governance architecture.*

*Author: Stian Skogbrott, https://github.com/darklordVirtual/REMORA*
