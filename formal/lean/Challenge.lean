-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
import Remora.Authority.Model
/-!
# The statements, without proofs

Frozen. Each theorem the model claims is stated here over the definitions of
`Remora.Authority.Model`, with `sorry` for a proof. `lake comparator` accepts
the proofs under `Remora/` only if each proves exactly the statement written
here, over the same definitions, with the permitted axioms, and the kernel
accepts it. `expected.json` pins this file's SHA-256, so a statement cannot
be weakened without a reviewed change to the pin.

This module is never imported by the proofs and is not part of the `Remora`
library. It is built on its own, and its `sorry` is the point of it.
-/
namespace Remora

/-! ## A decider with partial evidence -/

section Local
variable {World Obs : Type}

/-- An exact local decision exists iff the required answer is constant on
every class of worlds the decider cannot tell apart. -/
theorem local_iff_constant (obs : World → Obs) (required : World → Bool) :
    (∃ ctrl, Exact obs required ctrl) ↔ ObsDetermined obs required := sorry

/-- The rule that accepts when every compatible world allows is sound. -/
theorem largest_sound (obs : World → Obs) (allowed : World → Prop) :
    Sound obs allowed (largest obs allowed) := sorry

/-- Every sound rule accepts no more than `largest`. -/
theorem largest_sound_rule (obs : World → Obs) (allowed : World → Prop)
    (rule : Obs → Prop) (hs : Sound obs allowed rule) :
    ∀ o, rule o → largest obs allowed o := sorry

end Local

/-! ## Every history of the model -/

/-- An invariant preserved by every enabled step holds after every run. -/
theorem run_induction (r : Receiver) (P : State → Prop)
    (hstep : ∀ s e s', P s → step r s e = some s' → P s') :
    ∀ es s s', P s → run r s es = some s' → P s' := sorry

/-- The ticket is consumed at most once, whatever the receiver and whatever the history. -/
theorem admit_at_most_once (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') : s'.admits ≤ 1 := sorry

/-- A revocation that is visible at the final check stops the permit. -/
theorem permit_requires_valid (r : Receiver) (s s' : State)
    (h : step r s .permit = some s') : s.revoked = false := sorry

/-- Nothing is sent, and nothing is written, without a permit; and one ticket
gives at most one write. -/
theorem write_requires_permit (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') :
    s'.writes ≤ 1 ∧ (0 < s'.writes → s'.permitted.isSome) := sorry

/-- Nothing is dispatched without a permit. -/
theorem dispatch_requires_permit (r : Receiver) (s s' : State)
    (h : step r s .dispatch = some s') : s.permitted.isSome = true := sorry

/-- A dispatch in any history rests on exactly one successful admission. -/
theorem dispatch_requires_admission (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') (hd : s'.dispatched = true) : s'.admits = 1 := sorry

/-- With a receiver that reads the authoritative version and writes in one
step, no history at all produces a write while revoked. -/
theorem atomic_no_revoked_write (es : List Event) (s' : State)
    (h : run .atomic init es = some s') : s'.revokedWrites = 0 := sorry

/-! ## The revocation gap -/

/-- The two runs put the same command and grant in front of the receiver,
and the policy requires opposite answers. -/
theorem revocation_gap (r : Receiver) :
    ∃ a b, run r init runA = some a ∧ run r init runB = some b ∧
      grantOnly a = grantOnly b ∧ a.revoked = false ∧ b.revoked = true := sorry

/-- So no decision made from the grant alone is right in both runs. -/
theorem no_exact_grant_only_receiver (r : Receiver) :
    ∃ a b, run r init runA = some a ∧ run r init runB = some b ∧
      ¬ ∃ ctrl : Option Nat → Bool, ctrl (grantOnly a) = !a.revoked ∧ ctrl (grantOnly b) = !b.revoked := sorry

/-- (writes, writes committed while revoked) for each receiver on each run.
Trusting the grant, or a cache that was not refreshed, writes after the
revocation. Refusing everything loses the valid command. Only the receiver
that reads the authoritative version in the step that writes gets both. -/
theorem receiver_outcomes :
    outcome .naive runA = some (1, 0) ∧ outcome .naive runB = some (1, 1) ∧
    outcome .blockAll runA = some (0, 0) ∧ outcome .blockAll runB = some (0, 0) ∧
    outcome .cached runA = some (1, 0) ∧ outcome .cached runB = some (1, 1) ∧
    outcome .cached (runB ++ [.sync]) = some (0, 0) ∧
    outcome .atomic runA = some (1, 0) ∧ outcome .atomic runB = some (0, 0) := sorry

end Remora
