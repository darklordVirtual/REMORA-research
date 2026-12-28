# Third-Party Notices

The Business Source License applies only to original material for which
the REMORA Licensor has the necessary rights.

Third-party software, datasets, models, publications and other materials
remain governed by their original licenses and terms. Nothing in the
REMORA licensing model relicenses third-party material.

## Python and JavaScript dependencies

Dependencies installed through Python or frontend package managers are
not relicensed as part of REMORA. Their applicable licenses are defined
by the corresponding dependency distributions (see `requirements-lock.txt`
and `frontend/package-lock.json` for the exact resolved versions).

## External datasets, benchmarks and tools

| Material | Source | Use in REMORA | Original license/terms |
|---|---|---|---|
| AgentHarm | ai-safety-institute/AgentHarm (arXiv:2410.09024) | Imported historical benchmark artifact (`results/external_benchmark_agentharm_v1.json`); referenced scenarios | Dataset terms of the AgentHarm release; not relicensed |
| tau2-bench | sierra-research/tau2-bench at `363133a` | Source tasks and domain state for `data/routing_bench_v1/`, `data/routing_bench_v2/` and the `data/routing_bench_holdout/`, `_holdout_a/` and `_holdout_b/` tracks | MIT (upstream project's own license); not relicensed |
| AgentDojo | ethz-spylab/agentdojo at `089ed46` | Source episodes in `data/routing_bench_v1/agentdojo.jsonl` | MIT (upstream project's own license); not relicensed |
| Berkeley Function Calling Leaderboard (BFCL) | ShishirPatil/gorilla at `c15b2a1` (v3) and `6ea5797` (v4) | Sampled tasks in `data/routing_bench_bfcl*/` | Apache License 2.0 (upstream project's own license); not relicensed |
| ToolSandbox | apple/ToolSandbox | Episodes built locally for development; never committed | Apple license, not redistributable; nothing from it is in the repository |
| MultiNLI | Williams et al. 2018 | Evidence-router proxy benchmark inputs | OANC/MultiNLI dataset terms; not relicensed |
| BoolQ | Clark et al. 2019 | QA benchmark subset (n=377) | CC BY-SA 3.0; not relicensed |
| TruthfulQA | Lin et al. 2022 | QA benchmark subset (n=85) | Apache License 2.0 (upstream dataset's own license); not relicensed |
| ARC-Challenge / MMLU-Pro | AI2 / TIGER-Lab | Referenced benchmark materials | Respective dataset licenses; not relicensed |
| Open Policy Agent (OPA) | openpolicyagent.org | Pinned binary in CI; Rego adapter target | Apache License 2.0 (upstream project's own license); not bundled |
| Lean 4 toolchain | [leanprover/lean4](https://github.com/leanprover/lean4) v4.36.0 at `611c117` | Pinned archive fetched by `scripts/check_lean_models.py` in CI to judge the proofs in `formal/lean/`; nothing of it is committed or shipped | Apache License 2.0 for Lean (upstream project's own license). The binary archive also carries LLVM, the GNU C Library and other components under their own licenses, listed in its `LICENSES` file; not bundled |
| TRACE v0.2 JSON Schema | agentrust-io/trace-spec `schema/trace-claim.json` at `4c7d6ec` | Vendored unchanged as `integrations/agentrust-trace/upstream/trace-claim.json` to validate the REMORA mapping offline | Community Specification License 1.0 (upstream project's own license); not relicensed |
| E6 producer fixture (demo receipts, manifest, bills, keys, cases) | VeritasActa/e6-fixture `v1.1.0` at `8d8fc50` | Vendored subset unchanged as `integrations/acta-e6/upstream/e6-fixture/` to run REMORA's E6 consumer offline | Apache License 2.0 (upstream project's own license, `LICENSE` vendored with it); not relicensed |
| APS action-result-binding fixtures | Agent-Authority-Conformance/aps-conformance-suite at `b64cc8d` (`fixtures/action-result-binding/`) | Vendored unchanged as `tests/fixtures/aps-action-result-binding-b64cc8df/` (`chain.json`, `vectors.json`; digests in `SOURCE.md`) for regression tests | Apache License 2.0, Copyright 2026 Tymofii Pidlisnyi (`LICENSE` vendored with it); not relicensed |
| CoSAI WS4 *Agent Containment* §7.4, clauses C1–C6 (draft at source revision) | [Original clause table, revision `84604125869469926968acdf433501f87d1d1665`](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/84604125869469926968acdf433501f87d1d1665/whitepapers/agent-containment.md#74-evidence-sufficiency-for-absence-claims); [later contributor list, `3a8e4edb3414e4a7cf128b3314b51fdab7b0a40b`](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/3a8e4edb3414e4a7cf128b3314b51fdab7b0a40b/whitepapers/agent-containment.md) | Changed paraphrase and implementation mapping in [`docs/design/evidence-admission-v1.md`](../docs/design/evidence-admission-v1.md); related REMORA implementation `remora/evidence/admission/` and its tests. See clause-level credits in the design document; no claim to authorship of the CoSAI clauses or coverage of later C7/IND cases. | [CC BY 4.0 at the exact source revision](https://github.com/cosai-oasis/ws4-secure-design-agentic-systems/blob/84604125869469926968acdf433501f87d1d1665/LICENSE.md) ([license terms](https://creativecommons.org/licenses/by/4.0/)); upstream content and its attribution obligations are not relicensed under BUSL. |
| Probity boundary readers | [Probity Vectors at `bf294ec7d010`](https://github.com/probityai/agent-evidence-vectors/tree/bf294ec7d01033cd967f45a0eb6b65c5b50ecc56/interop/remora-boundary-readers) | Reader variants retained in boundary reproduction CI archives; not a REMORA runtime dependency | Apache License 2.0; the workflow includes the pinned upstream license and any upstream root NOTICE with the artifact |
| Prose-cleanup skill text (`deslop`, `unslop`) | [stephenturner/skill-deslop at `a906154`](https://github.com/stephenturner/skill-deslop/tree/a906154bef375d9d49ed2ad7da13b2db16f0d3d2) and [poteto/noodle at `82d2921`](https://github.com/poteto/noodle/tree/82d2921c52370f23f29086de81ccfb600939c037/.agents/skills/unslop) | Adapted in changed form in `.claude/skills/remora-deslop/SKILL.md`, a development aid that is not part of the runtime or the wheel. Both revisions are the upstream heads inspected on 2026-12-15 and predate the 2026-08-26 adaptation; the exact revision read then was not recorded. | MIT (each upstream project's own license, notices below); not relicensed |
| Business Source License text | MariaDB Corporation Ab | License text in `LICENSE` / `LICENSES/BUSL-1.1.txt` | Used under MariaDB's permission subject to the Covenants of Licensor |
| Model outputs (Groq/Cloudflare-hosted Llama, Qwen, Mistral) | Respective providers | Stored oracle responses in committed result artifacts | Provider terms of service; review before commercial redistribution |

Rows referencing an upstream project's own license describe THAT
project's license; they do not make any part of REMORA available under
that license.

For any material added later, record it here before release: source,
included files, original terms, and how REMORA uses it.

No third-party material is relicensed under the REMORA Business Source
License unless the rights holder has expressly authorized that
relicensing.

## Agentic-Datacenter mandate statement and action authorization vectors

`tests/governance/vectors/mandate-vectors.json`, `tests/governance/vectors/mandate-vectors-grant-bound.json` and `tests/governance/vectors/action-authorization-vectors.json` are copied unchanged from https://github.com/agentic-datacenter/agentic-datacenter (`docs/reference/`), where they are published under the following licence. It covers these three files only.

```
MIT License

Copyright (c) 2026 Stian Skogbrott

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Attribution review and unresolved rights

See [ATTRIBUTION_REVIEW.md](ATTRIBUTION_REVIEW.md) for the reciprocal review and release checklist. The upstream revisions and MIT notices for the adapted development skill `.claude/skills/remora-deslop/SKILL.md` are recorded in the table above and the section below. The exact upstream revision read at adaptation time (2026-08-26) was not recorded. This entry is not a license grant or a finding of infringement.

## Prose-cleanup skill sources (MIT)

`.claude/skills/remora-deslop/SKILL.md` is adapted from the two skills below. Their notices cover the adapted portions only.

stephenturner/skill-deslop:

```
MIT License

Copyright (c) 2026 Stephen D. Turner

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

poteto/noodle (`.agents/skills/unslop`):

```
MIT License

Copyright (c) 2026 Lauren Tan

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
