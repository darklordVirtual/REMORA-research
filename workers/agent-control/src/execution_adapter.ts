/**
 * Canonical-execution adapter (ADR-single-authoritative-execution-path,
 * migration step 3).
 *
 * When the deployment binds EXECUTION_SERVICE (a service binding or URL to
 * the canonical REMORA execution API), write-effect tools are no longer
 * executed in-worker: the proposal is forwarded through the canonical
 * proposal → decision → grant → PEP → lease path, and this worker becomes
 * pure ingress for those calls. Without the binding, the structural
 * write floor (WRITE_IMPACT_TOOLS + first-class approvals) remains in force
 * — the adapter never weakens it, it replaces it with something stronger.
 *
 * Fail-closed: any transport error, malformed response or non-accept
 * decision results in NOT executing. There is no fallback from canonical to
 * in-worker execution — a deployment that binds the canonical service has
 * chosen its authority.
 */

export interface CanonicalExecutionEnv {
  /** Service binding or absent. When absent the adapter is inactive. */
  EXECUTION_SERVICE?: { fetch(input: string, init?: RequestInit): Promise<Response> };
  /** Bearer for the canonical API (workload principal there). */
  EXECUTION_API_TOKEN?: string;
}

/**
 * What is known about the effect of a call sent to the canonical service.
 *
 * `not_executed` is a claim and needs the service to have made it. `unknown`
 * is a dispatch whose result was lost or never stated; `pending` one that is
 * queued or running; `not_approved_or_redeemed` an older service's bare
 * `review_conflict`, which covers both.
 */
export type CanonicalState =
  | "executed"
  | "not_executed"
  | "awaiting_review"
  | "pending"
  | "unknown"
  | "not_approved_or_redeemed";

export interface CanonicalOutcome {
  /** True only when the canonical service reports a real dispatch. */
  executed: boolean;
  state: CanonicalState;
  /** accept | verify | abstain | escalate | error */
  decision: string;
  proposal_id?: string;
  review_item_id?: string;
  refusal_reason?: string;
  result?: unknown;
  detail?: string;
}

export function canonicalExecutionConfigured(env: CanonicalExecutionEnv): boolean {
  return Boolean(env.EXECUTION_SERVICE && env.EXECUTION_API_TOKEN);
}

async function post(
  env: CanonicalExecutionEnv,
  path: string,
  body: unknown,
): Promise<{ ok: boolean; status: number; data: Record<string, unknown> | null }> {
  const resp = await env.EXECUTION_SERVICE!.fetch(`https://execution${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${env.EXECUTION_API_TOKEN}`,
    },
    body: JSON.stringify(body),
  });
  let data: Record<string, unknown> | null = null;
  try {
    data = (await resp.json()) as Record<string, unknown>;
  } catch {
    data = null;
  }
  return { ok: resp.ok, status: resp.status, data };
}

type Answer = Awaited<ReturnType<typeof post>>;

/** What an answer to execute / execute-accepted establishes about the effect.
 *  The caller has already handled a 409 that is about the review item. */
function dispatchOutcome(exec: Answer): Pick<CanonicalOutcome,
  "executed" | "state" | "refusal_reason" | "result" | "detail"> {
  if (exec.status === 202) {
    return { executed: false, state: "pending", refusal_reason: "canonical_dispatch_pending" };
  }
  if (exec.status >= 500) {
    // The service may have dispatched before it failed.
    return { executed: false, state: "unknown",
             refusal_reason: `canonical_execute_failed_state_unknown:${exec.status}` };
  }
  if (!exec.ok) {
    return { executed: false, state: "not_executed",
             refusal_reason: `canonical_execute_refused:${exec.status}`,
             ...(exec.data?.detail ? { detail: String(exec.data.detail) } : {}) };
  }
  const run = exec.data?.tool_execution as Record<string, unknown> | undefined;
  if (!run || typeof run !== "object") {
    return { executed: false, state: "unknown",
             refusal_reason: "canonical_answer_without_tool_execution" };
  }
  if (run.executed === true) return { executed: true, state: "executed", result: run.result };
  // Refused means the dispatcher said so: it did not begin, or it named why
  // it declined. A result that was lost is neither.
  const refused = run.state_unknown !== true && run.dispatch_began !== true
    && (run.dispatch_began === false || Boolean(run.refusal_reason));
  return {
    executed: false,
    state: refused ? "not_executed" : "unknown",
    refusal_reason: String(run.refusal_reason ?? "canonical_dispatch_refused"),
    result: run.result,
  };
}

/**
 * Run one write-effect tool call through the canonical execution service.
 *
 * assess → (accept) execute-accepted under the single-use token, or
 * (verify/escalate) surface the review item id so the canonical review path
 * — not this worker — owns the approval. Every other shape refuses.
 */
