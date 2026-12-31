// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// A deployment /mcp refuses as not ready takes no approvals either, also from
// a caller whose Access assertion verifies.
import { afterEach, expect, it, vi } from "vitest";
import { gateway } from "./worker_harness";

vi.mock("../src/admission", async (original) => ({
  ...(await original<typeof import("../src/admission")>()),
  admitMcp: async () => ({ ok: true }),
}));

afterEach(() => vi.unstubAllGlobals());

it.each(["/approve", "/mcp"])("%s refuses a misspelt profile", async (path) => {
  const reached: string[] = [];
  const g = await gateway({ env: { REMORA_DEPLOYMENT_PROFILE: "prod",
    REMORA_API_URL: undefined,
    REMORA: { fetch: async (r: Request) => { reached.push(r.url); return Response.json({}); } } } });
  const res = await g.post(path, JSON.stringify({ item_id: "i" }), { Authorization: "Bearer a" });
  expect(res.status).toBe(503);
  expect(await res.json()).toMatchObject({ error: "deployment_not_ready",
    problems: ["deployment_profile_unknown"] });
  expect([...g.sent, ...reached]).toEqual([]);
});
