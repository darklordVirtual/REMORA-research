// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// A request body is read whole and refused whole, before any call in it runs.
//
// `[call, null]` executed the call and then threw on null, so the caller got a
// server error for a change that had been made. A byte that is not UTF-8 was
// replaced by U+FFFD, and the replaced argument was bound and executed.
import { afterEach, describe, expect, it, vi } from "vitest";
import { gateway, toolCall } from "./worker_harness";

afterEach(() => vi.unstubAllGlobals());

const CALL = toolCall("kg_retract_fact", { id: "fact-9", intent_ref: "task:t" });
const executed = (g: Awaited<ReturnType<typeof gateway>>) =>
  g.sent.filter((s) => s.path.includes("/execute")).length;

describe("a batch", () => {
  it("of valid messages runs each and answers each", async () => {
    const g = await gateway();
    const res = await g.post("/mcp", JSON.stringify([CALL, { ...CALL, id: 2 }]));
    expect(res.status).toBe(200);
    expect(await res.json()).toHaveLength(2);
    expect(executed(g)).toBe(2);
  });

  it.each([
    ["null", [CALL, null]], ["a number", [CALL, 7]], ["a string", [CALL, "x"]],
    ["an array", [CALL, [CALL]]], ["no method", [CALL, { jsonrpc: "2.0", id: 2 }]],
    ["a method that is not a string", [CALL, { id: 2, method: 7 }]],
    ["nothing at all", []],
  ])("holding %s is refused before anything runs", async (_name, body) => {
    const g = await gateway();
    const res = await g.post("/mcp", JSON.stringify(body));
    expect(res.status).toBe(400);
    expect(await res.json()).toMatchObject({ error: { code: -32600 } });
    expect(g.sent).toEqual([]);
  });

  it("a single null is an invalid request, not a server error", async () => {
    const g = await gateway();
    const res = await g.post("/mcp", "null");
    expect(res.status).toBe(400);
    expect(await res.json()).toMatchObject({ error: { code: -32600 } });
  });

  it("a lone notification is still accepted without a reply", async () => {
    const g = await gateway();
    const res = await g.post("/mcp",
      JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }));
    expect(res.status).toBe(202);
  });
});

describe("the bytes of the body", () => {
  const withArgument = (bytes: number[]) => {
    const [head, tail] = JSON.stringify(
      toolCall("kg_retract_fact", { id: "@@", intent_ref: "task:t" })).split("@@");
    const enc = new TextEncoder();
    return new Uint8Array([...enc.encode(head), ...bytes, ...enc.encode(tail)]);
  };

  it("valid UTF-8 reaches REMORA unchanged", async () => {
    const g = await gateway();
    const res = await g.post("/mcp", withArgument([0xc3, 0xa6]));
    expect(res.status).toBe(200);
    expect((g.sent[0].body.arguments as any).id).toBe("æ");
  });

  it.each([["a lone 0xFF", [0xff]], ["a truncated sequence", [0xc3]],
           ["an encoded surrogate", [0xed, 0xa0, 0x80]]])(
    "%s is refused, never replaced", async (_name, bytes) => {
      const g = await gateway();
      const res = await g.post("/mcp", withArgument(bytes));
      expect(res.status).toBe(400);
      expect(await res.json()).toMatchObject({ error: { code: -32700 } });
      expect(g.sent).toEqual([]);
    });

  it("a byte order mark is refused", async () => {
    const g = await gateway();
    const res = await g.post("/mcp", new Uint8Array(
      [0xef, 0xbb, 0xbf, ...new TextEncoder().encode(JSON.stringify(CALL))]));
    expect(res.status).toBe(400);
    expect(g.sent).toEqual([]);
  });
});