export async function executeViaCanonicalService(
  env: CanonicalExecutionEnv,
  toolName: string,
  args: Record<string, unknown>,
  targetEnvironment: string,
): Promise<CanonicalOutcome> {
  const toolCall = {
    tool_name: toolName,
    arguments: args,
    target_environment: targetEnvironment,
  };

  let assess;
  try {
    assess = await post(env, "/v1/execution/assess", toolCall);
  } catch (e) {
    return {
      executed: false,
      state: "not_executed",
      decision: "error",
      refusal_reason: "canonical_service_unreachable",
      detail: e instanceof Error ? e.message : String(e),
    };
  }
  if (!assess.ok || !assess.data) {
    return {
      executed: false,
      state: "not_executed",
      decision: "error",
      refusal_reason: `canonical_assess_failed:${assess.status}`,
    };
  }

  const decision = String(assess.data.decision ?? "");
  const proposalId = assess.data.proposal_id as string | undefined;

  if (decision !== "accept") {
    const reviewItemId = assess.data.review_item_id as string | undefined;
    return {
      executed: false,
      state: reviewItemId ? "awaiting_review" : "not_executed",
      decision: decision || "error",
      proposal_id: proposalId,
      review_item_id: reviewItemId,
      refusal_reason:
        decision === "verify" || decision === "escalate"
          ? "canonical_review_required"
          : "canonical_not_accepted",
    };
  }

  const token = assess.data.execution_token;
  if (!token) {
    return {
      executed: false,
      state: "not_executed",
      decision,
      proposal_id: proposalId,
      refusal_reason: "canonical_accept_without_token",
    };
  }

  let exec;
  try {
    exec = await post(env, "/v1/execution/execute-accepted", {
      execution_token: token,
      tool_call: toolCall,
    });
  } catch (e) {
    // The token may or may not have been consumed server-side; state is
    // unknown and MUST NOT be retried from here (the outbox owns it).
    return {
      executed: false,
      state: "unknown",
      decision,
      proposal_id: proposalId,
      refusal_reason: "canonical_execute_unreachable_state_unknown",
      detail: e instanceof Error ? e.message : String(e),
    };
  }
  return { decision, proposal_id: proposalId, ...dispatchOutcome(exec) };
}

/** Outcomes where the canonical service put the item back in its queue. */
const LAPSED = new Set(["approval_expired", "approval_invalidated"]);

/**
 * Redeem a canonical review item a person has approved.
 *
 * POST /v1/execution/execute with the item and the call, re-presented in
 * full so the service re-checks that what runs is what was approved. Until
 * RMR-AUD-010 nothing called this: every retry ran assess again, opened a new
 * review item and answered 402, so an approved write never ran.
 *
 * Still unapproved, or approved and then lapsed, answers with the SAME review
 * item; nothing here opens a new one. Changed arguments are refused. A
 * transport failure after the request was sent is unknown and is not retried.
 */
export async function redeemViaCanonicalService(
  env: CanonicalExecutionEnv,
  toolName: string,
  args: Record<string, unknown>,
  targetEnvironment: string,
  reviewItemId: string,
): Promise<CanonicalOutcome> {
  const toolCall = {
    tool_name: toolName,
    arguments: args,
    target_environment: targetEnvironment,
  };
  let exec;
  try {
    exec = await post(env, "/v1/execution/execute", {
      item_id: reviewItemId,
      tool_call: toolCall,
    });
  } catch (e) {
    return {
      executed: false,
      state: "unknown",
      decision: "verify",
      review_item_id: reviewItemId,
      refusal_reason: "canonical_execute_unreachable_state_unknown",
      detail: e instanceof Error ? e.message : String(e),
    };
  }
  const data = exec.data ?? {};
  const proposalId = data.proposal_id as string | undefined;
  const notRun = (state: CanonicalState, reason: string, detail?: string): CanonicalOutcome => ({
    executed: false,
    state,
    decision: "verify",
    proposal_id: proposalId,
    review_item_id: reviewItemId,
    refusal_reason: reason,
    ...(detail ? { detail } : {}),
  });
  const waiting = (detail: string) =>
    notRun("awaiting_review", "canonical_review_required", detail);
  if (exec.status === 409) {
    // Only an explicit "not approved" is awaiting review. Before the service
    // named the case, a bare review_conflict also covered an item that had
    // already been redeemed, whose effect may have happened.
    const detail = String(data.detail ?? "");
    if (detail === "review_conflict:not_approved" || detail === "item not approved") {
      return waiting(detail);
    }
    // Services before 2026-08-28 answered "item I is <state>, not approved" for
    // every state, "executed" included. Only a pending one waits for a person.
    const state = / is ([a-z_]+), not approved$/.exec(detail)?.[1];
    if (state === "pending") return waiting(detail);
    if (state) return notRun("not_approved_or_redeemed", "canonical_review_conflict", detail);
    // The first of two required approvals is in; the item is still open.
    if (detail === "dual_control_second_approval_required") return waiting(detail);
    if (detail === "review_conflict:already_redeemed") {
      return notRun("unknown", "canonical_already_redeemed", detail);
    }
    if (detail === "review_conflict:in_flight") {
      return notRun("pending", "canonical_redemption_in_flight", detail);
    }
    if (!detail || detail === "review_conflict" || detail.startsWith("review_conflict:")) {
      return notRun("not_approved_or_redeemed", "canonical_review_conflict", detail);
    }
  }
  if (!exec.ok) {
    return { decision: "error", proposal_id: proposalId, review_item_id: reviewItemId,
             ...dispatchOutcome(exec) };
  }
  const outcome = String(data.outcome ?? "");
  if (LAPSED.has(outcome)) return waiting(outcome);
  if (outcome === "binding_refused") {
    return {
      executed: false,
      state: "not_executed",
      decision: "verify",
      proposal_id: proposalId,
      refusal_reason: "canonical_binding_refused",
    };
  }
  return { decision: "verify", proposal_id: proposalId, review_item_id: reviewItemId,
           ...dispatchOutcome(exec) };
}

/** Redeem `reviewItemId` when the caller names one, otherwise assess. */
export function runViaCanonicalService(
  env: CanonicalExecutionEnv,
  toolName: string,
  args: Record<string, unknown>,
  targetEnvironment: string,
  reviewItemId: string | undefined,
): Promise<CanonicalOutcome> {
  return reviewItemId
    ? redeemViaCanonicalService(env, toolName, args, targetEnvironment, reviewItemId)
    : executeViaCanonicalService(env, toolName, args, targetEnvironment);
}
