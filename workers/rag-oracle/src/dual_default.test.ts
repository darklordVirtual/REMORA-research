import { describe, expect, it } from "vitest";
import worker from "./index";

/**
 * ENABLE_DUAL_CONSENSUS is the default for a request that does not choose.
 *
 * It was never read: the request's choice was defaulted to false before the
 * variable was consulted, while /status reported it as enabled.
 */

async function modelsRun(enabled: string, body: Record<string, unknown>) {
  const ran: string[] = [];
  const index = { query: async () => ({
    matches: [{ id: "1", score: 0.9, metadata: { source: "s", content: "c" } }] }) };
  const env = {
    ORACLE_SECRET: "s", EMBED_MODEL: "embed", EMBED_MODEL_MULTI: "embed",
    SYNTH_MODEL: "fast", SYNTH_MODEL_STRONG: "strong", DEFAULT_TOP_K: "5",
    RERANK_CANDIDATES: "20", MAX_CONTEXT_CHR: "4000", CACHE_TTL_S: "60",
    ENABLE_RERANK: "false", ENABLE_TRANSLATION: "false", ENABLE_DUAL_CONSENSUS: enabled,
    AI: { run: async (model: string) => {
      if (model === "embed") return { data: [[0.1]] };
      ran.push(model);
      return { response: '{"answer":true,"claim":"c","confidence":0.8}' };
    } },
    CACHE: { get: async () => null, put: async () => {} },
    VECTORIZE: index, VECTORIZE_MULTI: index,
  };
  const res = await worker.fetch(new Request("https://oracle.test/query", {
    method: "POST", headers: { Authorization: "Bearer s" },
    body: JSON.stringify({ query: "is it so", ...body }) }), env as never);
  const verdict = await res.json() as { dual_consensus: boolean };
  return { ran, reported: verdict.dual_consensus };
}

const DUAL = { ran: ["fast", "strong"], reported: true };
const SINGLE = { ran: ["fast"], reported: false };

describe("ENABLE_DUAL_CONSENSUS", () => {
  it.each([
    ["true", {}, DUAL], ["false", {}, SINGLE],
    ["true", { dual_consensus: false }, SINGLE], ["false", { dual_consensus: true }, DUAL],
    ["true", { dual_consensus: null }, DUAL], ["false", { use_case: "legal" }, DUAL],
    ["true", { use_case: "legal", dual_consensus: false }, DUAL],
  ])("%s with %j", async (enabled, body, expected) => {
    expect(await modelsRun(enabled, body)).toEqual(expected);
  });
});
