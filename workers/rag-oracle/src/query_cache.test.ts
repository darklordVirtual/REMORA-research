import { describe, expect, it } from "vitest";
import worker from "./index";

/**
 * A cached /query answer is served only to a request that would have produced
 * it, and the deployment's dual-consensus default is honoured.
 *
 * The key used to hold the index, domain, complexity, query and an optional
 * caller-supplied partition. A dual-consensus request was answered with an
 * earlier single-model verdict, and a request scoped to one tenant with a
 * verdict synthesised from another tenant's documents.
 */

const SECRET = "test-oracle-secret";

function oracle(overrides: Record<string, unknown> = {}) {
  const cache = new Map<string, string>();
  const models: string[] = [];
  const env = {
    ORACLE_SECRET: SECRET,
    EMBED_MODEL: "embed", EMBED_MODEL_MULTI: "embed-multi",
    SYNTH_MODEL: "fast", SYNTH_MODEL_STRONG: "strong", RERANKER_MODEL: "rerank",
    DEFAULT_TOP_K: "5", RERANK_CANDIDATES: "20", MAX_CONTEXT_CHR: "4000", CACHE_TTL_S: "60",
    ENABLE_RERANK: "false", ENABLE_TRANSLATION: "false", ENABLE_DUAL_CONSENSUS: "false",
    AI: { run: async (model: string, input: { messages?: { content: string }[] }) => {
      if (model.startsWith("embed")) return { data: [[0.1]] };
      models.push(model);
      const context = input.messages?.map((m) => m.content).join("\n") ?? "";
      const secret = /secret of (\w+)/.exec(context)?.[0] ?? "public";
      return { response: JSON.stringify({ answer: true, claim: secret, confidence: 0.8 }) };
    } },
    CACHE: { get: async (k: string) => cache.get(k) ?? null,
             put: async (k: string, v: string) => { cache.set(k, v); } },
    ...overrides,
  } as Record<string, unknown>;
  const index = { query: async (_e: number[], opts: { filter?: Record<string, { $eq?: string }> }) => ({
    matches: [{ id: "1", score: 0.9, metadata: {
      source: "s", content: `secret of ${opts.filter?.tenant_id?.$eq ?? "nobody"}` } }] }) };
  env.VECTORIZE = index;
  env.VECTORIZE_MULTI = index;
  const query = async (body: Record<string, unknown>) => {
    models.length = 0;
    const res = await worker.fetch(new Request("https://oracle.test/query", {
      method: "POST", headers: { Authorization: `Bearer ${SECRET}` },
      body: JSON.stringify({ query: "is it so", ...body }) }), env as never);
    expect(res.status).toBe(200);
    const verdict = await res.json() as { cache_hit: boolean; claim: string };
    return { ...verdict, ran: [...models] };
  };
  return { env, query };
}

const access = (tenant_id: string | null, clearance_levels = ["public"], acl_groups: string[] = []) =>
  ({ access: { tenant_id, clearance_levels, acl_groups } });

describe("the cache", () => {
  it("answers a repeated request", async () => {
    const o = oracle();
    expect((await o.query({})).cache_hit).toBe(false);
    expect(await o.query({})).toMatchObject({ cache_hit: true, ran: [] });
  });

  it("answers a request that only orders its access lists differently", async () => {
    const o = oracle();
    await o.query(access("acme", ["public", "internal"], ["a", "b"]));
    expect((await o.query(access("acme", ["internal", "public"], ["b", "a"]))).cache_hit).toBe(true);
  });

  it("does not answer dual consensus with a single model's verdict", async () => {
    const o = oracle();
    await o.query({});
    expect(await o.query({ dual_consensus: true })).toMatchObject({
      cache_hit: false, dual_consensus: true, ran: ["fast", "strong"] });
  });

  it("does not answer one tenant with another's documents", async () => {
    const o = oracle();
    expect((await o.query(access("acme"))).claim).toBe("secret of acme");
    expect(await o.query(access("beta"))).toMatchObject({
      cache_hit: false, claim: "secret of beta" });
  });

  it.each([
    ["top_k", { top_k: 1 }], ["clearance", access(null, ["secret"])],
    ["groups", access(null, ["public"], ["legal"])], ["access at all", access(null, [])],
    ["use_case", { use_case: "general" }], ["domain", { domain: "legal" }],
    ["complexity", { complexity: "high" }], ["index", { multilingual: true }],
    ["partition", { cache_partition: "p" }],
  ])("separates requests that differ in %s", async (_name, body) => {
    const o = oracle();
    await o.query({});
    expect((await o.query(body)).cache_hit).toBe(false);
  });

  it.each([
    [{ domain: "a::auto", query: "q" }, { domain: "a", query: "auto::q" }],
    [{ query: "q::p" }, { query: "q", cache_partition: "p" }],
  ])("does not confuse %j with %j", async (first, second) => {
    const o = oracle();
    await o.query(first);
    expect((await o.query(second)).cache_hit).toBe(false);
  });

  it("does not survive a change of the translator, when it translates", async () => {
    const o = oracle({ ENABLE_TRANSLATION: "true" });
    await o.query({});
    o.env.TRANSLATE_MODEL = "translate-2";
    expect((await o.query({})).cache_hit).toBe(false);
  });

  it.each([
    ["SYNTH_MODEL", "other"], ["ENABLE_RERANK", "true"], ["MAX_CONTEXT_CHR", "10000"],
    ["EMBED_MODEL", "embed-2"], ["ENABLE_TRANSLATION", "true"],
  ])("does not survive a change of %s", async (name, value) => {
    const o = oracle();
    await o.query({});
    o.env[name] = value;
    expect((await o.query({})).cache_hit).toBe(false);
  });
});
