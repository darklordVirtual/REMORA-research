/**
 * What /execute and its DecisionEnvelope say about a canonical dispatch.
 *
 * `refused` is a claim that the effect did not happen. It was also what a tool
 * that raised after dispatch, a lost connection, a 5xx and a queued dispatch
 * were recorded as, and every 409 on a redemption was recorded as waiting for
 * review, including an approval that had already been used.
 */
import { describe, expect, it } from "vitest";

import worker from "./index";
import { testD1 } from "./testing_d1";

type Exec = () => Response;
const answer = (body: unknown, status = 200): Exec => () => Response.json(body, { status });
const lost: Exec = () => { throw new Error("connection reset"); };
const conflict = (detail: string) => answer({ detail }, 409);

const RAISED = { outcome: "refused", tool_execution: {
  executed: false, dispatch_began: true, state_unknown: true,
  refusal_reason: "tool_failed_nonce_burned" } };
const EXECUTOR_UNREACHABLE = { outcome: "refused", tool_execution: {
  executed: false, state_unknown: true, refusal_reason: "execution_domain_unreachable" } };

function run(d1: ReturnType<typeof testD1>, exec: Exec, reviewItem?: string) {
  const env = {
    AUDIT_DB: d1.db, CONTROL_SECRET: "s", APPROVAL_REQUIRED_TOOLS: "",
    EXECUTION_API_TOKEN: "t",
    EXECUTION_SERVICE: { fetch: async (url: string) => url.endsWith("/assess")
      ? Response.json({ decision: "accept", proposal_id: "P", execution_token: { jti: "J" } })
      : exec() },
  };
  return worker.fetch(new Request("https://a/execute", {
    method: "POST", headers: { Authorization: "Bearer s" },
    body: JSON.stringify({ tool: "store_artifact", session_id: "S", input: {
      key: "k", content: "c", ...(reviewItem ? { review_item_id: reviewItem } : {}) } }),
  }), env as never);
}

async function execute(exec: Exec, reviewItem?: string) {
  const d1 = testD1();
  const res = await run(d1, exec, reviewItem);
  const body = await res.json() as { success: boolean; output: Record<string, unknown> };
  const stored = d1.rows("SELECT envelope_canonical c FROM decision_envelopes");
  expect(stored).toHaveLength(1);
  const effect = JSON.parse(String(stored[0].c)).effect;
  return { http: res.status, success: body.success, output: body.output,
           executed: effect.executed, effect: effect.effect_outcome };
}

describe("outcomes that are established", () => {
  it("executed", async () => {
    expect(await execute(answer({ tool_execution: { executed: true, dispatch_began: true } })))
      .toMatchObject({ http: 200, success: true, executed: true, effect: "succeeded" });
  });

  it("refused before dispatch", async () => {
    for (const item of [undefined, "I"]) {
      expect(await execute(answer({ tool_execution: {
        executed: false, dispatch_began: false, refusal_reason: "pep_denied" } }), item))
        .toMatchObject({ http: 409, output: { status: "REFUSED" }, effect: "refused" });
    }
  });

  it("a request the service rejected outright", async () => {
    expect(await execute(conflict("token_already_consumed")))
      .toMatchObject({ http: 409, output: { status: "REFUSED",
        refusal_reason: "canonical_execute_refused:409",
        detail: "token_already_consumed" }, effect: "refused" });
  });

  it.each([
    ["not approved yet", "review_conflict:not_approved"],
    ["not approved yet, in an older service's words", "item I is pending, not approved"],
    ["approved by the first of two", "dual_control_second_approval_required"],
  ])("%s", async (_name, detail) => {
    expect(await execute(conflict(detail), "I"))
      .toMatchObject({ http: 402, output: { status: "CANONICAL_REVIEW_REQUIRED",
        review_item_id: "I" }, effect: "awaiting_canonical_review" });
  });
});

describe("outcomes that are not known", () => {
  const cases: [string, Exec][] = [
    ["the tool raised after dispatch", answer(RAISED)],
    ["the execution domain did not answer", answer(EXECUTOR_UNREACHABLE)],
    ["the connection was lost", lost],
    ["a gateway timeout", answer({}, 504)],
    ["a server error", answer({}, 500)],
    ["a 200 without a tool_execution", answer({ outcome: "execute" })],
    ["a 200 that is not JSON", () => new Response("<html>", { status: 200 })],
  ];
  for (const [path, item] of [["accept", undefined], ["redeem", "I"]] as const) {
    it.each(cases)(`${path}: %s`, async (_name, exec) => {
      const r = await execute(exec, item);
      expect(r).toMatchObject({ http: 409, success: false, executed: false,
                                output: { status: "OUTCOME_UNKNOWN" }, effect: "unknown" });
    });
  }

  it("an approval that was already used", async () => {
    expect(await execute(conflict("review_conflict:already_redeemed"), "I"))
      .toMatchObject({ http: 409, effect: "unknown", output: {
        status: "OUTCOME_UNKNOWN", refusal_reason: "canonical_already_redeemed" } });
  });

  it.each(["executed", "authorized", "dispatch_unknown", "rejected"])(
    "an older service's text for an item that is %s", async (state) => {
      // It ends in "not approved" whatever the state, so it was read as waiting.
      expect(await execute(conflict(`item I is ${state}, not approved`), "I"))
        .toMatchObject({ http: 409, effect: "unknown", output: {
          status: "NOT_APPROVED_OR_ALREADY_REDEEMED", review_item_id: "I" } });
    });

  it("a bare review_conflict from an older service", async () => {
    // Unapproved and already redeemed are the same answer there.
    expect(await execute(conflict("review_conflict"), "I"))
      .toMatchObject({ http: 409, effect: "unknown", output: {
        status: "NOT_APPROVED_OR_ALREADY_REDEEMED", review_item_id: "I" } });
  });
});

describe("outcomes that are not settled yet", () => {
  it.each([["accept", undefined], ["redeem", "I"]] as const)(
    "%s: a queued dispatch is pending", async (_name, item) => {
      expect(await execute(answer({ outcome: "execute", dispatch: "pending" }, 202), item))
        .toMatchObject({ http: 202, success: false, executed: false,
                         output: { status: "DISPATCH_PENDING" }, effect: "pending" });
    });

  it("an approval being used right now is pending", async () => {
    expect(await execute(conflict("review_conflict:in_flight"), "I"))
      .toMatchObject({ http: 202, output: { status: "DISPATCH_PENDING",
        review_item_id: "I" }, effect: "pending" });
  });
});

describe("an envelope that could not be written", () => {
  it("does not say an unknown outcome was not executed", async () => {
    for (const [exec, executed] of [
      [lost, null], [answer({}, 202), null],
      [answer({ tool_execution: { executed: false, dispatch_began: false } }), false],
    ] as const) {
      const d1 = testD1();
      d1.exec("DROP TABLE decision_envelopes");
      const res = await run(d1, exec);
      expect(res.status).toBe(500);
      expect(await res.json()).toMatchObject({
        executed, output: { status: "ENVELOPE_WRITE_FAILED" } });
    }
  });
});

describe("a stopped or revoked redemption", () => {
  it("is refused with its reason, not reported as awaiting review", async () => {
    for (const detail of ["execution_stopped", "principal_revoked"]) {
      expect(await execute(conflict(detail), "I")).toMatchObject({
        http: 409, effect: "refused",
        output: { status: "REFUSED", review_item_id: "I", detail } });
    }
  });
});
