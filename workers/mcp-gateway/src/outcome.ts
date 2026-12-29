// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// What the gateway tells the model actually happened.
//
// Both execution sites in mcp.ts reported `status: "executed"` on any HTTP 200:
//
//     status: run.status === 200 ? "executed" : "execution_failed"
//
// A 200 means the execution API answered, not that the tool ran. The body it
// answers with carries the real outcome, and after RMR-003 that outcome is
// explicit: `tool_execution.executed`, `dispatch_began` and `state_unknown`.
// A refused dispatch and a dispatch whose result was lost both arrived at the
// model as "executed" (RMR-006).
//
// This is the same rule as remora/execution/outcome.py, kept deliberately
// small and in its own module so it can be unit tested rather than exercised
// only through a deploy — the lesson from the read-only SQL predicate.
//
// The vocabulary is the model's, not the lifecycle model's. What the model has
// to decide is whether it may tell the user the thing was done, and "unknown"
// has to be a word it cannot read as success.

export type DispatchStatus =
  | "executed"
  | "refused"
  | "unknown"
  | "dispatch_pending"
  | "execution_failed";

/** What a poll of a proposal can report besides a dispatch outcome. */
export type PollStatus =
  | DispatchStatus
  | "pending_approval"
  | "already_redeemed"
  | "in_flight"
  | "not_approved_or_already_redeemed";

export interface ToolExecution {
  executed?: unknown;
  dispatch_began?: unknown;
  state_unknown?: unknown;
  refusal_reason?: unknown;
}

/** No answer arrived: the connection failed after the request was sent. */
export const NO_ANSWER = 0;

/**
 * Classify a dispatch from the transport status and the body.
 *
 * `execution_failed` is reserved for the case where the execution API itself
 * answered with an error. It says nothing about the side effect, which is why
 * a 200 whose body reports a lost result is `unknown` and not this.
 *
 * A 200 with no tool_execution at all is `unknown`, not `executed`. Absence of
 * evidence is the exact thing this module exists to stop reading as success.
 */
export function dispatchStatus(
  httpStatus: number,
  execution: ToolExecution | null | undefined,
): DispatchStatus {
  if (httpStatus === NO_ANSWER) return "unknown";
  // Accepted and queued (REMORA_ASYNC_DISPATCH). The dispatch may still run.
  if (httpStatus === 202) return "dispatch_pending";
  if (httpStatus !== 200) return "execution_failed";
  if (!execution || typeof execution !== "object") return "unknown";

  if (execution.executed === true) return "executed";
  if (execution.state_unknown === true) return "unknown";
  if (execution.dispatch_began === true) return "unknown";

  // Refused requires the dispatcher to have SAID it did not dispatch, not
  // merely to have left the field out. This is stricter than the Python
  // classifier, which reads a dict its own dispatcher built and can rely on
  // the keys being present. Here the object is wire data: an empty body would
  // otherwise become the strongest negative claim the gateway can make, out of
  // no evidence whatsoever.
  if (execution.dispatch_began === false) return "refused";
  return "unknown";
}

/**
 * Classify a poll that did not answer 200.
 *
 * `review_conflict:not_approved`, and the first of two required approvals,
 * state that nothing was executed. Older
 * servers answer a bare `review_conflict` both for an item nobody has approved
 * and for one an earlier poll already redeemed, so the bare form, and any
 * suffix this build does not know, is reported as either.
 */
export function pollStatus(httpStatus: number, body: unknown): PollStatus {
  if (httpStatus !== 409) return dispatchStatus(httpStatus, null);
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const reason = String(b.detail ?? b.outcome ?? "");
  if (reason === "review_conflict:not_approved" || reason === "not_approved" ||
      reason === "dual_control_second_approval_required") {
    return "pending_approval";
  }
  if (reason === "review_conflict:already_redeemed") return "already_redeemed";
  if (reason === "review_conflict:in_flight") return "in_flight";
  if (reason === "review_conflict" || reason.startsWith("review_conflict:")) {
    return "not_approved_or_already_redeemed";
  }
  return "execution_failed";
}

/** REMORA redeems an approved item at most once, so polling the same proposal
 *  is safe where proposing the change again is not. */
const POLL_NOT_PROPOSE =
  " Do not propose the same change again. Polling remora_proposal_status " +
  "with this proposal_id is safe: an approval is redeemed at most once.";

/** What the model must be told alongside a non-200 poll. */
export function pollExplanation(status: PollStatus): string {
  switch (status) {
    case "pending_approval":
      return "Still not approved, so nothing has been executed. Wait and poll " +
        "again, or tell the user the call is waiting on their approval. Some " +
        "calls need a second person to approve as well.";
    case "already_redeemed":
      return "An earlier attempt already used this approval, and its answer " +
        "did not reach this poll. The change may have taken effect. Do not " +
        "propose the same change again; report that the result is not known " +
        "here and that the system of record needs to be checked.";
    case "in_flight":
      return "The approved call is being executed now and has not reported " +
        "its result." + POLL_NOT_PROPOSE;
    case "not_approved_or_already_redeemed":
      return "REMORA refused this poll without saying why: either nobody has " +
        "approved the call yet, or an earlier poll already used the approval " +
        "and the change may have taken effect." + POLL_NOT_PROPOSE;
    default:
      return statusExplanation(status) + POLL_NOT_PROPOSE;
  }
}

/**
 * What the model must be told alongside the status.
 *
 * Empty for `executed`: adding prose to the success path is how a caveat
 * becomes noise. The others each carry the thing a model would otherwise
 * get wrong, and `unknown` carries the strongest wording because retrying a
 * call that may already have taken effect is the one move that must not
 * happen.
 */
export function statusExplanation(status: DispatchStatus): string {
  switch (status) {
    case "executed":
      return "";
    case "refused":
      return "Nothing was executed. REMORA declined the call before it " +
        "could take effect, so the side effect did not happen.";
    case "unknown":
      return "The call was dispatched and the outcome is NOT known. It may " +
        "have taken effect. Do not retry it, and do not tell the user it " +
        "succeeded or that it failed. Report that the result is unknown and " +
        "that the system of record needs to be checked.";
    case "execution_failed":
      return "The execution API did not answer successfully. This says " +
        "nothing about whether the side effect happened.";
    case "dispatch_pending":
      return "The call was accepted and queued, and its outcome is NOT known " +
        "yet. It may take effect at any time. Do not propose it again, and do " +
        "not tell the user it is done.";
  }
}
