-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
/-!
# What a decision from local evidence can do

A decider sees `obs w` of a world `w`. These statements are about any such
decider. They carry no model of REMORA and no assumption about one.

The theorem names `local_iff_constant` and `largest_sound_rule` follow those
reported for the Lean model in Erlend Bårli-Olsen's evidence package
(CONTRIBUTION-ERLEND-2026-12-20 in provenance/AUTHORS.yaml). That package is
not vendored, and the statements and proofs here were written without its
Lean file.
-/
namespace Remora

section Local
variable {World Obs : Type}

/-- `ctrl` sees only `obs w` and gives the required answer in every world. -/
def Exact (obs : World → Obs) (required : World → Bool) (ctrl : Obs → Bool) : Prop :=
  ∀ w, ctrl (obs w) = required w

/-- Worlds that look the same require the same answer. -/
def ObsDetermined (obs : World → Obs) (required : World → Bool) : Prop :=
  ∀ w₁ w₂, obs w₁ = obs w₂ → required w₁ = required w₂

/-- An exact local decision exists iff the required answer is constant on
every class of worlds the decider cannot tell apart. -/
theorem local_iff_constant (obs : World → Obs) (required : World → Bool) :
    (∃ ctrl, Exact obs required ctrl) ↔ ObsDetermined obs required := by
  constructor
  · intro ⟨ctrl, h⟩ w₁ w₂ heq
    rw [← h w₁, ← h w₂, heq]
  · intro h
    refine ⟨fun o => open Classical in
      if hx : ∃ w, obs w = o then required (Classical.choose hx) else false, ?_⟩
    intro w
    have hx : ∃ w', obs w' = obs w := ⟨w, rfl⟩
    simp only [hx, dite_true]
    exact h _ _ (Classical.choose_spec hx)

/-- A rule is sound if it accepts only where the policy allows. -/
def Sound (obs : World → Obs) (allowed : World → Prop) (rule : Obs → Prop) : Prop :=
  ∀ w, rule (obs w) → allowed w

/-- Accept exactly when every world compatible with the evidence allows. -/
def largest (obs : World → Obs) (allowed : World → Prop) : Obs → Prop :=
  fun o => ∀ w, obs w = o → allowed w

theorem largest_sound (obs : World → Obs) (allowed : World → Prop) :
    Sound obs allowed (largest obs allowed) :=
  fun w h => h w rfl

/-- Every sound rule accepts no more than `largest`. -/
theorem largest_sound_rule (obs : World → Obs) (allowed : World → Prop)
    (rule : Obs → Prop) (hs : Sound obs allowed rule) :
    ∀ o, rule o → largest obs allowed o := by
  intro o ho w hw
  exact hs w (hw ▸ ho)

end Local

end Remora
