// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// /approve reaches the same container as /mcp, so it is admitted the same way.
// It forwarded any bearer to REMORA without the Access check, which made it a
// way to try approver tokens from outside the Access policy (#1106 P3-5).
import { afterEach, describe, expect, it, vi } from "vitest";
import { gateway } from "./worker_harness";

afterEach(() => vi.unstubAllGlobals());

const BODY = JSON.stringify({ item_id: "i" });
const AUTH = { Authorization: "Bearer approver" };
const ok = () => Response.json({ status: "approved" });

describe("/approve", () => {
  it("relays the caller's own bearer in development", async () => {
    const g = await gateway({ remora: ok });
    const res = await g.post("/approve", BODY, AUTH);
    expect(res.status).toBe(200);
    expect(g.sent).toEqual([{ path: "/v1/execution/approve", auth: "Bearer approver",
                              body: { item_id: "i" } }]);
  });

  it("still asks for a bearer", async () => {
    const g = await gateway({ remora: ok });
    expect((await g.post("/approve", BODY)).status).toBe(401);
    expect(g.sent).toEqual([]);
  });

  it.each([
    ["no profile", { REMORA_DEPLOYMENT_PROFILE: undefined }, 503],
    ["no Access configuration", { REMORA_API_URL: undefined,
      REMORA_DEPLOYMENT_PROFILE: "staging" }, 503],
    ["no Access assertion", { REMORA_API_URL: undefined,
      REMORA_DEPLOYMENT_PROFILE: "staging", ACCESS_TEAM_DOMAIN: "t.example",
      ACCESS_AUD: "aud" }, 401],
  ])("%s: refused before REMORA sees the bearer", async (_name, env, status) => {
    const reached: string[] = [];
    const g = await gateway({ remora: ok, env: { ...env,
      REMORA: { fetch: async (r: Request) => { reached.push(r.url); return ok(); } } } });
    const res = await g.post("/approve", BODY, AUTH);
    expect(res.status).toBe(status);
    expect(await res.json()).toMatchObject({ error: "not_admitted" });
    expect([...g.sent, ...reached]).toEqual([]);
  });

  it("a forged assertion is refused", async () => {
    const g = await gateway({ remora: ok, env: { REMORA_API_URL: undefined,
      REMORA_DEPLOYMENT_PROFILE: "staging", ACCESS_TEAM_DOMAIN: "t.example",
      ACCESS_AUD: "aud", REMORA: { fetch: async () => ok() } } });
    const res = await g.post("/approve", BODY,
      { ...AUTH, "Cf-Access-Jwt-Assertion": "a.b.c" });
    expect(res.status).toBe(403);
  });
});
