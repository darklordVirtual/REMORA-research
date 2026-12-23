-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
import Remora.Authority.Model
/-!
# Invariants of the model, for every receiver and every history

`atomic_no_revoked_write` holds for the `atomic` receiver only, and its
atomicity is an assumption of the model: `deliver` reads the authoritative
version and writes in one step, so no `revoke` can fall between the two.
-/
namespace Remora

/-- An invariant preserved by every enabled step holds after every run. -/
theorem run_induction (r : Receiver) (P : State → Prop)
    (hstep : ∀ s e s', P s → step r s e = some s' → P s') :
    ∀ es s s', P s → run r s es = some s' → P s' := by
  intro es
  induction es with
  | nil => intro s s' hp h; simp [run] at h; exact h ▸ hp
  | cons e es ih =>
    intro s s' hp h
    simp only [run] at h
    cases hs : step r s e with
    | none => simp [hs] at h
    | some s₁ => simp [hs] at h; exact ih s₁ s' (hstep s e s₁ hp hs) h

/-! ### Admission -/

/-- The ticket is consumed at most once, whatever the receiver and whatever the history. -/
theorem admit_at_most_once (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') : s'.admits ≤ 1 := by
  have key := run_induction r (fun s => s.admits ≤ 1 ∧ (s.ticketSpent = false → s.admits = 0))
    (by
      intro s e s' ⟨h1, h2⟩ hs
      cases e <;> simp only [step] at hs
      · split at hs
        · simp at hs
        · rename_i hc
          simp at hc
          cases hs
          simp [h2 hc.1]
      · split at hs <;> simp at hs; cases hs; exact ⟨h1, h2⟩
      · split at hs
        · split at hs <;> simp at hs; cases hs; exact ⟨h1, h2⟩
        · simp at hs
      · simp at hs; cases hs; exact ⟨h1, h2⟩
      · simp at hs; cases hs; exact ⟨h1, h2⟩
      · split at hs
        · simp at hs
        · split at hs <;> simp at hs <;> cases hs <;> exact ⟨h1, h2⟩)
    es init s' (by simp [init]) h
  exact key.1

/-- A revocation that is visible at the final check stops the permit. -/
theorem permit_requires_valid (r : Receiver) (s s' : State)
    (h : step r s .permit = some s') : s.revoked = false := by
  simp only [step] at h
  split at h
  · rename_i hc; simp at hc; exact hc.2
  · simp at h

/-- Nothing is sent, and nothing is written, without a permit; and one ticket
gives at most one write. -/
theorem write_requires_permit (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') :
    s'.writes ≤ 1 ∧ (0 < s'.writes → s'.permitted.isSome) := by
  have key := run_induction r
    (fun s => s.writes + (if s.msg.isSome then 1 else 0) ≤ (if s.dispatched then 1 else 0)
              ∧ (s.dispatched = true → s.permitted.isSome))
    (by
      intro s e s' ⟨h1, h2⟩ hs
      cases e <;> simp only [step] at hs
      · split at hs <;> simp at hs; cases hs; exact ⟨h1, h2⟩
      · split at hs <;> simp at hs
        rename_i hc; simp at hc
        cases hs
        refine ⟨h1, fun _ => by simp⟩
      · split at hs
        · rename_i e he
          split at hs <;> simp at hs
          rename_i hd
          cases hs
          simp at hd
          simp [hd] at h1
          simp [he]
          omega
        · simp at hs
      · simp at hs; cases hs; exact ⟨h1, h2⟩
      · simp at hs; cases hs; exact ⟨h1, h2⟩
      · split at hs
        · simp at hs
        · rename_i e he
          simp [he] at h1
          split at hs <;> simp at hs <;> cases hs <;> simp <;> refine ⟨by omega, h2⟩)
    es init s' (by simp [init]) h
  obtain ⟨k1, k2⟩ := key
  have hw : s'.writes ≤ (if s'.dispatched then 1 else 0) := by omega
  refine ⟨by split at hw <;> omega, fun hpos => k2 ?_⟩
  cases hd : s'.dispatched
  · simp [hd] at hw; omega
  · rfl

/-- Nothing is dispatched without a permit. -/
theorem dispatch_requires_permit (r : Receiver) (s s' : State)
    (h : step r s .dispatch = some s') : s.permitted.isSome = true := by
  simp only [step] at h
  split at h
  · rename_i e he; simp [he]
  · simp at h

/-- A dispatch in any history rests on exactly one successful admission. -/
theorem dispatch_requires_admission (r : Receiver) (es : List Event) (s' : State)
    (h : run r init es = some s') (hd : s'.dispatched = true) : s'.admits = 1 := by
  have key := run_induction r
    (fun s => (s.ticketSpent = true → s.admits = 1)
              ∧ (s.admits ≤ 1 ∧ (s.ticketSpent = false → s.admits = 0))
              ∧ (s.permitted.isSome = true → s.ticketSpent = true)
              ∧ (s.dispatched = true → s.permitted.isSome = true))
    (by
      intro s e s' ⟨h1, ⟨h2, h2'⟩, h3, h4⟩ hs
      cases e <;> simp only [step] at hs
      · split at hs
        · simp at hs
        · rename_i hc
          simp at hc
          cases hs
          have := h2' hc.1
          exact ⟨fun _ => by simp [this], ⟨by simp [this], by simp⟩, fun _ => rfl, h4⟩
      · split at hs <;> simp at hs
        rename_i hc; simp at hc
        cases hs
        exact ⟨h1, ⟨h2, h2'⟩, fun _ => hc.1.1, fun hd => by simp⟩
      · split at hs
        · rename_i e he
          split at hs <;> simp at hs
          cases hs
          exact ⟨h1, ⟨h2, h2'⟩, h3, fun _ => by simp [he]⟩
        · simp at hs
      · simp at hs; cases hs; exact ⟨h1, ⟨h2, h2'⟩, h3, h4⟩
      · simp at hs; cases hs; exact ⟨h1, ⟨h2, h2'⟩, h3, h4⟩
      · split at hs
        · simp at hs
        · split at hs <;> simp at hs <;> cases hs <;> exact ⟨h1, ⟨h2, h2'⟩, h3, h4⟩)
    es init s' (by simp [init]) h
  exact key.1 (key.2.2.1 (key.2.2.2 hd))

/-- With a receiver that reads the authoritative version and writes in one
step, no history at all produces a write while revoked. -/
theorem atomic_no_revoked_write (es : List Event) (s' : State)
    (h : run .atomic init es = some s') : s'.revokedWrites = 0 := by
  have key := run_induction .atomic
    (fun s => s.revokedWrites = 0
              ∧ (∀ e, s.msg = some e → s.permitted = some e)
              ∧ (∀ e, s.permitted = some e → e ≤ s.epoch ∧ (s.revoked = true → e < s.epoch)))
    (by
      intro s e s' ⟨h1, h2, h3⟩ hs
      cases e <;> simp only [step] at hs
      · split at hs <;> simp at hs; cases hs; exact ⟨h1, h2, h3⟩
      · split at hs <;> simp at hs
        rename_i hc; simp at hc
        cases hs
        refine ⟨h1, ?_, ?_⟩
        · intro e he
          have := h2 e he
          simp [hc.1.2] at this
        · intro e he
          simp at he
          subst he
          simp [hc.2]
      · split at hs
        · rename_i e he
          split at hs <;> simp at hs
          cases hs
          refine ⟨h1, ?_, h3⟩
          intro e' he'
          simp at he'
          subst he'
          exact he
        · simp at hs
      · simp at hs; cases hs
        refine ⟨h1, h2, ?_⟩
        intro e he
        have := (h3 e he).1
        simp
        omega
      · simp at hs; cases hs; exact ⟨h1, h2, h3⟩
      · split at hs
        · simp at hs
        · rename_i e he
          split at hs
          · rename_i hacc
            simp [accepts] at hacc
            simp at hs; cases hs
            have hp := h3 e (h2 e he)
            have hr : s.revoked = false := by
              cases hr : s.revoked
              · rfl
              · have := hp.2 hr; omega
            exact ⟨by simp [h1, hr], by simp, h3⟩
          · simp at hs; cases hs
            exact ⟨h1, by simp, h3⟩)
    es init s' (by simp [init]) h
  exact key.1

end Remora
