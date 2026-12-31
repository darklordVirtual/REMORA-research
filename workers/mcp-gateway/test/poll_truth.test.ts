// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// A poll says "nothing has been executed" only when REMORA said so.
//
// statusTool() reported every non-200 as `pending_approval` with "Still not
// approved, so nothing has been executed". A queued dispatch (202), a server
// error after dispatch, an expired credential and an item redeemed by an
// earlier poll whose answer was lost all reached the model as that sentence,
// which invites it to propose the same change again.
//
// REMORA answers 409 with one of
//     review_conflict:not_approved | :already_redeemed | :in_flight
// Servers before that answer a bare `review_conflict` for every one of them,
// so the bare form must be read as "one of these", never as the first.

import { describe, expect, it } from "vitest";
import { handleRpc, type Deps, type PendingProposal } from "../src/mcp";

const NOTHING_RAN = /nothing (has been|was) executed|did not happen/i;

type Answer = { status: number; body: unknown } | Error;

function gateway(answers: Answer[], opts: { deleteFails?: boolean } = {}) {
  const map = new Map<string, PendingProposal>();
  map.set("p-1", {
    review_item_id: "item-1",
    call: { tool_name: "gh_create_issue", arguments: { repo: "o/r", title: "t" },
            target_environment: "test" },
  } as PendingProposal);
  const next = async () => {
    const a = answers.shift();
    if (!a) throw new Error("no more answers");
    if (a instanceof Error) throw a;
    return a;
  };
  const deps = {
    remora: {
      assess: async () => ({ status: 200, body: {
        decision: "accept", execution_token: { jti: "j" }, reasons: [] } }),
      execute: next,
      executeAccepted: next,
    },
    store: {
      put: async (id: string, p: PendingProposal) => { map.set(id, p); },
      get: async (id: string) => map.get(id) ?? null,
      delete: async (id: string) => {
        if (opts.deleteFails) throw new Error("storage reset");
        map.delete(id);
      },
    },
    newId: () => "p-new",
    env: { REMORA_GITHUB_TOKEN: "t", REMORA_GITHUB_REPOS: "o/r" },
  } as unknown as Deps;
  const send = async (name: string, args: Record<string, unknown>) => {
    const r: any = await handleRpc(
      { jsonrpc: "2.0", id: 1, method: "tools/call",
        params: { name, arguments: args } }, deps);
    return { ...JSON.parse(r.result.content[0].text), isError: r.result.isError };
  };
  return {
    map,
    poll: () => send("remora_proposal_status", { proposal_id: "p-1" }),
    accept: () => send("gh_read_issue", { repo: "o/r", number: 1, intent_ref: "o/r#1" }),
  };
}

const conflict = (detail: string) => ({ status: 409, body: { detail } });

describe("the one answer that means nothing was executed", () => {
  it.each([
    "review_conflict:not_approved",
    "dual_control_second_approval_required",
  ])("%s is pending, and says nothing ran", async (detail) => {
    const g = gateway([conflict(detail)]);
    const p = await g.poll();
    expect(p.status).toBe("pending_approval");
    expect(p.explanation).toMatch(NOTHING_RAN);
    expect(p.isError).toBe(false);
    expect(g.map.has("p-1")).toBe(true);
  });
});

describe("answers that do not say nothing was executed", () => {
  const cases: [string, Answer, string][] = [
    ["409 already redeemed", conflict("review_conflict:already_redeemed"), "already_redeemed"],
    ["409 in flight", conflict("review_conflict:in_flight"), "in_flight"],
    ["409 from an older server", conflict("review_conflict"), "not_approved_or_already_redeemed"],
    ["409 with a suffix this build does not know",
      conflict("review_conflict:something_new"), "not_approved_or_already_redeemed"],
    ["409 for another reason", conflict("execution_stopped"), "execution_failed"],
    ["202 queued", { status: 202, body: { outcome: "execute", dispatch: "pending" } },
      "dispatch_pending"],
    ["401", { status: 401, body: { detail: "invalid token" } }, "execution_failed"],
    ["404", { status: 404, body: { detail: "review item not found" } }, "execution_failed"],
    ["500", { status: 500, body: { raw: "boom" } }, "execution_failed"],
    ["504", { status: 504, body: {} }, "execution_failed"],
    ["a dropped connection", new Error("Network connection lost."), "unknown"],
  ];
  it.each(cases)("%s", async (_name, answer, status) => {
    const p = await gateway([answer]).poll();
    expect(p.status).toBe(status);
    expect(p.status).not.toBe("pending_approval");
    expect(JSON.stringify(p)).not.toMatch(NOTHING_RAN);
    expect(p.explanation.length).toBeGreaterThan(40);
    expect(p.proposal_id).toBe("p-1");
  });

  it("warns against proposing the same change again when it may have run", async () => {
    for (const answer of [
      { status: 202, body: {} }, { status: 504, body: {} },
      conflict("review_conflict:already_redeemed"),
      conflict("review_conflict:in_flight"), conflict("review_conflict"),
      new Error("Network connection lost."),
    ] as Answer[]) {
      expect((await gateway([answer]).poll()).explanation)
        .toMatch(/do not propose (it|the same change) again/i);
    }
  });

  it("keeps the proposal while a later poll can still settle it", async () => {
    for (const answer of [
      { status: 202, body: {} }, { status: 504, body: {} },
      conflict("review_conflict:in_flight"), conflict("review_conflict"),
      new Error("Network connection lost."),
    ] as Answer[]) {
      const g = gateway([answer]);
      await g.poll();
      expect(g.map.has("p-1")).toBe(true);
    }
  });

  it("a lost answer followed by a poll reports the redemption", async () => {
    const g = gateway([new Error("Network connection lost."),
                       conflict("review_conflict:already_redeemed")]);
    expect((await g.poll()).status).toBe("unknown");
    expect((await g.poll()).status).toBe("already_redeemed");
  });
});

describe("the ACCEPT path", () => {
  it("a dropped connection after the token was sent is unknown", async () => {
    const p = await gateway([new Error("Network connection lost.")]).accept();
    expect(p.status).toBe("unknown");
    expect(p.explanation).toMatch(/do not propose it again/i);
    expect(p.isError).toBe(true);
  });

  it("a queued dispatch is pending, not failed", async () => {
    const p = await gateway([
      { status: 202, body: { outcome: "execute", dispatch: "pending" } }]).accept();
    expect(p.status).toBe("dispatch_pending");
    expect(JSON.stringify(p)).not.toMatch(NOTHING_RAN);
  });
});

describe("a failure in the gateway's own bookkeeping", () => {
  it("does not replace the outcome of an executed call", async () => {
    const p = await gateway([{ status: 200, body: {
      outcome: "executed",
      tool_execution: { executed: true, dispatch_began: true, state_unknown: false },
    } }], { deleteFails: true }).poll();
    expect(p.status).toBe("executed");
  });
});
