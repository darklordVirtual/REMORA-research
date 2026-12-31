// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// A gateway without a graph binding has not looked, so it has verified nothing.
//
// The reader returned null when GRAPH_DB was unbound. For a retraction null
// means "the fact is gone", so a gateway bound only to STATE_DB reported, and
// filed with REMORA, EFFECT_VERIFIED for a fact nobody had looked for.
import { afterEach, describe, expect, it, vi } from "vitest";
import { verifyGraphWrite } from "../src/effect";
import { gateway, toolCall } from "./worker_harness";

afterEach(() => vi.unstubAllGlobals());

const graphWith = (row: unknown) => ({
  prepare: () => ({ bind: () => ({ first: async () => row }) }) });
const VERIFIER = { REMORA_EFFECT_VERIFIER_TOKEN: "v",
                   REMORA_EFFECT_VERIFIER_IDENTITY: "verifier:kg" };

async function retract(env: Record<string, unknown>) {
  const g = await gateway({ env: { ...VERIFIER, ...env } });
  const res = await g.post("/mcp", JSON.stringify(
    toolCall("kg_retract_fact", { id: "fact-9", intent_ref: "task:t" })));
  const reply = await res.json() as any;
  return {
    observation: JSON.parse(reply.result.content[0].text).effect_observation,
    receipts: g.sent.filter((s) => s.path.endsWith("/effect")).map((s) => s.body),
  };
}

describe("a retraction read back through the Worker", () => {
  it("is VERIFIED when the bound graph no longer has the fact", async () => {
    const r = await retract({ STATE_DB: {}, GRAPH_DB: graphWith(null) });
    expect(r.observation.status).toBe("EFFECT_VERIFIED");
    expect(r.receipts[0].status).toBe("EFFECT_VERIFIED");
  });

  it("is MISMATCH when it still has it", async () => {
    const r = await retract({ STATE_DB: {}, GRAPH_DB: graphWith({ id: "fact-9" }) });
    expect(r.observation.status).toBe("EFFECT_MISMATCH");
  });

  it("is UNOBSERVABLE without a graph binding, in the answer and the receipt", async () => {
    const r = await retract({ STATE_DB: {} });
    expect(r.observation).toMatchObject({ status: "EFFECT_UNOBSERVABLE",
                                          reason_code: "reader_not_configured" });
    expect(r.receipts.map((x) => x.status)).toEqual(["EFFECT_UNOBSERVABLE"]);
  });
});

describe("verifyGraphWrite without a reader", () => {
  it.each([["kg_retract_fact", { id: "f" }, {}],
           ["kg_assert_fact", { subject: "s" }, { id: "f" }]] as const)(
    "%s is UNOBSERVABLE", async (tool, args, result) => {
      expect(await verifyGraphWrite(tool, args, result, null)).toMatchObject({
        status: "EFFECT_UNOBSERVABLE", reason_code: "reader_not_configured",
        observed_sha256: "" });
    });
});
