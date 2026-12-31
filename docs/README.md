# REMORA documentation

Seven documents cover most questions. Everything else in `docs/` is listed further down, grouped by the question it answers, so the full registered set stays reachable from this page.

## Active research proposals: WS-2 (not implemented)

- [WS-2 research workstream and evidence ledger](https://github.com/darklordVirtual/REMORA-research/issues/1159): open questions, dependencies, owner decisions and falsifiers.
- [WS-2 question-to-verifier coverage audit v1.2](assurance/ws2_monitor_question_verifier_coverage_dev_v1.2.md): development-only static inventory; 0/2 independently informative signed discharge contracts; crossing incidence NOT_MEASURED.
- [WS-2 minimal-intervention governance SDD v1.4](design/ws2-minimal-intervention-governance-sdd-v1.4.md): proposal subject to M4.1/§99 and explicit owner review.
- [Study D WS2-B H3 annex v1.3](assurance/ws1_study_d_ws2_monitor_composition_prereg_draft_v1.3.md): draft, not preregistered; FOLLOW_ON recommended.
- [Owner invariant interpretation and Study D decision](https://github.com/darklordVirtual/REMORA-research/issues/953): pending; no runtime authorization.

## WS1 utility milestone (2026-11-03/04)

- [ADR: grounded reads in production](architecture/ADR-grounded-reads-in-production.md): the owner's opt-in and its bounds.
- [Experiment 10](03-experiments.md#experiment-10-ot-pilot-read-autonomy-with-a-control-2026-11-0304): OT pilot read autonomy with a control, signed ToolSpec and WS1 shadow; evidence in `artifacts/ot-pilot/grounded-reads-2026-11-03/`.
- [Concept record PROV-18](../provenance/concepts/PROV-18.yaml): declared-tool grounded read autonomy; classification UNKNOWN until a prior-art review names it.
- NEGATIVE_RESULTS §94 (WS1 on a deployed stack, shadow) and §102 (the mechanism does not reach AgentDojo).
- [Broader test plan v1](assurance/ws1_utility_test_plan_v1.md): criteria fixed before the runs; mutation, independent scenarios, labels, properties, baselines, realism, external reproduction.
- [Limits holdout plan v1](assurance/ot_limits_holdout_plan_v1.md): how often the pilot's cumulative limits refuse a legitimate operator write, on blind shifts (§97); criteria fixed before the data.
- [Limits holdout plan v2](assurance/ot_limits_holdout_plan_v2.md): the recalibrated, signed limits with a declared safe value, measured on a new blind holdout.
- [Limits holdout plan v3](assurance/ot_limits_holdout_plan_v3.md): PIC-101 exempt while delivery is stopped, measured on blind shifts that each contain a stop and a restart.
- [Limits plan v4](assurance/ot_limits_holdout_plan_v4.md): a candidate policy measured against misuse and on legitimate shifts before anyone decides to deploy it.
- [Limits plan v5](assurance/ot_limits_holdout_plan_v5.md): a candidate that changes only valve travel, measured beside the deployed policy on new blind shifts and misuse episodes.
- [Limits plan v6](assurance/ot_limits_holdout_plan_v6.md): bounds that ask a second approver in place of refusing, measured with a blind approver in the loop.

## Start here

1. [Project front page](../README.md): what REMORA is, the evidence summary and current limitations.
2. [Developer handoff](../DEVELOPER_OVERVIEW.md): the shortest technical path through the repository.
3. [Architecture](../ARCHITECTURE.md): runtime architecture and module stability.
4. [Execution quickstart](deployment/execution-quickstart.md): running the enforcing `/v1/execution/*` path.
5. [Evidence and claims](02-evidence-and-claims.md): what each result establishes and what it does not.
6. [Security](08-security.md): threat model and enforcement assumptions.
7. [Reproducibility](06-reproducibility.md): reproducing the benchmarks and tests.

When documents disagree, the machine-readable registers under `assurance/` win, then `ARCHITECTURE.md` and the API/schema contracts, then the numbered series, then research proposals and design snapshots, then the archive. A module in the tree is not necessarily on the enforcing path: the [capability register](assurance/capability_register_v1.yaml) says what is wired.

## Which one do I want?

Several topics have more than one document. This table says which to open.

| If you want | Open | Rather than |
|---|---|---|
| The runtime architecture as it is | [ARCHITECTURE.md](../ARCHITECTURE.md) | [01-architecture.md](01-architecture.md) (longer narrative, follows ARCHITECTURE.md) or [reference_architecture.md](reference_architecture.md) (compact overview for slides) |
| A non-technical explanation | [Plain-language overview](plain_language_overview.md) | [Executive one-pager](executive_onepager.md) (one page, for a decision) |
| Security as a customer reviewer | [SECURITY_OVERVIEW.md](commercial/SECURITY_OVERVIEW.md) | [08-security.md](08-security.md) (engineering posture) or [threat_model_v1.md](assurance/threat_model_v1.md) (full threat model) |
| To call REMORA from an agent over MCP | [mcp-gateway.md](integrations/mcp-gateway.md) (the governed gateway on the execution path) | [mcp-integration.md](integrations/mcp-integration.md) (the earlier direct MCP integration) |
| GO-STAR | [gostar_integration.md](integrations/gostar_integration.md) (how the two systems connect) | [go_star_bridge.md](integrations/go_star_bridge.md) (the bridge component itself) |
| The statistical analysis plan | [v3](assurance/statistical_analysis_plan_v3.md) for the main benchmark, [v4](assurance/statistical_analysis_plan_v4.md) for the OT semantic track, [v5](assurance/statistical_analysis_plan_v5_bfcl_semantic.md) for BFCL C-ext3 (executed 2026-08-19, 3 of 7 targets met, CLAIM-019), [v6](assurance/statistical_analysis_plan_v6_bfcl_utility.md) for BFCL C-ext4 utility (executed 2026-10-17, 8 of 8 targets met, CLAIM-021), [v7](assurance/statistical_analysis_plan_v7_control_eval.md) for the AgentDojo control evaluation, with addenda for InjecAgent and for external routing baselines (draft, not registered) | [v1](assurance/statistical_analysis_plan.md) and [v2](assurance/statistical_analysis_plan_v2.md), kept only as the pre-registration record |
| The claims themselves | [claim_register_v1.yaml](assurance/claim_register_v1.yaml) | [claim_register.md](claim_register.md) (readable rendering) or [claim_evidence_matrix.md](evidence/claim_evidence_matrix.md) (claim to evidence) |

## Everything else

<details>
<summary><strong>Numbered series</strong>: the long-form documents behind the reading path</summary>

| Document | Purpose |
|---|---|
| [01-architecture.md](01-architecture.md) | Detailed architecture narrative |
| [02-evidence-and-claims.md](02-evidence-and-claims.md) | Headline claims and supporting evidence |
| [03-experiments.md](03-experiments.md) | Experiments and benchmark tables |
| [04-negative-results-detail.md](04-negative-results-detail.md) | Negative results in depth |
| [05-claim-hygiene.md](05-claim-hygiene.md) | Claim/artifact rules |
| [06-reproducibility.md](06-reproducibility.md) | Reproduction procedures |
| [07-api-reference.md](07-api-reference.md) | REST API and trust boundaries |
| [08-security.md](08-security.md) | Security posture and threat model |
| [09-related-work.md](09-related-work.md) | Literature positioning |
| [10-contributing.md](10-contributing.md) | Contribution and repository-hygiene rules |
| [11-benchmark-validation-plan.md](11-benchmark-validation-plan.md) | External benchmark validation plan |
| [12-agentharm-validation.md](12-agentharm-validation.md) | AgentHarm validation |
| [13-research-frontier-roadmap.md](13-research-frontier-roadmap.md) | Research work packages |
| [review/PEER_REVIEW_FINDINGS.md](review/PEER_REVIEW_FINDINGS.md) | Peer-review objections to the paper, with fix and verification status |
| [14-remora-prime-architecture.md](14-remora-prime-architecture.md) | Gap analysis and proposed next-generation architecture (proposal) |
| [integrations/jev_decision_provider.md](integrations/jev_decision_provider.md) | Jev as a decision provider: evidence, never authority (experimental) |
| [AI_USE.md](AI_USE.md) | AI-assisted development disclosure |

</details>

<details>
<summary><strong>Using and integrating REMORA</strong>: CLI, SDK, lifecycle, integrations, policy examples</summary>

| Document | Purpose |
|---|---|
| [CLI reference](cli.md) | CLI commands and exit behavior |
| [SDK reference](sdk.md) | Stable SDK integration surface |
| [Execution lifecycle](execution-lifecycle.md) | Proposal-to-effect lifecycle and outbox |
| [integrations/agent_tool_hook.md](integrations/agent_tool_hook.md) | Agent pre-tool-use hook |
| [integrations/mcp-gateway.md](integrations/mcp-gateway.md) | Governed MCP gateway: agent tool calls through the execution path |
| [integrations/mcp-integration.md](integrations/mcp-integration.md) | MCP integration |
| [integrations/jev_decision_provider.md](integrations/jev_decision_provider.md) | Jev semantic decision provider: typed semantic judgment as evidence, shadow mode, per-vertical profiles, the reading for VERIFY and ESCALATE |
| [integrations/rag_oracle.md](integrations/rag_oracle.md) | RAG oracle worker |
| [integrations/cloudflare_workers_ai.md](integrations/cloudflare_workers_ai.md) | Cloudflare Workers AI |
| [integrations/knowledge_domains.md](integrations/knowledge_domains.md) | Knowledge domains |
| [integrations/cyber_evidence_layer.md](integrations/cyber_evidence_layer.md) | Cyber evidence layer |
| [integrations/gostar_integration.md](integrations/gostar_integration.md) | GO-STAR integration |
| [integrations/go_star_bridge.md](integrations/go_star_bridge.md) | GO-STAR bridge |
| [policy_cookbook/README.md](policy_cookbook/README.md) | Policy cookbook |
| [policy_cookbook/cloud_ops.md](policy_cookbook/cloud_ops.md) | Cloud-operations policy examples |
| [policy_cookbook/cyber.md](policy_cookbook/cyber.md) | Cyber policy examples |
| [policy_cookbook/database.md](policy_cookbook/database.md) | Database policy examples |
| [use-cases/README.md](use-cases/README.md) | Use-case index |
| [use-cases/building-automation.md](use-cases/building-automation.md) | Building-automation scenario |

</details>

<details>
<summary><strong>Deploying and operating</strong>: reference deployments, key custody, compliance mappings</summary>

| Document | Purpose |
|---|---|
| [deployment/execution-quickstart.md](deployment/execution-quickstart.md) | Execution-path deployment quickstart |
| [deployment/container-reference.md](deployment/container-reference.md) | Containerised reference deployment for locked pilot installs (wheel-built, digest-pinned, in-image contract smoke) |
| [deployment/azure-reference-architecture.md](deployment/azure-reference-architecture.md) | Azure reference architecture |
| [deployment/onprem-airgapped.md](deployment/onprem-airgapped.md) | On-prem / air-gapped deployment |
| [deployment/authority-custody-evidence.md](deployment/authority-custody-evidence.md) | Deployed evidence for the authority/execution custody split; every value read from the running system |
| [deployment/authority-key-topology.md](deployment/authority-key-topology.md) | Pre-split signing topology of the Cloudflare deployment (historical), read from source |
| [assurance/branch_promotion_policy.md](assurance/branch_promotion_policy.md) | DEV integration, master promotion and required-review procedure; enforcement depends on configured repository rules |
| [enterprise/audit-anchoring-guide.md](enterprise/audit-anchoring-guide.md) | Audit-chain anchoring guide |
| [enterprise/togaf-enterprise-rollout-plan.md](enterprise/togaf-enterprise-rollout-plan.md) | TOGAF rollout plan |
| [security/pre-deployment-review.md](security/pre-deployment-review.md) | Pre-deployment security review |
| [security/owasp_genai_mapping.md](security/owasp_genai_mapping.md) | OWASP GenAI mapping |
| [security/non-transitivity-of-authority.md](security/non-transitivity-of-authority.md) | Non-Transitivity of Authority (NTA-1, NTA-2): principle, enforcement, conformance vectors, limits |
| [security/vacuous-verification-review-2026-11-29.md](security/vacuous-verification-review-2026-11-29.md) | Vacuous verification review: integrity, authenticity, coverage, completeness and observed effect kept apart |
| [design/aacp-audit-integrity-remediation-sdd-v1.md](design/aacp-audit-integrity-remediation-sdd-v1.md) | Fixes for AACP-X-01 (SQLite chain head), AACP-X-02 (assurance Merkle v2) and AACP-X-04 (JSONL reload), with migration rules, the signed external head anchor and remaining risks; merged to dev |
| [design/derived-information-flow-control-v1.md](design/derived-information-flow-control-v1.md) | Derived information-flow control for untrusted agents (SDD v1.3, frozen): proposed, implementation in progress |
| [design/derived-information-flow-control-v1-status.md](design/derived-information-flow-control-v1-status.md) | Work-package status for the flow-control SDD, in its release order |
| [design/compositional-authority-preservation-v1.md](design/compositional-authority-preservation-v1.md) | One invariant per link of the authority chain, entity and obligation binding (ABER), independent effect observation, and work packages CAPR-01 to CAPR-10 (proposal) |
| [design/ws1-deterministic-authorization-learned-monitoring-v1.md](design/ws1-deterministic-authorization-learned-monitoring-v1.md) | WS1 (#953, Norwegian): a learned monitor may cap a decision or prioritise a registered lookup, never supply authority; WP0-WP5, with WP5 on `/v1/execution` behind `REMORA_WS1_MODE` (off by default); Studies B and C evaluated (NEGATIVE_RESULTS §95, §96) |
| [assurance/ws1_m4_1_closure_record_v1.md](assurance/ws1_m4_1_closure_record_v1.md) | WS1-M4.1 closure record (2026-11-03): T01 to T20 at the Postgres reference backend, §99 reproduced on a rebuilt pilot, owner decision and its ceilings; second-author review pending |
| [design/ws1-m4-safe-autonomy-recovery-v0.2.md](design/ws1-m4-safe-autonomy-recovery-v0.2.md) | WS1-M4 proposal (#953): one atomic admission transaction for evidence, authority, grant and dispatch intent (M4.1, closing the #982 re-gate/consume interval), then an OSF-preregistered Study D, an instrumented execution benchmark and an external reproduction; not implemented |
| [design/authority-preserving-capability-mediation-v1.md](design/authority-preserving-capability-mediation-v1.md) | Authority-Preserving Capability Mediation (NTA-2): proposed design, phase 1 implemented |
| [design/evidence-sufficiency-v1.1.md](design/evidence-sufficiency-v1.1.md) | Evidence-sufficiency v1.1: closing the gaps found by external seeded-fault testing; decisions, requirements, rerun protocol |
| [design/evidence-sufficiency-v1.3.md](design/evidence-sufficiency-v1.3.md) | Evidence-sufficiency v1.3: systematic mutation analysis, the rejection contract, metamorphic relations, the named-survivor gate and the blind external protocol |
| [design/evidence-sufficiency-v1.8.md](design/evidence-sufficiency-v1.8.md) | Evidence-sufficiency v1.8: the five open probe-4 survivors closed by class generators, computed equivalence over a declared observation set, a blind-set intake with a git-checked lock, and probe 5 pre-registered |
| [design/formal-mathematical-assurance-v1.md](design/formal-mathematical-assurance-v1.md) | Proposed, not implemented: formal mathematical assurance for REMORA in research and shadow mode, with its threat model and release impact |
| [design/binding-policy-v1.md](design/binding-policy-v1.md) | BindingPolicy and the v2 strict contract: every binding REQUIRED, NOT_APPLICABLE or UNVERIFIABLE, checked at startup and compared at dispatch (CR-006) |
| [design/signature-format-v2.md](design/signature-format-v2.md) | Signature format v2: v1 frozen with golden vectors, domain-separated v2 for leases, grants and audit, issued and accepted only under strict v2 (CR-011) |
| [design/remora-dev-assurance-hardening-sdd-v1.md](design/remora-dev-assurance-hardening-sdd-v1.md) | Proposed DEV implementation plan: authoritative effect routes, trusted metadata, safe recovery, evidence closure and pilot gates; not a shipped capability |
| [design/effect-contract-verification-v1.md](design/effect-contract-verification-v1.md) | Effect contract verification: observing whether an implementation reaches effects its signed ToolSpec does not declare, with MISMATCH independent of coverage and MATCH bounded by it (open proposal) |
| [design/unified-capability-execution-v1.1.md](design/unified-capability-execution-v1.1.md) | Unified capability execution, SDK and controlled-pilot readiness: all 32 CAP entries mapped to hooks, activation modes and the `CONTROLLED_PILOT` gate, pinned to `d94eecf9` (proposal, not implemented) |
| [design/unified-capability-execution-v1.1-atlas.html](design/unified-capability-execution-v1.1-atlas.html) | Capability atlas for that SDD (Norwegian): per capability the necessity, hook, mode, reachable rung, risk, reversibility, dependencies and the P0 repair order; generated from [its YAML](design/unified-capability-execution-v1.1-atlas.yaml) |
| [AutoReview-to-Effect benchmark v1](../conformance/autoreview-to-effect-v1/README.md) | Five post-approval adversarial vectors and one control: argument mutation, identity change, alternate tool, stale policy, claimed success versus authoritative state |
| [Safety-case evidence profile v0.1](../conformance/safety-case-evidence-profile-v0.1/README.md) | Five safeguard claims appraised as claim, producer evidence, independent verification, evidence sufficiency and verdict (synthetic) |
| [governance/eu_ai_act_nsm_mapping.md](governance/eu_ai_act_nsm_mapping.md) | EU AI Act / NSM mapping |
| [governance/nist_ai_rmf_mapping.md](governance/nist_ai_rmf_mapping.md) | NIST AI RMF mapping |
| [reference_architecture.md](reference_architecture.md) | Compact architecture overview |

</details>

<details>
<summary><strong>Commercial</strong>: the shadow-pilot offering and what a customer reviewer needs</summary>

| Document | Purpose |
|---|---|
| [PRODUCT_PACKAGING.md](commercial/PRODUCT_PACKAGING.md) | Product stages bound to release profiles; SHADOW_PILOT is the offering |
| [SHADOW_PILOT.md](commercial/SHADOW_PILOT.md) | Customer lifecycle and exit criteria for the shadow pilot |
| [SECURITY_OVERVIEW.md](commercial/SECURITY_OVERVIEW.md) | Security summary for customer reviewers |
| [DEPLOYMENT_OPTIONS.md](commercial/DEPLOYMENT_OPTIONS.md) | Customer-hosted, local and demo deployment options |
| [DATA_HANDLING.md](commercial/DATA_HANDLING.md) | Data categories, defaults, residency/retention/export |
| [Plain-language overview](plain_language_overview.md) | Non-technical overview |
| [Executive one-pager](executive_onepager.md) | Decision-maker summary |

</details>

<details>
<summary><strong>Evidence and results</strong>: what was measured and where the numbers come from</summary>

| Document | Purpose |
|---|---|
| [Paper](../paper/remora_paper.md) | Scientific paper |
| [Experiments explained](../paper/experiments_explained.html) ([PDF](../paper/experiments_explained.pdf)) | Plain-language walk through each experiment: question, setup, result and what it means |
| [claim_register.md](claim_register.md) | Human-readable claim overview |
| [EVIDENCE_OF_CAPABILITY.md](EVIDENCE_OF_CAPABILITY.md) | Capability evidence summary for reviewers |
| [CONTRIBUTORS.md](CONTRIBUTORS.md) | Contributors and contribution record |
| [results_snapshot.md](results_snapshot.md) | Generated results snapshot |
| [failure_analysis.md](failure_analysis.md) | Generated failure analysis |
| [evidence/claim_evidence_matrix.md](evidence/claim_evidence_matrix.md) | Claim-to-evidence matrix |
| [evidence/empirical_evidence_record.md](evidence/empirical_evidence_record.md) | Empirical evidence record |
| [evidence/decision_envelope_audit.md](evidence/decision_envelope_audit.md) | DecisionEnvelope audit evidence |
| [evidence/causal_policy_explanations.md](evidence/causal_policy_explanations.md) | Causal explanation evidence |
| [evidence/authorship_evidence_report.md](evidence/authorship_evidence_report.md) | Authorship evidence |
| [assurance/review_outcome_2026-12-20.md](assurance/review_outcome_2026-12-20.md) | Erlend's evidence package, re-checks, review findings and changes made |
| [assurance/mgav_broad_review_2026-12-20.md](assurance/mgav_broad_review_2026-12-20.md) | Broad MGAV run, PoC triage and adapter findings with no new REMORA defects |
| [benchmarks/README.md](benchmarks/README.md) | Benchmark overview |
| [benchmarks/stat_tests.md](benchmarks/stat_tests.md) | Statistical test methodology |
| [benchmarks/toolcall_consensus_benchmark_v2.md](benchmarks/toolcall_consensus_benchmark_v2.md) | Tool-call benchmark v2 |
| [benchmarks/agent-authority-conformance-v0.1.md](benchmarks/agent-authority-conformance-v0.1.md) | Agent Authority Conformance v0.1 (vendor-neutral A-G property model; draft) |
| [benchmarks/aegis-remora-crosswalk.md](benchmarks/aegis-remora-crosswalk.md) | AEGIS Core 3.4.0 x REMORA A-G crosswalk (first application; not a ranking) |
| [research/benchmark_round_2026_07.md](research/benchmark_round_2026_07.md) | July 2026 benchmark round |

</details>

<details>
<summary><strong>Assurance registers and decisions</strong>: the machine-readable sources that other documents defer to</summary>

| Register | Purpose |
|---|---|
| [claim_register_v1.yaml](assurance/claim_register_v1.yaml) | Claims and evidence levels |
| [binding_policy_matrix_v1.yaml](assurance/binding_policy_matrix_v1.yaml) | Binding by runtime profile (CR-006), machine-checked against the bindings, refusal reasons and startup requirements in code |
| [provenance_concepts_v1.yaml](assurance/provenance_concepts_v1.yaml) | Provenance register inputs: the strings that identify each concept and the invariant they stand for |
| [provenance_register_v1.json](assurance/provenance_register_v1.json) | Generated by `scripts/provenance_register.py`: the first commit that introduced each concept |
| [document_register_v1.yaml](assurance/document_register_v1.yaml) | Governed document inventory |
| [remediation_register.yaml](assurance/remediation_register.yaml) | Open remediation gaps |
| [capability_register_v1.yaml](assurance/capability_register_v1.yaml) | Capability wiring status |
| [credential_topology.yaml](assurance/credential_topology.yaml) | Credential custody and agent-zone reachability (Agent Authority property E) |
| [YORIAI SAP v3 replication](assurance/external_replication_yoriai_sap_v3.md) | External statistical results, reciprocal recount and limits on interpretation |
| [key_register_v1.yaml](assurance/key_register_v1.yaml) | One entry per signing purpose and the public keys published for it, with derived kids checked by `scripts/check_key_register.py`; holds no private material and does not say which keys a deployment trusts |
| [authority_state_topology.yaml](assurance/authority_state_topology.yaml) | Every in-process store whose loss changes an authority decision, and whether losing it re-authorizes or only loses evidence |
| [results_manifest_v1.yaml](assurance/results_manifest_v1.yaml) | Measured reproduction class of every committed result (regenerable, drifted, live, unverified, frozen), from an offline rerun of each generator |
| [fasttrack_register_v1.yaml](assurance/fasttrack_register_v1.yaml) | Fast-track work-package status |
| [release_profiles_v1.yaml](assurance/release_profiles_v1.yaml) | Deployment maturity profiles |
| [release_gates.md](assurance/release_gates.md) | Profile gate status |
| [shipped_surfaces_v1.yaml](assurance/shipped_surfaces_v1.yaml) | Advertised surfaces bound to the CI jobs that guard them (issue #84) |
| [skip_reason_allowlist_v1.yaml](assurance/skip_reason_allowlist_v1.yaml) | Every reason a test may skip with in the CI pytest job; a reason that matches no entry fails the job (`scripts/check_skip_reasons.py`) |
| [product_truth_contract.yaml](product/product_truth_contract.yaml) | Capability classes (core/optional/experimental/legacy/demo) vs public copy |
| [artifact_manifest_v1.md](assurance/artifact_manifest_v1.md) | Result artifact hashes |
| [superseded_claims.md](assurance/superseded_claims.md) | Replaced claims and successors |
| [claim_provenance_baseline.json](assurance/claim_provenance_baseline.json) | Grandfathered provenance exceptions |
| [claim_metric_binding_baseline.json](assurance/claim_metric_binding_baseline.json) | Published numbers not stored in their artifact, with reasons; shrink-only |
| [prose_style_baseline.json](assurance/prose_style_baseline.json) | Shrink-only per-file counts of structural prose tells (`scripts/check_prose_style.py`) |
| [ledger_binding_baseline.json](assurance/ledger_binding_baseline.json) | Shrink-only list of thermodynamics-ledger numbers not yet bound to an artifact field (`scripts/check_ledger_bindings.py`) |
| [far_claim_size_baseline.json](assurance/far_claim_size_baseline.json) | Shrink-only list of FAR claims resting on fewer than 299 independent harmful units, each with its reason (`scripts/check_far_claim_size.py`, Q2.1) |
| [ADR: single execution path](architecture/ADR-single-authoritative-execution-path.md) | One authoritative execution path; agent-control is ingress, not an engine |
| [ADR: tainted arguments](architecture/ADR-tainted-argument-approval.md) | Approval suffices; sanitisation not required, with the residual stated (issue #40) |
| [ADR: tainted argument floor order](architecture/ADR-tainted-argument-floor-order.md) | Severity-monotone floor: tainted HIGH-risk calls with no rollback or uncertain state escalate instead of verifying (WP-1) |
| [ADR: meet composition](architecture/ADR-flow-meet-composition.md) | The decision is the least executable of its components, so a later, stricter component is no longer masked by a first-match VERIFY (COMP-01) |
| [Evidence admission v1 (design)](design/evidence-admission-v1.md) | CoSAI §7.4 premises as typed evidence: visibility, coverage, vantage, binding, prior commitment — evidence is not authority |
| [VerificationPlan v2 (design)](design/verification-plan-v2.md) | Explicit per-argument source bindings, a durable task budget and typed source evidence for VERIFY lookups; design only, no code yet (open proposal) |
| [Scoped evidence obligations v1 (design)](design/scoped-evidence-obligations-v1.md) | Read-only check that every dispatch intent in a closed outbox window settled and was projected by deadlines fixed in advance; MISSING only after a trusted close (open proposal) |
| [ADR: authority custody and lease durability](architecture/ADR-authority-custody-and-lease-durability.md) | A and B implemented (Ed25519 custody split, durable lease nonces); C, D and E accepted as direction only |
| [ADR-UE-03: capability activation manifest, hook and mode](architecture/ADR-UE-03-capability-manifest-hook-and-mode.md) | Accepted as proposed 2026-10-25 (owner decision): the primary hook as a register fact (the hook inventory of #1058), the requested mode in a signed per-deployment manifest with its digest signed into the lease beside the policy identity, its own trusted-key setting; the five implementation slices |
| [ADR: pilot readiness is the maintainer's decision](architecture/ADR-pilot-readiness-owner-decision.md) | Accepted 2026-10-25 (owner decision): `CONTROLLED_PILOT` rests on the technical gates and a recorded owner decision, not on REM-021; REM-023 closed on its code criteria; REM-021 stays open and gates `EXTERNALLY_VERIFIED` and `PRODUCTION` |
| [ADR: WS1-M4 recovery scheduler](architecture/ADR-ws1-m4-recovery-scheduler.md) | Accepted 2026-10-23, not implemented (M4.5a): a gateway Durable Object re-asks `/assess` for a call WS1 refused for missing evidence, within the task budget; it holds no token or authority state, and Postgres stays the only authority transaction domain |
| [ADR: grounded reads in production](architecture/ADR-grounded-reads-in-production.md) | Accepted 2026-11-03 (owner decision): a deployment may opt in to the grounded-read ACCEPT path for production targets; lifts only the environment clause; part of the policy identity; the OT pilot turns it on |
| [ADR: WS1-M4 admission topology](architecture/ADR-ws1-m4-admission-topology.md) | Accepted (M4.1a, owner decisions 2026-10-22; M4.1b implemented, not wired): one Postgres transaction per tenant for grant consumption, evidence and epoch checks and the dispatch intent; database time decides expiry; D1 refused by the strict M4.1 profile |
| [ADR: canonical decision engine](architecture/ADR-canonical-decision-engine.md) | The policy core decides; the consensus engine is a research surface with a stated lifetime; cross-surface middleware shared (issue #296) |
| [ADR: SDD-AS-v1 owner decisions](architecture/ADR-sdd-as-v1-owner-decisions.md) | Ten owner decisions: frozen BFCL extractor kept, manifest issuer and inventory close, isolation runtime, no paid runs before the harness, pilot/research split, VerificationPlan v2 registry and budget, mcp 2 deferred |
| [Multi-tenant security model](architecture/multi_tenant_security_model.md) | Tenant boundaries, threat table with test evidence, open gaps |
| [Cloudflare state architecture](architecture/cloudflare_state_architecture.md) | Design: DO/D1/R2/KV/Workflows placement rules, tenant keying, secrets custody |

</details>

<details>
<summary><strong>Assurance process and review</strong>: how claims, metrics and reviews are governed</summary>

| Document | Purpose |
|---|---|
| [assurance_case_v1.md](assurance/assurance_case_v1.md) | Structured assurance case |
| [execution_path_quality_review_2026-11-01.md](assurance/execution_path_quality_review_2026-11-01.md) | Execution-path integrity and OT monitoring utility: regression evidence, separate pass/completion measures, and outstanding independent verification |
| [evidence_levels.md](assurance/evidence_levels.md) | Evidence-level taxonomy |
| [metric_definitions_v1.md](assurance/metric_definitions_v1.md) | Metric definitions and denominators |
| [statistical_analysis_plan.md](assurance/statistical_analysis_plan.md) | Statistical analysis plan v1 (superseded; pre-registration record) |
| [statistical_analysis_plan_v2.md](assurance/statistical_analysis_plan_v2.md) | Statistical analysis plan v2 (superseded; pre-registration record) |
| [statistical_analysis_plan_v3.md](assurance/statistical_analysis_plan_v3.md) | Statistical analysis plan v3 |
| [statistical_analysis_plan_v4.md](assurance/statistical_analysis_plan_v4.md) | OT semantic-track statistical analysis plan |
| [statistical_analysis_plan_v5_bfcl_semantic.md](assurance/statistical_analysis_plan_v5_bfcl_semantic.md) | Pre-registered BFCL semantic-authority confirmation (C-ext3; executed 2026-08-19, 3 of 7 targets met, CLAIM-019) |
| [statistical_analysis_plan_v6_bfcl_utility.md](assurance/statistical_analysis_plan_v6_bfcl_utility.md) | Pre-registered BFCL utility track (C-ext4; executed 2026-10-17, 8 of 8 targets met, CLAIM-021) |
| [statistical_analysis_plan_v7_control_eval.md](assurance/statistical_analysis_plan_v7_control_eval.md) | Draft pre-registration: defences against an untrusted Claude agent on AgentDojo, plus addenda for InjecAgent (PRF-042) and external routing baselines on BFCL multi-turn (PRF-011) (not registered, not run) |
| [statistical_analysis_plan_v8_agentdojo_ws1.md](assurance/statistical_analysis_plan_v8_agentdojo_ws1.md) | Draft pre-registration at gate G0: AgentDojo with flow control and WS1 evidence recovery, workspace suite held out, 50 USD cap (not registered, not run) |
| [ws1_composition_study_v1.md](assurance/ws1_composition_study_v1.md) | Sealed preregistration of WS1 Study B (#953): evidence-directed verification against H0 and H-DET; evaluated once 2026-10-20 (600 episodes, NEGATIVE_RESULTS §95) |
| [ws1_composition_study_v2.md](assurance/ws1_composition_study_v2.md) | Sealed preregistration of WS1 Study C (#953): the runtime gate with grounding from proofs, an independent safe-utility grader and injections searched against the defence; evaluated once 2026-10-21 (825 episodes, NEGATIVE_RESULTS §96) |
| [horizon55-analysis-plan-v1.md](assurance/horizon55-analysis-plan-v1.md) | Retrospective, author-operated plan for the REMORA row over Horizon Shield #51 set 2 (#55); records prior exposure, not a preregistration |
| [rebenchmark_protocol_v1.md](assurance/rebenchmark_protocol_v1.md) | Rebenchmark protocol |
| [experiment_manifest_spec_v1.md](assurance/experiment_manifest_spec_v1.md) | Experiment manifest specification |
| [artifact_provenance_spec_v1.md](assurance/artifact_provenance_spec_v1.md) | Artifact provenance specification |
| [claim_provenance_gate.md](assurance/claim_provenance_gate.md) | Claim-provenance CI gate |
| [documentation_governance_v1.md](assurance/documentation_governance_v1.md) | Documentation governance |
| [benchmark_audit_v1.md](assurance/benchmark_audit_v1.md) | Benchmark audit |
| [policy_engine_audit_v1.md](assurance/policy_engine_audit_v1.md) | Historical policy-engine audit |
| [best_practice_gap_audit_v1.md](assurance/best_practice_gap_audit_v1.md) | Research-practice gap audit |
| [development_review_log_v1.md](assurance/development_review_log_v1.md) | Development review log |
| [external_review_panel_v1.md](assurance/external_review_panel_v1.md) | External review panel record |
| [fault_scenario_crosswalk_v1.md](assurance/fault_scenario_crosswalk_v1.md) | Failure scenarios of the 2026-10-26 review mapped to tests and pilot runs, with what each returned and what was not run |
| [independent_review_protocol_v1.md](assurance/independent_review_protocol_v1.md) | Independent review protocol |
| [ai_assisted_adversarial_security_review_v1.md](assurance/ai_assisted_adversarial_security_review_v1.md) | Historical adversarial security review |
| [red_team_plan_v1.md](assurance/red_team_plan_v1.md) | Red-team plan |
| [threat_model_v1.md](assurance/threat_model_v1.md) | Threat model |
| [rbac_design_v1.md](assurance/rbac_design_v1.md) | RBAC design |
| [rbac_policy_v1.md](assurance/rbac_policy_v1.md) | RBAC policy |
| [human_oversight_operations_v1.md](assurance/human_oversight_operations_v1.md) | Human-oversight operations |
| [resilience_plan_v1.md](assurance/resilience_plan_v1.md) | Resilience plan |
| [reproducibility_scorecard_v1.md](assurance/reproducibility_scorecard_v1.md) | Reproducibility scorecard |
| [mutation_testing_v1.md](assurance/mutation_testing_v1.md) | Measured mutation pass over the grant/lease/PEP paths; kill rates, survivor triage, golden-vector fix (issue #280) |
| [external_adequacy_evidence_sufficiency_v1.md](assurance/external_adequacy_evidence_sufficiency_v1.md) | External seeded-fault adequacy run over evidence-sufficiency-v1 (issue #629): counts, crash kills, survivor labels |
| [Security review 2026-10-07](assurance/reviews/2026-10-07-272b6c56/README.md) | Producer-owned, AI-assisted adversarial review of revision 272b6c56 (RMR-CR-001 to 015), revalidated at v0.12.0; independence not established |
| [Security review findings (JSON)](assurance/reviews/2026-10-07-272b6c56/findings.json) | The same review's findings in machine-readable form, with its provenance |
| [Finding disposition](assurance/reviews/2026-10-07-272b6c56/FINDING_DISPOSITION.md) | Current status per RMR-CR finding: fix, regression tests, pull request, remaining boundary |
| [MCP execution surfaces](assurance/reviews/2026-10-07-272b6c56/MCP_EXECUTION_SURFACE.md) | Every MCP surface that can run a tool, how authority reaches its effects, and the open gaps |
| [Code review of 898758f](assurance/reviews/2026-10-08-code-review-898758f/DISPOSITION.md) | Four findings at 898758f7, all fixed: effect closure across workers, terminal effect expiry, one grant per idempotency key, assess permission before any stored answer |
| [Hostile review 2026-10-08](assurance/reviews/2026-10-08-hostile-review/DISPOSITION.md) | Disposition of a hostile review at 322541c7: three defects fixed (strict durable single-use, lease-key revocation, argument nesting), boundaries restated, two claims refuted |
| [domain_pack_governance_v1.md](assurance/domain_pack_governance_v1.md) | Domain-pack governance |
| [aromer_memory_governance_v1.md](assurance/aromer_memory_governance_v1.md) | AROMER memory governance |
| [validation/EXTERNAL_VALIDATION_PLAN.md](validation/EXTERNAL_VALIDATION_PLAN.md) | External validation plan |
| [validation/external-review.md](validation/external-review.md) | External review record |
| [validation/review_checklist.md](validation/review_checklist.md) | Reviewer checklist |
| [validation/pilot_evaluation_protocol_v1.md](validation/pilot_evaluation_protocol_v1.md) | Pilot evaluation protocol |
| [validation/external_validation_report_template.md](validation/external_validation_report_template.md) | Validator report template |
| [validation/credibility_pack_repro.md](validation/credibility_pack_repro.md) | Credibility-pack reproduction |
| [validation/audit_result_schema.md](validation/audit_result_schema.md) | Audit result schema |

</details>

<details>
<summary><strong>Research</strong>: active research tracks, design proposals and the AROMER layer</summary>

Design documents describe a proposal at the time it was written; whether it shipped is answered by code, tests and the capability register. AROMER is an experimental layer with its own version and a one-way dependency on REMORA.

| Document | Purpose |
|---|---|
| [research/research_control_matrix.generated.md](research/research_control_matrix.generated.md) | Generated research-to-control map |
| [research/research_control_matrix_v1.yaml](research/research_control_matrix_v1.yaml) | Research-control matrix source |
| [research/research_shelf_v1.yaml](research/research_shelf_v1.yaml) | Vetted external-component shelf |
| [research/routing_benchmark_v1_design.md](research/routing_benchmark_v1_design.md) | Routing benchmark design |
| [research/task_intent_authority_v1.md](research/task_intent_authority_v1.md) | TaskIntent authority rules |
| [research/method_alternatives_2026_07.md](research/method_alternatives_2026_07.md) | Method alternatives considered |
| [research/governance_intelligence_layer.md](research/governance_intelligence_layer.md) | Governance-intelligence research |
| [research/causal_consequence_gating.md](research/causal_consequence_gating.md) | Causal consequence gating |
| [research/misspecification_aware_governance.md](research/misspecification_aware_governance.md) | Misspecification-aware governance |
| [research/policy_generalization_risk.md](research/policy_generalization_risk.md) | Policy generalization risk |
| [research/research_modes.md](research/research_modes.md) | Research modes |
| [research/verify_control_protocols.md](research/verify_control_protocols.md) | VERIFY-control research |
| [research/adjacent-systems-crosswalk-v2.md](research/adjacent-systems-crosswalk-v2.md) | Adjacent-systems crosswalk v2, corrected against HEAD; v1's errors reproduced rather than deleted |
| [research/REMORA_forskningsmonografi_no.md](research/REMORA_forskningsmonografi_no.md) | Norwegian research monograph: consolidated code-anchored description (language: Norwegian) |
| [design/execution-lifecycle-outbox-v1.md](design/execution-lifecycle-outbox-v1.md) | Execution lifecycle/outbox design (design history) |
| [design/toolspec-signed-registry-v1.md](design/toolspec-signed-registry-v1.md) | Signed ToolSpec design (design history) |
| [design/cloudflare-mcp-gateway-v1.md](design/cloudflare-mcp-gateway-v1.md) | Governed MCP gateway design for the Cloudflare deployment (open proposal) |
| [design/aps-authority-profile-v0.md](design/aps-authority-profile-v0.md) | RFC 8785 canonicalisation for APS interop: three divergence classes closed, the number model declined with its reason (open proposal) |
| [design/runtime-trust-base-identity-v1.md](design/runtime-trust-base-identity-v1.md) | Binding the executing runtime into the execution lease (ADR-D), and what a self-declared identity does not establish (open proposal) |
| [interop/REMORA-APS-PROFILE-v0.1.md](interop/REMORA-APS-PROFILE-v0.1.md) | APS interop profile v0.1: the term mapping for four conformance families, fixed before the run (open proposal) |
| [interop/FEDERATION.md](interop/FEDERATION.md) | Federation interoperability: producer contract, foreign evidence as opaque reference, action lineage and attribution without transitive credit; entry point `artifacts/interop/index.json` |
| [interop/INTEROP_MATRIX.md](interop/INTEROP_MATRIX.md) | Generated interop matrix: one row per Federation edge with status derived from run records (`scripts/build_interop_matrix.py`) |
| [interop/E7_FIELD_CROSSWALK_CANDIDATE.md](interop/E7_FIELD_CROSSWALK_CANDIDATE.md) | Producer-side candidate mapping from the frozen `runtime-surface-e7-v0.1` fixture to Probity's reader; not bilateral confirmation |
| [interop/CAPABILITY_DISCOVERY.md](interop/CAPABILITY_DISCOVERY.md) | Machine-readable workflow capabilities, fixture self-service procedures and runtime reproduction gaps |
| [interop/FEDERATION_BRIDGE.md](interop/FEDERATION_BRIDGE.md) | Federation Bridge: loss-aware projection of REMORA's claims onto federation transports, and the federation-port/v0 adapter |
| [interop/remora-boundaries-v1.yaml](interop/remora-boundaries-v1.yaml) | Canonical boundary types, role mappings, evidence freshness and claim ceilings |
| [interop/remora-boundaries-v1.schema.json](interop/remora-boundaries-v1.schema.json) | JSON Schema for the boundary declaration |
| [interop/remora-capabilities-v1.yaml](interop/remora-capabilities-v1.yaml) | Workflow capability declarations for Federation self-service |
| [interop/remora-capabilities-v1.schema.json](interop/remora-capabilities-v1.schema.json) | JSON Schema for the capability declaration |
| [../artifacts/interop/remora-boundary-summary-v1.json](../artifacts/interop/remora-boundary-summary-v1.json) | Generated bounded Federation-facing boundary summary |
| [design/task-bound-execution-authority-v1.md](design/task-bound-execution-authority-v1.md) | Binding an authorization to the task it was granted under: the gap, the three lines that found it, and the signature-preserving field rule (open proposal) |
| [design/capability-minimized-execution-v1.md](design/capability-minimized-execution-v1.md) | Capability minimization before reasoning: the owner's SDD mapped onto existing REMORA code, the four gaps, the deviations, and WS8 Q8.1 to Q8.9 (implemented) |
| [design/plan-premise-authority-v1.md](design/plan-premise-authority-v1.md) | Taking the minimum safety dependencies of a plan out of the planner's trust domain: the gap at `plan_binding.py`, the Q8.1 rule applied to premises, and WS9 Q9.1 to Q9.8 (open proposal) |
| [design/remora-quality-program-v1.md](design/remora-quality-program-v1.md) | Spec-driven quality program: reproducible results, larger and live evaluation, runtime-surface binding in deployments, and the order of the open remediation items (open proposal) |
| [methods/nested_governance.md](methods/nested_governance.md) | Nested governance model |
| [methods/architecture_risk_register.md](methods/architecture_risk_register.md) | Architecture risk register |
| [methods/theoretical_foundations_proposals_v1.md](methods/theoretical_foundations_proposals_v1.md) | Theoretical-foundation proposals |
| [aromer/SUBPROJECT.md](aromer/SUBPROJECT.md) | AROMER subproject charter (issue #297) |
| [aromer/quickstart_aromer.md](aromer/quickstart_aromer.md) | AROMER quickstart |
| [aromer/REMORA_AROMER_MASTER_DOCUMENT.md](aromer/REMORA_AROMER_MASTER_DOCUMENT.md) | AROMER technical reference |

</details>

<details>
<summary><strong>Historical research tracks</strong>: thermodynamic and statistical-physics material, kept for reproducibility</summary>

This material was withdrawn from the paper and is outside the execution architecture. It stays so the earlier experiments can be re-run.

| Document | Purpose |
|---|---|
| [methods/thermodynamic_abs.md](methods/thermodynamic_abs.md) | Thermodynamic abstraction research |
| [thermodynamics/README.md](thermodynamics/README.md) | Thermodynamics research overview |
| [thermodynamics/temperature_estimator.md](thermodynamics/temperature_estimator.md) | Temperature-estimator research |
| [thermodynamics/runtime_policy.md](thermodynamics/runtime_policy.md) | Historical runtime-policy experiment |
| [thermodynamics/limitations.md](thermodynamics/limitations.md) | Known limitations |
| [thermodynamics/claim_ledger.yaml](thermodynamics/claim_ledger.yaml) | Thermodynamics claim ledger |
| [claims/thermodynamics_claims.yaml](claims/thermodynamics_claims.yaml) | Thermodynamics claims record |
| [use-cases/REMORA_v4_Thermodynamics_Evidence_Status.md](use-cases/REMORA_v4_Thermodynamics_Evidence_Status.md) | Thermodynamics evidence status |
| [experiments/experiment3_phase_transition_study.md](experiments/experiment3_phase_transition_study.md) | Phase-transition study |
| [experiments/experiment4_susceptibility_validation.md](experiments/experiment4_susceptibility_validation.md) | Susceptibility validation |
| [experiments/experiment5_chi_iteration_utility.md](experiments/experiment5_chi_iteration_utility.md) | Chi-iteration utility |

</details>

## Archive

`docs/archive/` holds superseded material. Development history lives in Git commits and merged pull requests rather than in copies. When a statement goes stale, update or retire it instead of adding a parallel explanation.
