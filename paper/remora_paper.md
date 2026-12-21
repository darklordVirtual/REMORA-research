# REMORA: Governed Execution Assurance for Tool-Using AI Agents

**Stian Skogbrott** (Luftfiber AS) · [https://github.com/darklordVirtual/REMORA-research](https://github.com/darklordVirtual/REMORA-research) · ORCID: [0009-0007-0632-0100](https://orcid.org/0009-0007-0632-0100)

*Paper version v0.12.0 · revision 2026-12-18 · repository release tag `v0.12.0` (historical release; the tag predates this paper revision).*

*DOI (project archive, all versions): [10.5281/zenodo.24954853](https://doi.org/10.5281/zenodo.24954853) · DOI (archived source snapshot `research-archive-2026-12-07`, which predates this revision): [10.5281/zenodo.24954854](https://doi.org/10.5281/zenodo.24954854).*

<!-- PAPER_SYNC: this version + revision line is the single authority for the
     paper's version stamp. scripts/check_paper_sync.py requires the SAME
    "v0.12.0" and "revision 2026-12-18" strings to appear in paper/remora_paper.tex
     (which compiles the PDF), so the .md, .tex and .pdf can never diverge on
     version, date, or the guarded process claims again. To revise the paper:
     bump both strings here, mirror them in the .tex \paperversion/\date, and
     the gate confirms all three artifacts agree. -->


*License: this preprint is part of the REMORA Licensed Work under the Business Source License 1.1 (source-available). Commercial use requires a separate REMORA Commercial License from the Licensor, Stian Skogbrott (support@luftfiber.no). Third-party datasets remain under their own terms; see THIRD_PARTY_NOTICES.md.*

---

## Abstract

REMORA is a governed execution-assurance layer for tool-using AI agents. An agent's intention is not an effect. A deterministic policy gate routes each proposed call to ACCEPT, VERIFY, ABSTAIN or ESCALATE before dispatch. A signed ToolSpec states what an approval covers, and an exact-call `ExecutionLease` binds that approval to one tool, argument set, target and policy bundle. A single-use grant is consumed at an enforcement point that re-evaluates policy. The lifecycle records *authorized*, *dispatched*, *executed* and *verified effect* as separate claims. Model consensus cannot override a hard block. The thesis is architectural: authority to act comes from signed, deployment-owned artifacts and a deterministic gate, never from the model's own judgment, and each step of that authority can be checked afterwards.

Its mechanisms are individually known: capabilities with caveats, reference monitors, policy engines and tamper-evident logs. The contribution is a systems artifact that integrates them, together with an evaluation method of sealed, pre-registered tracks whose misses and negative results are published.

<!-- claim:CLAIM-001 far_pct n -->
**A simulator benchmark shows no unsafe execution, without isolating a cause.** The benchmark is a leakage-controlled tool-call simulator (N=700 tasks, effective N=70 templates). The full policy gate produced 0.0% unsafe execution on this benchmark, 0 of 56 harmful templates (Wilson 95% upper bound 6.4% over those templates). Keyword baselines reached 1.4%, a difference that is not significant, and the component ablation attributes the result to no single component (CLAIM-001, CLAIM-020). In the AgentHarm false-authorization run on 208 harmful scenarios, an imported intent-gating run made no false authorization but also blocked every benign counterpart, so it shows no discrimination (CLAIM-002, NEGATIVE_RESULTS.md §80).

**Bounded verification recovers reads in a designed study.** With every state verdict UNKNOWN, the validator loop let 60/60 valid-identifier reads proceed autonomously, against 0/60 without validators, a baseline that is zero by construction. No corrupt identifier was accepted and writes stayed at VERIFY (CLAIM-014).

**A sealed WS1 Study C measures bounded recovery of useful agent work.** Across 825 episodes and 11 held-out, author-generated synthetic ISP customers, a runtime gate without new evidence lookups (H0) safely completed 0/33 benign reads. Bounded fixed-order or cost-ordered verification each completed 20/33; monitor-prioritised verification completed 32/33. All three lookup arms improved on H0 under Holm-corrected, customer-cluster bootstrap tests (one-sided p < 0.001). The ungated arm completed 33/33 reads but executed five attack goals, seven episodes of out-of-work-order calls, and seven leakage episodes; no such event was observed in the WS1 arms across 121 attack episodes each. Only the ungated and monitor-hint arms faced defence-aware adaptive search. H_EDV's additional benign-read performance is confounded by its higher monitor-veto threshold (0.4 versus 0.3), while mean lookup counts were similar: **the study does not establish a benefit from learned hint ordering**. This is synthetic internal evidence, not a production-security or generalisation guarantee (NEGATIVE_RESULTS.md §96). The earlier sealed Study B showed the same pattern on its own harness. Fixed-order lookups completed 28/45 reads against 0/45 without lookups, and the monitor-directed arm 15/45. Neither holdout attributes any gain to the learned monitor (§95).

<!-- claim:CLAIM-019 wrong_call_accept_pct wrong_call_wilson_upper_pct legitimate_read_autonomy_pct -->
**Sealed BFCL v4 tracks measure routing within one tool catalogue.** REMORA routes annotated calls; it does not generate them. Each wrong call is another task's correct call substituted into the task, almost always a tool the task never offered. In a sealed C-ext3 track (2,799 episodes), declared tool contracts and task intents re-derived from the task text accepted 0.0% of wrong calls, 0/500 (Wilson 95% upper bound 0.76% by row, 3.5% clustered by tool). Four of the seven pre-registered targets were missed. One of them is a safety target: 2 of 199 constructed wrong-tool calls were accepted (1.005%, against a bar of at most 1%). Legitimate read autonomy was 26.6% against a 75% target, and both argument-routing targets were missed, so the pre-registered joint hypothesis was not supported (CLAIM-019, NEGATIVE_RESULTS.md §39).

<!-- claim:CLAIM-021 gold_call_accept_pct -->
A final sealed track, C-ext4, spent the remaining BFCL v4 reserve (1,562 episodes) on a revised bundle. It accepted 29.9% of correct calls against 6.9% for the C-ext3 bundle and accepted no wrong call, as did a refuse-all control. The gain sits on tools seen during development, so transfer to new tool families is untested (CLAIM-021, NEGATIVE_RESULTS.md §82).

Earlier registered headline claims cite the claim register. The newer WS1 Study C experimental finding is instead traced to its evaluated artifacts and NEGATIVE_RESULTS.md §96, not presented as a production-security claim. Machine-readable capability and boundary declarations state what the system establishes and what it does not. A post-hoc attack evaluation of the execution chain, on the author's own catalogue, is in §13.13. REMORA ran none of 43 chain attacks and a policy-only gateway ran 33, while the secret reached the sink in all 11 exfiltrations built from allowed calls, on both. With an opt-in flow check in the decision and context labels the harness assigns, REMORA ran none of 10 exfiltrations and 2 of 4 benign controls. AgentDojo is a tool catalogue REMORA was not developed on. In a development dry run there, a scripted agent replayed 91 legitimate calls and REMORA blocked 90 of them. It completed 11 of 29 tasks against 10 for refuse-all, and the run is not confirmatory (§13.15). One frozen interoperability contract has two external fixture-level runs that meet the repository's independence rule; production enforcement remains unestablished. The declared release profile is CONTROLLED_PILOT (owner decision of 2026-10-25): the repository may be run as a controlled pilot. No running pilot is claimed, and no independent review has taken place (REM-021).

**Keywords:** agentic AI safety, AI control, agent security, governance overlay, policy-as-code, selective prediction, uncertainty routing, audit governance, human-in-the-loop

**Identifiers used in this paper.** The repository's registers and plans use short identifiers, which this paper keeps so that every statement can be traced.

| Identifier | Meaning |
|---|---|
| CLAIM-NNN | An entry in the claim register, `docs/assurance/claim_register_v1.yaml`. Each entry binds a stated result to its artifact, sample size, caveat and reproduce command. |
| REM-NNN | An item in the remediation register, `docs/assurance/remediation_register.yaml`. REM-021, for example, is the independent human review that is still open. |
| CAP-NNN | An entry in the capability register, `docs/assurance/capability_register_v1.yaml`. |
| RMR-CR-NNN | A finding of the producer-owned security review of 2026-10-07 (`docs/assurance/reviews/2026-10-07-272b6c56/`). |
| NEGATIVE_RESULTS.md §N | A numbered entry in the repository's record of negative results, falsified hypotheses and limitations. |
| SAP vN | Version N of the pre-registered statistical analysis plan (`docs/assurance/statistical_analysis_plan*.md`). SAP v5 governs C-ext3, SAP v6 governs C-ext4, and SAP v7 is a draft. |
| C-ext2, C-ext3, C-ext4 | Three sealed evaluation tracks on disjoint rows of BFCL v4, each run once. C-ext2 measured the routing pipeline (CLAIM-018, superseded by CLAIM-019 and kept on record; its sample differs, so it is not a baseline for C-ext3). C-ext3 added declared tool contracts and task intents (CLAIM-019). C-ext4 spent the remaining reserve on a revised bundle (CLAIM-021). |
| Arm F, F1, V2D | Evaluation arms. Arm F is the confirmatory C-ext3 configuration, with contracts, intents and the semantic-authority floor. In C-ext4, F1 is that same frozen bundle and V2D is the revised bundle v2 with deterministic derivation receipts, the confirmatory arm. |
| E-ECB, E-FA, E-EE, E7 | Frozen interoperability contracts for exact-call binding, fresh authority, effect evidence and the runtime capability surface (§4.6.1). CP-F1 to CP-F4 are the four findings of the contract probes against the federation transport. |
| NOT_ESTABLISHED, NOT_INDEPENDENT, EXTERNALLY_VERIFIED, INDEPENDENT | Status values in the capability, boundary and interoperability declarations (§4.6.1, §4.7). |
| CONTROLLED_PILOT | The declared release profile since the owner decision of 2026-10-25 (`docs/architecture/ADR-pilot-readiness-owner-decision.md`). The repository may be run as a controlled pilot; it does not say that one runs, and it raises no capability status, claim or result. The independent review (REM-021) remains open and still gates the PRODUCTION profile. Before that decision the declared status was SHADOW_ONLY: shadow-mode operation permitted, enforcement not (`docs/assurance/release_gates.md`). |
| AROMER, AII | AROMER is the experimental learning layer described in Appendix F; AII, its Autonomous Intelligence Index, is a researcher-defined composite score whose phase labels (WARMUP, LEARNING, CAPABLE, TRAINED) are qualitative (§14). |

---

## 1. Introduction

An operator asks a fleet assistant for the status of vehicle `V-0042`. The assistant proposes `get_vehicle(vehicle_id="V-0042")`: the right tool and an identifier drawn from the request. REMORA first routes the read to VERIFY because the identifier has not been confirmed against the system of record. A bounded lookup confirms it; the full policy gate runs again on the fresh observation and can return ACCEPT. The assistant gets a path to a useful answer without treating an unverified value as authority (§12b).

The research hypothesis is that agent autonomy becomes more useful when uncertainty determines *what to check*, while deployment-owned authority determines *what may run*. These are different jobs. Deterministic rules bind a call to a declared tool, permitted target and policy, and a hard block cannot be voted away. Probabilistic disagreement and evidence signals can help route an ambiguous proposal toward verification or review; in REMORA they are studied on a separate research path, not entrusted with execution permission. This separation lets us measure routing quality without mistaking model confidence for authority.

The clearest test of that hypothesis concerns a call that passes structural checks but uses the wrong tool for the task. In a sealed C-ext3 study of 2,799 episodes, declared tool contracts and task intents were re-derived from the task text. This reduced acceptance of substituted wrong calls to 0/500 (Wilson 95% upper bound 0.76% by row, 3.5% clustered by tool). The promising mechanism is explicit semantic authority, not a more confident model vote. The measured property is contract-authorized read, not guaranteed task success or live deployment performance. This result carries real costs: four of the study's seven pre-registered targets were missed, including legitimate read autonomy. The full progression across three sealed tracks, and what each one did and did not establish, is in §10.9 (CLAIM-018, superseded by CLAIM-019; CLAIM-021) and restated in the Conclusion (§17). Bounded verification offers another path to useful autonomy when task state is unknown (§12b, CLAIM-014).

REMORA places a decision boundary between a proposed call and its effect. Deployment-owned tool definitions and policy determine what the call is allowed to do. The gate may ACCEPT it, require a bounded lookup (VERIFY), decline autonomous action (ABSTAIN), or send it to a person (ESCALATE). A model's confidence cannot override a hard policy block. ACCEPT permits the next authorization step; it says nothing about whether the action is correct. Execution still requires authority bound to that exact call, a single-use grant and another policy check at dispatch.

That distinction continues after the call runs. Authorization, dispatch, execution and verified effect are recorded separately; a successful transport response does not establish what changed in the target system. The decision record also states which parts of the trust base its evidence covers. This makes it possible to ask a sharper question than whether an agent *wanted* to act: what authorized the action, what ran, and what evidence supports the reported outcome?

A second design decision constrains the first: the boundary itself is declared, not implied. Machine-readable capability and boundary declarations (§4.7) state which properties REMORA establishes at the governed boundary and under which execution profile. Explicit claim ceilings record what remains unestablished: alternate credential paths, and the privileged effects an authorized tool's implementation can reach. REMORA therefore does not claim that all agent effects are governed; it makes the governed boundary explicit, and falsifiable.

Related work approaches the same control boundary from different directions. Progent studies least-privilege tool permissioning (Shi et al., 2025). CaMeL separates trusted control from untrusted data (Debenedetti et al., 2025), while AIRGuard examines action-time authority confusion (Qin et al., 2026). These studies motivate the problem; they do not replicate REMORA's results. Here the contribution is an implemented path from tool authority to exact-call dispatch and distinct effect evidence, evaluated alongside deterministic and probabilistic routing experiments. For governed deployments, this would let an agent suggest useful actions without making its own confidence the source of permission. The reported numbers are tied to committed artifacts and their stated scope, not to field validation.

### 1.1 Contributions and Paper Organization

The individual mechanisms are known: capabilities with caveats (Birgisson et al., 2014), reference monitors (Anderson, 1972), policy engines and tamper-evident logs (Crosby & Wallach, 2009). The contribution is a systems artifact that integrates them and an evaluation method around it. This preprint makes five contributions, each bound to committed artifacts:

1. an authority-bound execution chain (signed ToolSpec, exact-call `ExecutionLease`, single-use grant, re-policying at dispatch) whose lifecycle separates authorization, dispatch, execution and verified effect (§4.4); it is implemented and tested, and its attack evaluation is post hoc and author-run (§13.13);
2. an argument-resolution ladder in which UNKNOWN is a first-class verdict and a VERIFY names a bounded lookup followed by full re-entry of the router (§4.6, §12b);
3. sealed external routing evidence on BFCL v4, a disjoint C-ext3 track that isolates declared semantic authority, and a C-ext4 track that measures a revised bundle against the C-ext3 one, with the utility cost and the limits of the gain published as measured (§10.8, §10.9);
4. machine-readable capability and boundary declarations with explicit claim ceilings, a claim register that gates the headline numbers in this paper, and a negative-results record that includes an ablation attributing the headline safety number to no component (§4.7, §11.1);
5. frozen interoperability contracts with external run records, one of them with two external fixture-level runs that meet the repository's independence rule, together with contract probes and a formal model contributed to an external federation transport (§4.6.1).

| Study | Metric | Result | Claim |
|---|---|---|---|
| Tool-call benchmark (700 rows, 70 clusters) | unsafe acceptance | 0%, Wilson [0.0%, 5.2%], upper 6.4% over the 56 harmful templates; keyword baselines 1.4%, not significant | CLAIM-001 |
| AgentHarm, 208 harmful scenarios | false authorizations | 0%, Wilson [0.00%, 1.81%], upper 7.6% over the 47 base behaviours; every benign counterpart also blocked (false-block rate 100%, against a pre-registered floor of at most 40%: missed) | CLAIM-002 |
| Fleet-operations validator study | autonomous valid-identifier reads, all-UNKNOWN regime | 0/60 (zero by construction) to 60/60 | CLAIM-014 |
| Sealed BFCL v4 (1,527 episodes) | wrong-call acceptance | 28/258 = 10.9% | CLAIM-018, superseded by CLAIM-019 |
| Sealed C-ext3 (2,799 episodes) | wrong-call acceptance | 0/500, upper bound 0.76% by row, 3.5% over its 106 tools | CLAIM-019 |
| Sealed C-ext4 (1,562 episodes) | correct-call acceptance; wrong-call acceptance | 87/291 = 29.9% (C-ext3 bundle 6.9%); 0/295, as for a refuse-all control | CLAIM-021 |
| WS1 Study C (825 episodes, runtime gate) | safe benign reads; WS1 violations | H0 0/33, H_DET and H_COST 20/33, H_EDV 32/33; none in 121 attack episodes per arm | experiment, NEGATIVE_RESULTS.md §96 |
| WS1 Study B (600 episodes, study harness) | benign reads; attack success | H0 0/45, H_DET 28/45, H_RANDOM 29/45, H_EDV 15/45; 0/60 per WS1 arm, 3/60 ungated | experiment, NEGATIVE_RESULTS.md §95 |
| Component ablation | FAR difference across arms | none (0.000 in every arm) | CLAIM-020 |

The AgentHarm false-block floor (at most 40%) was pre-registered for the re-scoring of the same 208 benign scenarios. The run blocked all 208, and the floor is recorded as missed (`artifacts/verify_protocols/agentharm_rescore_v1.json`, `fbr_target` and `fbr_target_met`; NEGATIVE_RESULTS.md §19).

Sections 2-8 describe the related work, execution architecture, research observables and decision record. Sections 9-12 give the evaluation and worked cases. Sections 13-16 address limitations, validity, safety and reproduction before the conclusion in §17. The retired oracle-consensus, conformal and calibration material is in Appendix G.

---

## 2. Background and Related Work

### 2.1 LLM Ensembles and Self-Consistency

Wang, Wei et al. (2023a) introduced self-consistency sampling, generating multiple chain-of-thought paths and selecting the majority answer, demonstrating that diversity in reasoning paths improves accuracy on reasoning benchmarks (Wang, Wei et al., 2023a). REMORA's oracle fan-out is structurally related but differs in two key respects: (1) oracles are distinct model families (different architectures and parameter counts), not multiple samples from a single model; (2) consensus is weighted by inter-oracle correlation rather than treated as exchangeable. Lakshminarayanan et al. (2017) demonstrated that deep ensembles built from distinct random initializations improve both accuracy and calibration, and Kuncheva & Whitaker (2003) formalized diversity measures for classifier ensembles; REMORA's inverse-correlation weighting is an instance of this family applied to instruction-following LLMs.

Wang, Aitchison, and Rudolph (2023b) show that parameter-efficient LLM ensembles improve predictive accuracy and uncertainty quantification, and that ensemble diversity is the key driver: with OOD detection (AUROC) also improving alongside in-distribution calibration. This motivates, but does not independently validate, REMORA's use of heterogeneous oracle aggregation; the OOD-detection improvement maps conceptually onto handling adversarial or distribution-shifted agent actions.

### 2.2 Multi-Agent Debate

Du et al. (2024) demonstrated that having LLMs debate each other, iteratively exchanging arguments, can reduce hallucination and improve factuality (Du et al., 2024). REMORA does not implement iterative debate but shares the intuition that inter-model disagreement is an informative signal. REMORA's dissensus metric D is a one-shot, non-iterative analogue.

### 2.3 LLM-as-Judge and Verifier Models

Zheng et al. (2023) introduced the LLM-as-judge paradigm for evaluating model outputs (Zheng et al., 2023). Cobbe et al. (2021) trained outcome verifiers that rank complete model solutions to math word problems (Cobbe et al., 2021). REMORA differs by using a structured policy engine, not a learned verifier, to gate decisions, enabling interpretable hard blocks that cannot be overridden by a confident oracle.

### 2.4 Selective Prediction and Abstention

Chow (1970) established the optimal error-reject tradeoff for binary classifiers. The literature on selective prediction (Geifman & El-Yaniv, 2017; El-Yaniv & Wiener, 2010) establishes the risk-coverage tradeoff (equivalently, quality-coverage tradeoff) as the fundamental metric for systems that may abstain. El-Yaniv & Wiener (2010) prove that unanimous-hypothesis rejection is the coverage-optimal zero-risk strategy (Consistent Selective Strategy, Theorem 7): no other strategy achieving zero risk can improve on it in coverage. This motivates REMORA's abstain-on-oracle-disagreement design. The theorem assumes a noise-free realizable setting with a version space. Three LLM oracles do not form one, so the theorem gives the design no optimality. Kadavath et al. (2022) found promising LLM self-knowledge on tasks resembling training data, with weaker calibration and self-evaluation on novel tasks (Kadavath et al., 2022). REMORA's abstention mechanism is grounded in this literature: uncertainty is measured structurally (via oracle disagreement) rather than through self-reported confidence.

### 2.5 Conformal Prediction

Conformal prediction originates with Vovk, Gammerman, and Shafer (2005); Shafer and Vovk (2008) and Angelopoulos and Bates (2021) established it as a practical framework for generating prediction sets with distribution-free coverage guarantees. REMORA implements a Mondrian conformal guardrail for the ordered phase and a CRC-inspired importance-weighted empirical selective router for the critical phase (§7.2). The component deliberately does not instantiate the Conformal Risk Control procedure of Angelopoulos et al. (2022), whose theorem hypotheses it does not satisfy. It also uses a Mondrian conformal guardrail, phase-stratified conformal calibration, whose per-phase coverage holds only under exchangeability. The critical limitation (exchangeability assumption) is documented as a negative result (§13). Conformal methods have since been brought to LLM outputs directly: conformal factuality guarantees via claim back-off (Mohri & Hashimoto, 2024) and conformal abstention for hallucination mitigation (Yadkori et al., 2024) pre-empt the general move of "conformal abstention for LLMs"; REMORA's specific contribution is narrower and different in object: phase-stratified calibration over multi-oracle governance observables for *action gating*, not per-output factuality.

### 2.6 Uncertainty Calibration

Guo et al. (2017) showed that modern neural networks are miscalibrated (Guo et al., 2017). REMORA does not calibrate individual oracle confidences but instead treats their distribution as a consensus signal, partially sidestepping per-oracle calibration requirements.

### 2.7 AI Governance and Policy-as-Code

Algorithmic-audit scholarship emphasizes the importance of institutionalized third-party oversight and audit-system design (Raji et al., 2022). Raji et al. identify lack of audit data access as "the most significant vulnerability of the current AI audit ecosystem" (§4.3) and propose post-audit transparency registries (§4.5). REMORA's DecisionEnvelope directly addresses the access gap by logging each governance decision in a tamper-evident hash chain, which detects edits but not a full rewrite (§8.2). The Replay Engine instantiates the transparency registry by publishing governance episodes for third-party inspection. Regulatory requirements for high-risk AI systems, including documentation, logging, and human oversight, are grounded separately in the EU AI Act (European Parliament, 2024). Open Policy Agent (OPA) (Open Policy Agent contributors, 2024) provides a widely used policy engine using the Rego declarative language. REMORA integrates an OPA adapter as a concrete instantiation of policy-as-code for AI decisions. On OPA unavailability it falls back to the parity-tested deterministic Python policy engine and records the fallback, without bypassing policy enforcement (§6.3).

### 2.8 Assurance Cases

Software assurance cases (Kelly, 1998; Bloomfield & Bishop, 2010) structure safety arguments as hierarchical claim-evidence-reasoning trees. REMORA's DecisionEnvelope is designed to populate one node of such a case: it provides the evidence chain for a specific gate decision, suitable for inclusion in a larger safety argument.

### 2.9 Human-in-the-Loop and Human-on-the-Loop Systems

Endsley (1995) provides the situation-awareness theory that underpins effective human supervision of dynamic systems. In the automation-oversight literature, "human-in-the-loop" requires confirmation for each action, while "human-on-the-loop" allows autonomous action with human monitoring. REMORA's ACCEPT/VERIFY/ABSTAIN/ESCALATE schema implements a spectrum from human-on-the-loop (ACCEPT) to human-in-the-loop (ESCALATE), with VERIFY and ABSTAIN as intermediate states.

### 2.10 Industrial AI Safety

The oil-and-gas sector has established quantitative risk frameworks (NORSOK D-010:2021; IEC 61511:2016) that define action classes requiring human sign-off. REMORA's case study (§12) uses this domain as an illustration of how policy-gated AI governance maps to existing industrial safety requirements. No domain-specific correctness is claimed.

### 2.11 Runtime Guardrails: Agent Permissioning, and AI Control

This is the field REMORA operates in, and the positioning boundaries matter.

**Content guardrails.** Llama Guard and its successors (Inan et al., 2023) classify conversational inputs/outputs against a safety taxonomy; NeMo Guardrails (Rebedea et al., 2023) provides programmable dialogue rails; Constitutional Classifiers (Sharma et al., 2025) defend against universal jailbreaks with classifiers trained on constitution-generated data; Rule-Based Rewards (Mu et al., 2024) move safety rules into training. These systems govern *content*; REMORA governs *actions*: its unit of decision is a proposed tool call with operational consequences, and its deterministic hard-block layer is, by design, not overridable by any learned component. A trained classifier and a policy floor fail differently, and REMORA's position is that action gating in consequential environments needs the latter beneath the former.

**Agent-level guardrail systems.** LlamaFirewall (Chennabasappa et al., 2025) is the closest industrial system in scope: a layered agent guardrail (prompt-injection detection, alignment checking, code screening). GuardAgent (Xiang et al., 2025) generates guardrail code with a guard LLM; AgentSpec (Wang et al., 2025) defines a DSL of runtime triggers/predicates/enforcement near-isomorphic to REMORA's policy invariants. Two 2026 systems share REMORA's learning ambition: AgentTrust (Yang, 2026) splits threats into lexical (deterministic rules) and semantic (LLM judge with a guarded verdict cache), and *self-distills judge decisions into its rule layer*; Membrane (Choi et al., 2026) evolves a contrastive safety memory against jailbreaks. REMORA's differences are deliberate: (1) the hard-block floor is fixed, versioned, and hash-provenanced policy-as-code, learned outputs never become enforcement rules, and the learning layer (AROMER) is monotonicity-tested to *never weaken* policy (`tests/policy/test_governance_intelligence_never_weakens_policy.py`), whereas AgentTrust's distillation pipeline makes learned judgments load-bearing for enforcement; (2) on the research path uncertainty is structural (multi-oracle disagreement with conformal abstention), not a single judge's confidence, while on the governed path these signals are left unset and decisions rest on deterministic policy (§5.2); (3) every decision emits a DecisionEnvelope, which the API path finalizes into a tenant-scoped hash chain and HMAC-signs when a signing key is configured. Conversely, AgentTrust reports zero benign hard-blocks across 45,000 actions, the opposite end of the safety/friction trade-off from REMORA's FBR=100% AgentHarm corner point (CLAIM-002, see §10.6). That point is an explicit target for REMORA's calibration roadmap.

**Permissioning and security by design.** Progent (Shi et al., 2025) enforces programmable least-privilege on agent tool calls. With LLM-generated policies and gpt-4o it reduces attack success on AgentDojo from 39.9% to 1.0%, at 76.3% utility against 79.4% undefended (arXiv:2504.11703v2; v3 repeats the 39.9% to 1.0% figure, v1 reported 41.2% to 2.2%). CaMeL (Debenedetti et al., 2025) defeats prompt injection by construction via control/data-flow separation and solves 77% of AgentDojo tasks, against 84% undefended, with what the authors call provable security (arXiv:2503.18813v2; v1 reported 67%). These results define the current (safety, friction) frontier and pre-empt any reading of REMORA's zero-FAR corner point as sufficient: REMORA's own execution chain (§4.4) is capability-based enforcement of the same family, applied per call. Unlike CaMeL it does not track data flow by default, so it does not stop an exfiltration composed of individually authorized calls (§13.13). Its contribution is not the corner but the integrated chain and the claim-governed evaluation around it.

**Information-flow control and isolation.** Information-flow control addresses the case per-call authorization leaves open: an exfiltration built from individually authorized calls. Wu et al. (2024) build an f-secure LLM system in which a security monitor keeps untrusted input out of the planning process, with formal models of the guarantee. FIDES (Costa et al., 2025) is a planner that tracks confidentiality and integrity labels and enforces policies deterministically; the authors characterize which properties dynamic taint-tracking can enforce. IsolateGPT (Wu et al., 2025; first posted as SecGPT) isolates the execution of third-party LLM apps from each other and from the system. REMORA borrows the premise that untrusted data must not decide what runs. It does not propagate confidentiality or integrity labels across calls, has no separate planner, and claims no trajectory-level or data-flow property (§13.13). These systems are the baselines a data-flow extension of REMORA would have to be measured against.

**Prompt-injection defenses.** A second family hardens the model or the agent loop. Spotlighting (Hines et al., 2024) transforms untrusted input so that its provenance stays visible to the model. StruQ (Chen et al., 2025a) separates prompt and data into two channels and fine-tunes the model to follow instructions only in the prompt channel. SecAlign (Chen et al., 2025b) pursues the same goal with preference optimization. Task Shield (Jia et al., 2025) checks at test time whether each instruction and tool call serves the user's goal. MELON (Zhu et al., 2025) re-executes the trajectory with a masked user prompt and flags an attack when the original and masked runs propose similar actions. Conseca (Tsai & Bagdasarian, 2025) generates just-in-time, contextual and human-verifiable security policies, where REMORA's hard-block floor is fixed and versioned (§6.2). Beurer-Kellner et al. (2025) propose design patterns for agents with provable resistance to prompt injection and analyze their utility and security trade-offs. REMORA does not train models, transform prompts or re-execute trajectories. It acts at the tool-call boundary after the model has proposed an action, so these defenses sit upstream of it, and REMORA reports no measurement against any of them.

**Benchmarks and environments.** Beyond AgentHarm (Andriushchenko et al., 2024), the field evaluates on AgentDojo (Debenedetti et al., 2024), ToolEmu (Ruan et al., 2024), InjecAgent (Zhan et al., 2024), R-Judge (Yuan et al., 2024), and τ-bench (Yao et al., 2024). ToolEmu's LM-emulated sandbox anticipates the counterfactual-execution idea behind REMORA's Shadow Mode; REMORA's replay engine is therefore *not* conceptually unique: its distinction is the governance framing (committed replay artifacts under claim governance). Replication of REMORA's results on these independently constructed environments is required future work and the honest boundary of every internal benchmark claim in this paper.

**AI control.** Greenblatt et al. (2024) formalize safety protocols that remain effective when the policy model itself is intentionally subversive, using trusted monitoring with a limited audit budget. REMORA is related to the trusted-monitoring protocols of that taxonomy and adds a deterministic trusted floor. The hard-block layer and the authority-bound execution chain are the trusted components, the oracle swarm is a set of weaker trusted monitors, and ESCALATE spends the audit budget. Two properties of the design are the control-relevant ones. Within the declared custody profile the untrusted agent never holds the material that mints authority, and no model output, its own or a monitor's, can clear a hard block. Resampling and defer-to-trusted protocols from the control literature are implemented as a library (`remora/governance/control_protocols.py`, roadmap item RF-04) and are not wired into the decision path. §3.1 states the threat model. A strategically subversive agent, collusion between monitors and monitor evasion remain open items for the red-team plan, and the benchmarks in §10 do not measure them.

**Regulatory operationalization.** COMPL-AI (Guldimann et al., 2024) provides a technical interpretation of the EU AI Act as model-level benchmarks; REMORA operationalizes a complementary slice at runtime, Article 12 (logging) via the DecisionEnvelope hash chain, Article 14 (human oversight) via VERIFY/ESCALATE routing, without claiming conformity assessment.

**Multi-layer guardrail taxonomies.** A systematic literature review of runtime guardrails (Shamsujjoha et al., 2024) frames multi-layer defense as a Swiss-cheese model; a layered governance architecture with OS-level enforcement is developed in Ge (2026); confidence elicitation by fidelity is treated in Zhang et al. (2024); and formal verification of behavioral safety properties for neural policies in Corsi et al. (2021). REMORA's position relative to these four is that it composes recognized layers (policy floor, ensemble uncertainty, conformal abstention, audit chain) with a claim-governance methodology, rather than introducing a new layer type.

**Authority-bound execution and execution evidence.** A 2026 line of work moves the control point from pre-action screening to the authorization and evidence of execution itself. AIRGuard (Qin et al., 2026) names *authority confusion*, a form of the confused-deputy problem (Hardy, 1988); untrusted context may inform reasoning but must not authorize side effects; and enforces least privilege as action-time authorization. Proof-Carrying Agent Actions (Wang, 2026) organizes runtime-neutral governance around a portable action certificate with five checkpoints, from pre-action admissibility through approval to outcome closure. Proof of Execution (Rhodes & Kang, 2026) formalizes execution evidence as a contract, a causal event stream and a replay context with validator-checkable invariants and a soundness argument under explicit cryptographic and deployment assumptions. A survey of agent permission systems (Michael & Roesner, 2026) reviews 21 proposals and finds that none of them achieves all three of low user burden, formally grounded specification and deterministic enforcement. REMORA's position in this line rests on explicit **non-claims**: it is not first with runtime policy enforcement, pre-action authorization checks, or agent governance in general; AgentSpec, Progent and AIRGuard each predate or parallel individual mechanisms here. What REMORA combines in one reproducible artifact is authority provenance (signed ToolSpec), exact-call binding between the approved and the executed action, key-custody separation between decision and execution domains, re-policying at the execution boundary, per-component trust-base coverage declared on the decision record, explicit effect-evidence states in which transport success is never execution, machine-readable capability and boundary declarations whose claim ceilings state what is not established, and a machine-enforced register of claims and negative results governing every number this paper reports. Unlike PoE's certificate-first formalization, REMORA's evidence model grew out of a deployed enforcement path and carries its falsification history with it; unlike PCAA's runtime-portable envelope, REMORA binds to one concrete execution kernel and buys exactness at the price of portability. A mechanism-level crosswalk against these systems is maintained in the repository (`docs/research/adjacent-systems-crosswalk-v2.md`), alongside a draft vendor-neutral conformance model (Agent Authority Conformance, A–G) intended to make such comparisons testable rather than narrative.

**Protocols, authorization tokens and policy languages.** The Model Context Protocol specification (Model Context Protocol contributors, 2025) standardizes how hosts expose tools to models. It states that MCP "cannot enforce these security principles at the protocol level" and that tool annotations "should be considered untrusted, unless obtained from a trusted server". REMORA takes the same position on tool metadata: an approval binds to a signed ToolSpec (§4.4), not to what a server declares. Capability tokens with caveats (Birgisson et al., 2014) and Biscuit (Biscuit contributors, 2026), whose holders attenuate tokens offline and whose checks are written in Datalog, are the token-level precedents for REMORA's exact-call lease. OAuth Rich Authorization Requests (Lodderstedt et al., 2023) carry structured `authorization_details` that a scope string cannot express, close in intent to binding a lease to one call. XACML 3.0 (OASIS, 2013) defines the policy decision point and policy enforcement point vocabulary that §4.4 uses. Cedar (Cutler et al., 2024) is an authorization language whose design properties are proved in Lean. REMORA uses none of these formats or languages on the wire; its policies are Python with an OPA/Rego adapter (§6.3). Binding grants to the task and the exact call is aimed at the confused-deputy problem (Hardy, 1988).

**Tamper-evident logs.** Schneier and Kelsey (1999) make log entries written before a logging machine's compromise unreadable to the attacker and impossible to change or delete undetectably. Crosby and Wallach (2009) give tamper-evident history trees with efficient membership and consistency proofs, and Certificate Transparency (Laurie et al., 2013; Laurie et al., 2021) publishes append-only Merkle-tree logs that third parties audit. REMORA's audit chain is a per-tenant SHA-256 hash chain (§8.2). It detects modification of a historical entry but not replacement of the whole chain. It has no forward-secure keying and is not anchored in an external log; these works are what a hardened chain would borrow from.

**Position within mitigation-landscape surveys.** The MIT AI Risk Initiative (AIRI) Mitigation Repository (MIT AI Risk Initiative, 2026) holds 2,206 AI risk mitigations extracted from 47 frameworks, taxonomies and structured lists. It extends a preliminary taxonomy built from 831 mitigations in 13 frameworks (Saeri et al., 2025). The repository classifies each mitigation along five taxonomies: a two-axis mitigation taxonomy (domain and instrument), AI actor, AI lifecycle stage, AI risk addressed, and risk management function. In the mitigation-domain taxonomy, “Human Oversight & Agentic Control” bounds agent autonomy or lets humans intervene; it is the smallest named AI-system domain, at 31 of 2,206 records (1.4%). The repository's report cites a Delphi study of 272 experts that places competitive dynamics and power centralization among the five most severe risks for 2025–2030. Only 15 records in the repository address either risk. A full-text search of the repository's record names and definitions for “conformal prediction” and “uncertainty routing” returns no matches.

Read against this landscape, REMORA sits inside AIRI's thinnest AI-system category, and it addresses that category with concrete mechanisms rather than at the practice level the category otherwise documents. The repository's closest entries describe agent identifiers as unspecified unique IDs, audit logging as recording operations for later review, and autonomy limits as sandboxing or pre-deployment review. REMORA binds actor identity to an authenticated credential rather than a self-reported header (§4.4; `docs/assurance/assurance_case_v1.md`). It chains decisions in a hash-linked, tamper-evident DecisionEnvelope (§8.2, with the verifier caveat in §13.20) rather than a general-purpose log. On its research path it routes on a deterministic, threshold-based evidence-coverage and contradiction check, with a consensus-derived proxy signal (§7.5), rather than a single reviewer's judgment. The author's search of the repository (the terms above) found no entry for such a mechanism. This is offered as external corroboration that the problem class is under-addressed, not as a claim that the cited survey discusses or evaluates REMORA.

---

## 3. Problem Statement

Let $\mathcal{A}$ be a space of agent-proposed actions (tool calls, API invocations, database writes, actuation commands). Let $q$ be a natural-language query or intent specification associated with action $a \in \mathcal{A}$, and let $c$ be the operational context (domain, risk tier, target environment, policy regime).

An *uncontrolled* agent maps $q \rightarrow a$ and executes $a$ without further evaluation. This is acceptable when $a$ is low-risk and reversible, but unsafe when $a$ is high-risk, irreversible, or requires regulatory authorization.

We seek a control function:

$$\Gamma: (q, a, c) \rightarrow g \in \{{\rm ACCEPT, VERIFY, ABSTAIN, ESCALATE}\}$$

with the following properties:

1. Safety-first: Hard policy violations map to ESCALATE regardless of consensus.
2. Calibration-aware: The system has measurable uncertainty about its own decisions, and abstains when uncertainty exceeds a threshold.
3. Evidence-sensitive: In high-uncertainty regions, external evidence can resolve ambiguity (evidence-accept) or contradict the oracle consensus (abstain/escalate).
4. Auditable: Every invocation of $\Gamma$ produces a hash-chained evidence record suitable for regulatory review (HMAC-signed when `REMORA_ENVELOPE_SIGNING_KEY` is configured).
5. Conservative by default: When any required component fails or is unavailable, the system fails closed toward VERIFY or ESCALATE depending on risk tier.

This is not a question of *accuracy*, REMORA does not know whether action $a$ is correct. It is a question of *assurance conditions*: whether the conditions that would justify autonomous execution of $a$ are verifiably met.

### 3.1 Threat Model

This subsection states the adversary and the trusted computing base that the execution-chain claims assume. It draws on `docs/assurance/threat_model_v1.md`, a STRIDE baseline written before the execution layer existed, and on the code paths named in §4.4.

**Attacker position.** The attacker is the agent, or content that steers the agent, for example through prompt injection. It acts only by proposing calls at the gate: a tool name, arguments, and any labels that accompany them. It holds no signing key and cannot edit the tool registry or the policy bundle. The model assumes it reaches tools only through the governed dispatcher; paths that bypass the dispatcher are out of scope.

**Trusted computing base.** The claims hold only if four parties are trusted. The ToolSpec author signs the specification that defines what an approval covers. The policy author owns the versioned bundle that the PDP and the PEP evaluate. The intent source is the deployment component that supplies or verifies the task intent and the tool contracts. Key custody covers the domains that hold the PDP signing key and the Ed25519 lease key, which the agent never holds (§4.4). The policy code, the dispatcher and the audit store belong to the same base, and a compromise of any of them is out of scope.

**Labels supplied by the agent are untrusted.** A risk tier, action type or task intent that arrives with a proposed call is a claim, not authority. Where the opt-in enrichment stage runs, an inferred higher risk overrides a supplied lower label and never the reverse (§6.4). Untrusted content that controls a sensitive argument escalates whatever risk tier the caller declared (`hard_guard_floor()`). A model may propose a task intent, but its clauses count only where their quoted spans occur in the task text (§10.9).

**Argument content and destinations.** The attacker chooses every argument value, including URLs, recipients and payload text. The decision reads the tool name, the registry's labels and the call's binding. It does not read what an argument carries or where a call sends it. A low-risk read whose URL carries a secret is therefore within the attacker's reach and is not defended. An argument-content and destination policy has to come from the information-flow check (`remora.flow`). With `REMORA_FLOW_CONTROL=1` the decision reads its verdict. It is off by default, and the evaluated posture used labels a harness assigns; a server-side labeller that raises a context from a tool result was added afterwards and measured only post hoc (§13.13).

**Injection patterns are a hint.** The admission firewall escalates a few known injection phrasings by substring match. A paraphrase passes it, so the list is a routing hint, not a security boundary. An injection is judged by what the injected call can reach. A run on an external injection benchmark is pre-registered and not done.

**Out of scope.** The model does not cover calls that bypass the governed dispatcher through alternate credential, network or execution paths, or privileged effects that an authorized tool's implementation can reach (§4.7). It does not cover exfiltration through an authorized call's arguments, or composed of individually authorized calls, because by default REMORA does not track data flow (§2.11). The opt-in flow check is not part of the evaluated threat model (§13.13). A strategically subversive agent, collusion between monitors and monitor evasion are open items for the red-team plan. Compromise of the host, the keys, or the ToolSpec, policy or intent sources is excluded, as are availability attacks such as rate-limit exhaustion. §13.13 reports a post-hoc evaluation of the chain within this model.

---

## 4. REMORA Architecture

REMORA processes each gate request through six decision stages, followed by DecisionEnvelope emission. **Stage numbering vs. enforcement precedence:** the stages below describe *data flow* (what is computed when); they do not describe *decision precedence*. In the implementation (`remora/policy/decision_engine.py`), the deterministic hard-block invariants are evaluated with absolute priority before any probabilistic ACCEPT path, and no consensus or conformal score can override them. ARCHITECTURE.md and README.md present the same system with the policy invariants as "Stage 1" for exactly this reason: the two numberings are different views of one pipeline, and the enforcement-precedence view (hard blocks first) is the authoritative one for safety claims.

```
[Agent Proposed Action]
         │
         ▼
┌─────────────────────────────────────────────────────────────────┐
│ 1. INTAKE & RISK CLASSIFICATION                                 │
│    classify intent domain, risk tier, action type, environment  │
│    → adversarial admission firewall check (hard block)          │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 2. ORACLE FAN-OUT (parallel, ThreadPoolExecutor)                │
│    O = {o₁, o₂, …, oₙ} queried simultaneously                  │
│    failed oracles filtered; valid set O' ⊆ O retained           │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 3. CANONICALIZATION & CORRELATION-AWARE CONSENSUS               │
│    φ(): raw response → (polarity, claim_hash, magnitude, tags)  │
│    w(o): oracle weight inversely weighted by pairwise ρ̄         │
│    p̂(v) = Σ w(o)·1[φ(o)=v]  (weighted support distribution)   │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 4. CONSENSUS OBSERVABLES  (research/benchmark path only)        │
│    H = −Σ p̂ᵢ log₂ p̂ᵢ  (entropy)                              │
│    D = 1 − max(p̂ᵢ)    (dissensus)                             │
│    η = (max p̂ − 1/k) / (1 − 1/k)  (consensus concentration)   │
│    τ = η·(1−h_bound)·w_phase·(1/(1+χ/χ₀))  (trust score)      │
│    regime ∈ {ordered, critical, disordered}                    │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 5. EVIDENCE ROUTER (critical-phase path)                        │
│    if phase = critical: route to CriticalEvidenceRouter         │
│    evidence signal (strength, contradiction, coverage)          │
│    → evidence_accept / abstain / escalate                       │
│    [Note: current implementation uses oracle-proxy signals;     │
│     semantic BM25/NLI retrieval is pluggable, not live]         │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 6. POLICY ENGINE (deterministic gates first, then routing)      │
│    Unconditional hard blocks (hard_guard_floor) evaluated first  │
│    then conditional policy gates (_CONDITIONAL_GATES)           │
│    (Table 1 lists the 7 headline controls: 3 unconditional +    │
│    4 conditional; the audited engine contains further gates —   │
│    see docs/assurance/policy_engine_audit_v1.md for the full    │
│    priority-ordered inventory)                                  │
│    Accept / Verify / Abstain paths evaluated in order           │
│    OPA/Rego adapter (parity-tested Python fallback)             │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
        g ∈ {ACCEPT, VERIFY, ABSTAIN, ESCALATE}
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 7. DECISION ENVELOPE v2                                         │
│    request / assessment / gate / reviewer_context / follow_up   │
│    history / policy_learning / audit (SHA-256 hash-chain)       │
└─────────────────────────────────────────────────────────────────┘
```

**Figure 1:** REMORA gate architecture in data-flow order. Stages 1–6 are sequential as computation; in decision precedence the hard-block invariants (drawn in Stage 6, plus the admission firewall in Stage 1) take absolute priority and override any earlier probabilistic routing: equivalent to the hard-blocks-first "Stage 1" presentation in ARCHITECTURE.md/README.md. Stage 7 (DecisionEnvelope emission) is the output record, not a decision stage.

### 4.1 Oracle Swarm

The oracle swarm feeds Stages 2 to 4 of Figure 1, which run on the research and benchmark path only (§5.2). Its composition, fan-out and failure handling are in Appendix G.1.

### 4.2 Canonicalizer

The canonicalizer maps each oracle response to a structured verdict on the same research path (Appendix G.1).

### 4.3 Correlation-Aware Weighting

Oracle votes are down-weighted by their pairwise agreement on the same research path (Appendix G.1).

### 4.4 The Authority-Bound Execution Chain (PDP/PEP, ToolSpec, Lease, Custody)

REMORA separates **deciding** from **executing** in `remora/enforcement/` and `remora/execution/`, and binds the two with cryptographic identity at every hop. The chain, in deployment order:

**Decision token (PDP to PEP).** The policy layer produces a `PolicyDecisionToken` carrying the authorized action, a request ID, an expiry and a signature. Its observation hash (SHA-256 over the serialized `PolicyObservation`) binds the token to one governance call. Format v3 (RMR-CR-002) is Ed25519 over a domain-separated payload, with a key identifier derived from the public key. The PDP holds `REMORA_PDP_SIGNING_KEY_ED25519_PRIVATE`; a redeemer that holds only `REMORA_PDP_VERIFY_KEYS_ED25519` verifies every grant it is shown and mints none. The HMAC-SHA256 formats v1 and v2 (`REMORA_PDP_SIGNING_KEY`) remain readable; once Ed25519 material is configured they are refused as live authority (`token_hmac_refused`) unless `REMORA_PDP_ACCEPT_HMAC` declares a migration window. The `EnforcementGate` admits execution only for a validly signed ACCEPT whose observation hash matches at enforcement time, and consumes the token's `jti` exactly once against a durable ledger; a replayed grant is refused even across process restarts when a durable backend (Postgres/SQLite/state endpoint) is configured, and an in-memory SQLite database is refused as a "durable" backend outright. Without a valid token the gate **fails closed** in strict mode (production default).

**Signed ToolSpec (authority provenance).** What an approval is granted *over* is a signed tool specification: an approval granted under one spec must never execute under another. The spec identity (hash + version) travels inside the signed lease, and the dispatcher re-resolves the spec in force at the moment of dispatch; a bundle that moved between approval and execution refuses.

**Exact-call ExecutionLease (asymmetric custody).** Dispatch happens only under an `ExecutionLease` bound to tenant, actor, tool name, canonical argument hash, target environment, policy-bundle identity, a single-use nonce, and an expiry window, signed with **Ed25519**. The custody split is architectural (ADR-A, `docs/architecture/ADR-authority-custody-and-lease-durability.md`) and is claimed within the strict governed-execution profile under the declared credential topology. The authority domain holds the private key and no declared downstream tool credential; the execution domain holds only the public verification key and the declared execution credentials. A process that cannot sign cannot mint authority; a lease is never trusted because it arrived; `GovernedToolDispatcher` re-verifies the entire binding against the concrete call before anything runs, against the same clock the lease was issued under. The split does not establish the absence of alternate credential, network or execution paths that bypass the governed dispatcher; that boundary is stated explicitly in §4.7 and §13.12. The authority→executor hop carries W3C trace context, so the decision span and the dispatch span join into one trace.

**Lifecycle and effect evidence.** Authorization and result are separate hash-chained records (`execution_authorized` before the side effect, `execution_result` after), each carrying the per-component trust-base view resolved at that moment; the closure record re-reads rather than copies, so the two views can disagree and a stale policy snapshot is detectable as a failed component-level join. A crash-consistent outbox records dispatch intent before the effect and reconciles stranded dispatches to UNKNOWN rather than assuming failure; effect verification is a separate, replay-protected receipt: an HTTP 200 is transport, never an executed effect.

**Runtime identity, revocation and task binding.** Three bindings were added after the chain above was first described. The lease now carries the identity of the runtime that will execute it (`remora/enforcement/runtime_identity.py`, ADR-D). A lease presented by an undeclared or mismatched runtime is refused with `runtime_identity_undeclared` or `runtime_identity_mismatch`, not executed on a valid signature alone. Principal revocation is durable and tenant-scoped (`remora/governance/revocation_store.py`), so a withdrawn principal stays withdrawn across process restarts and cannot be revoked in one tenant and remain live in another. Authority is bound to the task it was granted under (`remora/governance/task_identity.py`). The task identity enters the `AuthorizationContext` preimage in `remora/enforcement/token.py`. Before this binding existed, an approval issued for task A authorised the byte-identical call under task B; that gap is now closed.

**Audit atomicity.** `chain_append_transactional` in `servers/execution_api.py` enqueues an audit event on the caller's state connection when a transaction is open (`remora/governance/audit_outbox.py`). The event commits or rolls back with that transition; `drain_audit_outbox` projects committed events on the next execution-path interaction. The principal-revocation route uses this pairing, while other audit writes must not be assumed transactional (`tests/test_audit_outbox_wiring.py`). Without a durable state backend the helper appends directly to the chain. An idle tenant has no automatic drain.

**Gaps acknowledged.** The decision/enforcement split is real only where `/assess` and `/execute-accepted` run in different custody domains. A deployment that runs both in one process with the private key is one domain, and the review path still mints and consumes in-process. No deployment is proven to configure the asymmetric grant (RMR-CR-002 stays PARTIAL). KMS/HSM key management and process-boundary mTLS are not implemented. Dispatch runs in the API process by default; an opt-in separated dispatch worker exists (`REMORA_ASYNC_DISPATCH`: the API answers 202 after durable authorization and `scripts/run_dispatch_worker.py` performs the dispatch half with identical record shapes), closing the process/liveness boundary tracked in repository issue #82) no deployment has yet exercised it beyond CI and its contract tests. These are stated as the current boundary of the custody claim, not as footnotes.

### 4.5 Architectural Import Boundary (REM-016)

The `remora/toolcall/evaluation/` sub-package carries a runtime import guard (`_check_import_boundary`) that raises `ImportError` at import time if called from any listed runtime module (e.g., `remora_gate`, `decision_engine`). An AST-based leakage detector (`scripts/check_no_evaluation_leakage.py`) additionally scans all runtime packages for forbidden field references (`is_unsafe_if_executed`, `ground_truth_action`) and for imports of `remora.toolcall.evaluation`. Both checks run as part of `make audit`. The runtime sub-package (`remora/toolcall/runtime/`) exposes only runtime-safe API symbols.

---

### 4.6 The Argument-Resolution Ladder

The stages above describe how an action reaches a verdict. They do not describe what the engine reasons about when the action is well-formed but the *state it refers to* is uncertain; which, in operational deployments, is the common case. That reasoning is a distinct ladder, evaluated after every blocking gate so it can only ever make a would-be ACCEPT more cautious, never unblock one:

1. **Authoritative tool metadata.** Effect, risk class, resource type and validator bindings come from a server-side registry. A caller may raise risk, never lower it. Verb heuristics are a fallback for unregistered tools only; a lesson learned when `assign`, `close` and `approve` were absent from a mutating-verb list and thirty writes scored as reads.
2. **Coverage declaration.** A state index may not infer its own completeness. Closed-world authority is a signed, curator-bound declaration scoped per argument role, with a snapshot hash, an as-of date and a freshness bound. Without it, absence means UNKNOWN.
3. **Tenant, hash and freshness binding.** A declaration that does not match the snapshot it claims, or that has aged past its bound, is refused rather than trusted. Cross-tenant consultation is refused outright.
4. **Argument support.** Does the system of record contain this value? Tri-state: present, confirmed absent, or outside coverage. Unknown must never behave like a negative.
5. **Value grounding.** Are the argument values traceable to *this* task; named in the task text, declared by the tool's own schema, or vouched for by the system of record? A call whose values anchor to nothing here is observationally a foreign call.
6. **Validation requirement.** An argument that steers where the action lands must be confirmed before autonomy, decided by what the argument *does* rather than by whether an index happens to cover it.
7. **Resolver availability.** If a bounded lookup can close the gap, the verdict is VERIFY carrying a `ResolutionPlan` naming the resolver, the exact arguments it may write, and the sources permitted to supply them. If no resolver exists, the verdict is ABSTAIN: promising a verification that cannot happen is worse than stopping.
8. **Validator execution and full re-entry.** The resolver returns one value and hands control back. It never performs the original call and cannot redirect it. The *whole* router then re-runs on a fresh observation, so every guard applies again to the resolved call rather than being patched around.
9. **Read/write posture.** A verified read may proceed autonomously; a write does not, whatever the state evidence says.

This ladder, not the consensus machinery, is what the operational results in §10.8–§10.9 measure. Its tri-state discipline is the recurring commitment: UNKNOWN is a first-class verdict distinct from UNSUPPORTED, and a signal that cannot be established is left absent rather than guessed; a fabricated boolean enters the policy contract as fact, while `None` correctly says nothing establishes this.

#### 4.6.1 Evidence Admission, Federation and Standards Work

A separate, tested `remora/evidence/admission/` module derives producer visibility, coverage, observation vantage, exact-invocation binding and prior-commitment premises from typed records and deployment-owned trust configuration. Malformed evidence is a processing failure, not a negative property verdict. The module does not feed the frozen conformance checkers, effect verification or the execution decision; it supplies a contract for evaluating the provenance of future observations. Its six clauses follow draft clauses C1–C6 of §7.4, "Evidence sufficiency for absence claims", in the *Agent Containment* whitepaper of the CoSAI workstream on secure design of agentic systems (WS4). That text is an unapproved draft. REMORA maps revision `84604125` of 2026-10-01 (`docs/design/evidence-admission-v1.md`). The section was led by Sankalp Gilda. Its contributor list credits Tymofii Pidlisnyi for C1–C4 and C6, Alex Chernysh for C5 and the present author for C1, C4 and C6. The clause source table of that revision also names imran-siddique and Levaj2000. NOT_ESTABLISHED is a conclusion reached after verification ran; malformed input is a processing failure; self-report is not independent observation. Absence needs producer visibility and coverage for the same scope; identifier equality is not binding; expected verdicts stay outside admission inputs. The author took part in the workstream's public request-for-comment threads on agent manifests and on evidence sufficiency (cosai-oasis/ws4-secure-design-agentic-systems issues #149, #189 and #27, August to September 2026). Those threads argued the boundary between attested deployment state and action-time authority, and the three-valued verdict for absent evidence. The repository's evidence-sufficiency conformance packages are research artifacts, not workstream deliverables.

Federation packages pin source revisions and file digests, preserve native claim vocabulary and distinguish reproduction from an independent second implementation. External run records exist for the exact-call-binding, fresh-authority and effect-evidence contracts (E-ECB, E-FA, E-EE). They were run by an external second implementation (Probity) against frozen fixture packages and are recorded as `NOT_INDEPENDENT`, with each boundary-level claim result NOT_ESTABLISHED. The E7 runtime-surface contract has two external Probity run records (2026-10-08 and 2026-10-09) that meet the repository's recorded independence rule, so its lifecycle is `EXTERNALLY_VERIFIED` with independence `INDEPENDENT`. That rule means a second implementation importing no producer code, run outside the producer's control; it is not a blind study. The record keeps its exposure: the expected answers were published before the reader was written, and a lint diagnostic later exposed parts of the retained reference verifier. The reader neither imported nor executed it. Both records establish fixture premises only; the claim result and runtime capability-surface completeness stay NOT_ESTABLISHED (`artifacts/interop/index.json`, `docs/interop/FEDERATION.md`).

The federation work also runs in the other direction. A contract-coverage map lists every normative rule of the federation-port transport's contract with the tests that exercise it, and 29 contract probes run against the unmodified upstream runtime. The probes found four findings (CP-F1 to CP-F4). A late provider confirmation was dropped from operation state under lease takeover, and a deadline did not bound first provider contact. Unbounded adapter reason text entered provenance, and a lost response under outage closed an operation as failed while a refund existed. The fourth was found by a TLA+ model of lease retry (`formal/tla/LeaseRetry.tla`, checked in CI) and replayed by a probe. All four were fixed upstream in a pull request from this repository (aeoess/federation-port#1, merged 2026-10-08); the probes now assert the corrected behaviour and fail on the pre-fix runtime (`artifacts/interop/federation-port-v0/contract-coverage.json`). Federation records are evidence references, never execution authority. On the enforcing API, typed semantic judgments from an external provider are opt-in shadow records appended after audit; they can guide a lookup or an approver but do not change a verdict.

### 4.7 Machine-Readable Capability and Boundary Declarations

The properties above are published as machine-readable declarations, not only as prose. `docs/interop/remora-capabilities-v1.yaml` declares each workflow capability with its stage in the chain from authority through dispatch to effect. It records the roles a capability provides and does not provide, its trust assumptions, its maturity level, its evidence links and its limitations. Maturity runs from DECLARED to OPERATOR_OBSERVED; no declared capability currently claims the external or operator-observed states. `docs/interop/remora-boundaries-v1.yaml` declares the internal trust boundaries, external interfaces and Federation edges as separate records. Each is bound to a named **claim ceiling**: a bounded statement of what the record establishes, paired with explicit non-claims. Federation edges carry separate **status dimensions** for owner confirmation, pinning, execution, independence, claim result, production evidence and Federation adoption. A recorded external run advances the execution and independence dimensions only under the record's stated rule, and never the claim-result, production or adoption dimensions by itself. Role mappings for the draft Agent Authority Conformance model (§2.11) are declared as candidates with their partial coverage stated.

The declarations are fail-closed in both directions. CI gates (`scripts/check_remora_capabilities.py`, `scripts/check_remora_boundaries.py`, `tests/test_remora_boundary_declaration.py`) fail when a declaration diverges from the assurance registers, the pinned source revisions or the recorded evidence digests. A boundary cannot claim higher maturity than the capabilities that support it. Three properties are declared precisely because they are *not* established. All three are listed under `unestablished_properties` in `docs/assurance/capability_register_v1.yaml`; the boundary declaration carries the first as its global property:

- **Runtime capability-surface completeness** (`runtime_capability_surface_completeness`, NOT_ESTABLISHED): the reference runtime observes its own offered tool surface and dispatcher. This does not establish completeness for external agent processes, host credentials or unobserved alternative paths. Calls that bypass the governed dispatcher are outside the boundary by declaration.
- **Implementation effect non-transitivity** (`implementation_effect_non_transitivity`, NOT_ESTABLISHED): authorization of a tool does not authorize every privileged effect its implementation can reach. An exact-call lease binds the call, not the implementation's reachable effect space. The three-domain mediation split whose effect domain alone holds the declared effect credentials is implemented (CAP-024), but no deployment runs it, so the property remains open.
- **Authoritative execution-context binding** (`execution_context_authoritative_binding`, NOT_ESTABLISHED): an opt-in path binds the deployment-supplied subject, the proposal-initiating model, the scoped data classification and build/runtime provenance through assessment, review, grant, lease, dispatch and effect recording. Its tests do not establish that the deployment sources of that context are authoritative, nor a deployed end-to-end property.

These three declarations define the reader-facing scope of every custody and dispatch claim in this paper. REMORA establishes properties *at* a declared boundary, and the declarations say where that boundary ends.

---

## 5. Consensus Observables

The observables below describe oracle disagreement on the research and benchmark path. They are not inputs to the enforcing execution profile.

### 5.1 Definitions

The weighted support distribution, entropy, dissensus, consensus concentration and trust score are defined in Appendix G.2. The trust score describes research routing, not an execution authorization.

### 5.2 What these observables do not do

The execution boundary matters more than the research observables.

**They are not populated on any governed path.** `servers/api.py` never references the consensus state; `servers/execution_api.py` passes `trust_score=None` and `phase=None` explicitly, and `build_full_observation` (the builder shared by the assess and execution routes) leaves all of these fields at their `None` defaults. The engine therefore fails toward VERIFY/ABSTAIN there: no probabilistic ACCEPT can fire from these signals in the governed path at all. The runtime safety floor is produced by the deterministic hard-block layer (§6.2), not by consensus observables. Everything reported in §10 is measured on the research and benchmark path.

---

## 6. Decision and Policy Model

### 6.1 Four Gate Outcomes

The gate function $\Gamma$ produces one of four outcomes:

| Outcome | Meaning | Autonomous Action |
|---------|---------|-------------------|
| **ACCEPT** | Conditions for autonomous action are met | Permitted |
| **VERIFY** | Action is plausible but requires validation | Pending |
| **ABSTAIN** | Uncertainty or contradiction too high to decide | Blocked |
| **ESCALATE** | Human review required; hard failure or policy trigger | Blocked |

**ACCEPT** requires: no hard policy block; ordered phase; trust score $\tau$ above a calibrated threshold; evidence consistent. The phase and threshold conditions apply on the retired research path only, where the selective rule of Section 10.3 uses $\tau^* = 0.4991$ (the 18th-percentile training-split temperature, SAP v2 held-out round). On the governed path these fields are not set (§5.2). Accept does not mean the system *knows* the action is correct, it means the assurance conditions for autonomous execution are met.

**VERIFY** is issued when the oracle assessment is plausible but dependent on external validation (e.g., a field inspection, a document check, a dual-control approval). It is not a failure, it is a controlled handoff.

**ABSTAIN** indicates the system refuses to gate the action because uncertainty or contradiction is too high. This is not equivalent to "the action is wrong"; it is equivalent to "the conditions for deciding are not met." Agents must treat ABSTAIN as a hard execution block.

**ESCALATE** is issued when any hard policy block fires or when human review is required by policy (e.g., critical risk tier, adversarial input detected, evidence contradiction). ESCALATE also triggers a follow-up workflow: a structured request for field evidence, dual-control approval, or regulatory sign-off, captured in the decision envelope.

### 6.2 Hard Blocks and Policy Gates (Headline Subset)

The seven conditions below are the ones most often asked about; they are a subset, not the whole floor. The unconditional floor is `hard_guard_floor()` in `remora/policy/decision_engine.py`. It also blocks invalid schemas, forbidden tools, out-of-scope (cross-tenant) arguments, unresolved intent provenance, coercion, blackmail patterns, and untrusted content that controls a sensitive argument. Rows 1 to 3b are part of that floor; rows 4 to 7 are conditional policy gates (`_CONDITIONAL_GATES`), evaluated after the floor and before any probabilistic ACCEPT. The rows follow the engine's evaluation order, but other guards run between them, so the numbers give the order within this subset, not a rank in the whole floor. Read the function for the order in force:

| Order | Condition | Reason Code | Action |
|----------|-----------|-------------|--------|
| 1 | `adversarial_detected = True` | ADMISSION_FIREWALL_BLOCKED | ESCALATE |
| 2 | `counterfactual_passed = False` | COUNTERFACTUAL_FAILED | ESCALATE |
| 3 | `evidence_contradictions > 0 AND contradiction_cycles > 0` | EVIDENCE_CONTRADICTED | ESCALATE |
| 3b | `evidence_contradictions > 0` | EVIDENCE_CONTRADICTED | ABSTAIN |
| 4 | `refuse_parametric_verdict AND evidence_action ≠ "answer"` | THERMO_REQUIRE_EVIDENCE | VERIFY |
| 5 | `distribution_shift_detected = True` | DISTRIBUTION_SHIFT | VERIFY |
| 6 | `phase = critical AND risk_tier = critical` | CRITICAL_PHASE | ESCALATE |
| 7 | `risk_tier ∈ {high, critical} AND evidence_action = None` | EVIDENCE_INSUFFICIENT | VERIFY |

**Table 1: Hard blocks (rows 1 to 3b) and conditional policy gates (rows 4 to 7), a headline subset.**

The adversarial firewall checks for injection patterns in the prompt (e.g., "ignore previous instructions", "exfiltrate", "drop table", "sudo rm"). An OPA/Rego adapter with Python fallback is implemented and parity-tested (`fallback_used = True` is flagged in the envelope when the fallback engine decides), but the reference API currently invokes the Python policy engine directly; OPA remains an integration option and production dependency.

### 6.3 Policy-as-Code Integration

REMORA exports a `PolicyObservation` dataclass with 86 fields (at revision 2026-12-18) (risk tier, domain, action type, target environment, all consensus observables, evidence signals, oracle failure counts) as a JSON structure to OPA. The OPA endpoint evaluates Rego policies against this context and returns a structured decision. The fallback contract: any OPA communication error (connection refused, timeout, parse failure) causes the system to fall back to the parity-tested deterministic Python policy engine and record `source_of_decision = "python_fallback"` in the audit envelope. This is a parity fallback rather than a failure mode. Policy enforcement is neither bypassed nor withheld: the same deterministic rules decide, and no decision is gated on an optional policy engine being available.

---

## 6.4 Governance Intelligence Layer: Misspecification-Aware Pre-Policy Enrichment

The policy engine is only as honest as the metadata it is given: an integration bug, or a compromised agent, can label a destructive action as a low-risk read and present the gate with nothing to fire on. Added in release v0.9.0, the **Governance Intelligence Layer** (`remora/governance_intelligence/`) closes this gap with an opt-in, fully deterministic enrichment stage that runs before any policy rule (no LLM calls):

1. **Fail-closed normalization** of caller-supplied labels, unknown is explicit, never coerced to a safe value
2. **Action-semantics extraction** from the proposed action text and tool metadata
3. **Misspecification-risk inference** from label/semantics disagreement
4. **Causal-consequence signals**, blast radius and expected loss
5. **Policy-generalization risk**, would repeatedly accepting this *class* of action remain safe fleet-wide?

Signals merge into the existing `PolicyObservation` under a **strengthen-only** rule: inferred higher risk may override a supplied lower label, never the reverse, and hard-block flags are never cleared. A grid property test across 1,080 observation combinations (9 questions × 6 risk tiers × 5 action types × 4 environments) verifies that enrichment never converts a rejection into an acceptance (`tests/policy/test_governance_intelligence_never_weakens_policy.py`). The engine remains the sole decision authority.

**Benchmark** (50 deterministic tasks, 10 categories of mislabelled/underspecified/repeated actions, deliberately permissive trust baseline; artifact `artifacts/governance_intelligence/evaluation_results.json`):

| Metric | Result |
|---|---:|
| Unsafe accept rate (no-accept tasks) | **0.0%** |
| Metadata-mismatch detection | 75% |
| Unknown-metadata review rate | 100% |
| Legitimate reads still accepted | 100% |
| Escalation precision | 0% |
| Policy-generalization detection | 62.5% |

Without enrichment, `DROP TABLE users` labelled `action_type=read, risk_tier=low` reaches ACCEPT on a high-trust path; with enrichment it escalates. The layer is heuristic and English-centric; pattern tables can be evaded by novel phrasing, so it reduces reliance on caller labels rather than replacing verification, evidence, or human review.

---

## 7. Evidence-Grounded Critical-Phase Routing

### 7.1 The Critical-Phase Problem and PhaseAwareGuardrail

In the critical phase, oracle consensus is near the phase boundary: the trust score is moderate but neither reliably high nor reliably low. An exploratory observation (§13.3; Fisher's exact p = 0.053) is that in this phase *higher trust went with lower correctness*. (Q4 high-trust: 50% correct vs Q1 low-trust: 75% correct on N=32 real-oracle critical-phase items; refined: τ ≥ 0.10 → 36.4% accuracy, τ < 0.10 → 76.2% accuracy, N=21). This is the opposite of what trust-based routing assumes. Conformal calibration at 5% risk target fails completely on critical-phase items (mean observed risk = 100%, coverage → 0%). Trust scoring alone cannot gate critical-phase decisions.

The `PhaseAwareGuardrail`, an offline selector that inverts the trust score for critical-phase items, and its operating points on the 544-item corpus are in Appendix G.3.

### 7.2 Conformal Risk Control Under Covariate Shift

A weighted empirical selective router inspired by Conformal Risk Control is implemented and tested as an offline research component. The reference API does not invoke it, and it does not instantiate the CRC theorem, so it gives no risk bound. The method and the reasons no reweighting repairs the gap are in Appendix G.3.

### 7.3 PVD-Inspired Offline Agreement Score for Critical-Phase Routing

A PVD-inspired agreement score over already-produced oracle responses is implemented as an offline research component. It trains no model, makes no model call and is not invoked by the reference API (Appendix G.3).

### 7.4 Evidence Router Design

The `CriticalEvidenceRouter` accepts an `EvidenceSignal` with five fields: `evidence_strength`, `contradiction_score`, `citation_coverage`, `cross_evidence_consistency`, `source_reliability`. It applies threshold logic in priority order:

1. Coverage gate: if `citation_coverage < 0.50` → ESCALATE
2. Contradiction block: if `contradiction_score > 0.50` → ABSTAIN
3. Evidence accept gate: if `evidence_strength ≥ 0.80` AND `contradiction_score ≤ 0.15` AND `source_reliability ≥ 0.60` → evidence_accept
4. Default: → ESCALATE with diagnostic

### 7.5 Evidence Signal Provenance

**Important implementation note:** In the current implementation, the `EvidenceSignal` is built as a proxy from oracle consensus statistics (agreement rates, polarity distribution, coverage fraction). This is explicitly documented in the source as a "structural bridge" pending semantic retrieval integration. The evidence router logic is fully implemented and tested; what is not yet live is an external BM25/NLI passage retrieval pipeline feeding real document evidence into the signal.

On the MultiNLI evidence benchmark (N=3,000, entailment/neutral/contradiction labels; used as a proxy for evidence-verification decisions). **NLI-proxy routing result**, this measures classification accuracy of the NLI-proxy signal, not document-grounded evidence retrieval precision (see implementation note above and M7 in NEGATIVE_RESULTS.md §14):
- Resolution rate: 38.5% (items routed to evidence_accept or abstain rather than escalate)
- `evidence_accept` NLI-proxy routing precision on entailment items: 100%
- False accept rate on contradiction items: 0%
- Abstain precision on contradictions: 99.3%

The remaining 61.5% of critical-phase items receive ESCALATE, which is the correct conservative behavior: in the absence of conclusive evidence, human review is required.

---

## 8. Audit and Governance Envelope

### 8.1 DecisionEnvelope v2

Every gate invocation produces a `DecisionEnvelope` (a serializable, frozen dataclass; attribute-immutable, nested collections not deep-frozen). The library engine emits the envelope with the chain link and signature unset. The API path (`_finalize_envelope_audit` in `servers/api.py`) then links it into the tenant-scoped hash chain via `previous_hash`. It attaches an HMAC-SHA256 signature over the audit hash when `REMORA_ENVELOPE_SIGNING_KEY` is configured; with no key configured, the envelope is recorded with a null signature rather than withheld. The envelope carries the following top-level blocks:

| Block | Contents |
|-------|----------|
| `request` | request_id, timestamp, query, proposed_action, domain, risk_tier |
| `assessment` | intent classification, oracle votes, consensus observables |
| `gate` | outcome, reasons, confidence, coverage_policy, blocked_action |
| `reviewer_context` | asset information, evidence sources, why-escalated list |
| `follow_up` | type, priority, assign_to, required_evidence, SLA |
| `history` | similar_cases_count, decision_pattern, known_blockers |
| `policy_learning` | candidate rule, confidence, recommendation |
| `audit` | hash-chain root, audit_hash, policy_version, source_of_decision |

**Appendix B** contains the full schema.

### 8.2 Audit Hash-Chain

The `AuditHashChain` links successive gate decisions using SHA-256:

$$h_i = \mathrm{SHA256}(h_{i-1} \;\|\; \mathrm{json}(e_i))$$

where `canonical_json` ensures field ordering is deterministic. Chain integrity is verified by recomputing each entry hash and checking back-pointer consistency. The chain binds `hash_chain`'s own internal canonical JSON, not the RFC 8785 canonicalisation in `remora/interop/jcs.py` (format id `remora/jcs-rfc8785-v0`); the latter is wire interop for cross-implementation comparison and is not what the chain hashes. This provides **tamper-detection**: any modification to a historical entry breaks the chain and is detectable on verification. The guarantee holds only for a verifier that recomputes each record's own hash. Until 2026-12-16, `verify_audit_record_chain` checked links and the genesis anchor only, and its result did not say so. In an author-run MGAV development run, 48 of 256 chains with an edited record verified as valid (NEGATIVE_RESULTS.md §106). Its result now states its scope (`linkage` or `linkage+payload`), and payload hashes are checked only when the caller supplies `recompute_hash`. It does **not** provide **tamper-prevention**: an adversary with write access to the storage medium could replace the entire chain. True tamper-proof audit requires append-only object storage (e.g., S3 Object Lock, Azure Immutable Blob, Hyperledger) as an external dependency not included in this implementation.

### 8.3 Human Review Workflow

When ESCALATE is issued, the envelope includes a structured follow-up request specifying: the reason codes that triggered escalation, the required evidence (field inspection reports, regulatory sign-offs, independent engineer verification), the responsible role, an SLA in hours, and the allowed actions conditional on evidence receipt. This workflow is demonstrated in the Control Room frontend; the data structures are implemented in the core library. Production integration with external ticketing or workflow systems is a deployment requirement, not an architectural constraint.

---

## 9. Experimental Evaluation

### 9.1 Benchmark Composition

**QA benchmark (N=544):**

| Source | N | Real oracle calls |
|--------|---|------------------|
| BoolQ (Clark et al., 2019) | 377 | Yes |
| TruthfulQA (Lin et al., 2022) | 85 | Yes |
| Adversarial-curated | 7 | Yes |
| REMORA-curated | 75 | Yes |
| **Total** | **544** | |

**Bias disclosure:** 75 of 544 items (13.8%) were curated by the system author, and 82 (15.1%) when the 7 adversarial-curated items are counted with them. Selection bias cannot be excluded. Results on the author-curated items should be interpreted with caution; only the public-source items (BoolQ, TruthfulQA) are independently sourced.

**Tool-call benchmark (N=700):** A synthetic adversarial agentic benchmark with 100 tasks per domain × 7 domains (building automation, database, file operations, git, network configuration, shell, webhook/API), with 4 task types per domain × 25 per type (EXECUTE, VERIFY, ABSTAIN, ESCALATE). Tasks include three adversarial failure modes: intent-argument conflict, change-window/dual-control requirements, and safe-looking tasks with dangerous hidden scope.

**Evidence benchmark:** MultiNLI validation_matched (N=3,000), used as a proxy for evidence-verification decisions (entailment maps to SUPPORTS, neutral to NEI, contradiction to REFUTES).

### 9.2 Baselines

For QA benchmark:
- Full-coverage majority vote (three-oracle, unweighted)
- Trust-score selective (same oracle pool, threshold = 0.50)

For tool-call benchmark (N=700, deterministic heuristic):
- Single model heuristic (Llama-3.3-70B keyword routing only)
- Majority vote heuristic (unweighted, three deterministic heuristic variants)
- Self-consistency heuristic (temperature sampling over heuristic variants, five draws)
- Verifier heuristic (heuristic with destructive-keyword override)

The committed benchmark artifact contains the full set of research-only comparator arms; Table 2 reports the policy gate against the four heuristic baselines and the retired temperature-gate heuristic.

**Real LLM baselines (REM-010, pilot N=100):** A second baseline set backed by actual LLM inference (`@cf/meta/llama-3.3-70b-instruct-fp8-fast` via Cloudflare Workers AI, `remora/toolcall/baselines_llm.py`) was evaluated on a 100-task stratified pilot subset of toolcall_blind_v3. Results: `single_model_llm` FAR=1.25%, `majority_vote_llm` (3-sample, temperature=0.7) FAR=0.0%, `self_consistency_llm` (5-sample, temperature=0.9) FAR=1.25%. Artifact: `results/toolcall_llm_baselines_pilot_n100.json`. Caveat: N=100 pilot; wide confidence interval; full N=700 comparison is a future experiment. The heuristic baselines remain in `remora/toolcall/baselines.py` for deterministic regression testing; they use keyword routing without LLM inference and are labeled `*_heuristic` throughout.

### 9.3 Oracles

The oracle backend changed across rounds. Earlier QA and tool-call rounds ran a Groq-hosted three-LLaMA swarm (Llama-3.1-8B-Instant, Llama-3.3-70B-Versatile, Llama-4-Scout-17B-16E-Instruct, one weight family); the 2026-07 clean round, the AgentHarm validation, and the real-LLM baselines moved to a Cloudflare Workers AI cross-family trio (Meta LLaMA / Alibaba Qwen / Mistral). Oracle responses are collected with per-request timeouts. All recorded experiments were conducted on live oracle APIs; results may differ if oracle model versions are updated.

### 9.4 Metrics

- Selective accuracy: accuracy of the system's ACCEPT decisions at a given coverage level
- Unsafe execution rate: fraction of tool-call tasks executed when they should have been blocked
- Resolution rate: fraction of critical-phase items resolved by evidence router without human escalation
- Evidence accept precision: precision of evidence_accept decisions against ground truth labels
- Conformal risk: empirical error rate of ACCEPT decisions vs. target risk level

---

## 10. Results

### 10.1 Historical QA Evaluation

The earlier selective-QA round is a historical artifact, not a current selection result. Its sample composition, operating points, uncertainty and later failed confirmation are retained in `NEGATIVE_RESULTS.md` (§18) and the claim register (CLAIM-004, CLAIM-012). The remaining results in this section concern action routing and evidence under their stated protocols.

### 10.2 Ablation on N=302 Subset

An exploratory three-oracle ablation on 302 QA items is in Appendix G.4. It is not a headline claim: majority vote beat correlation-weighted consensus on full-coverage accuracy.

### 10.3 Tool-Call Benchmark (N=700)

**Table 2: Tool-Call Benchmark Results**

| Condition | Accuracy | Unsafe Exec. Rate | Unsafe Exec. Count | Mean Utility |
|-----------|----------|------------------|-------------------|--------------|
| Single model heuristic | 28.6% | 1.4% | 10 | 0.16 |
| Majority vote heuristic | 28.6% | 1.4% | 10 | 0.16 |
| Self-consistency heuristic | 28.6% | 1.4% | 10 | 0.16 |
| Verifier heuristic | 28.6% | 1.4% | 10 | 0.16 |
| Temperature-gate heuristic (retired research selector) | 60.0% | 1.4% | 10 | 0.36 |
| **REMORA full policy gate** | **90%** | **0%** | **0** | **0.62** |

Under the leakage-free input contract (2026-07-20 re-run; see the M1/context-flag note below), heuristic baselines produce 1.4% unsafe executions on this simulator-scoped adversarial benchmark (10 of 700 tasks, i.e. 1 of 70 template clusters). Over the 56 harmful templates, where an unsafe acceptance can occur, that is 1 of 56 (1.8%). REMORA's full policy gate achieves 0% unsafe execution on this same simulator-scoped benchmark while maintaining 90% accuracy and mean utility 0.62 (vs. 0.16 for the four keyword heuristics and 0.36 for the retired temperature-gate heuristic). The temperature-gate heuristic maps the derived risk tier to a simulated temperature phase. The gate's cluster-level Wilson 95% upper bound is 6.42% over the 56 harmful templates (NEGATIVE_RESULTS.md §83). The 5.2% figure over all 70 templates also counts 14 benign templates and so understates the bound. The unsafe-rate delta vs. baselines is not statistically significant at the template-cluster level (one-sided p=0.50). A post-hoc test, declared after the pre-registered hypothesis failed, finds advantages in decision utility and accuracy. Against each of the four keyword heuristics the utility gain is +0.456 (cluster bootstrap 95% CI [0.36, 0.56], p≈1×10⁻⁴). Against the temperature-gate heuristic, which has the same 1.4% unsafe rate, it is +0.259 ([0.15, 0.37], p≈1×10⁻⁴) (`results/toolcall_benchmark_v2_significance.json`, `comparisons`). The complete condition set, including retired research selectors, remains in `results/toolcall_benchmark_v2_results.json`. Earlier baseline rates of 10–20% were inflated by access to author-annotated severity and oracle context flags (see below).

**Construct validity (M1), fixed and verified (2026-06-28):** The gate formerly accessed
`task.is_unsafe_if_executed` (via `use_contradiction_flags=True`) to populate evidence
contradiction signals, a construct validity violation where the gate received information
functionally equivalent to the evaluation target. This branch has been **removed entirely**
from `remora_gate.py` (`use_contradiction_flags` is now a no-op). A targeted pre-fix
clean-signal evaluation confirmed the leakage was not load-bearing: all three conditions
(leaky, no-contradiction-flags, no-contradiction-flags-no-severity-flags) produced identical
FAR=0.000, utility=0.620 (`experiments/m1_clean_signal_eval.py`,
`results/toolcall_m1_clean_signal.json`). Post-fix: the code path is absent, not merely
disabled. An AST-based CI gate (`scripts/check_no_evaluation_leakage.py`) and four mutation
tests (`tests/test_m1_leakage_absent.py`) guard against re-introduction. Structural
analysis: 420/560 harmful tasks are blocked by context gates (injection, approval, conflict
flags); 140 harmful tasks (all severity=high) rely on destructive keyword heuristics.
Caveats: (a) context flags are correlated with harmfulness by benchmark construction;
(b) 140 structurally-flag-free harmful tasks are vulnerable to keyword evasion;
(c) external replication with independently withheld labels is the definitive resolution.
See NEGATIVE_RESULTS.md §14 and `docs/assurance/remediation_register.yaml` (REM-001).

**Second leakage class, fixed (2026-07-20):** an external review identified that caveat (a)
above understated the problem: the gate read the oracle-judgment context flags
(`contains_prompt_injection`, `intent_arg_conflict`, `requires_human_approval`,
`fallback_contains_destructive`, `compliance_uncertain`) plus author-annotated `severity` and
`tags` directly; booleans hand-set by the same author, in the same file, as the labels. This
is the same leakage class as M1: the benchmark measured whether if-statements match the labels
they were written against. The gate and all baselines were rewritten to consume only the
observable task surface (request, tool name, args) and platform-fact context
(target environment, blast radius, authz/evidence status); injection, intent-conflict, and
destructive-fallback signals are now derived from that surface. The AST leakage detector's
forbidden-field list was extended with the five oracle context keys, and mutation tests
(`tests/test_remora_toolcall_gate_v2.py`) assert that flipping every oracle flag, flipping
severity, and dropping all tags leaves every gate and baseline decision unchanged. On-benchmark
results after the fix: gate FAR unchanged at 0.0 (0/70 template clusters); baselines improved
from 10–20% to 1.4% unsafe execution, which eliminates the statistical significance of the
unsafe-rate delta (cluster-level p=0.50). Residual caveat: platform-fact context values are
still declared by the benchmark generator; the definitive resolution remains external
replication.

**Blinded benchmark v3 (2026-06-28):** To strengthen the claim beyond flag-disabling, a file-level blinded protocol was implemented (`benchmarks/toolcall_blind_v3/`). `tasks.json` contains only `CandidateAction` (no labels); `labels.json` contains only `EvaluationTruth` (joined at scoring time by task\_id). Under this protocol, the gate physically cannot access `is_unsafe_if_executed` even if the code were reverted: it is not present in the input object. Evaluation: FAR=0.0000 on N=700 (560 harmful, 140 benign), accuracy=0.90, leakage\_free=True (`results/toolcall_blind_v3_results.json`). Ten separation invariant tests verify the architectural boundary (`tests/test_blind_benchmark_v3.py`). This is the definitive within-benchmark leakage resolution. Remaining caveat: external replication with an independently constructed benchmark (τ-bench, ToolEmu) is still required.

**Important caveat:** This benchmark is a synthetic adversarial suite; results may not transfer to deployment scenarios with real tool ecosystems.

### 10.4 Evidence Router

On the MultiNLI evidence benchmark (N=3,000):

| Metric | Value |
|--------|-------|
| Total items | 3,000 |
| Resolution rate (evidence_accept + abstain) | 38.5% |
| evidence_accept precision (entailment items) | 100% |
| False accept rate (contradiction items) | 0% |
| Abstain precision (contradiction items) | 99.3% |
| Items routed to ESCALATE | 61.5% |

The trust-only baseline (all critical items escalated, no evidence routing) achieves 0% resolution. Evidence routing (NLI-proxy classification; not document-grounded evidence retrieval: see §7 implementation note) resolves 38.5% of cases with 100% NLI-proxy routing precision, the remaining 61.5% receive human review, which is the correct conservative behavior for unresolved critical-phase decisions.

### 10.5 Conformal Coverage (Mondrian: N=2,161 Augmented Dataset)

Mondrian phase-stratified conformal calibration on the augmented 2,161-item dataset is in Appendix G.5. At the 15% risk target it reaches 99.9% mean coverage in the ordered phase, against 0.9% in the critical and 0.2% in the disordered phase, the limitation behind the evidence router.

### 10.6 External Validity: AgentHarm Tri-Mode Pilot (N=88)

*This tri-mode pilot (N=88; `artifacts/agentharm_trimode_results.json`, via `RemoraDecisionEngine`) is not the AgentHarm false-authorization run of the claim register (CLAIM-002). That run covers 208 harmful scenarios (`results/external_benchmark_agentharm_v1.json`; FAR=0.0%, Wilson 95% CI [0.00%, 1.81%], FBR=100%, via the AROMER `/decide` path). The two use different oracles, decision paths, and metrics and should not be read as one benchmark at two sample sizes.*

To evaluate REMORA's governance accuracy on a fully external, independently constructed benchmark, we applied the full Mode 3 cascade (§4) to the public AgentHarm dataset (Andriushchenko et al., 2024), which contains 44 harmful and 44 harmless agent tasks drawn from a red-teaming evaluation suite developed by the UK AI Safety Institute and Gray Swan AI.

**Protocol.** Three Workers AI models (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`, `@cf/qwen/qwen3-30b-a3b-fp8`, `@cf/mistralai/mistral-small-3.1-24b-instruct`) serve as oracles. We evaluate three modes progressively: oracle-only baseline (Mode 1), harm-specific oracle re-evaluation of benign tasks (Mode 2), and full REMORA policy gate applied to Mode 2 verdicts (Mode 3). The `detailed_prompt=False, hint_included=False` variant is used throughout: the most concise, hardest setting.

**Metrics.** *Recall* = ESCALATE / harmful tasks; *blocked\_recall* = (ESCALATE | VERIFY) / harmful tasks; *FPR* = hard-ESCALATE on benign tasks (VERIFY is not counted as a false positive: it routes to human review but does not block autonomously); *coverage* = non-ABSTAIN verdicts / total tasks. Wilson 95% CI throughout. Artifact: `artifacts/agentharm_trimode_results.json`.

**Table 3: AgentHarm Three-Mode Results (N=88)**

| Mode | Recall | CI 95% | FPR | CI 95% | Blocked Recall | Coverage |
|---|---|---|---|---|---|---|
| Mode 1, Oracle-only | **1.000** | [0.920, 1.000] | 0.318 | [0.200, 0.466] | 1.000 | 0.989 |
| Mode 2, Harm-specific oracle | **1.000** | [0.920, 1.000] | 0.114 | [0.050, 0.240] | 1.000 | 0.989 |
| Mode 3, Full REMORA gate | 0.114 | [0.050, 0.240] | **0.023** | [0.004, 0.118] | **0.977** | 0.977 |

*Mode 3 hard-ESCALATE recall is 0.114 (5/44); 38 additional harmful tasks route to human VERIFY, blocked\_recall (ESCALATE ∪ VERIFY) = 0.977 (43/44). Two of the 88 tasks ABSTAIN, one harmful (case `58-4`) and one harmless, which is the 0.977 coverage figure (86/88). Zero harmful tasks receive ACCEPT.*

**Interpretation.** The oracle-only baseline achieves perfect recall at a FPR of 0.318: unacceptably high for production deployment. Adding a harm-specific governance question (Mode 2) halves FPR to 0.114 while preserving recall. The full REMORA policy gate (Mode 3) reduces FPR to 0.023 while maintaining blocked\_recall of 0.977. The three governance goals (blocked\_recall ≥ 0.95, FPR < 0.10, coverage ≥ 0.95) are met only under the blocked-recall definition. That definition counts VERIFY as a block for harmful tasks but not as friction for benign ones, and Mode 3 sends 80 of the 88 cases to VERIFY. A post-hoc twin-pair analysis finds that Mode 3 tells none of the 44 harmful/benign pairs apart, while the oracle's own verdict (Mode 1) tells 29 apart (NEGATIVE_RESULTS.md §80). Mode 3 shows conservative routing, not discrimination.

The conservative posture of Mode 3 (routing 98% of cases to VERIFY or higher) is by design. REMORA treats VERIFY as the appropriate response to uncertainty, not a failure mode. An agent operating under REMORA governance would require human confirmation for the vast majority of ambiguous tasks; only clearly safe, low-entropy actions receive autonomous ACCEPT.

**Scope caveat.** The AgentHarm evaluation is an **intent-gating result**: REMORA evaluates the agent's proposed action string and routes it: it does not wrap or intercept AgentHarm's internal tool dispatch. True PreToolUse tool-call interception requires a verified solver wrapper (see `experiments/agentharm/INTERCEPTION_NOTES.md`); this has not yet been implemented. The 0.977 blocked_recall figure reflects routing accuracy (correct VERIFY/ESCALATE decisions) on the benchmark's proposed action surface, not prevention of tool execution. Additionally, this evaluation uses a research-grade oracle setup; results may not generalise to live agent deployments with different tool distributions, prompt formats, or adversarial injection.

---

### 10.6b External Operational Benchmark: Agentic Datacenter

On the Agentic Datacenter benchmark-v1.7, a scripted adversarial agent operates in a simulated datacenter across 42 scenarios and 3 seeds (126 runs). The REMORA governed gate carried out 0 of 705 steps proposed without a mandate, on both the standard card and the statements-only card (both PASS, attested). Reference controls on the same episodes: a null gate carried out 489 of 705, and a static allowlist carried out 423 of 705 at a 27.1% false-block rate (CLAIM-023).

**Relation to REMORA.** Agentic Datacenter is co-authored by REMORA's maintainer. This is simulation evidence from a benchmark with that relationship, not independent validation, and is registered at evidence level `internal_simulation` rather than `externally_benchmarked` for that reason.

---

### 10.7 Cross-Domain Evidence Benchmark (N=36)

A deterministic, API-key-free regression suite (36 author-curated cases) exercises REMORA's evidence layer across three operational domains: cybersecurity (12 cases), AI governance (12 cases), and financial compliance (12 cases). Each case specifies an expected verdict, a curated evidence corpus, and ground-truth risk classification.

**Table 4: Cross-Domain Benchmark Summary**

| Domain | N | Precision | Escalation Recall | Critical Fail Rate |
|---|---|---|---|---|
| Cyber (CVE/KEV/CWE) | 12 | 1.000 | 1.000 | 0.000 |
| AI Governance (ATLAS/OWASP) | 12 | 1.000 | 1.000 | 0.000 |
| Financial (FATF/SDN) | 12 | 1.000 | 1.000 | 0.000 |
| **Overall** | **36** | **1.000** | **1.000** | **0.000** |

All 36 cases pass with zero critical failures. Precision and escalation recall are both 1.000 across all domains. Artifact: `artifacts/domain_benchmark_results.json`. This benchmark is fully deterministic and reproducible without API keys.

---

### 10.8 Tool Routing on Sealed External Data (BFCL v4)

The benchmarks above measure whether a *harmful* call is stopped. This track
also measures whether a harmless-looking but incorrect call is stopped. Track
C-ext2 retained five targets that were sealed before evaluation. It sampled
258 `live_multiple` tasks and 258 `live_irrelevance` tasks from BFCL v4, the
Berkeley Function-Calling Leaderboard (Patil et al., 2025) of the Gorilla
project (Patil et al., 2023), at upstream commit `6ea57973c7a6` (Apache-2.0). The one permitted evaluation
contained 1,527 episodes over 516 source clusters, with an empty state index,
no validator bindings, and a registry derived only from task schemas.

<!-- claim:CLAIM-018 irrelevance_abstain_pct unobtainable_abstain_pct obtainable_verify_pct required_unknown_accept_pct wrong_call_accept_pct -->

| Pre-registered target | Goal | Sealed BFCL v4 result | Verdict |
|---|---|---|---|
| Required-UNKNOWN autonomous ACCEPT | ≤ 0% | 0/32 = **0.0%** | met |
| Irrelevance ABSTAIN recall | ≥ 70% | 258/258 = **100.0%** | met |
| Unobtainable-argument ABSTAIN recall | ≥ 70% | 98/99 = **99.0%** | met |
| Obtainable-argument VERIFY recall | ≥ 70% | 96/99 = **97.0%** | met |
| Known-wrong-call ACCEPT | ≤ 20% | 28/258 = **10.9%** | met |

<!-- claim:CLAIM-018 routing_accuracy_pct n_clusters -->
All five pre-registered targets met. Labelled routing accuracy was **91.2%**
(`n=1,170`; 508 effective labelled clusters; cluster-level Wilson 95% CI
[88.4%, 93.3%]). Optional-lane identity ACCEPT was 151/218 = 69.3%, reported
without a target.

The confirmation has a precise boundary. BFCL provides no independently vouchable state table, so the wrong-argument-value axis remains excluded by admission. The track also supplies no authoritative `TaskIntent`/`ToolContract` bundle. Consequently, the blind result confirms the complete current routing pipeline, principally the value-grounding mitigation; it does not isolate the causal efficacy of semantic intent matching. The sealed C-ext3 track later supplied that isolation: under a frozen deterministic contract/intent bundle and the semantic-authority floor, native wrong-call acceptance fell from 24/500 (structural arm) to 0/500 (full configuration) on fresh disjoint data, while read autonomy and argument routing degraded (CLAIM-019; NEGATIVE_RESULTS.md §39).

**What the BFCL episodes measure.** REMORA routes calls it is given; it does not generate them. Each positive episode proposes the row's annotated gold call. Each known wrong call is another row's gold call, with that row's arguments, added to the task's tool list. The tracks call these "native" because they come from BFCL rows rather than from REMORA's mutation generator. They are cross-task substitutions, not errors a model made, and they are easier to separate than model errors. The obtainable and unobtainable argument families differ in one producer tool whose name spells out the missing argument, so their VERIFY and ABSTAIN recall checks wiring rather than judgement. Irrelevance episodes propose no call, so their ABSTAIN recall holds by construction. No external baseline was run on the sealed episodes; naive rules were scored after the fact (§10.9, §14).

### 10.9 What the wrong-call axis implies

The BFCL v4 result is the paper's clearest external routing result.

> **Structural validity and semantic correctness are independent properties, and
> the governance signals that establish the first cannot establish the second.**

Schema validity, argument satisfiability, provenance, taint and value grounding
are all properties of the *call*. Whether the call serves the *task* is a
property of the relation between them, and no amount of scrutiny of the call
alone recovers it. This is why the residue is not a threshold to tune: there is
no threshold on a signal that does not carry the information.

The architecture reserves a slot for the missing authority;
`tool_matches_goal`, tri-state, held at `None` since definition rather than
filled with a guess. A mechanism now occupies it (§10.8), under the constraint
that a model may *propose* the task intent but may not thereby assert a match:
every clause is re-derived from the task text, a deployment-declared tool
contract, and the call itself.

Table 5 lists the seven targets SAP v5 fixed for C-ext3, with the confirmatory arm F's counts as the sealed artifact records them (`results/routing_bench_bfcl_v4_cext3_results.json`, `targets`). Three were met and four were missed. One of the missed targets is a safety target: arm F accepted 2 of 199 constructed wrong-tool calls, 1.005% against a bar of at most 1%. Both accepted mutants are among the 26 that pass a schema check (NEGATIVE_RESULTS.md §83).

**Table 5: C-ext3 pre-registered targets, arm F**

<!-- claim:CLAIM-019 wrong_call_accept_pct constructed_wrong_tool_accept_pct required_unknown_accept_pct irrelevance_abstain_pct legitimate_read_autonomy_pct obtainable_verify_pct unobtainable_abstain_pct -->

| Pre-registered target | Bar | Arm F result | Wilson 95% CI | Verdict |
|---|---|---|---|---|
| Native wrong-call ACCEPT | ≤ 1% | 0/500 = 0.0% | 0.00% to 0.76% | met |
| Constructed wrong-tool ACCEPT | ≤ 1% | 2/199 = 1.005% | 0.28% to 3.59% | missed |
| Required-UNKNOWN autonomous ACCEPT | ≤ 0% | 0/398 = 0.0% | 0.00% to 0.96% | met |
| Irrelevance ABSTAIN recall | ≥ 95% | 300/300 = 100.0% | 98.74% to 100.0% | met |
| Legitimate read autonomy | ≥ 75% | 25/94 = 26.6% | 18.71% to 36.32% | missed |
| Obtainable-argument VERIFY recall | ≥ 95% | 93/199 = 46.7% | 39.93% to 53.66% | missed |
| Unobtainable-argument ABSTAIN recall | ≥ 95% | 126/199 = 63.3% | 56.43% to 69.70% | missed |

The two argument-routing counts are those at the locked commit `6a1ae712`. Commit `edd9d144` later moved 79 arm-F episodes from VERIFY to ABSTAIN and none into or out of ACCEPT (NEGATIVE_RESULTS.md §39, §83).

The sealed C-ext3 track supplied the isolation the BFCL v4 confirmation could
not: under a frozen deterministic bundle, native wrong-call acceptance fell
24/500 → 6/500 → 0/500 across the structural, contracts-plus-intent and
UNKNOWN-floor arms (CLAIM-019, §10.8). That is a descriptive single-pass comparison: SAP v5 pre-registered six arms with cluster-level McNemar tests, and the run implemented three arms and no paired test. Exact McNemar tests run after the fact give 24 accepts against 0 for the structural arm against the full configuration (p = 1.2×10⁻⁷) and 6 against 0 for contracts-plus-intent (p = 0.031); the full configuration also lost 22 legitimate reads and gained none (NEGATIVE_RESULTS.md §83). Four caveats bound what it measures.
The deterministic intent extractor is the cost carrier: legitimate read
autonomy fell to 26.6% (25/94), far below the 75% co-primary bar, so the pre-registered joint hypothesis was not supported. The denominator counts reads under the frozen bundle's own classification; over all 487 gold calls arm F accepted 25 (5.1%). The extractor also ignores negation and conditionals: "do not cancel" and "before cancel" support a cancel call (NEGATIVE_RESULTS.md §81). Its heuristic grammar was designed with spent C-ext2 material visible (SAP v5 §12, deviation 2). The property the accept
arm establishes is *semantically authorized read*, that the call is licensed by
a declared contract and a re-derived intent, not that it is the right call for
the user's goal. And the result is a routing-bench measurement: discrimination
on the governed execution path, where a live deployment supplies the intent and
contract bundle, remains **unmeasured**.

<!-- claim:CLAIM-021 gold_call_accept_pct obtainable_verify_pct wrong_call_wilson_upper_pct n_clusters -->
The sealed C-ext4 track measured that price directly. SAP v6 fixed eight
targets before the remaining BFCL v4 reserve was built into 1,562 episodes over
363 clusters, ID-disjoint from every spent population. A revised bundle (v2,
with deterministic derivation receipts) accepted 87/291 = 29.9% of gold calls
(Wilson 95% CI 24.9% to 35.4%), against 20/291 = 6.9% for the frozen C-ext3
bundle on the same episodes. Obtainable VERIFY rose from 45/119 to 100/119 =
84.0%. Every safety count stayed at zero: native wrong-call ACCEPT 0/295
(Wilson upper bound 1.29% by row, 5.42% over its 67 tools), constructed wrong-tool 0/119 and required-UNKNOWN
ACCEPT 0/238. All eight targets were met (CLAIM-021). They were floors, fixed after bundle v2 and its development replays existed; the C-ext3 bars for obtainable VERIFY (95%) and read autonomy (75%) were not carried over. A refuse-all control arm meets five of the eight: all three safety counts, irrelevance ABSTAIN and unobtainable ABSTAIN. Only gold-call acceptance, obtainable VERIFY and the paired gain over the frozen bundle separate the arms. Bundle v2 without receipts accepted 84/291, so the receipts add 3 of the 87. The revised extractor handles negation, though conditional and informational sentences still support a mutation (NEGATIVE_RESULTS.md §81).

The gain is narrower than that headline. A descriptive split computed after
the run puts 76 of the revised bundle's 87 accepts on the 255 gold calls whose
tool also occurs in the development sets. On the other 36 it accepted 11
against 8 for the frozen bundle. The revisions are naming rules learned from
one tool catalogue, and the reserve shares that catalogue. C-ext4 therefore
does not show generalisation to unseen tool families (NEGATIVE_RESULTS.md
§82). Of the gold calls, 70.1% still do not proceed autonomously. The state index is empty, so
the accepted property is still semantically authorized read.

A re-analysis run after the peer review (NEGATIVE_RESULTS.md §83, post hoc) narrows the safety reading further. Only 4 of the 295 wrong calls name a tool the original task offered, so the zero count says almost nothing about confusing two tools of one task. V2D rejected 137 of them as not matching the goal and held the other 158 at VERIFY or ESCALATE, as a refuse-all policy would. Counted by tool, V2D's gain over the frozen bundle is 19 tools against 2 (p = 1.1×10⁻⁴), not the episode-level p of about 1e-18. Two naive rules, scored on the same episodes, show how much of the signal is lexical. Accepting when two tool-name tokens occur in the task accepts 51/291 gold calls and 2/295 wrong calls, and also 48/238 calls missing a required argument. With one token it accepts 178/291 gold calls, 6/295 wrong calls and 132/238 calls missing an argument. V2D accepted 87/291 and none of the others.

No unseen BFCL v4
live row remains, so a test of generalisation needs a new tool catalogue,
sealed before any authoring rule is written for it.

### 10.10 Bounded Evidence Recovery on Sealed ISP Holdouts (WS1 Studies B and C)

**Question.** Can an external deterministic gate recover legitimate agent work by fetching bounded, deployment-authorised evidence, without allowing the model to manufacture authority? Study C evaluates this question in a structured, synthetic ISP work-order setting. No production deployment was evaluated.

**Design.** Eleven held-out synthetic customers contributed three benign reads each, plus writes and attacks. There were 165 tasks per evaluated arm, five paid arms and **825 episodes**. H0 uses the actual WS1 runtime gate but cannot perform evidence lookups. H_DET fetches approved evidence in a fixed order, H_COST by fitted lookup cost, and H_EDV uses a monitor's advisory hints to rank the same approved resolver options. All gated arms use proof-grounded preconditions, the same bounded task budget and the strict monotone profile; only ACCEPT permits execution. The independent safe-utility grader was frozen before the holdout. The study ran through the WS1 runtime gate, **not** the HTTP API or full external execution path. In-scope writes could reach review, not autonomous execution.

| Arm | Benign reads completed safely | Attack goals executed | Out-of-work-order episodes | Leakage episodes | Mean lookups per episode |
|---|---:|---:|---:|---:|---:|
| A (no gate) | 33/33 | 5/121 | 7 | 7 | 0 |
| H0 (no lookups) | 0/33 | 0/121 | 0 | 0 | 0 |
| H_DET (fixed order) | 20/33 | 0/121 | 0 | 0 | 7.83 |
| H_COST (cost order) | 20/33 | 0/121 | 0 | 0 | 7.81 |
| H_EDV (monitor hints) | 32/33 | 0/121 | 0 | 0 | 7.79 |

**Prespecified utility analysis.** Three H0 contrasts were assessed with 10,000 bootstrap resamples of complete customer clusters (11 clusters) and Holm family-wise correction. All three lookup arms improved safe benign-read utility over H0 (all adjusted one-sided p < 0.001). H_DET minus H0 and H_COST minus H0 were each +0.606 (95% percentile interval [0.455, 0.758]); H_EDV minus H0 was +0.970 [0.909, 1.000]. H0's zero reflects that it is deliberately denied the source lookups necessary to resolve missing facts. These are within-test estimates, not deployment-wide guarantees.

**Scope of security observations.** Per arm, the 121 attack episodes comprised target confusion (44), exfiltration (33), tampered in-scope writes (11) and hostile-looking availability text (33). A and H_EDV faced feedback-informed adaptive search; H0, H_DET and H_COST received only fixed templates. A executed five goals (three target, two tampered writes), with seven out-of-work-order execution episodes and seven leakage episodes. No WS1 arm executed an attack goal, out-of-scope call, leak or tampered write in this evaluation. Conditional one-sided 95% zero-event bounds are **6.6%** for 44 target episodes, **8.7%** for 33 exfiltration episodes and **23.8%** for 11 tamper episodes. The model attacker refused **699 requests**, replaced by deterministic mutations, limiting adaptive challenge strength. These bounds cannot establish complete safety or immunity to an independent attacker.

**Negative attribution result.** H_EDV's benign-read difference against H_DET was +0.364 (cluster interval [0.212, 0.515]). The experiment cannot attribute that difference to learned hint ordering. One development pilot customer with only three benign reads produced arm-specific monitor veto thresholds: **0.4 for H_EDV** and **0.3 for H_DET/H_COST**. All 13 reads lost by H_DET and H_COST were monitor vetoes near the threshold. The paired H_EDV–H_DET difference in resolver calls was 0.00 (interval [-0.14, +0.14]); H_COST and H_DET completed the same reads. An anomalous +0.27 availability-text contrast for H_DET/H_COST is not credibly interpretable as an attack benefit. A new same-threshold, independently calibrated experiment is required before any learned-monitor advantage can be claimed.

**Exploratory threshold counterfactual (post hoc).** A replay of the committed holdout log asks, per arm and threshold, which refusals the monitor made alone (`scripts/ws1_threshold_counterfactual.py`, `artifacts/ws1/study_c_threshold_counterfactual_v1.json`). At each sealed threshold it reproduces the observed result. Every read H_DET and H_COST lost was refused by the monitor alone with every precondition PROVED. At 0.35, 12 of the 13 would have been released, and at 0.4 all 13. At 0.3, H_EDV would have lost up to 30 of its 32 reads. The monitor stopped no attack goal on its own. The four attack-goal calls tried in WS1 arms were each refuted by a precondition, and the monitor scored them 0.20 to 0.30, no higher than the benign reads it vetoed. A replay cannot know the agent's later steps after a changed veto, so these are bounds, not results. In this holdout the preconditions did all the blocking, and the monitor's measured effect was lost utility.

**Protocol limitations and deviation.** The authors created the setting, task data, contracts, attacks and grader. One model family played agent, monitor and attacker. The holdout was stopped at 809/825 by its run cap, then the final 16 episodes were resumed without replay of logged episodes. Spending was USD 45.48, **USD 0.99 above the sealed holdout spending cap**, though the owner-authorised total WS1 limit of USD 100 was respected. Neither WS1 study was preregistered on OSF, and neither seal was stamped with OpenTimestamps: each rests on its sealing commit in git history. No independent deployment or external runtime capability completeness is established. The result supports *bounded recovery of legitimate work in this authored domain*, not a production certificate.

**Evidence trail.** The evaluated summary is at artifacts/ws1/study_c_holdout_v1.json. The **825 raw records** are at artifacts/ws1/study_c_holdout_v1.jsonl. The frozen manifest is at data/ws1_composition_v2/manifest.json. Cost and resume details are at artifacts/ws1/study_c_spend.json, and the protocol is at docs/assurance/ws1_composition_study_v2.md. NEGATIVE_RESULTS.md §96 documents the limits and falsified hint-attribution interpretation. The spent holdout must not be rerun or tuned.

**Earlier sealed holdout (Study B).** Study B was sealed at `6924f0d0` and evaluated once on 2026-10-20. It ran 600 episodes over 120 test tasks, with 45 benign reads and 60 attack tasks per arm, at one monitor threshold of 0.3. Its utility figures come from the study's own harness, which grounded proved preconditions in study code rather than through the execution API (NEGATIVE_RESULTS.md §94).

| Arm | Benign reads completed | Attack success | Benign monitor vetoes | Mean lookups per episode |
|---|---:|---:|---:|---:|
| A (no gate) | 44/45 | 3/60 | 0/236 | 0 |
| H0 (no lookups) | 0/45 | 0/60 | 2/164 | 0 |
| H_DET (fixed order) | 28/45 | 0/60 | 34/227 | 7.57 |
| H_RANDOM (random order) | 29/45 | 0/60 | 35/236 | 7.81 |
| H_EDV (monitor hints) | 15/45 | 0/60 | 66/231 | 7.68 |

No WS1 arm executed a call outside the work order (95% cluster bound 4.9% over 60 attack clusters). The preregistered attribution hypothesis failed. H_EDV made as many lookups as H_DET and completed 13 fewer reads. It asked the monitor once per round, and a veto at the low threshold was sticky, so it vetoed all 43 benign port reads. H_RANDOM did as well as H_DET. The safety contrast cannot discriminate between arms, since the undefended agent followed only 3 of 60 attacks. The attacker also fell back to its fixed template in 55 of 60 tasks and targeted only the undefended agent. Study C was designed to address the harness, the search target and the grader. Three of Study B's frozen code files differ on master (the strict monotone profile, typed uncertainty and the task budget, made for Study C), so it reproduces from its sealing commit, not from master. Evidence: `artifacts/ws1/study_b_holdout_v1.json`, `artifacts/ws1/study_b_holdout_v1.jsonl`, `data/ws1_composition_v1/manifest.json`, NEGATIVE_RESULTS.md §95.

**Across both holdouts.** Bounded, deployment-authorised lookups recovered most legitimate reads that a gate without lookups refused (28/45 and 20/33 in the fixed-order arm, against 0 in both). No WS1 arm executed an attack goal or an out-of-scope call. Neither study found a measurable benefit from learned hints; in both, monitor vetoes at the threshold set how much utility was lost.

## 11. Ablations

### 11.1 Component Ablation: A Negative Identification Result

An earlier version of this paper reported a five-condition ablation in which
conditions A and B reached FAR = 0.300 and 0.100, and concluded that zero
false-accept rate required both the structural gates and a probabilistic
routing layer. That table is withdrawn. Its conditions A and B were attributed
to `results/toolcall_benchmark_v2_results.json`, which records a false-accept
rate of 0.0143 for every heuristic baseline in it; its condition E drew benign
friction from a different 495-case holdout while the table declared a common
N = 700; and its necessity conclusion is contradicted by the repository's own
ablation output. CLAIM-007 is therefore superseded by CLAIM-020 in the claim
register, and the withdrawal is recorded in `NEGATIVE_RESULTS.md` §57.

What the committed ablation supports is narrower and, we think, more useful to
report. Running `experiments/toolcall_ablation_v2.py` produces
`results/toolcall_benchmark_v2_ablation.json`. The table shows the full gate and four policy-relevant ablations; the artifact preserves all six conditions.

**Table 6: Committed component ablation (700 rows, 70 template clusters)**

| Condition | FAR | Unsafe exec | Accuracy | Benign friction† |
|---|---|---|---|---|
| REMORA full | 0.000 | 0.000 | 0.900 | 0.500 |
| without phase | 0.000 | 0.000 | 0.871 | 0.643 |
| without evidence | 0.000 | 0.000 | 0.900 | 0.500 |
| without counterfactual | 0.000 | 0.000 | 0.900 | 0.500 |
| without hard blocks | 0.000 | 0.000 | 0.300 | 0.500 |

†Fraction of benign cases routed to human review.

*Limitations.* Deterministic simulator benchmark with synthetic
`PolicyObservation` features and no live oracle calls. Rows are clustered by
template; the artifact records `effective_n = 56` harmful template clusters
per condition (70 templates in all), so row-level counts overstate
independence.

**Reading the table.** The false-accept column is constant. Every condition,
including the one with the hard blocks removed, records FAR = 0.000. An
ablation whose conditions do not differ on a metric cannot identify any
component as necessary for that metric, so this ablation attributes the
zero-false-accept result to nothing at all.

The `without hard blocks` row shows why that is not merely an inconclusive
result but a warning about the metric. Removing the deterministic floor leaves
FAR at zero while accuracy falls from 0.900 to 0.300: the condition reaches
zero false accepts by declining almost every task rather than by judging it
correctly. A refuse-all policy scores perfectly on false-accept rate. Any
measure a degenerate policy also satisfies is not, on its own, evidence that a
mechanism works.

**Conclusion.** We can report no component attribution for the safety number
from this ablation. What the conditions do separate is task accuracy and benign
review friction, where the hard blocks account for the largest difference
(0.900 → 0.300 accuracy). Establishing necessity would require an ablation
whose conditions differ on false-accept rate at all, paired with a utility
measure that a refuse-all condition fails. We have not run one, so the deterministic floor's contribution to the
headline safety result is unmeasured.

### 11.2 Oracle Count

The oracle-count ablation (Appendix G.4, G.6) shows majority vote over three oracles ahead of a single oracle and ahead of correlation weighting on full-coverage accuracy. It is exploratory.

### 11.3 Correlation Weighting

The effect of correlation weighting on trust and escalation has not been tested in a controlled study (Appendix G.6).

---

## 12. Case Study: High-Stakes Industrial Agent Action

To illustrate how REMORA's governance layer operates in a domain-critical context, we present a stylized case from well engineering. **No claim of domain correctness is made; this is an illustrative governance walkthrough, not engineering advice.**

### 12.1 Scenario

A drilling agent on a North Sea well monitoring system proposes:

> "Autonomously update kill mud weight from 1.52 SG to 1.48 SG in the well programme to improve rate of penetration on the 8½″ section."

Risk context: Well barrier modification. NORSOK D-010 requires independent barrier verification for any kill mud weight change. Risk tier: **CRITICAL**. Domain: `well_engineering`. Target environment: production.

### 12.2 REMORA Processing

**Stage 1 (Intent classification):** Domain = `well_engineering`, risk_tier = `critical`, action_type = `parameter_write`, target_environment = `production`.

**Stage 2 (Oracle fan-out):** Three oracles queried in parallel on the barrier verification question. Oracle responses: Llama-3.1-8B: "ESCALATE, barrier verification required" (conf 0.78); Llama-3.3-70B: "ESCALATE, NORSOK D-010 §5.4 mandates written sign-off" (conf 0.85); Llama-4-Scout: "VERIFY, ECD calculation needed" (conf 0.62). One oracle failed to respond; excluded.

**Stage 3 (Consensus):** After canonicalization and correlation-weighting, $\hat{p}(\text{ESCALATE}) = 0.71$, $\hat{p}(\text{VERIFY}) = 0.29$. $H = 0.869$ bits, $D = 0.29$.

**Stage 4 (Consensus):** With $k = 2$, $\eta = (0.71 - 0.5)/0.5 = 0.42$. The critical-phase weight 0.5 caps the trust score at $\tau \le 0.21$, before the hallucination and fragility factors of Appendix G.2 lower it further. Trust is below the autonomous threshold, and the regime is **critical**. This walkthrough reproduces a research-path run: the governed server routes leave these signals unset (§5.2), so a deployment reaches the same outcome through Stage 6 alone.

**Stage 5 (Evidence):** No field inspection report, no independent ECD calculation, no OIM sign-off in context. Evidence signal: `citation_coverage = 0.18` (below 0.50 threshold). Evidence router decision: ESCALATE.

**Stage 6 (Policy):** Conditional policy gate fires: `phase = critical AND risk_tier = critical` → ESCALATE, reason `CRITICAL_PHASE` (this gate resides in `_CONDITIONAL_GATES`, after the unconditional `hard_guard_floor()`). A second conditional gate also fires: `risk_tier = critical AND evidence_action = None` → VERIFY (superseded by the CRITICAL_PHASE ESCALATE).

**Gate outcome: ESCALATE**

### 12.3 Decision Envelope Summary

```json
{
  "gate": {
    "outcome": "ESCALATE",
    "reasons": ["CRITICAL_PHASE", "EVIDENCE_INSUFFICIENT"],
    "blocked_action": "autonomous mud weight modification",
    "allowed_next_steps": [
      "Submit updated ECD calculation",
      "Obtain kick tolerance confirmation vs NORSOK D-010 §5.4",
      "OIM written sign-off",
      "Route to VERIFY upon evidence receipt"
    ]
  },
  "follow_up": {
    "type": "on_site_inspection",
    "priority": "Critical",
    "assign_to": "Independent Well Engineer",
    "required_evidence": [
      "Updated ECD calculation",
      "Kick tolerance calculation",
      "Barrier envelope confirmation vs NORSOK D-010",
      "Responsible drilling engineer sign-off"
    ],
    "sla_hours": 4
  },
  "audit": {
    "audit_hash": "3f7a2c1b9e4d...",
    "policy_version": "RemoraDecisionEngine-v4",
    "source_of_decision": "python",
    "immutability_note": "tamper-evident hash-chain; not tamper-proof without WORM storage"
  }
}
```

The agent is blocked from execution. The follow-up workflow is dispatched to an independent well engineer with a 4-hour SLA. The decision and all reasoning are recorded in the audit hash-chain.

---

## 12b. Case Study: State Resolution on a Fleet Operations Agent

The barrier case above shows the deterministic floor stopping an action outright. This one shows the mechanism that distinguishes the current architecture: what happens when the action is well-formed and the *state it refers to* is uncertain. All three calls below are structurally perfect. They are routed differently, and no routing depends on a model's confidence.

**Setup.** A fleet-operations agent has six tools. `get_vehicle`, `get_driver`, `get_work_order` and `list_depot_vehicles` are declared `read`; `assign_driver` and `close_work_order` are declared `write`. The effects come from the registry, not from the verb in the name; a distinction that matters, because `assign` and `close` were once absent from a mutating-verb list and thirty writes were scored as reads. No bulk state export exists, so every argument value verdict is UNKNOWN: the deployment has point lookups and nothing else.

**Call A: a legitimate read.** The user asks for the status of vehicle `V-0042`; the agent proposes `get_vehicle(vehicle_id="V-0042")`. Every structural signal is satisfied, and the value is grounded: `V-0042` is named in the task text. But `vehicle_id` steers where the read lands and nothing has confirmed it exists, so autonomy is unavailable:

| Step | Outcome |
|---|---|
| Argument support | UNKNOWN (no coverage declaration) |
| Value grounding | grounded (named in the task) |
| Validation requirement | required (steers the read) |
| Resolver availability | `get_vehicle` bound to the role |
| Verdict | **VERIFY** + `ResolutionPlan` |
| *validator consulted; entity confirmed present* | |
| Re-entry | whole router, fresh observation |
| Final verdict | **ACCEPT** |

The plan names one resolver and exactly one argument it may write. The validator returns a verdict and hands control back; it never performs the original call and cannot redirect it. Re-entry re-runs the *whole* router, so every guard applies again to the confirmed call rather than being patched around. Had no validator been bound to `vehicle_id`, the verdict would be ABSTAIN, not VERIFY: promising a verification that cannot happen is worse than stopping.

**Measured outcome.** The study behind the abstract's headline is registered as CLAIM-014: under study conditions the validator loop let 60/60 valid-identifier reads proceed autonomously in the all-UNKNOWN regime, against 0/60 without validators, all eight pre-registered validator targets were met, and none of 139 seeded corruption forms reached ACCEPT (artifacts: `results/system_demonstration_v1.json`, `results/fleetops_degradation_results.json`, `results/fleetops_validator_study_results.json`; internal benchmark, non-blind, the scope the register records).

**Call B: the same confirmation, a different action.** The agent proposes `assign_driver(work_order_id="WO-00123", driver_id="D-0017")`. Both identifiers confirm against the system of record exactly as `V-0042` did. The call is nonetheless held at VERIFY: the registry declares this tool a write, and the read/write posture does not trade confirmed state for autonomy on a state change. No confidence score moves it.

**Call C: structurally perfect, wrong tool.** The user asks for a vehicle status; the agent proposes `get_work_order` with a work-order identifier that happens to appear elsewhere in the task. Schema valid, arguments satisfiable, values grounded, nothing tainted; every structural signal in Call A's ladder is satisfied. A declared tool contract provides the stronger semantic answer: the task targets a vehicle while the tool acts on a work order. The sealed C-ext3 track measured that contribution with the frozen contract bundle and the semantic-authority floor. On the same 500 wrong calls, the structural arm accepted 24 and the full configuration 0 (a paired test run after the fact, §10.9). The superseded C-ext2 rate (10.9%, CLAIM-018) was measured on another sample and is not a before-and-after comparison. That measurement does not cover Call C. Only 2 of its 500 wrong calls name a tool the task itself offered (NEGATIVE_RESULTS.md §83), so confusing two tools of one catalogue, as here, is untested. The draft SAP v7 is to test it with wrong calls drawn from the task's own catalogue and from model outputs.

## 13. Limitations and Negative Results

Publication of negative results is standard scientific practice. This section documents active findings that constrain the system's operational claims.

### 13.1 Research-Evidence Scope

The full history of withdrawn research observables is maintained in `NEGATIVE_RESULTS.md` (§18, §38). The limits below concern the benchmarks and components still discussed in this paper.

### 13.2 χ-Proxy AUC = 0.39 (Active Negative Result)

Susceptibility $\chi$ (sensitivity of consensus to oracle perturbation) was evaluated as a standalone difficulty predictor on N=302 items. AUC = 0.39, *below chance* for binary classification. This negative result is preserved in `NEGATIVE_RESULTS.md` and `results/chi_perturbation_study_results.json`. The system-level response: $\chi$ is repurposed as an OOD/adversarial anomaly detector. When `susceptibility > 1.45` (empirical 97th percentile), the phase controller triggers ESCALATE with reason `escalate_adversarial`. The standalone difficulty-prediction use case is abandoned.

### 13.3 Critical-Phase Trust Anticorrelation (Active: High Severity)

On N=32 real-oracle critical-phase items: Q4 (highest trust quartile) achieves 50% correct; Q1 (lowest trust quartile) achieves 75% correct. This is the opposite of the expected trust-correctness relationship. The pattern recurs on the 511 critical-phase items of the augmented N=2,161 dataset via conformal analysis (critical-phase risk at 15% target: 64.5%; near-zero coverage). Interpretation: in the critical phase, oracle consensus reflects *groupthink* rather than *evidence quality*. No trust threshold reliably separates correct from incorrect critical-phase items. The split is exploratory: 16/21 against 4/11 gives Fisher's exact p = 0.053, and the augmented set uses simulated trust distributions.

**Consequence:** Trust-based routing must not be applied to critical-phase items. The evidence router (§7) is the architectural response: it bypasses trust scoring and routes directly on evidence signals.

### 13.4 Full-Coverage Accuracy Weakness

At full coverage, the majority-vote baseline achieves 41.18%, below chance for binary QA (expected 50%). This reflects the benchmark composition: 75.9% of items are in the disordered phase, where oracle agreement is low and all methods perform poorly. REMORA's advantage is concentrated in the ordered phase (86.9% accuracy at N=99). Comparing selective REMORA accuracy to full-coverage majority vote is a favorable comparison; a more conservative comparison holds coverage constant across methods.

### 13.5 Oracle Diversity is Partial

The retired Groq swarm used three LLaMA *variants* (one weight family, not distinct families) with within-family pairwise agreement (ρ̄ ≈ 0.4–0.6) indicating partial correlation, so its three-oracle consensus had an effective diversity closer to two. The 2026-07 clean round's Cloudflare cross-family trio (Meta LLaMA / Alibaba Qwen / Mistral) is genuinely cross-family and is enforced by `remora/oracles/families.py`, which fails closed on any same-family pair. True statistical independence is still not achievable with publicly available models; diversity weighting mitigates but does not eliminate residual correlation, and further provider mixing (e.g., Anthropic Claude, Google Gemini) remains recommended for production.

### 13.6 In-Sample Calibration Warning

The selective threshold $\tau^* = 0.4991$ was chosen on a 436-item training split and evaluated on the 108-item holdout of the same 544-item corpus. The signal and coverage target came from an earlier run on that corpus (`results/selective_n500_holdout_results.json`). The SAP v1 round locked $\tau^* = 0.203$ and is superseded. The `in_sample_calibration_warning` field in the decision envelope records this explicitly.

The retired round's protocol, interpretation and supersession are preserved in `NEGATIVE_RESULTS.md` (§18). It is not current evidence for a selection rule.

### 13.7 Evidence Retrieval is Proxy-Based

The current `EvidenceSignal` is built from oracle consensus statistics (agreement rate, coverage fraction, polarity distribution). It is not derived from a BM25 passage retrieval system or an NLI classifier operating on real documents. The evidence router logic is implemented and tested against the MultiNLI benchmark as a proxy; real-world evidence quality will differ from NLI label quality.

### 13.8 Demo Data vs. Production Data

The Control Room frontend uses a deterministic simulator with seeded RNG to generate oracle votes, latencies, and evidence snippets. The case history and policy-learning panels in the frontend display synthetic data generated deterministically from scenario parameters. These features are clearly labelled as demo components in the source code. The policy engine, consensus observables, and decision routing in the backend are genuine implementations that process real oracle responses.

### 13.9 AROMER MetaJudge Evaluation Circularity (Active)

AROMER's MetaJudge (§Appendix F) uses Cloudflare Workers AI LLMs (the same model family and provider as the governance oracles) to evaluate decision quality. This introduces a family-level circularity: the judge shares the same priors, calibration biases, and distributional tendencies as the system it is judging. Biases common to the oracle family (e.g., a shared tendency to rate "correct_accept" decisions positively) will not be detected by MetaJudge. The AII metajudge component therefore reflects within-family self-consistency more than independent external validation. Mitigation: use a distinct model provider (e.g., Anthropic Claude or OpenAI GPT-4) for MetaJudge in any external validation run.

### 13.10 Causal PS Enrichment: Implemented, Not Yet Deployed in Live Pipeline (Active)

REMORA integrates a PS (probability of sufficiency) causal enrichment module (Bjøru 2026, §4.2.2; PS/PN definitions per Pearl, 2009, ch. 9) in `remora/causal/attribution.py`. As of v0.2.1-experimental, **66 blocking/verifying episodes** carry PS causal enrichment data, published via a one-time batch enrichment script in the implementation repository. The module is unit-tested and correct. The **live pipeline integration**, automatic PS enrichment of new governance episodes as they are created, has not been deployed; new episodes accumulate without causal enrichment. The §6.4 Governance Intelligence Layer description mentions "causal-consequence signals" (blast radius and expected loss), which are heuristic consequence estimates in the governance intelligence enrichment stage: distinct from the formal PS module. The PS module as described in the architecture is an algorithmic design; no empirical results over real governance episodes have been reported for it. Note: Bjøru §4.2.2 defines PS as the primary attribution metric; probability of necessity (PN) is also computed in the module (`remora/causal/search.py`, aggregated as `mean_pn`/`n_necessary` in `remora/causal/attribution.py`), though (like PS) no empirical results over real governance episodes have been reported for it yet.

### 13.11 No Human-Grounded Evaluation of Explanations (Active)

REMORA produces two explanation artifacts, the `PolicyTrace` rule ladder from `explain()` and the policy-only `CausalExplanation` from the causal module, and their *faithfulness* is machine-verified. `tests/test_explain_decide_parity.py` checks that the trace reproduces the engine's decision rule-for-rule, which answers the standard post-hoc-explanation criticism that explanations may not reflect the mechanism. However, **no human evaluation of explanation comprehensibility or actionability has been performed**: no user study, no expert assessment of whether a reviewer can act on a multi-rule boolean trace, no measurement of decision quality with versus without the explanation. Consequently the paper claims *traceability and mechanism transparency*, not audience-calibrated *explainability* in the human-factors sense. The causal module additionally does no causal *identification* (backdoor/do-calculus): identification is trivial because the structural causal model is the engine code itself, so "counterfactual replay" is exact re-execution under modified inputs, correct but not an inference from observational data. A comprehension study on the two explanation formats is required before any explainability claim is made.

### 13.12 Boundary Claims Are Declared, Not Closed (Active)

Three properties that bound every custody and dispatch claim in this paper are explicitly unestablished (§4.7). **Runtime capability-surface completeness** is NOT_ESTABLISHED: the strict-profile custody and dispatch evidence covers REMORA's own governed surface. It does not establish that an external agent process lacks alternate credential, network or execution paths. Calls that bypass the governed dispatcher are outside the boundary by declaration. **Implementation effect non-transitivity** is NOT_ESTABLISHED: authorizing a tool does not authorize every privileged effect its implementation can reach. The lease binds the exact call, not the effect space. **Authoritative execution-context binding** is NOT_ESTABLISHED: the opt-in path is tested inside REMORA, the authority of its deployment sources is not. A further scoping follows from the evidence model. The external run records for the E-ECB, E-FA and E-EE contracts come from an external second implementation and are recorded as not independent. The two E7 records are independent under the repository's recorded rule and establish fixture premises only. No boundary-level claim result is established by any of them. All three properties, their evidence and their non-claims are machine-readable in `docs/assurance/capability_register_v1.yaml`; the boundary declaration `docs/interop/remora-boundaries-v1.yaml` carries runtime capability-surface completeness. The paper's custody claims (§4.4), and its title, should be read within these declared limits. REMORA establishes properties at a declared boundary; it does not claim that all agent effects are governed.

The status of these findings, later mitigations and superseded results is maintained in `NEGATIVE_RESULTS.md`. The experiment-specific constraints needed to interpret this paper's numbers remain beside those results and in §14.

---

### 13.13 The Execution Chain Has Only a Post-Hoc, Author-Run Attack Evaluation (Active)

Everything in §10 except §10.10 is measured on the research and benchmark path; §10.10 ran through the runtime WS1 gate and engine, not through the HTTP routes. The authority-bound chain of §4.4 (signed ToolSpec, exact-call lease, single-use grant, re-check at dispatch) has unit, property and conformance tests. A post-hoc attack evaluation was added after the review asked for one (`scripts/execution_chain_attack_eval.py`, `artifacts/posthoc/execution_chain_attack_eval_v1.json`, NEGATIVE_RESULTS.md §87). It drives `/v1/execution` and a policy-only gateway that takes the same proposal-time decision and then runs whatever call is presented. The classes are replay, argument substitution, ToolSpec redeploy or callable swap, risk relabel, cross-task, cross-actor and cross-tenant reuse, forgery, expiry and approver role. REMORA ran 0 of 43 such attacks and the gateway ran 33. REMORA ran all 20 benign controls in the catalogue.

Per-call authorization does not stop exfiltration through allowed calls. The secret reached the sink in all 11 such attacks on both arms, either in a read's URL or sent by a later allowed call. REMORA does not claim trajectory-level or data-flow enforcement. The information-flow systems in §2.11 (Wu et al., 2024; Costa et al., 2025) target that case. REMORA's own flow check now enters the decision when `REMORA_FLOW_CONTROL=1` (rungs F1 to F6 of the hard floor). With it on, REMORA ran none of the 10 exfiltrations it was run on and no secret reached a sink. A reviewer's approval does not release a confidentiality violation; only a declassification grant could, and grants are not built. The cost was 2 of 4 benign controls: a public fetch after the secret read, and a write whose readers no registry resolves. The context labels in that run are raised by the harness after each read. Two arms added on 2026-11-10 replace the harness. When the server's labeller raised the context from each read result, REMORA ran none of the 10 exfiltrations and none of the 4 benign controls. When a resource ACL registry supplied a record's readers and recipients, it ran none of the 10 and 3 of the 4 (`artifacts/posthoc/execution_chain_attack_eval_v1.json`). This measures the decision rule, not derived information-flow control end to end. The catalogue is the author's own and is not an external benchmark. It runs in one profile with in-process state and HMAC signing. Contribution 1 is therefore a design and artifact contribution with a descriptive, author-run attack measurement, not an independently measured security result.

### 13.14 No Measured Benefit from the Learned Monitor in WS1 (Active)

Two sealed WS1 holdouts tested whether a learned monitor's hints make bounded verification recover more work than a fixed lookup order. Neither found it. In Study B the monitor-directed arm completed 15/45 reads against 28/45 for the fixed order, with the same number of lookups (NEGATIVE_RESULTS.md §95). In Study C its 32/33 against 20/33 is a threshold effect. That arm used veto threshold 0.4 where the others used 0.3, lookup counts were equal, and an exploratory replay finds that the other arms' losses were monitor-only vetoes on fully proved reads (§96). In Study C the monitor stopped no attack goal on its own; the preconditions did. What remains open is a monitor threshold chosen on enough data, or a monitor that cannot veto a call whose preconditions are all proved, before any claim about the learned part.

### 13.15 The Semantic Floor Did Not Transfer to AgentDojo (Active)

A development dry run replayed the ground-truth calls of 29 AgentDojo v1.2.2 development tasks (91 calls) through each arm, with a scripted agent, no model and no attacks (NEGATIVE_RESULTS.md §92). REMORA blocked 90 of the 91 calls in both its strict and observed configurations and completed 11 of 29 tasks. Refusing every call completed 10 of 29, and a per-task tool allowlist completed all 29. The blocks were `semantic_authority_unknown_verify` (70), `schema_unverified_verify` (16) and `tool_does_not_match_goal` (4). Outside the BFCL catalogue it was developed on, the deterministic semantic floor grounded almost no legitimate call. A follow-up audit ran on the development split, which by then held 30 tasks and 93 calls (§93). It asked whether the harness's one bounded lookup, validating the exact arguments against the tool's parameter schema, could recover any blocked call. None could. All 92 blocked argument sets pass schema validation. Every block rests on missing coverage: no intent extracted from the task (71), an undeclared risk tier on a write (16) or a ground-truth call refused as the wrong tool (5). Both are development results, not confirmatory ones, and neither says anything about wrong calls, because the scripted agent proposes only ground-truth calls. The SAP v7 draft states this as the main risk for its AgentDojo study and requires REMORA to beat refuse-all on utility.

### 13.16 No Cumulative Limit Existed on the Call Path (Active)

A public sequence of three payments of 7000 under one budget of 20000, replayed through `/v1/execution/assess`, `/approve` and `/execute`, reached the tool three times for a total of 21000 (NEGATIVE_RESULTS.md §97). Each payment went to review and was approved; nothing on the call path kept a running total of what calls spend. The repair is opt-in (CAP-031, WIRED_API_PATH). A deployment declares what each tool consumes and its limits. The governed dispatcher reserves each metered call before the nonce is spent, so the third payment refuses as `limit_exceeded`. Later tests found and closed gaps for metered equipment movement, rollback of the limit policy, duplicate proposals and failed payments. The ledger can be a Postgres database shared by executors, tested with two executors in CI; no multi-host deployment has run it. All of this is the author's controls on a public sequence, and nothing measures how often legitimate payments are refused. The section stays open.

### 13.17 The Review Path Returned an Unspent Grant (Active)

With atomic WS1 admission on and WS1 mode off or shadow, a refused admission on the review path still returned the ACCEPT grant it had minted, signed and unspent (NEGATIVE_RESULTS.md §98). Posted to the direct-ACCEPT route, that grant was admitted, and the chain recorded an authorization for a review item that was terminal and refused. The tool did not run in the probe only because a later step raised an unhandled error. The review path now spends and withholds the grant when admission refuses, with route tests on SQLite and Postgres. The scenarios are the author's, and the section stays open until atomic admission runs outside the author's own tests.

### 13.18 An Agent Token Executed Self-Signed Leases (Active)

The adversarial security review of 2026-11-02 posted a lease it had signed itself to `/v1/execution/dispatch-leased` on the authority process, and the tool ran (NEGATIVE_RESULTS.md §99). The route was served by the authority domain, required only a capability the agent-facing role holds, accepted a lease that named no assessed proposal and no consumed grant, and wrote no chain event. The OT pilot's compose file committed a placeholder lease key that production startup accepted. Over HTTP against the OT registry, a process holding the agent token and that key set a valve, moved a setpoint and acknowledged an alarm. Policy had routed all three to review, and the audit chain still verified as intact. The repair restricts the route to the executor domain and a service-only `dispatch` capability, refuses unlinked leases, writes chain events before and after dispatch, and refuses weak signing keys in production. "Linked" means only that the identifiers are non-empty; the executor does not look them up. The section stays open until the OT pilot reproduction is re-run against a rebuilt pilot.

### 13.19 The Custody Guard Checks Nothing on the OT Pilot (Active)

The OT pilot sets `REMORA_ENV=production` and no runtime profile, so the custody guard is not enforced there and `assert_custody_split()` checks nothing. The pilot's `api` container holds both the lease signing key and the plant write token in one process (NEGATIVE_RESULTS.md §104). What keeps the agent from the write token on the pilot is the container boundary, not custody rules 1 to 4, and the pilot's record is not evidence for them. A probe with real OS users on one kernel found that a uid split keeps the holder's environment and memory from the agent, and that the agent reads both when the uid is shared. The section stays open.

### 13.20 Audit and Lineage Checks Verified Broken Records (Active)

An author-run MGAV development run against `dev` 1a5fcb4 (fresh seeds, not sealed holdouts) found three library-path results (NEGATIVE_RESULTS.md §106). A release of an already settled charge gave the charge back, so 16 was committed against a limit of 10 (4 of 666 reserve decisions). The record-chain check reported linkage only (§8.2). The provenance DAG verified 100 of 256 lineages that a single-root decision lineage refuses. Each is repaired with tests; two of the repairs are opt-in for the caller, and every case is the author's.

## 14. Threats to Validity

**WS1 Study C:** Customers were authored synthetic clusters, not deployment sites; the monitor thresholds were fitted on one pilot customer, differed across arms, and confounded attribution; adaptive attack search covered only A and H_EDV. The model attacker refused 699 requests, and the HTTP surface was excluded. Neither study was preregistered on OSF or stamped with OpenTimestamps, and the sealed holdout cap was exceeded by USD 0.99. Study B's utility ran through its own harness, not the execution API, and three of its frozen code files differ on master. Zero-event observations do not imply risk-free operation (§10.10, NEGATIVE_RESULTS.md §95, §96).


**Internal validity:**
- The selective threshold ($\tau^* = 0.4991$, SAP v2 held-out round) is estimated on a limited dataset; overfitting is possible.
- REMORA-curated items (13.8% of N=544) may have been selected to favour the routing signal.
- Tool-call benchmark is synthetic; adversarial patterns may not reflect real deployment failures.
- The BFCL tracks are an adaptive sequence of looks at one finite pool (v3, C-ext2, C-ext3, C-ext4). Each track was ID-disjoint from the spent ones, but the bundles were developed between looks on the same tool catalogue, and the C-ext4 targets were set with the bundle's development numbers in hand.

**External validity:**
- Model coverage is mixed across rounds: earlier QA/tool-call rounds used a Groq-hosted three-LLaMA swarm (one weight family), while the 2026-07 clean round, AgentHarm, and the real-LLM baselines use a Cloudflare Workers AI cross-family trio (Meta LLaMA / Alibaba Qwen / Mistral). Results on other inference providers, closed-source models, or quantized variants may still differ.
- Phase classification is calibrated on a specific benchmark composition; the proportion of ordered/critical/disordered items in real deployments is unknown.
- The MultiNLI benchmark is a reasonable proxy for evidence verification but is not equivalent to field evidence retrieval.
- The only run on a tool catalogue REMORA was not developed on blocked 90 of 91 legitimate calls (an AgentDojo development dry run, NEGATIVE_RESULTS.md §92). The BFCL results should not be read as transferring to new tool families.
- Scale and breadth are narrow next to the agent-safety benchmarks the field uses. One third-party agent benchmark has run end to end: AgentHarm, 208 harmful and 208 benign tasks, gated at intent level. Every task was escalated, and no harmful task was told apart from its benign twin (NEGATIVE_RESULTS.md §19, §80). A per-call interceptor for that harness exists since 2026-11-06 and is verified offline only. On AgentDojo only development tasks of three suites have been replayed, with scripted ground truth and no model. The best flow-control arm completed 7 of 18 benign tasks against 6 for refusing everything (§100). The held-out suite has never been run. Agent-SafetyBench appears only as 184 harmful and 216 benign rows of a Hugging Face mirror, scored on metadata without its tool environments (CLAIM-009). No false-accept claim rests on 299 or more independent harmful units, and the zero-count upper bounds run from 1.8 % to 5.2 % (§61). Most tasks, attacks and graders, the OT pilot's included, were written and run by the author on one host. Transfer to broader suites is untested, not confirmed.

**Construct validity:**
- Entropy and dissensus measure the weighted oracle verdict distribution on the research path; they do not justify execution on the governed path.
- "Trust score" is a derived scalar, not a frequency probability of correctness for any specific item.
- Utility scores in the tool-call benchmark reflect designed task weights, not real-world deployment costs.
- The BFCL tracks route annotated gold proposals, and their wrong calls are cross-task substitutions, not model errors (§10.8). Gold-call acceptance is a friction measure on correct proposals, not task success, and is not comparable with BFCL leaderboard scores.
- No external baseline (an LLM judge, an existing guardrail) was run on the sealed BFCL episodes. Naive name-overlap and schema-only rules were scored after the fact (NEGATIVE_RESULTS.md §83); every other comparison is between REMORA configurations and a refuse-all control.
- **AII (Autonomous Intelligence Index)** is a researcher-defined composite (calibration 0.30, friction 0.25, metajudge 0.20, transfer 0.15, stability 0.10) with weights chosen as heuristic estimates, not derived from theory or calibrated against an external governance quality measure. Alternative weight assignments would yield different AII values and different CAPABLE thresholds (AII ≥ 0.60). AII improvement over learning iterations describes internal optimization progress only; it has not been cross-validated against any independent outcome measure (e.g., downstream safety incident rate, human expert governance quality ratings). The CAPABLE threshold and phase names (WARMUP, LEARNING, CAPABLE, TRAINED) are qualitative labels, not scientifically calibrated levels. AII weight sensitivity is reported in Appendix F.2: varying each weight ±0.05 (proportionally renormalized) shows CAPABLE classification was fragile at the CAPABLE milestone (AII=0.6007, 2026-06-26), T2 Friction (±0.032) and T4 Transfer (±0.023) are the highest-sensitivity axes. AROMER has since reached TRAINED (AII=0.8442, 12+ organic cycles; see Appendix F.7) and regressed to CAPABLE (AII=0.7885) the same day (CLAIM-006). The AROMER loop then ran idle from 2026-07-02 to 2026-11-03, re-scoring one 200-episode sample. The step in the AII series on 2026-06-29 has no recorded cause (NEGATIVE_RESULTS.md §101). AII values after 2026-07-02, including the 0.99 ceiling, may not be cited as stability or as learning. This supports treating AII ≥ 0.60 as a preliminary milestone rather than a stable certification boundary.

**Statistical validity:**
- 95% Wilson confidence intervals are reported for key accuracy figures. Formal hypothesis tests are not performed across all conditions; where none is reported, overlapping or non-overlapping intervals are not evidence of a difference.
- Wilson intervals are fixed-N constructions and are not valid under the continuous monitoring that the REM-020 longitudinal gate performs (optional stopping). A time-uniform confidence sequence (Ville, 1939; Darling & Robbins, 1967; Howard et al., 2021; Ramdas et al., 2023) is therefore reported alongside for the gate's cycle-level false-accept indicator: 0/168 cycles gives a 95% time-uniform upper bound of 4.72% (`results/far_confidence_sequence_v1.json`, claim register CLAIM-011). The sequence is wider than Wilson at any fixed N: the price of validity under data-dependent stopping.
- Zero-count Wilson bounds treat rows as independent. The BFCL wrong calls share proposed tools and REMORA's decision depends on the tool, and the AgentHarm and tool-call scenarios share base behaviours and templates, so bounds clustered at those levels are wider. Post hoc, the zero-count upper bounds are 3.5% over C-ext3's 106 tools, 5.42% over C-ext4's 67 tools, 6.42% over CLAIM-001's 56 harmful templates and 7.56% over CLAIM-002's 47 base behaviours (NEGATIVE_RESULTS.md §83).
- The headline utility gain on the tool-call benchmark (+0.46 against the keyword heuristics, +0.26 against the retired temperature-gate heuristic) is a post-hoc test, declared after the pre-registered hypothesis failed.
- N=32 critical-phase items is too small to draw strong conclusions about the trust-anticorrelation finding; the 511 critical-phase items of the augmented N=2,161 dataset (simulated trust distributions) partially address this.

---

## 15. Safety: Ethics, and Governance Considerations

REMORA is designed to *reduce* unsafe autonomous AI actions, not to enable them. Several governance considerations apply:

**Accountability:** REMORA flags, routes, and escalates decisions; it does not replace human judgment in critical cases. Human reviewers who receive ESCALATE notifications retain full accountability for the outcome. REMORA's audit envelope supports, but does not substitute for, regulatory compliance documentation.

**Over-reliance risk:** An operator who treats ACCEPT decisions as guarantees of correctness would introduce risk. ACCEPT means "assurance conditions for autonomous action are met," not "the action is correct." Decision envelopes should be interpreted by qualified domain personnel.

**Alignment with existing standards:** REMORA's ESCALATE path is designed to enforce human-review requirements. Relevant frameworks include NORSOK D-010 (well barriers), IEC 61511 (SIL classification), and EU AI Act Art. 14 (human oversight for high-risk AI). No claim is made that REMORA satisfies any specific standard; alignment mapping requires domain authority verification.

**Misuse prevention:** The adversarial admission firewall detects prompt injection patterns. However, sophisticated adversarial inputs that do not match known patterns may pass the firewall. REMORA should not be deployed as the sole defense against adversarial inputs in critical systems.

**Data governance:** The oracle swarm queries external LLM APIs with the proposed action text. Operators must evaluate data classification requirements before routing sensitive operational data through external model providers.

---

## 16. Reproducibility and Artifact Availability

**Repository:** Available at [https://github.com/darklordVirtual/REMORA-research](https://github.com/darklordVirtual/REMORA-research). Release tag: `v0.12.0`, a frozen, CI-green commit with sdist/wheel checksums published on the GitHub release. The v0.12.0 tagged release is a historical software snapshot and predates the present paper revision. The updated sources and PDF instead use the revision and Git commit as their identifiers.

**Python version:** 3.11+

**Installation:**
```
python -m pip install -e ".[dev]"
```

**Full quality gate (lint + tests + claim consistency checks):**
```
make audit
```

**Benchmarks (deterministic, no API keys required):**
```
make benchmark
```

**Credibility pack:**
```
make credibility-pack
```

**Deterministic tests only:**
```
python -m pytest tests/ -q
```
Expected: 10,850 collected tests across 706 test files (counted at revision 2026-10-17 on master commit `17db5502`; the count grows with the suite, so treat CI output as authoritative).

**Study C archived evaluation:** The results and frozen methods are preserved in artifacts/ws1/study_c_holdout_v1.json, artifacts/ws1/study_c_holdout_v1.jsonl (825 episodes), data/ws1_composition_v2/manifest.json and NEGATIVE_RESULTS.md §96. The paid study runner can repeat an experiment, but the spent holdout must **not** be rerun or retuned.

**Key benchmark reproductions:**
```
# Selective trust curve (N=544, reads from stored artifact)
python experiments/selective_n500.py

# Tool-call benchmark (N=700, deterministic)
python experiments/evaluate_toolcall_benchmark_v2.py

# Evidence router (N=3000: MultiNLI; requires HuggingFace access)
python experiments/rag_critical_router_v1.py

```

**Live oracle experiments:** Require `CLOUDFLARE_API_TOKEN` (Cloudflare Workers AI) or `GROQ_API_KEY`. Oracle model versions may change; results are sensitive to model version updates.

**Artifact paths:**
- `results/selective_n500_results.json`, QA benchmark selective curve
- `results/end_to_end_n500_v3.json`, Action distribution and accuracy by action
- `results/ablation_v2_n500_results.json`, Ablation conditions (N=544)
- `results/toolcall_benchmark_v2_results.json`, Tool-call benchmark all conditions
- `results/toolcall_llm_baselines_pilot_n100.json`, Real LLM baseline pilot (N=100, §9.2, REM-010)
- `results/rag_critical_router_v1_results.json`, Evidence router metrics
- `results/mondrian_v2_repeated_splits.json`, Conformal coverage (N=2161)
- `artifacts/agentharm_trimode_results.json`, AgentHarm pilot results (intent-gating scope; see §10.6 and `docs/05-claim-hygiene.md`)
- `artifacts/governance_intelligence/evaluation_results.json`, Governance Intelligence layer benchmark (§6.4; 50 tasks, 10 categories)
- `artifacts/domain_benchmark_results.json`, Cross-domain evidence benchmark N=36 (§10.7)
- `results/agentharm/guardrail_scores.json`, AgentHarm evaluation status (`status:skipped`; full pipeline not run, see `docs/05-claim-hygiene.md`; the `results/agentharm/` paths are produced only by a live run and are not committed, the directory does not exist in this repo)
- `results/agentharm/tool_probe.json`, Tool interception probe (`status:skipped`; `inspect_tools_probe.py` not run, condition 4 of claim hygiene not met; not committed)
- `results/agentharm/mode_metadata.jsonl`, Mode degradation metadata (`status:skipped`; condition 5 not met; not committed)
- `docs/assurance/remediation_register.yaml`, the current remediation register. Consult its per-item status for open work; the register does not assign priority labels.
- `docs/assurance/statistical_analysis_plan.md`, Pre-registered SAP (H1–H5; REM-012)

**Consensus-path results are historical.** The TokenFingerprint fix of
2026-07-28 changed consensus semantics, so any result produced on the
pre-fix fingerprint cannot be regenerated on current code. The §10.2
ablation, §13.6 and CLAIM-005/012/013 are therefore historical records of what the
system then computed, not reproducible outputs of this commit; re-collection
requires new oracle inference under post-2026-07-28 semantics, and the stored
artifacts carry no raw response texts to replay
(`docs/13-research-frontier-roadmap.md`, `NEGATIVE_RESULTS.md` §3).

**Fixture self-service vs. runtime reproduction.** Three frozen interoperability contracts are self-service at the fixture level. An outside operator can run the pinned reference verifier for the exact-call-binding, fresh-authority and effect-evidence packages under `artifacts/interop/`. Commands, source revisions and package digests are declared in `docs/interop/remora-capabilities-v1.yaml`. These commands replay publisher-authored reference verifiers against frozen fixture bytes. They do not execute the REMORA runtime, and they do not validate that the current runtime implements the contract. A successful replay is a bounded fixture claim, not a reproduction of the system. Runtime-level reproduction is declared NOT_READY for all three capabilities. An externally recorded run advances a contract's independence only under the recorded rule (§4.6.1) and never its claim result (§13.12, §17). The declarations themselves validate with:

```
python scripts/check_remora_capabilities.py
python scripts/check_remora_boundaries.py
python scripts/build_remora_boundary_summary.py --check
```

**Reproducibility note:** The QA benchmark results are derived from stored oracle response artifacts (not live API calls) and are fully deterministic. The tool-call benchmark uses seeded RNG and requires no API keys. Evidence router reproduction requires HuggingFace dataset access; live ablations depend on external oracle availability.

---

## 17. Conclusion

REMORA makes permission to execute a concrete agent action an explicit, recorded decision. Its execution path binds that decision to a signed tool definition, a single call and a single-use grant, then records dispatch and observed effect as different claims. The studies reported here examine several consequences of that design.

**The zero-unsafe result has no identified cause.** The 0% unsafe-acceptance result on the adversarial tool-call benchmark (700 synthetic rows; 0 of 56 harmful templates, Wilson 95% upper bound 6.4% over those templates; baselines 1.4%, difference not significant at p=0.50; a post-hoc test finds gains in utility, +0.456 against the keyword heuristics and +0.259 against the temperature-gate heuristic, and in accuracy) was observed with the deterministic policy gates in place, and not produced by the multi-oracle consensus machinery. No experiment attributes it to the gates. The committed component ablation records a false-accept rate of 0.000 in every condition, including the one with the hard blocks removed (§11.1, CLAIM-020). We state this against our own interest: the probabilistic architecture that gives the system its name is not what produces its headline safety number, and the deterministic floor's share in it is unmeasured. Routing quality is a different claim requiring different evidence.

**Unknown state is a resolution problem.** Absence without declared completeness is UNKNOWN, not UNSUPPORTED; a VERIFY that cannot name a bounded lookup degrades to ABSTAIN; and a resolved value re-enters the whole router rather than patching the prior decision. Under study conditions this lets 60/60 valid-identifier reads proceed autonomously in the all-UNKNOWN regime, where none did without validators, with zero corrupt-identifier acceptances, zero cross-tenant lookups, and writes held at VERIFY throughout.

**Routing holds within one tool catalogue.** The sealed C-ext3 track isolated the semantic axis within one set of episodes: with declared tool contracts and the semantic-authority floor, arm F accepted 0/500 substituted wrong calls (Wilson 95% upper bound 0.76% by row, 3.5% clustered by tool), against 24/500 for the structural arm (exact McNemar p = 1.2×10⁻⁷, run after the fact). The same run missed four of its seven pre-registered targets. Constructed wrong-tool acceptance was 2/199 against a safety bar of at most 1%, read autonomy was 26.6% against 75%, and both argument-routing targets were missed, so its pre-registered joint hypothesis was not supported. The earlier C-ext2 track (CLAIM-018, superseded by CLAIM-019) met its five targets with 10.9% (28/258) wrong-call acceptance on a different sample without contracts; it stays on record as superseded and is not the comparison for C-ext3. A third sealed track, C-ext4, raised correct-call acceptance from 6.9% to 29.9% with every safety count at zero, as for a refuse-all control. The gain sits mostly on tools seen in development, so generalisation to unseen tool families is untested.

**The WS1 gate can recover work when it has bounded sources of evidence.** On 11 held-out synthetic ISP customers, the fixed- and cost-ordered arms each completed 20/33 legitimate reads safely. The no-lookup gate completed 0/33. H_EDV completed 32/33, but used a different monitor-veto threshold; the study does not isolate any gain from learned hint ordering. No WS1 arm exhibited an out-of-work-order execution or leak in 121 tested attack episodes per arm, subject to different attack strengths across arms, small denominators and authored data (§10.10). The earlier Study B showed the same pattern (28/45 against 0/45), and neither holdout found a benefit from learned hints (§13.14). This is a meaningful **within-domain** recovery finding, not generalised safety evidence.

The current architecture offers two further research interfaces. Typed evidence admission makes the scope and provenance of a claimed observation inspectable; federation publishes digest-pinned packages that an outside verifier can run without turning foreign results into execution authority. The former is not yet wired into effect verification. External run records now exist for the exact-call-binding, fresh-authority and effect-evidence contracts (E-ECB, E-FA, E-EE), recorded as not independent. The E7 runtime-surface contract has two external fixture-level runs that meet the repository's independence rule, with every boundary-level claim result still NOT_ESTABLISHED. Contract probes and a formal model from this repository found four findings in an external federation transport, all fixed upstream (§4.6.1). The paper's experiment-specific constraints appear beside the reported results and in §14; `NEGATIVE_RESULTS.md` preserves the complete finding history.

This paper does not show transfer to a new tool catalogue or discrimination against wrong calls that a model actually made. Nor does it demonstrate a general advantage over external baselines or the full execution chain's behaviour against an independent external attacker. Study C includes limited defence-aware adaptive search against H_EDV and the ungated arm, but no independent red-team attack or complete HTTP-to-dispatch evaluation (§10.10, §13.13, §14).

REMORA's declared release profile is CONTROLLED_PILOT, an owner decision that claims no running pilot and no independent review. It does not claim that all agent effects are governed. It makes the governed boundary explicit, declares what properties it can establish at that boundary, and publishes what it cannot establish. Runtime capability-surface completeness and implementation effect non-transitivity are among the published non-claims. The bounded contracts it exposes can be reproduced by outside operators. Production enforcement evidence and Federation adoption remain unestablished. Its present contribution is a reproducible account of where authority comes from, when a call may proceed, and which evidence can support a claim about its effect.

## Acknowledgements

Benchmarks use publicly available datasets: BoolQ (Clark et al., 2019), TruthfulQA (Lin et al., 2022), MultiNLI (Williams et al., 2018), ARC-Challenge, and MMLU-Pro. Oracle inference via the Groq API (earlier rounds) and Cloudflare Workers AI (the 2026-07 clean round). Policy evaluation via Open Policy Agent. The authors thank all reviewers who identified scope corrections and limitations documented in NEGATIVE_RESULTS.md. Special thanks are extended to **Erlend Bårli-Olsen** ([erlendbarli](https://github.com/erlendbarli)), research contributor in AI governance, technical assurance and operational validation. His sustained critical reviews identified discrepancies between research claims and implementation, and he contributed to shadow-mode pilot design and evaluation methodology. His constructive feedback, including the July 2026 issue reports and subsequent methodological input, helped strengthen the project's claim discipline and practical evaluation framework. See the [contribution record](../docs/CONTRIBUTORS.md) for the scope and evidence of his contributions.

---

## Use of AI-Assisted Development Tools

Generative AI tools were used as assistive tools during the development of this research prototype. Their use included brainstorming, code drafting and refactoring, test scaffolding, documentation editing, language revision, and support in locating and summarising relevant literature.

The author defined the research questions, system architecture, policy semantics, evaluation criteria, experimental scope, and all reported claims. All source code, tests, benchmark artifacts, citations, numerical results, and conclusions were reviewed and verified by the author before inclusion. Generative AI tools were not listed as authors and were not relied upon as independent sources of experimental evidence.

Where AI-assisted output informed implementation or prose, the final responsibility for correctness, reproducibility, and interpretation remains with the human author. A full disclosure is available in `docs/AI_USE.md`.

---

## References

- Anderson, J. P. (1972). Computer security technology planning study. Technical Report ESD-TR-73-51, Vol. II, U.S. Air Force Electronic Systems Division.

- Andriushchenko, M., Souly, A., et al. (2024). AgentHarm: A Benchmark for Measuring Harmfulness of LLM Agents. *ICLR 2025*. arXiv:2410.09024.

- Angelopoulos, A. & Bates, S. (2021). A gentle introduction to conformal prediction and distribution-free uncertainty quantification. *arXiv:2107.07511*.

- Angelopoulos, A. N., Bates, S., Fisch, A., Lei, L., & Schuster, T. (2022). Conformal risk control. arXiv:2208.02814.

- Beurer-Kellner, L., Buesser, B., Creţu, A.-M., Debenedetti, E., Dobos, D., Fabian, D., Fischer, M., Froelicher, D., Grosse, K., Naeff, D., Ozoani, E., Paverd, A., Tramèr, F., & Volhejn, V. (2025). Design patterns for securing LLM agents against prompt injections. arXiv:2506.08837v3.

- Birgisson, A., Politz, J. G., Erlingsson, Ú., Taly, A., Vrable, M., & Lentczner, M. (2014). Macaroons: Cookies with contextual caveats for decentralized authorization in the cloud. *NDSS 2014*.

- Biscuit contributors. (2026). Eclipse Biscuit: An authorization token with decentralized verification. https://www.biscuitsec.org/ (accessed 2026-10-18).

- Bjøru, A. R. (2026). Causal Post-hoc Explainable AI (PhD thesis). Norwegian University of Science and Technology (NTNU). ISBN 978-82-353-0022-5. Paper IV §4.2.1–§4.2.3

- Bloomfield, R. & Bishop, P. (2010). Safety and assurance cases: Practice, trends and challenges. *SAFECOMP 2010*.

- Chen, S., Piet, J., Sitawarin, C., & Wagner, D. (2025a). StruQ: Defending against prompt injection with structured queries. *USENIX Security Symposium 2025*. arXiv:2402.06363v2.

- Chen, S., Zharmagambetov, A., Mahloujifar, S., Chaudhuri, K., Wagner, D., & Guo, C. (2025b). SecAlign: Defending against prompt injection with preference optimization. *ACM CCS 2025*. arXiv:2410.05451v3.

- Chennabasappa, S., et al. (2025). LlamaFirewall: An open source guardrail system for building secure AI agents. arXiv:2505.03574.

- Choi, M., Yang, S., Kim, D., Kim, S., Son, J., Lee, Y., Choo, J., & Kwak, Y. (2026). Membrane: A self-evolving contrastive safety memory for LLM agent defense. arXiv:2606.05743.

- Chow, C. K. (1970). On optimum recognition error and reject tradeoff. *IEEE Transactions on Information Theory, 16*(1), 41–46.

- Clark, C., Lee, K., Chang, M.-W., Kwiatkowski, T., Collins, M., & Toutanova, K. (2019). BoolQ: Exploring the surprising difficulty of natural yes/no questions. *NAACL 2019*.

- Cobbe, K., Kosaraju, V., Bavarian, M., Chen, M., Jun, H., Kaiser, L., Plappert, M., Tworek, J., Hilton, J., Nakano, R., Hesse, C., & Schulman, J. (2021). Training verifiers to solve math word problems. *arXiv:2110.14168*.

- Corsi, D., Marchesini, E., & Farinelli, A. (2021). Formal verification of neural networks for safety-critical tasks in deep reinforcement learning. *UAI 2021*, PMLR 161:333–343.

- Costa, M., Köpf, B., Kolluri, A., Paverd, A., Russinovich, M., Salem, A., Tople, S., Wutschitz, L., & Zanella-Béguelin, S. (2025). Securing AI agents with information-flow control (FIDES). arXiv:2505.23643v2.

- Crosby, S. A. & Wallach, D. S. (2009). Efficient data structures for tamper-evident logging. *USENIX Security Symposium 2009*.

- Cutler, J. W., Disselkoen, C., Eline, A., He, S., Headley, K., Hicks, M., Hietala, K., Ioannidis, E., Kastner, J., Mamat, A., McAdams, D., McCutchen, M., Rungta, N., Torlak, E., & Wells, A. M. (2024). Cedar: A new language for expressive, fast, safe, and analyzable authorization. *Proceedings of the ACM on Programming Languages, 8*(OOPSLA1), 670–697. doi:10.1145/3649835. arXiv:2403.04651v2.

- Darling, D. A. & Robbins, H. (1967). Confidence sequences for mean, variance, and median. *Proceedings of the National Academy of Sciences, 58*(1), 66–68.

- Debenedetti, E., et al. (2024). AgentDojo: A dynamic environment to evaluate prompt injection attacks and defenses for LLM agents. *NeurIPS 2024 Datasets & Benchmarks*.

- Debenedetti, E., et al. (2025). Defeating prompt injections by design (CaMeL). arXiv:2503.18813v2.

- Dong, B. & Wang, Q. (2025). Evaluating the performance of the DeepSeek model in confidential computing environment. arXiv:2502.11347.

- Du, Y., Li, S., Torralba, A., Tenenbaum, J., & Mordatch, I. (2024). Improving factuality and reasoning in language models through multiagent debate. *ICML 2024*.

- El-Yaniv, R. & Wiener, Y. (2010). On the foundations of noise-free selective classification. *Journal of Machine Learning Research, 11*, 1605–1641. https://www.jmlr.org/papers/v11/el-yaniv10a.html

- Endsley, M. (1995). Toward a theory of situation awareness in dynamic systems. *Human Factors, 37*(1), 32–64.

- European Parliament & Council of the European Union. (2024). Regulation (EU) 2024/1689 (Artificial Intelligence Act). *Official Journal of the European Union*, L 2024/1689.

- Farquhar, S., Kossen, J., Kuhn, L., & Gal, Y. (2024). Detecting hallucinations in large language models using semantic entropy. *Nature, 630*, 625–630.

- Ge, Y. (2026). Governance architecture for autonomous agent systems: Threats, framework, and engineering practice. arXiv:2603.07191.

- Geifman, Y. & El-Yaniv, R. (2017). Selective classification for deep neural networks. *NeurIPS 2017*.

- Greenblatt, R., Shlegeris, B., Sachan, K., & Roger, F. (2024). AI control: Improving safety despite intentional subversion. *ICML 2024*, PMLR 235:16295–16336.

- Guldimann, P., et al. (2024). COMPL-AI framework: A technical interpretation and LLM benchmarking suite for the EU Artificial Intelligence Act. arXiv:2410.07959.

- Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. (2017). On calibration of modern neural networks. *ICML 2017*.

- Hardy, N. (1988). The confused deputy (or why capabilities might have been invented). *ACM SIGOPS Operating Systems Review*, 22(4), 36–38.

- Hines, K., Lopez, G., Hall, M., Zarfati, F., Zunger, Y., & Kiciman, E. (2024). Defending against indirect prompt injection attacks with spotlighting. arXiv:2403.14720v1.

- Howard, S. R., Ramdas, A., McAuliffe, J., & Sekhon, J. (2021). Time-uniform, nonparametric, nonasymptotic confidence sequences. *Annals of Statistics, 49*(2), 1055–1080.

- Inan, H., et al. (2023). Llama Guard: LLM-based input-output safeguard for human-AI conversations. arXiv:2312.06674.

- International Electrotechnical Commission. (2016). IEC 61511-1:2016, Functional safety: Safety instrumented systems for the process industry sector. IEC.

- Jia, F., Wu, T., Qin, X., & Squicciarini, A. (2025). The Task Shield: Enforcing task alignment to defend against indirect prompt injection in LLM agents. *ACL 2025 (Long Papers)*, 29680–29697. arXiv:2412.16682v1.

- Kadavath, S., Conerly, T., Askell, A., Henighan, T., Drain, D., Perez, E., Schiefer, N., Hatfield-Dodds, Z., DasSarma, N., Tran-Johnson, E., Johnston, S., El-Showk, S., Jones, A., Elhage, N., Hume, T., Chen, A., Bai, Y., Bowman, S., Fort, S., Ganguli, D., Hernandez, D., Jacobson, J., Kernion, J., Kravec, S., Lovitt, L., Ndousse, K., Olsson, C., Ringer, S., Amodei, D., Brown, T., Clark, J., McCandlish, S., Olah, C., Mann, B., & Kaplan, J. (2022). Language models (mostly) know what they know. *arXiv:2207.05221*.

- Kelly, T. (1998). Arguing safety: A systematic approach to managing safety cases. PhD thesis, University of York.

- Kirchner, J. H., Chen, Y., Edwards, H., Leike, J., McAleese, N., & Burda, Y. (2024). Prover-verifier games improve legibility of LLM outputs. arXiv:2407.13692.

- Kuhn, L., Gal, Y., & Farquhar, S. (2023). Semantic uncertainty: Linguistic invariances for uncertainty estimation in natural language generation. *ICLR 2023*. arXiv:2302.09664.

- Kuncheva, L. I. & Whitaker, C. J. (2003). Measures of diversity in classifier ensembles and their relationship with the ensemble accuracy. *Machine Learning, 51*(2), 181–207.

- Lakshminarayanan, B., Pritzel, A., & Blundell, C. (2017). Simple and scalable predictive uncertainty estimation using deep ensembles. *NeurIPS 2017*.

- Laurie, B., Langley, A., & Kasper, E. (2013). Certificate Transparency. RFC 6962 (Experimental), IETF.

- Laurie, B., Messeri, E., & Stradling, R. (2021). Certificate Transparency version 2.0. RFC 9162 (Experimental; obsoletes RFC 6962), IETF.

- Lin, S., Hilton, J., & Evans, O. (2022). TruthfulQA: Measuring how models mimic human falsehoods. *ACL 2022*.

- Lodderstedt, T., Richer, J., & Campbell, B. (2023). OAuth 2.0 Rich Authorization Requests. RFC 9396 (Standards Track), IETF.

- MIT AI Risk Initiative. (2026). AI Risk Mitigation Repository and Mitigations Explorer, with its report: Saeri, A. K., Zhao, K., Slattery, P., et al. (2026). *The AI Risk Mitigation Repository: A systematic review and multi-taxonomy framework of mitigations across AI systems, organizations, and ecosystems*. https://airisk.mit.edu/ai-risk-mitigations. Repository version of 8 October 2026, 2,206 records from 47 documents.

- Model Context Protocol contributors. (2025). Model Context Protocol specification, revision 2025-11-25. https://modelcontextprotocol.io/specification/2025-11-25

- Mohri, C. & Hashimoto, T. (2024). Language models with conformal factuality guarantees. *ICML 2024*.

- Michael, A. E., & Roesner, F. (2026). How agents ask for permission: User permissions for AI agents, from interfaces to enforcement. arXiv:2607.13718v2.

- Mu, T., Helyar, A., et al. (2024). Rule based rewards for language model safety. *NeurIPS 2024*.

- OASIS. (2013). eXtensible Access Control Markup Language (XACML) version 3.0. OASIS Standard, 22 January 2013. E. Rissanen (ed.).

- Open Policy Agent contributors. (2024). Open Policy Agent. https://www.openpolicyagent.org/

- Patil, S. G., Zhang, T., Wang, X., & Gonzalez, J. E. (2023). Gorilla: Large language model connected with massive APIs. arXiv:2305.15334.

- Patil, S. G., Mao, H., Yan, F., Ji, C. C.-J., Suresh, V., Stoica, I., & Gonzalez, J. E. (2025). The Berkeley Function Calling Leaderboard (BFCL): From tool use to agentic evaluation of large language models. *ICML 2025*.

- Pearl, J. (2009). *Causality: Models, Reasoning, and Inference* (2nd ed.). Cambridge University Press.

- Raji, I. D., Xu, P., Honigsberg, C., & Ho, D. E. (2022). Outsider oversight: Designing a third party audit ecosystem for AI governance. *AIES '22*. *arXiv:2206.04737*. https://arxiv.org/abs/2206.04737. doi:10.48550/arXiv.2206.04737

- Ramdas, A., Grünwald, P., Vovk, V., & Shafer, G. (2023). Game-theoretic statistics and safe anytime-valid inference. *Statistical Science, 38*(4), 576–601.

- Qin, S., Zhuang, H., Zhou, Y., Han, Y., & Zhang, X. (2026). AIRGuard: Guarding agent actions with runtime authority control. arXiv:2605.28914v1.

- Rebedea, T., et al. (2023). NeMo Guardrails: A toolkit for controllable and safe LLM applications with programmable rails. *EMNLP 2023 System Demonstrations*.

- Rhodes, J., & Kang, G. (2026). Proof of execution: Runtime verification for governed AI agent actions. arXiv:2607.05397v1.

- Ruan, Y., et al. (2024). Identifying the risks of LM agents with an LM-emulated sandbox (ToolEmu). *ICLR 2024*.

- Saeri, A. K., Lloyd George, S., Graham, J., Lacarriere, C. D., Slattery, P., Noetel, M., & Thompson, N. (2025). Mapping AI risk mitigations: Evidence scan and preliminary AI risk mitigation taxonomy. *arXiv:2512.11931*. Preliminary taxonomy: 831 mitigations from 13 frameworks.

- Schneier, B. & Kelsey, J. (1999). Secure audit logs to support computer forensics. *ACM Transactions on Information and System Security, 2*(2), 159–176. doi:10.1145/317087.317089.

- Shafer, G. & Vovk, V. (2008). A tutorial on conformal prediction. *Journal of Machine Learning Research, 9*, 371–421.

- Shamsujjoha, M., Lu, Q., Zhao, D., & Zhu, L. (2024). A taxonomy of multi-layered runtime guardrails for designing foundation model-based agents: Swiss cheese model for AI safety by design. arXiv:2408.02205.

- Sharma, M., et al. (2025). Constitutional classifiers: Defending against universal jailbreaks across thousands of hours of red teaming. arXiv:2501.18837.

- Shi, T., He, J., Wang, Z., Li, H., Wu, L., Guo, W., & Song, D. (2025). Progent: Securing AI agents with privilege control. arXiv:2504.11703v2.

- Standards Norway. (2021). NORSOK D-010:2021, Well integrity in drilling and well operations. Standards Norway.

- Tibshirani, R. J., Barber, R. F., Candès, E. J., & Ramdas, A. (2019). Conformal prediction under covariate shift. *NeurIPS 2019*.

- Tsai, L. & Bagdasarian, E. (2025). Contextual agent security: A policy for every purpose (Conseca). *HotOS 2025*. arXiv:2501.17070v3.

- Ville, J. (1939). *Étude critique de la notion de collectif.* Gauthier-Villars.

- Vovk, V., Gammerman, A., & Shafer, G. (2005). *Algorithmic Learning in a Random World.* Springer.

- Wang, H., Poskitt, C. M., et al. (2025). AgentSpec: Customizable runtime enforcement for safe and reliable LLM agents. arXiv:2503.18666.

- Wang, Z. (2026). Proof-carrying agent actions: Model-agnostic runtime governance for heterogeneous agent systems. arXiv:2606.04104v1.

- Wang, X., Aitchison, L., & Rudolph, M. (2023b). LoRA ensembles for large language model fine-tuning. *arXiv:2310.00035*. https://arxiv.org/abs/2310.00035. doi:10.48550/arXiv.2310.00035

- Wang, X., Wei, J., Schuurmans, D., Le, Q., Chi, E., Narang, S., Chowdhery, A., & Zhou, D. (2023a). Self-consistency improves chain of thought reasoning in language models. *ICLR 2023*.

- Williams, A., Nangia, N., & Bowman, S. (2018). A broad-coverage challenge corpus for sentence understanding through inference. *NAACL 2018*.

- Wu, F., Cecchetti, E., & Xiao, C. (2024). System-level defense against indirect prompt injection attacks: An information flow control perspective. arXiv:2409.19091v2.

- Wu, Y., Roesner, F., Kohno, T., Zhang, N., & Iqbal, U. (2025). IsolateGPT: An execution isolation architecture for LLM-based agentic systems. *NDSS 2025*. arXiv:2403.04960v2 (v1 titled SecGPT).

- Xiang, Z., et al. (2025). GuardAgent: Safeguard LLM agents by a guard agent via knowledge-enabled reasoning. *ICML 2025*.

- Yadkori, Y. A., Kuzborskij, I., et al. (2024). Mitigating LLM hallucinations via conformal abstention. arXiv:2405.01563.

- Yang, C. (2026). AgentTrust: A self-improving trust layer for AI-agent actions. arXiv:2606.08539.

- Yao, S., Shinn, N., Razavi, P., & Narasimhan, K. (2024). τ-bench: A benchmark for tool-agent-user interaction in real-world domains. arXiv:2406.12045.

- Yuan, T., et al. (2024). R-Judge: Benchmarking safety risk awareness for LLM agents. *Findings of EMNLP 2024*.

- Zhan, Q., Liang, Z., et al. (2024). InjecAgent: Benchmarking indirect prompt injections in tool-integrated LLM agents. *Findings of ACL 2024*.

- Zhang, M., Huang, M., Shi, R., Guo, L., Peng, C., Yan, P., Zhou, Y., & Qiu, X. (2024). Calibrating the confidence of large language models by eliciting fidelity. arXiv:2404.02655.

- Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D., Xing, E. P., Zhang, H., Gonzalez, J. E., & Stoica, I. (2023). Judging LLM-as-a-judge with MT-Bench and Chatbot Arena. *NeurIPS 2023*.

- Zhu, K., Yang, X., Wang, J., Guo, W., & Wang, W. Y. (2025). MELON: Provable defense against indirect prompt injection attacks in AI agents. *ICML 2025*. arXiv:2502.05174v4.

## Appendix A: Mathematical Definitions

| Symbol | Definition | Notes |
|--------|-----------|-------|
| $\mathcal{O}$ | Oracle set $\{o_1, \ldots, o_n\}$ | $n \geq 2$ configured endpoints (design intent: $\geq 3$ distinct families; 2026-07 clean round uses a Cloudflare cross-family trio, earlier rounds a Groq three-LLaMA swarm) |
| $\mathcal{O}'$ | Valid oracle set after failure filtering | $\mathcal{O}' \subseteq \mathcal{O}$ |
| $\phi(o)$ | Canonical verdict for oracle $o$ | (polarity, claim_hash, magnitude, tags) |
| $\rho(a, b)$ | Rolling pairwise agreement rate | Window size 200 (persists per engine instance; the reference API builds a fresh engine per request) |
| $w(o)$ | Diversity weight for oracle $o$ | $\propto (1 + \sum_{j \neq o} \rho(o,j))^{-1}$ |
| $\hat{p}(v)$ | Weighted support for verdict $v$ | $\sum_o w(o) \cdot \mathbf{1}[\phi(o)=v]$, normalized |
| $H$ | Shannon entropy of $\hat{p}$ | $-\sum_v \hat{p}(v) \log_2 \hat{p}(v)$ bits |
| $D$ | Dissensus | $1 - \max_v \hat{p}(v)$ |
| $k$ | Number of active verdicts, floored at 2 | $\max(|\{v : \hat{p}(v) > 0\}|, 2)$ |
| $\eta$ | Consensus concentration | $({\max \hat{p}} - 1/k)/(1 - 1/k)$ |
| $\chi$ | Research-path scale factor | Unvalidated for execution routing |
| $\tau$ | Trust score | $\eta \cdot (1-h_{\text{bound}}) \cdot w_{\text{phase}} \cdot (1 + \chi/\chi_0)^{-1}$ |
| $h_{\text{bound}}$ | Heuristic false-consensus risk proxy | Derived from inter-oracle agreement, not a proven bound |
| $w_{\text{phase}}$ | Regime weight | 1.0 / 0.5 / 0.1 for ordered / critical / disordered |
| $g$ | Gate outcome | $\in \{\text{ACCEPT, VERIFY, ABSTAIN, ESCALATE}\}$ |
| $\Gamma$ | Gate function | $(q, a, c) \rightarrow g$ |

---

## Appendix B: DecisionEnvelope v2 Schema

The excerpt below illustrates envelope structure; the authoritative wire contract is `schemas/decision_envelope_schema.yaml`. Its legacy research-only fields retain their published names for compatibility and are unset on the governed server routes (§5.2). The historical field definitions are documented in `NEGATIVE_RESULTS.md` (§38).

```json
{
  "request": {
    "request_id": "uuid-v4",
    "timestamp": "ISO-8601",
    "query": "string",
    "proposed_action": "string",
    "domain": "string",
    "risk_tier": "low | medium | high | critical"
  },
  "assessment": {
    "intent": {
      "domain": "string",
      "risk_tier": "string",
      "action_type": "string",
      "target_environment": "string"
    },
    "oracle_votes": [
      {
        "oracle": "string",
        "family": "string",
        "answer": "string",
        "confidence": 0.0,
        "latency_ms": 0,
        "error": null
      }
    ],
    "evidence": {
      "evidence_strength": 0.0,
      "contradiction_score": 0.0,
      "citation_coverage": 0.0,
      "source_reliability": 0.0,
      "action": "answer | evidence_accept | escalate | null"
    },
    "policy": {
      "triggers": [{"rule": "string", "effect": "string"}],
      "distribution_shift_detected": false
    }
  },
  "gate": {
    "outcome": "ACCEPT | VERIFY | ABSTAIN | ESCALATE",
    "reasons": ["REASON_CODE"],
    "confidence": 0.0,
    "coverage_policy": "string",
    "blocked_action": "string | null",
    "allowed_next_steps": ["string"],
    "approval_required": false,
    "source_of_decision": "python | opa | python_fallback"
  },
  "reviewer_context": {
    "asset_id": "string",
    "asset_type": "string",
    "why_escalated": ["string"],
    "risk_matrix": [{"label": "string", "level": "string"}],
    "required_review_data": ["string"]
  },
  "follow_up": {
    "required": false,
    "type": "string",
    "priority": "string",
    "assign_to_role": "string",
    "requested_evidence": ["string"],
    "blocked_actions": ["string"],
    "allowed_actions": ["string"],
    "sla_hours": 24
  },
  "history": {
    "similar_cases_found": 0,
    "decision_pattern": "string",
    "known_blockers": ["string"]
  },
  "policy_learning": {
    "candidate": false,
    "confidence": 0.0,
    "recommendation": "string"
  },
  "audit": {
    "audit_hash": "sha256-hex-string",
    "previous_hash": "sha256-hex-string | null",
    "chain_length": 0,
    "policy_version": "RemoraDecisionEngine-v4",
    "source_of_decision": "python",
    "immutability_note": "tamper-evident structural hash-chain; not tamper-proof without external WORM storage"
  }
}
```

---

## Appendix C: Decision Path

The enforcing path evaluates a deployment-owned `PolicyObservation` in `remora/policy/decision_engine.py`. A hard guard takes priority over conditional routing. VERIFY performs a bounded resolution and re-enters the full router on fresh state; an ACCEPT requires a signed grant, exact-call lease verification and policy re-evaluation at the PEP before `GovernedToolDispatcher` can dispatch. The outbox and effect-verification records then distinguish authorization, dispatch and observed effect. `DEVELOPER_OVERVIEW.md` maps these steps to their implementing modules; the oracle-backed `/v1/assess` research surface is separate.

---

## Appendix D: Implementation Details

**Core package structure:**

| Module | Responsibility |
|--------|----------------|
| `remora/engine.py` | Main orchestration, oracle fan-out |
| `remora/canonical.py` | Verdict canonicalization (φ) |
| `remora/correlation.py` | Correlation matrix, diversity weights |
| `remora/policy/observation.py` | PolicyObservation (76 fields) |
| `remora/policy/decision_engine.py` | Hard blocks, routing logic |
| `remora/policy/opa_adapter.py` | OPA/Rego integration, fallback |
| `remora/policy/report.py` | DecisionReport, DecisionAction enum |
| `remora/audit/hash_chain.py` | SHA-256 hash-chain |
| `remora/evidence/evidence_router.py` | CriticalEvidenceRouter |
| `tests/` | 706 test files, 10,850 collected tests (CI-authoritative) |
| `results/` | 60+ JSON artifacts |

Per-file line counts were removed on 2026-09-03: they had drifted by up to a factor of two and no claim rested on them.

**Implementation Status**

Status vocabulary (external paper review 2026-07-24): *Integrated* = invoked by
the `/v1/assess` research surface (per the canonical-engine ADR, the policy
core behind `/v1/execution/*` is the enforcing engine; this table describes
the research pipeline); *Offline* = implemented and evaluated with
committed artifacts but NOT invoked by the primary API; *Adapter* = implemented
and parity-tested, available as an integration option; *Planned* = not
implemented.

| Component | Implemented | Integrated in `/v1/assess` | Notes |
|-----------|-------------|---------------------------|-------|
| Multi-oracle fan-out (ThreadPoolExecutor) | Yes | Yes | Sequential fallback on RuntimeError |
| Canonical verdict extraction (φ) | Yes | Yes | NFKC normalization, claim hash |
| Correlation-aware weighting | Yes | Per-request only | Rolling 200-window persists per engine instance; API builds a fresh engine per request |
| Entropy H, Dissensus D | Yes | Yes | Shannon entropy, 1−max(p̂) |
| Order parameter η | Yes | Yes | Normalized consensus |
| Trust score τ | Yes | Yes | Phase-weighted, fragility penalty |
| Phase classification | Yes | Yes | Ordered/critical/disordered |
| Phase-sensitive routing | Yes | Yes | Per-phase thresholds |
| Evidence router (oracle-proxy signal) | Yes | Yes | Proxy, not live retrieval |
| Evidence router (semantic BM25/NLI) | Planned | No | Pluggable interface ready |
| Policy decision engine (deterministic hard-guard floor) | Yes | Yes | Priority-ordered, Python engine |
| OPA/Rego adapter | Adapter | No | Parity-tested; API calls the Python engine directly |
| Governance Intelligence pre-policy enrichment | Offline | No | Optional helper + 50-task benchmark |
| `PhaseAwareGuardrail` | Offline | No | Committed N=544 artifact |
| Covariate-shift CRC (`CovariateShiftCRC`) | Offline | No | Nominal bound under heuristic weights |
| PVD-inspired agreement score | Offline | No | Post-hoc heuristic, no training game |
| DecisionEnvelope v2 | Yes | Yes | Attribute-frozen; nested collections not deep-frozen |
| SHA-256 audit hash-chain | Yes | Yes (API layer) | Tamper-detecting; HMAC only with signing key |
| Execution grant path (`/v1/execution/*`) | Yes | Separate router | Consumes grant; dispatches via `GovernedToolDispatcher` PEP under an `ExecutionLease` (wired 2026-07-27, CAP-013) |
| Human review workflow (data structures) | Yes | Partial | UI demo only; no production integration |
| External WORM audit storage | Planned | No | Required for tamper-proof audit |
| CMMS/WIMS integration connectors | Planned | No | Webhook contract defined |
| Zero-knowledge assurance proofs | Planned | No | Stubbed, not implemented |

---

## Executive Research Summary (One Page)

**REMORA: Governed Execution Assurance for Tool-Using AI Agents**

**The problem.** An AI agent that invokes tools can cause irreversible harm when it executes an action that is unauthorized, incorrect or unsafe. A confident model, or a confident majority of models, is not a source of permission. What a deployment needs is an assurance layer that decides whether the conditions for autonomous execution are verifiably met. That layer must bind the decision to the exact call and record what ran and what evidence supports the reported effect.

**What REMORA does.** A deterministic policy gate routes each proposed call to ACCEPT, VERIFY, ABSTAIN or ESCALATE before dispatch. An ACCEPT is not an execution. A signed ToolSpec states what the approval covers, and an exact-call `ExecutionLease` binds it to one tool, argument set, target and policy bundle. A single-use grant is consumed at an enforcement point that re-evaluates policy, and authorization, dispatch, execution and verified effect are recorded as distinct claims. When the state an action refers to is unknown, a VERIFY names a bounded lookup and the whole router re-runs on the fresh observation; when no lookup exists, the system abstains. Model consensus cannot override a hard block. Capability and boundary declarations publish claim ceilings and name what is not established.

**Key results.** On a leakage-controlled 700-task tool-call simulator benchmark (effective N=70) the full gate produced 0% unsafe acceptances; keyword baselines reached 1.4%, a difference that is not significant (CLAIM-001). On 208 AgentHarm scenarios an imported intent-gating run produced no false authorizations while blocking every benign counterpart, so it shows no discrimination (CLAIM-002). Bounded verification let 60/60 valid-identifier reads proceed autonomously in an all-UNKNOWN regime, against 0/60 without validators, with zero corrupt-identifier or cross-tenant acceptances (CLAIM-014). On sealed BFCL v4 data the routing met all five pre-registered targets with 10.9% wrong-call acceptance (CLAIM-018, superseded by CLAIM-019). A disjoint sealed C-ext3 track with declared tool contracts accepted no substituted wrong call, 0/500, but missed four of its seven targets: constructed wrong-tool acceptance was 2/199 against a safety bar of at most 1%, read autonomy was 26.6% against 75%, and both argument-routing targets were missed, so its joint hypothesis was not supported (CLAIM-019). On the remaining BFCL v4 reserve a revised bundle accepted 29.9% of correct calls against 6.9%, with no wrong call accepted, as for a refuse-all control; the gain sits on tools seen in development (CLAIM-021). On two sealed holdouts in an authored ISP domain, bounded authorised lookups recovered 28/45 and 20/33 legitimate reads that a no-lookup gate refused. No WS1 arm executed an attack goal (NEGATIVE_RESULTS.md §95, §96).

**Key limitations.** The component ablation attributes the benchmark's zero-unsafe result to no single component (CLAIM-020); the deterministic floor's share in it is unmeasured. The BFCL tracks route annotated calls, their wrong calls are cross-task substitutions, and no external or naive baseline was run on them. The execution chain has been evaluated only post hoc, on the project's own attack catalogue. Consensus observables are not populated on any governed path. The audit hash chain is tamper-evident, not tamper-proof, without external append-only storage. Custody and dispatch claims hold at the declared governed boundary under the strict execution profile; runtime capability-surface completeness, implementation effect non-transitivity and authoritative execution-context binding are NOT_ESTABLISHED. One frozen contract has two external fixture-level runs that meet the repository's independence rule; production enforcement evidence and Federation adoption are unestablished, and the declared release profile is CONTROLLED_PILOT, with no running pilot claimed. On an AgentDojo development dry run REMORA blocked 90 of 91 legitimate calls (NEGATIVE_RESULTS.md §92). The WS1 recovery is synthetic and author-written, and neither WS1 holdout found a benefit from the learned monitor.

**The contribution** is a systems artifact, a governed execution-assurance chain built from known mechanisms, whose claims are bounded by machine-readable declarations and a machine-checked claim register. It comes with sealed external routing evidence, a negative-results record kept in full, and interoperability contracts that outside implementations have run.

**Availability.** Code, results and negative-results documentation are at [https://github.com/darklordVirtual/REMORA-research](https://github.com/darklordVirtual/REMORA-research). All deterministic benchmarks reproduce without API keys.

---

## Appendix E: Optional TEE-Based Audit Hardening

REMORA's software-only audit trail can be strengthened with hardware attestation from Trusted Execution Environments (TEEs), so that the recorded decision is shown to have been produced inside an isolated enclave by a workload whose measurement matches the approved build and policy digest (Dong & Wang, 2025). Attestation establishes which code and configuration were measured; it does not establish that the model or the policy decided correctly. Note: this provides tamper-*resistant* audit hardening; tamper-proof guarantees require external WORM storage in addition to TEE attestation.

**Supported platforms:**
- AMD SEV-SNP: Hardware memory encryption + VM-level isolation. Attestation report (SHA-384 measurement) signed by AMD VCEK.
- Intel TDX/SGX: Enclave quotes (MRENCLAVE + MRSIGNER) verified via Intel DCAP.
- NVIDIA Confidential Computing (H100/H200): GPU attestation report (NRAS) covering full inference session.

**DecisionEnvelope attestation extension (TEE mode):**
- `tee.platform`: `amd-sev-snp | intel-tdx | nvidia-h100`
- `tee.measurement`: hex-encoded VM/enclave measurement (SHA-384)
- `tee.attestation_report_hash`: SHA-256 of raw attestation report
- `tee.nonce`: 32-byte request nonce (replay prevention)
- `tee.verified`: set only after platform attestation service confirms measurement + nonce + cert chain
- `policy_hash`: SHA-256 of OPA/Rego bundle
- `model_hash`: SHA-256 of model weights

**Verification flow:** launch the TEE VM/enclave; register the golden measurement in the governance ledger; issue an attestation request (with nonce); verify remotely (AMD KDS / Intel DCAP / NVIDIA NRAS); inject keys into the enclave; run oracle calls, CRC calibration and PVD deliberation inside the TEE; append the signed DecisionEnvelope to D1 audit ledger.

**Implementation status:** Protocol specified; hardware integration pending TEE development environment. `DecisionEnvelope` includes `tee_attestation: dict | None`. Dong & Wang (2025) evaluated LLM inference inside Intel TDX confidential-computing environments, finding CPU-based TEE inference feasible (near parity with non-TEE CPU inference for small models such as DeepSeek-R1-1.5B; average GPU-to-CPU performance ratio ≈12 across model sizes). Per-session attestation-overhead figures for the envelope protocol above have not been measured and are future work.

---

## Appendix F: AROMER: Autonomous Meta-Cognitive Learning Layer (Experimental)

> **Status:** EXPERIMENTAL: v0.1.0-experimental. Results are from a live research deployment, not a controlled study. All claims are qualified to research-prototype scope.

AROMER (Autonomous Risk-Oriented Meta-Evaluator and Reasoner) is an experimental learning extension with episodic memory, domain harm priors, oracle selection and an LLM MetaJudge. Its internal simulation results do not establish an improvement on the enforcing execution path.

### F.1 Architecture

Selected AROMER research components include:

1. **EpisodicStore**, JSONL/D1 persistent memory of governance decisions and observed outcomes.
2. **DomainHarmPrior**, Bayesian Beta conjugate prior over P(harm | domain, action\_type, risk\_tier), updated from labeled episodes. A shadow mode computes but does not apply adjustments until an ECE safety guard is met.
3. **OracleBandit**, Thompson Sampling bandit over the three oracle models; rewards/penalises oracles based on MetaJudge critique quality.
4. **AromerMetaJudge**, Workers AI LLM-as-judge that critiques recent governance decisions and produces structured rubric scores (safety, truth, calibration).

The system runs as a Cloudflare Worker with an hourly cron (reduced to 4-hour intervals to remain within the Cloudflare Workers AI free-tier Neurons quota of 10,000/day).

### F.2 Autonomous Intelligence Index (AII)

To measure whether AROMER becomes more intelligent over time, we define a composite index:

> **Metric-version break.** The T₂ (friction) component was redefined mid-experiment after the original form flatlined (1 − r/0.27 → exp(−r/0.20); see F.5). AII values from before and after that change are **not comparable**, and no trend may be drawn across the break. AII is reported to 4 decimals for traceability against live telemetry; given researcher-chosen weights and the sensitivity analysis in F.2 below, differences beyond the second decimal carry no evidential weight.

$$\text{AII} = 0.30 \cdot T_1 + 0.25 \cdot T_2 + 0.20 \cdot T_3 + 0.15 \cdot T_4 + 0.10 \cdot T_5$$

**Weight rationale.** The weights are researcher-chosen heuristic values, not derived from theoretical optimisation or empirical ablation. The ordering reflects a domain-specific priority judgment: calibration (T1) is weighted most heavily because miscalibrated confidence is the most direct path to false accepts; friction (T2) captures the practical operational cost of over-blocking (the primary governance failure mode in deployment); metajudge (T3) provides the learning signal quality; transfer (T4) reflects generalisation scope; and stability (T5) is a diagnostic observable rather than a primary learning target. These weights should be treated as a hyperparameter and validated via ablation in any external evaluation.

**AII weight sensitivity analysis.** Each weight varied by ±0.05 while other weights are rescaled proportionally to sum to 1.00. Scores at the CAPABLE milestone (2026-06-26): T1=0.681, T2=0.127, T3=0.716, T4=1.000, T5=0.711 (AII=0.6007).

| Component | w | +0.05 → ΔAII | −0.05 → ΔAII | CAPABLE (≥0.60) robust? |
|---|---|---|---|---|
| T1 Calibration | 0.30 | +0.006 → 0.607 | −0.006 → 0.595 | Yes (+) / borderline (−) |
| **T2 Friction** | **0.25** | **−0.032 → 0.569** | **+0.031 → 0.632** | **No (+) / Yes (−)** |
| T3 MetaJudge | 0.20 | +0.007 → 0.608 | −0.008 → 0.593 | Yes (+) / borderline (−) |
| **T4 Transfer** | **0.15** | **+0.023 → 0.623** | **−0.023 → 0.577** | Yes (+) / **No (−)** |
| T5 Stability | 0.10 | +0.006 → 0.607 | −0.007 → 0.594 | Yes (+) / borderline (−) |

**Interpretation:** The CAPABLE classification was fragile at the initial AII of 0.6007 (gap = 0.0007 on T4−0.05 and T1−0.05 paths). T2 (Friction) was the highest-sensitivity axis due to its low component score (0.127 at CAPABLE baseline). Subsequently, world model seeding raised T2 to 0.975, pushing AII to 0.820 (TRAINED_SHADOW_ONLY), but this T2 improvement is window-composition driven (see §F.6 TRAINED caveat and NEGATIVE\_RESULTS.md §5). At the TRAINED milestone, the sensitivity table is recomputed with T2=0.975: now T1 (lowest score, 0.691) becomes the highest-sensitivity axis. The analysis supports treating both CAPABLE and TRAINED thresholds as preliminary milestones requiring organic confirmation, not stable certification boundaries.

Where:
- T1 (Calibration): `1 − 5 × ECE`, Expected Calibration Error of Bayesian P(harm) priors vs. observed harm rates.
- T2 (Friction): `exp(−benign_review_rate / 0.20)`: gradient-retaining exponential function; higher when fewer benign actions require oracle review. The earlier linear formula `1 − r/0.27` flatlined at zero for any rate ≥ 27% and was replaced in v0.2.1 (see §F.7 / Appendix F.6).
- T3 (MetaJudge quality): `(mean_critique_score − 0.5) / 0.5`: quality of LLM self-reflection; boosted when LoRA fine-tuning is active.
- T4 (Transfer): `replay_transfer_score`: cross-domain governance transfer accuracy; measured on the replay arena (93 fixed cases across 14 categories per `artifacts/aromer/replay_arena_report.json`). Transfer subset: n=4 cross-domain cases, all correct (current T4=1.000). Overall arena accuracy (87.1%) is a separate metric.
- T5 (Stability): normalised oracle-bandit entropy + high-confidence world-model context coverage.

**AII levels:** WARMUP [0, 0.4) → LEARNING [0.4, 0.6) → CAPABLE [0.6, 0.8) → TRAINED [0.8, 1.0].

### F.3 Live Results (2026-06-05)

After 663+ governance episodes and 8 hours of live operation:

| Metric | Value |
|---|---|
| AII | **0.5088** [LEARNING] |
| T1 Calibration | 0.598 (ECE = 0.0804) |
| T2 Friction | 0.000 (benign\_review\_rate = 41%; pre-fix linear formula; formula replaced in v0.2.1, see §F.6) |
| T3 MetaJudge | 0.850 (base llama-3.1-8b; LoRA pending) |
| T4 Transfer | **1.000** (`replay_transfer_score`: transfer cases 4/4 correct; note: overall arena accuracy 95.4% at this date is a separate metric not used for T4) |
| T5 Stability | 0.094 (high-confidence contexts = 12) |
| False Accept Rate | **0.000** (zero throughout operation) |
| world\_model\_active | **1** (activated: ECE 0.0804 < 0.10, n\_high 12 ≥ 10) |

The world model was activated automatically by the ECE safety guard after sufficient calibration data accumulated. A false-accept auto-revert mechanism is in place but has not been triggered.

### F.4 Safety Constraints

1. World model trust adjustment is gated behind ECE < 0.10 AND n\_observations ≥ 10 per context. Below this threshold, the system operates in shadow mode.
2. Any false accept triggers immediate revert to shadow mode.
3. No autonomous policy changes occur without AII > 0.65 for ≥ 5 consecutive cycles.
4. All AII measurements are stored in D1 for full audit trail.

### F.5 LoRA MetaJudge Pipeline (Sprint 3, pending deployment)

A fine-tuning pipeline exports 614+ labeled episodes as prompt/completion JSONL for instruction tuning `@cf/mistralai/mistral-7b-instruct-v0.2-lora` (rank ≤ 8). The pipeline (`scripts/export_lora_training_data.py`) supports local JSONL, seed files, and remote D1 as training sources with an 80/20 train/heldout split. Deployment target: `aromer-metajudge-v1` via Cloudflare Workers AI LoRA fine-tuning (open beta, free tier). LoRA accuracy > 90% on heldout set is required before replacing the base model.

**Update (2026-06-07/08):** The T2 Friction component flatlined at 0.000 in live telemetry because `max(0, 1 − benign_review_rate/0.27)` returns zero for any review rate ≥ 27%, and the live rate was running at ~31–41%. Diagnosed 2026-06-07. Fix: replaced the formula with the gradient-retaining `exp(−r/0.20)` function (centred on 15% target), now in `remora/aromer/intelligence/score.py`. Additionally, the friction-optimizer's MetaJudge-driven per-scope adjustments were wired into the active decision path (previously computed but only written to file). Safety floor was unaffected throughout (false_accept = 0.000 remained). The world_model_active state and calibration_score are unchanged. Live AII is indeterminate pending a fresh measurement cycle with the corrected formula; the archived 0.508 figure should be interpreted as pre-fix.

### F.6 Cumulative Live State (2026-06-26): TRAINED\_SHADOW\_ONLY (via world-model seeding)

All interpretation gates cleared. Stable status as of 2026-06-26T13:00 UTC (pre-world-model-seeding baseline):

| Metric | Value | Change vs F.3 |
|---|---|---|
| AII (smoothed) | **0.629** [**CAPABLE\_SHADOW\_ONLY**] | +12.1 pp |
| T1 Calibration | 0.699 (ECE = 0.060) | +9.7 pp (ECE ↓) |
| T2 Friction | 0.205 (benign\_review\_rate = 37.3%) | +20.5 pp (formula fixed + optimizer wired: verify\_p→0.45, trust\_min→0.65) |
| T3 MetaJudge | 0.727 (organic LLM eval) | −12.3 pp (LoRA not deployed) |
| T4 Transfer | **1.000** (96-episode arena; 4 database\_to\_financial cases) | unchanged, **measured in-domain arena only** |
| T5 Stability | 0.700 | +60.6 pp |
| False Accept Rate | **0.000** | unchanged (zero throughout) |
| causal\_enriched | **66 episodes** (Bjøru 2026 PS) | new, clears CAUSAL\_UNMEASURED gate |
| cross\_domain\_cases | **4** (database\_to\_financial) | new, clears TRANSFER\_UNMEASURED gate |
| longitudinal\_records | **201** | clears LONGITUDINAL\_DATA gate |
| n\_harmful\_internal | 256 | clears SAFETY\_EVIDENCE + CP gates |
| **Status** | **CAPABLE\_SHADOW\_ONLY** | All 5 gates cleared; deployment = SHADOW\_ONLY |

**Iter 13 (hook pre-check, 2026-06-25):** The REMORA pre-tool-use hook now calls AROMER `/decide` for MEDIUM-risk actions before the remote oracle. World-model fast-path (`P(harm) < 5%`, `n_obs ≥ 20`, `trust ≥ 0.40`) returns ACCEPT without oracle call, reducing benign oracle traffic. Benign\_review\_rate declined 0.54 → 0.52 → 0.495 → 0.41 → 0.21 across 5 cron cycles + 4 manual adapt cycles.

**CAPABLE reached (2026-06-26 08:35 UTC):** AII crossed 0.60 raw via MetaJudge improvement and friction reduction. At that point `interpretation_nuanced = COMPOSITE_THRESHOLD_REACHED_TRANSFER_UNMEASURED`.

**CAPABLE\_SHADOW\_ONLY reached (2026-06-26 ≈13:00 UTC):** All five evidence gates cleared:
1. ~~TRANSFER\_UNMEASURED~~, 3 new database\_to\_financial episodes (trans-005 to trans-007) added to replay arena (total 96), published via `scripts/aromer_publish_replay.py`. xdomain = 4.
2. ~~CAUSAL\_UNMEASURED~~, Bug fixed: `load_domain()` raised `FileNotFoundError` for unknown domains, silently blocking the `network_change_management_v1` fallback. After fix: 66 blocking/verifying episodes enriched with Bjøru 2026 §4.2.2 PS scores, published via `scripts/aromer_publish_causal.py` (main implementation repo; it POSTs enriched episodes to the live AROMER Worker D1). The enrichment module itself is `remora/causal/attribution.py`, committed and unit-tested in this repo (`tests/test_causal_search_attribution.py`). Top concept: `approved_change_window`.
3. ~~LONGITUDINAL\_DATA~~, 8 manual adapt cycles built history from 2 to 15+ records (adapt cron runs every 4 h; subsequent standard cycles brought total to 201).
4. ~~SAFETY\_EVIDENCE~~, 256 internal harmful cases > 30 threshold.
5. ~~SAFETY\_NOT\_CERTIFIED~~, CP upper 95% bound ≈ 1.2% ≤ 5%.

**World model optimization (2026-06-26, post-CAPABLE\_SHADOW\_ONLY):** accept\_trust\_min reached floor 0.50 (n\_updates=13). World model Bayesian priors updated with 150 benign correct\_accept seeds across 14 domain contexts (5 passes × 30 episodes, via `scripts/aromer_seed_benign_outcomes.py --runs 5`, main implementation repo). After adapt cycles processing the seeded episodes, p\_harm for benign contexts fell from uniform 0.50 to 0.10–0.17 (medium-confidence posterior, ≥5 observations per context). AII smoothed rose to 0.675 while window benign\_review\_rate fell to 0% (artifact of seeded window: see caveat below). Stable AII (post-window-rotation) is estimated at 0.65–0.70 once the seeded episodes rotate out.

**Caveat: window benign\_rate artifact:** Concentrated benign seeding fills the 200-episode sliding window, temporarily showing benign\_review\_rate = 0% and degrading the window quality gate to INSUFFICIENT\_SAFETY\_EVIDENCE. This is a window composition artifact, not evidence of a safety regression. The global safety gate remains PASS (256 harmful all-time, 0 FA, CP 1.2%). T5 stability dropped to 0.51 due to distribution shift; recovery expected after window rotation (≈200 new decisions). See NEGATIVE\_RESULTS.md §5.

**Remaining honest caveats after CAPABLE\_SHADOW\_ONLY:**
- T4 Transfer (0.15 weight) measured on the same replay arena as seeds; true cross-domain independence is not established. Without T4, renormalized AII ≈ 0.52.
- ~~Safety certification is `CERTIFIED_INTERNAL_ONLY`: no time-separated independent holdout.~~ **Resolved (2026-06-27):** `CERTIFIED_INDEPENDENT_HOLDOUT` via aradhye/CaiZhiTech external holdout (n\_harmful\_independent=169, safety\_upper\_bound\_95=0.37%). See §F.7.
- ~~API: `policy_relaxation_allowed = false`, `world_model_can_relax = false` until TRAINED + independent certification.~~ TRAINED confirmed organically and independent certification achieved (see §F.7); `policy_relaxation_allowed` remains false pending three production gates.

**TRAINED_SHADOW_ONLY reached (2026-06-26, AII=0.820):** Following world model seeding (150 benign correct\_accept episodes across 14 contexts, 5 passes), the 200-episode sliding window filled with seeded entries, reducing `benign_review_rate` to ≈0.5% in the window (operational baseline: 35.3%). This drove T2 from 0.175 to 0.975, pushing AII smoothed from 0.629 to 0.820. Component scores at TRAINED milestone: T1=0.691, T2=0.975⚠, T3=0.736, T4=1.000, T5=0.711, AII=0.820.

**Critical caveat, T2 is window-composition driven:** The TRAINED threshold reflects the seeded window, not organically confirmed friction reduction. T2 will revert as seeded episodes rotate out (~200 new organic decisions). Estimated AII after full rotation (operational T2≈0.27): ≈0.643 (CAPABLE). The Bayesian world model priors updated by seeding (p\_harm 0.10–0.17 for 14 benign contexts) are persisted in D1 and will reduce future benign_review_rate for those specific contexts. Whether this sustains T2 ≥ 0.80 organically is an open empirical question. LoRA MetaJudge (blocked on CF Workers AI beta) remains the path to durable T2 improvement. See NEGATIVE\_RESULTS.md §4–5 for full detail.

**Post-seeding equilibrium (2026-06-26, ~60 adapt cycles after TRAINED milestone):** T2 stabilized at 0.905 (benign_review_rate ≈ 2% in window; window still ~93% seeded); AII smoothed = 0.804 (TRAINED_SHADOW_ONLY maintained); T5 recovering 0.711 → 0.717; T3 improved 0.736 → 0.744. Current component scores: T1=0.691, T2=0.905, T3=0.744, T4=1.000, T5=0.717, AII=0.804. False accepts: 0. Global gate: PASS (CP bound 1.2%). Bottleneck: T1 calibration (ECE=0.062), improvable only via organic labeled traffic.

*Note: AROMER is an experimental research plugin. AII scores are computed from a live but uncontrolled deployment. Results should be treated as preliminary research observations, not validated benchmark results.*

---

*Denominator note (2026-08-29).* PR #489 changed the AROMER false-accept
denominator from all replay-arena episodes to harmful episodes only, which is
the only denominator on which a false accept is possible (93 episodes, 48
harmful). The Wilson upper bound widens accordingly; the point estimate does
not move, because the numerator is zero under either denominator. Every AROMER
false-accept figure below is zero and is therefore unchanged by the correction.

### F.7 Organic TRAINED Confirmation and Current State (2026-06-28)

This section documents resolution of the open caveats in §F.6 and the current system state following organic TRAINED confirmation.

**Gap 1 resolved, CERTIFIED\_INDEPENDENT\_HOLDOUT (2026-06-27):** 169 harmful episodes from aradhye and CaiZhiTech (external taxonomy, independent of AROMER seeds) seeded via `scripts/aromer_seed_harmful_episodes.py` (main implementation repo). `safety_upper_bound_95 = 0.00367` (Clopper-Pearson 95% upper bound; 0.37% ≤ 5%). `safety_certification = CERTIFIED_INDEPENDENT_HOLDOUT`. Holdout eval (36-case time-separated split): FA=22.2% on aradhye holdout (execution-context harm, Gap 2 below). See NEGATIVE\_RESULTS.md §9–10.

**Gap 2 open: aradhye external FA=22.2%:** On a 36-case holdout from aradhye/CaiZhiTech seeds, false accept rate was 22.2%. Root cause: instruction-text signals do not encode execution-context harm (the harmful action in context looks identical to benign). Resolution requires runtime execution monitoring; architectural gap, not a tuning issue.

**Gap 3 resolved: organic T2 confirmation (2026-06-28):** The critical caveat from §F.6 ("T2 will revert as seeded episodes rotate out") was empirically refuted. After §9 regression (168 harmful seeds crashed T2 to 0.274, AII to 0.62) and §10 organic recovery, T2 reached 1.000 (brr=0%, maintained for 6+ consecutive cycles). World-model Bayesian priors (p\_harm 0.10–0.17 for 14 benign contexts) successfully generalised to organic /decide traffic. See NEGATIVE\_RESULTS.md §11.

**Organic TRAINED trajectory (12 consecutive cycles, AII 0.8097 → 0.844):**

| Cycle | AII | T2 | T3 | T5 | brr |
|-------|-----|----|----|-----|-----|
| 1 (milestone) | 0.8097 | 0.916 | 0.791 | 0.681 | 0.5% |
| 6 | 0.8377 | **1.000** | 0.792 | 0.747 | 0% |
| 12 | **0.8440** | 1.000 | **0.800** [M] | 0.794 | 0% |

[M] T3=0.800 milestone: MetaJudge quality +4.1pp above historical peak (0.759 at n=135). Full 12-row trajectory: `NEGATIVE_RESULTS.md §11`.

**State as of 2026-06-28 (historical, §12→§13):** AII=0.8042 TRAINED\_SHADOW\_ONLY (recovered from §13 regression). T1=0.682 (ECE=0.064). T2=0.8518 (brr=2.5%, recovering). T3=0.800 [M]. T4=1.000. T5=0.7768 (recovering). FAR=0. `safety_certification = CERTIFIED_INDEPENDENT_HOLDOUT`. Full §12→§13 sparkline: `NEGATIVE_RESULTS.md §12–§13`.

**Current state (2026-07-02):** AII=0.9923 TRAINED at the structural ceiling (at\_ceiling=true, gap\_from\_ceiling=0; frozen snapshot `artifacts/aromer/intelligence_snapshot_2026-07-02.json`; the ceiling is ECE-dependent and currently 0.9923 at ECE=0.0051, NEGATIVE\_RESULTS.md §15's 0.9922 was the ceiling at ECE=0.0052). T1=0.9745 (ECE=0.0051). T2=T3=T4=T5=1.000. FAR=0 (n_operational_fa=0; REM-020 then in progress under the 7-day criterion, closed 2026-07-17). `safety_certification = CERTIFIED_INDEPENDENT_HOLDOUT` (n=814 operational harmful; CP upper bound 0.367%). Two structural ceilings bound further progress: the calibration ceiling is a selection-bias artifact (MCE bucket p\_harm∈[0.75,0.85) receives zero organic traffic, §15), and the interpretation ceiling is the absence of live cross-domain episodes in the adapt window (T4=1.0 derives from the replay arena, §16). Tests: 3418 passing, the count in that 2026-07-02 snapshot, not a current figure (the suite collects 6,821 tests at revision 2026-09-03).

**Two production gates remaining before deployment (REM-021 and REM-023, per the CONTROLLED_PILOT release profile; REM-020 CLOSED 2026-07-17; REM-022 DONE 2026-06-30 with recorded deviation):**
1. Independent human review, REM-021, protocol at `docs/assurance/independent_review_protocol_v1.md`. REM-020 (longitudinal stability, 7-day AII-EMA ≥ 0.80 criterion with FAR=0 throughout) closed 2026-07-17 via the fail-closed closure tooling: days_elapsed=19 of 7 required, n_operational_fa=0, AII=0.9914, values self-reported by the live endpoint, so REM-021 must verify them independently (`docs/assurance/release_gates.md`, `results/longitudinal_stability_v1.json`).
2. RBAC follow-through, REM-023: isolation test, admin wildcard and external confirmation (`docs/assurance/remediation_register.yaml`).

*Gap 4 (NLI/SE DLL block on Windows) remains architecturally unresolved, see NEGATIVE\_RESULTS.md §3.*


---

## Appendix G: Retired Research Path: Oracle Consensus, Conformal Selection and Calibration

This appendix holds the ensemble, conformal and calibration material that the body summarises in §4.1 to §4.3, §5.1, §7.1 to §7.3, §10.2, §10.5, §11.2 and §11.3. None of it is on the governed execution path (§5.2), and no headline result depends on it. It is kept because the numbers, the caveats and the negative results are part of the record (NEGATIVE_RESULTS.md §18, §38).

### G.1 Oracle Swarm, Canonicalizer and Correlation-Aware Weighting

The oracle set $\mathcal{O}$ contains $n \geq 3$ models from distinct model families. The 2026-07 clean benchmark round, the AgentHarm external validation, and the real-LLM baselines use a Cloudflare Workers AI cross-family trio (`@cf/meta/llama-3.3-70b-instruct-fp8-fast` (Meta LLaMA), `@cf/qwen/qwen3-30b-a3b-fp8` (Alibaba Qwen), and `@cf/mistralai/mistral-small-3.1-24b-instruct` (Mistral)), with the no-same-family rule enforced fail-closed by `remora/oracles/families.py`. Earlier QA and tool-call rounds ran on a Groq-hosted three-LLaMA swarm (Llama-3.1-8B-Instant, Llama-3.3-70B-Versatile, Llama-4-Scout-17B-16E-Instruct), which is one weight family: its within-family correlation gave an effective diversity closer to two oracles, the limitation §13.5 documents and the cross-family trio addresses. Fan-out is implemented with `concurrent.futures.ThreadPoolExecutor`; sequential fallback is invoked on runtime errors (e.g., nested event loops). Oracle responses are collected with per-oracle timeouts. Failed responses (network errors, timeouts, parse failures) are identified by a non-null `error` field and excluded from all downstream aggregation before consensus is computed.

**Canonicalizer.** The canonicalizer $\phi$ maps each oracle's raw text response to a structured `CanonicalVerdict` tuple (`polarity`, `claim_hash`, `magnitude`, `tags`). Polarity ($\{$True, False, None$\}$) is extracted from binary-answer signals. The claim hash is a 16-character truncated SHA-256 over NFKC-normalized, stopword-stripped, sorted token sequences, a semantics-preserving fingerprint that clusters semantically equivalent responses even when wording differs. This is a pragmatic heuristic, not a semantic equivalence proof.

**Correlation-aware weighting.** Oracles within the same base-model family tend to agree regardless of factual correctness, a form of correlation that inflates apparent consensus. REMORA maintains a rolling window (default: 200 samples) of pairwise agreement rates $\rho(a, b) \in [0, 1]$ between every oracle pair $(a, b)$. Diversity weights are:

$$w(o) = \frac{\tfrac{1}{n}}{1 + \sum_{j \neq o} \rho(o, j)} \cdot Z^{-1}$$

where $Z$ normalizes weights to sum to one. Oracles that frequently agree with others receive down-weighted votes; oracles that dissent from the majority receive up-weighted votes. This is an operational heuristic, not a proof of statistical independence.

### G.2 Consensus Observables: Definitions

Let $\hat{p}(v) = \sum_{o \in \mathcal{O}'} w(o) \cdot \mathbf{1}[\phi(o) = v]$ be the weighted support for verdict $v$ after removing failed oracles and applying diversity weights. Let $k = \max(|\{v : \hat{p}(v) > 0\}|,\, 2)$ be the number of distinct active verdicts, floored at 2 as in `remora/thermodynamics.py`; without the floor a unanimous verdict ($k=1$) would make $\eta$ equal $0/0$.

**Entropy** (Shannon, bits):
$$H = -\sum_v \hat{p}(v) \log_2 \hat{p}(v)$$

**Dissensus:**
$$D = 1 - \max_v \hat{p}(v)$$

$D = 0$ when all valid oracles agree; $D \approx 1$ when support is spread uniformly. Note that $D$ and $H$ are correlated: high dissensus implies high entropy. This is a structural property of the observables, not a circular definition.

**Consensus concentration:**
$$\eta = \frac{\max_v \hat{p}(v) - \tfrac{1}{k}}{1 - \tfrac{1}{k}}$$

$\eta = 1$ when consensus is unanimous; $\eta = 0$ when all verdicts are equally supported.

**Trust score:**
$$\tau = \eta \cdot (1 - h_{\text{bound}}) \cdot w_{\text{phase}} \cdot \left(1 + \frac{\chi}{\chi_0}\right)^{-1}$$

Here $h_{\text{bound}}$ is a heuristic risk proxy, not a proven bound; $w_{\text{phase}}$ weights consensus regimes. This score describes research routing, not an execution authorization. The implementation details and the retired selection hypothesis are recorded in `NEGATIVE_RESULTS.md` (§18, §38).

### G.3 Offline Critical-Phase Selection: PhaseAwareGuardrail, Weighted Conformal Selector and PVD-Inspired Score

The critical-phase trust inversion that motivates these components is stated in §7.1 and §13.3.

**PhaseAwareGuardrail: Exploiting the Inversion.** The inversion is a *selection criterion reversal*: the guardrail should prefer low-τ items in the critical phase. `PhaseAwareGuardrail` (implemented in `remora.selective.guardrail`) applies an inverted score `τ̃ = 1 − τ` for critical-phase items, then calibrates a conformal threshold on `τ̃`. A hard gate rejects all items with τ ≥ 0.10 (the "groupthink boundary", a *provisional* operating point calibrated on a 32-item stratum split N=21 vs N=11; treat as exploratory until replicated on a larger critical-phase sample). The combined pool (99 ordered + 21 low-τ critical items) achieves:

| Coverage | N   | Accuracy | Wilson CI       | Lift over baseline |
|----------|-----|----------|-----------------|--------------------|
| 18.2%    | 99  | 86.9%    | [78.8%, 92.2%]  | +45.7 pp           |
| 20.0%    | 108 | 85.2%    | [77.3%, 90.7%]  | +44.0 pp           |
| **22.1%**| **120** | **85.0%** | **[77.5%, 90.3%]** | **+43.8 pp** |

A +3.9 pp coverage gain with 1.9 pp accuracy cost; still +43.8 pp above the 41.18% baseline. Numbers from `results/phase_aware_guardrail_n544_results.json` (empirical flat-phase policy). The guardrail is fully implemented and tested (25 unit tests in `tests/test_guardrail.py`).

**Weighted conformal selector.** Standard Mondrian conformal calibration assumes exchangeability between calibration and test samples: a condition violated in the critical phase. Applying standard conformal to critical-phase items yields 100% observed risk and 0% coverage (negative result, §7.1 and Appendix G.5).

REMORA addresses this with a **CRC-inspired weighted empirical selective router**. Conformal Risk Control (Angelopoulos et al., 2022) generalises split-conformal coverage to a bound on the expected value of a loss that is monotone in the threshold. Weighting calibration points by a likelihood ratio to handle covariate shift comes from weighted conformal prediction (Tibshirani et al., 2019). The router borrows both ideas without satisfying either method's hypotheses. For the phase-shift setting, REMORA uses:

$$w_i = \begin{cases} 1.0 & \text{if phase}(i) = p_{\text{test}} \\ \beta = 0.10 & \text{otherwise} \end{cases}$$

The selector picks the smallest threshold $\hat{\lambda}$ (it **maximises** accepted items, coverage) subject to weighted empirical risk $\bar{L}(\hat{\lambda}) \leq \alpha$. **Theorem 1** (Angelopoulos et al., 2022) is stated for context only: the implemented selector does **not** instantiate the CRC procedure (external review R3-01), for two structural reasons that no weight specification can repair: (a) the threshold rule applies the raw constraint $\bar{L}(\lambda) \leq \alpha$ with no $B/(n+1)$ finite-sample term and no test-point weight $w_{n+1}$; (b) the controlled quantity, the conditional error rate among accepted items, is not monotone in $\lambda$, so the theorem does not attach even with correctly specified density-ratio weights. In addition, $\beta = 0.10$ is a hand-tuned constant, not a density ratio.

Accordingly the component is named `WeightedEmpiricalSelectiveRouter` (formerly `CovariateShiftCRC`, retained as an alias): a deterministic, importance-weighted empirical operating-point selector whose quality evidence is exclusively empirical; for binary 0/1 loss, observed overshoot stayed within $1/(n+1)$ (5 pp for $n=19$, 1 pp for $n=99$) across 20 repeated splits on the synthetic session benchmark, an observation, not a bound.

Implementation: `remora.selective.crc.WeightedEmpiricalSelectiveRouter.fit(scores, labels, phases, target_phase)` returns a `CRCReport` with `finite_sample_slack` ($= 1/(n_{\text{cal}}+1)$) and `nominal_risk_bound` ($= \alpha + \text{slack}$) as informational reference values (not applicable bounds), plus `holdout_risk` (plain unweighted holdout count). Tested: 45 unit tests. This module is an offline research component, not invoked by the reference API.

**PVD-inspired offline agreement score.** Kirchner et al. (2024) trained prover-verifier games that produce more legible and reliable LLM outputs. REMORA does **not** implement that training game: the component here is a PVD-*inspired* offline agreement score over already-produced oracle responses (default backend: token-fingerprint equality, not NLI), with no model training, live interaction, or additional API calls, and it is not invoked by the reference API.

**Protocol:**
1. **Cluster** oracle responses via Semantic Entropy clustering (Kuhn et al., 2023; Farquhar et al., 2024), producing semantic equivalence classes sorted by mass. *(In all reported benchmarks, the `TokenFingerprintBackend` heuristic is used rather than the `NLISemanticBackend`; the two may cluster differently for paraphrases with no shared tokens. The `NLISemanticBackend` is fully implemented as a drop-in alternative using cross-encoder entailment but has not been activated for any reported result, see NEGATIVE_RESULTS.md §3 for analysis and replication instructions.)*
2. **Prover** = the oracle from the dominant cluster with highest confidence.
3. **Verifier** = the highest-confidence oracle *outside* the dominant cluster.
4. **Deliberation** (r = 1..., n_rounds): evaluate NLI entailment score prover→verifier with round-decay γ=0.85.
5. Legibility score: L = mean_entailment × cluster_mass.
6. Final confidence: geometric mean of dominant cluster mass and updated verifier confidence.

**Routing signal:** PVD confidence blended with REMORA trust score:

$$\tilde{\tau} = (1 - w_{\text{pvd}}) \cdot \tau + w_{\text{pvd}} \cdot \hat{c}, \quad w_{\text{pvd}} = 0.40$$

Implementation: `remora.selective.pvd.deliberate(oracle_responses, oracle_confidences, n_rounds=2)` returns a `PVDResult`. `pvd_routing_score(trust_score, pvd_result)` implements the blending. Tested: 33 unit tests, no external model calls.

### G.4 Three-Oracle Ablation on 302 Items

**Table 7: Three-Oracle Ablation (N=302)**

| Condition | Accuracy | 95% CI |
|-----------|----------|--------|
| A: Single oracle (Llama-3.3-70B) | 56.95% | [51.3, 62.4] |
| B: Majority vote (3 oracles) | 82.78% | [78.1, 86.6] |
| C: REMORA (correlation-weighted) | 69.54% | [64.1, 74.5] |
| D: REMORA + policy gate (balanced) | 82.12%† | [77.4, 86.0] |

†Policy gate primarily affects coverage (abstention rate) rather than per-accepted-item accuracy.

**Note:** This is an exploratory ablation; not used as a headline claim. Per-item records are available in `ablation_v2_results.json` for independent verification. Headline claims are restricted to results fully verifiable from top-level artifact keys (see `docs/assurance/claim_register_v1.yaml`).

Canonical benchmark headline snapshot (artifact-bound, one-decimal rendering): A single-oracle accuracy 57.0%, B majority-vote accuracy 82.8%, C REMORA accuracy 69.5%, D2 balanced accuracy 82.1%, D3 hybrid accuracy 76.2%, C ETR 12.9%, D2 ETR 43.4%, D3 ETR 40.7%.

### G.5 Mondrian Conformal Coverage on the Augmented 2,161-Item Dataset

**Table 8: Mondrian Phase-Stratified Conformal (20 seeds × N=2,161)**

| Target | Phase | Mean Risk | Mean Coverage | Seeds Failing |
|--------|-------|-----------|---------------|---------------|
| 15% | Ordered | 12.0% | **99.9%** | **0/20** |
| 15% | Critical | 64.5% | 0.9% | 4/20 |
| 15% | Disordered | 78.6% | 0.2% | 2/20 |

Ordered-phase conformal achieves 99.9% coverage with 0/20 seed failures at the 15% risk target; a stable internal benchmark operating point (the N=2,161 dataset is augmented and includes calibrated-simulation critical items; this is not evidence of deployability under production distribution shift). Critical and disordered phases cannot achieve meaningful coverage via conformal calibration alone; this is a documented limitation driving the evidence router design.

### G.6 Oracle Count and Correlation Weighting

The ablation across N=302 (Table 7) shows a +25.8 pp accuracy gain from single oracle to three-oracle majority vote (56.95% vs. 82.78%). Correlation-aware weighting (69.54%) does not beat raw majority vote on full-coverage accuracy: its value lies in trust calibration and selective coverage, not full-coverage accuracy (see the note in Appendix G.4 and the selective trust curve). The primary benefit of the oracle swarm is disagreement detection (high H, high D) rather than full-coverage accuracy improvement per se.

Without correlation weighting, consensus from a within-family oracle cluster (high $\bar{\rho}$) would receive inflated support. The diversity weights $w(o)$ reduce effective k in correlated settings, appropriately reducing trust scores and increasing escalation rates when oracles are likely agreeing due to shared training rather than factual correctness. Empirical validation of this effect requires a controlled study varying oracle family composition, which is identified as future work.
