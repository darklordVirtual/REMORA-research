/**
 * Comparison of a presented credential with a configured secret.
 *
 * `===` on two strings stops at the first character that differs, so how long
 * a refusal takes says how much of the secret a guess got right. agent-control
 * compared CONTROL_SECRET that way in two places while the other Workers used
 * a constant-time loop (security review 2026-12-28, W-1). One implementation
 * here, for every Worker that admits a request on a shared bearer.
 *
 * The running time depends on the length of what was presented, which the
 * caller already knows, and on nothing in the secret: the loop runs over the
 * presented bytes and never leaves early, and a length difference is folded
 * into the result instead of being returned at once. Plain TypeScript with no
 * Workers imports, so it runs outside the runtime
 * (tests/test_worker_secret_compare.py).
 */

const encoder = new TextEncoder();

export function secretEquals(presented: string, expected: string): boolean {
  const a = encoder.encode(presented);
  const b = encoder.encode(expected);
  // An unset secret admits nothing, whatever is presented.
  if (b.length === 0) return false;
  let diff = a.length ^ b.length;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i % b.length];
  return diff === 0;
}

/** Whether an Authorization header carries exactly `Bearer <secret>`. */
export function bearerMatches(header: string | null, secret: string | undefined): boolean {
  if (!secret) return false;
  return secretEquals(header ?? "", `Bearer ${secret}`);
}
