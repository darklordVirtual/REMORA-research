# Contributors

## Author

**Stian** (darklordVirtual)
Contact: support@luftfiber.no

REMORA's primary research problem, architecture, implementation and research
leadership are attributed to its primary human author. Additional research,
review and methodological contributions are acknowledged below.
The following describes the nature of the author's contribution to make it
auditable and defensible.

## Contributors

### Erlend Bårli-Olsen ([erlendbarli](https://github.com/erlendbarli))

**Research Contributor – AI Governance, Technical Assurance and Operational Validation**

The REMORA project gratefully acknowledges Erlend's sustained, constructive
and critical contributions from May to December 2026. His technical and
scientific reviews have helped the project distinguish supported research
claims from intended capabilities, clarify limitations, and develop a
measurable approach to operational evaluation.

Documented contributions include:

- Validation and technical review: comparison of the research paper with
  implementation behaviour, including seven issue reports submitted in July
  2026 ([#10](https://github.com/darklordVirtual/REMORA-research/issues/10),
  [#11](https://github.com/darklordVirtual/REMORA-research/issues/11),
  [#12](https://github.com/darklordVirtual/REMORA-research/issues/12),
  [#13](https://github.com/darklordVirtual/REMORA-research/issues/13),
  [#14](https://github.com/darklordVirtual/REMORA-research/issues/14),
  [#15](https://github.com/darklordVirtual/REMORA-research/issues/15),
  [#16](https://github.com/darklordVirtual/REMORA-research/issues/16)).
  The issues concerned configuration, claim accuracy, regression coverage,
  execution semantics, packaging, persistent state, and policy binding.
  They were subsequently closed by the project; closure is not evidence
  of direct code authorship.
- Methodology and operational validation: proposed a bounded shadow-mode
  pilot, fixed software and configuration, human reference judgements,
  prespecified measures, acceptance criteria and stopping conditions.
  His framework informed the proposed pilot evaluation protocol
  ([PR #91](https://github.com/darklordVirtual/REMORA-research/pull/91)).
  This acknowledges methodological input, not a completed live pilot.
- Research analysis and communication: contributed comparative analyses,
  technical reassessments, reviews of research claims and experimental
  assumptions, and research communication drafts, including discussion
  of REMORA in a federation and operational technology context.
- Evaluation methodology: contributed corrections to an external BoolQ
  evaluation in December 2026, including record matching and interpretation
  of a recount as a sensitivity check. These are methodological contributions,
  not a claim of independent or blinded evaluation.
- Formal analysis and assurance review, 20 December 2026: supplied
  `REMORA-Bevispakke-for-Stian.zip`, a technical review of REMORA at `a5022ac2`
  with a standalone Lean model, Python reference checks, SMT2 examples, logs,
  findings and limitations. The package and its reproduction are recorded in
  [the review outcome](assurance/review_outcome_2026-12-20.md) and provenance
  record EXT-0026. Its ledger reference checks informed the committed
  regression tests in `tests/test_ws1_task_budget.py`; that test implementation
  is attributed to the follow-up commits, not presented as Erlend's code
  authorship. No independent certification, runtime code equivalence or rights
  transfer is asserted.

**CRediT-aligned contribution roles:** Validation; Methodology;
Writing – Review & Editing; Formal Analysis (AI-assisted); Investigation;
and Writing – Original Draft (research communication). Additional input
included proposed use cases and pilot planning.

Erlend used AI-assisted tools in his analysis and review work. The credit
here recognises his direction, critical judgement and documented
contributions, not AI-generated output as evidence in itself.

The project extends its sincere thanks to Erlend for challenging assumptions,
identifying inconsistencies, and helping improve the scientific discipline
and practical relevance of REMORA. His contribution is acknowledged as
research and review input, distinct from authorship of the original model,
core software implementation or OT testbed. This record is neither a formal
authorship appointment nor an assertion of independent certification.

*Contribution record updated 20 December 2026.*

---

## What the Author Built

REMORA is a research-grade governance overlay for autonomous AI actions. The
author designed, assembled, and validated the system from the ground up. This
was not a matter of prompting an AI tool and accepting its output, it was a
directed research and engineering project in which the author:

**Originated the research problem.** The question, how do we decide whether
an autonomous agent action is safe to execute, and how do we maintain an
auditable record of that decision: was the author's starting point.

**Designed the governance architecture.** The five-stage cascade pipeline,
the thermodynamic phase model (mapping agent uncertainty to physical
phase-transition analogues), the AROMER closed-loop learning layer, the
DecisionEnvelope audit contract, and the shadow-mode replay engine are the
author's designs. The claim-hygiene protocol that governs what can and cannot
be stated in this paper is the author's protocol.

**Constructed the system from components.** The author selected, integrated,
and validated each component: the multi-oracle consensus engine, the
conformal risk control layer, the prover-verifier deliberation module, the
NLI-based semantic entropy scorer, the causal attribution layer (Bjøru 2026
Paper IV), the Cloudflare Workers deployment stack, the D1 episodic store,
the Thompson-bandit oracle selection, the MetaJudge LLM critic, and the
Bayesian world model. Integration decisions required understanding how the
components interact under failure conditions.

**Ran all experiments.** The author executed and monitored all benchmarks,
all ablation runs, all live AROMER adaptation cycles, and all holdout
evaluations. The AII trajectory (LEARNING, CAPABLE, TRAINED, with full
§9–§13 regression and recovery documentation) is a live operational record of
the author's deployment and monitoring work.

**Preserved all negative results.** The project's claim register includes
`not_supported` and `failed` entries alongside supported ones. The
NEGATIVE_RESULTS.md document preserves every regression, every gap (FA=22.2%
on aradhye holdout, NLI DLL block, T2 window-composition artifact), and every
honest caveat. Retaining these results was the author's explicit decision.

**Verified all claims.** Every number in the paper corresponds to a committed
artifact and an automated regression test. The author reviewed and approved
every claim before inclusion. Citations were verified against original sources.

---

## Role of AI-Assisted Development Tools

Generative AI tools (primarily Claude, Anthropic) were used as development
assistants throughout this project. See `docs/AI_USE.md` for the complete
disclosure.

In summary:

- AI tools drafted code, documentation, and prose.
- The author reviewed, corrected, tested, and approved all output before it
  entered the codebase.
- AI tools did not define the research question, the architecture, the
  experimental protocol, or the claims.
- No AI-generated output was treated as evidence. All evidence is in committed
  artifacts and passing tests.
- AI tools are not listed as authors and cannot be held accountable for
  errors in this work. That accountability rests entirely with the human author.

---

## Acknowledgement of Human Authorship in the Context of AI Safety Research

REMORA is an AI safety project. It governs AI agent actions. That its own
development involved AI assistance is not a contradiction, it is consistent
with the project's thesis: AI tools are useful and should be used, but they
require governance, human oversight, and evidence-backed claims.

The author applied to REMORA's own development the same epistemic standard the
system enforces for agent actions:

- Proposals (from AI or human) require verification before acceptance.
- Uncertainty is recorded, not suppressed.
- Negative results are first-class outputs, not failures to hide.
- Accountability rests with the human decision-maker, not the tool.
