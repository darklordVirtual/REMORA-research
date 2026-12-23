-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
import Remora.Authority.Model
/-!
# After the last check: the revocation gap

Two runs that differ only in a revocation while the command is in transit.
The theorem name `revocation_gap` follows the one reported in Erlend
Bårli-Olsen's evidence package (see `Local.lean`).
-/
namespace Remora

/-- Run A: the permission stays valid while the command is in transit. -/
def runA : List Event := [.admit, .permit, .dispatch]
/-- Run B: the permission is revoked while the command is in transit. -/
def runB : List Event := [.admit, .permit, .dispatch, .revoke]

/-- What a receiver with no other source of authority information sees. -/
def grantOnly (s : State) : Option Nat := s.msg

/-- The two runs put the same command and grant in front of the receiver,
and the policy requires opposite answers. -/
theorem revocation_gap (r : Receiver) :
    ∃ a b, run r init runA = some a ∧ run r init runB = some b ∧
      grantOnly a = grantOnly b ∧ a.revoked = false ∧ b.revoked = true := by
  refine ⟨_, _, rfl, rfl, ?_⟩
  decide

/-- So no decision made from the grant alone is right in both runs. -/
theorem no_exact_grant_only_receiver (r : Receiver) :
    ∃ a b, run r init runA = some a ∧ run r init runB = some b ∧
      ¬ ∃ ctrl : Option Nat → Bool, ctrl (grantOnly a) = !a.revoked ∧ ctrl (grantOnly b) = !b.revoked := by
  obtain ⟨a, b, ha, hb, hobs, hra, hrb⟩ := revocation_gap r
  refine ⟨a, b, ha, hb, ?_⟩
  intro ⟨ctrl, h1, h2⟩
  rw [hobs, hra] at h1
  rw [hrb, h1] at h2
  simp at h2

/-! ### The four receivers on the two runs -/

def outcome (r : Receiver) (es : List Event) : Option (Nat × Nat) :=
  (run r init (es ++ [.deliver])).map fun s => (s.writes, s.revokedWrites)

/-- (writes, writes committed while revoked) for each receiver on each run.
Trusting the grant, or a cache that was not refreshed, writes after the
revocation. Refusing everything loses the valid command. Only the receiver
that reads the authoritative version in the step that writes gets both. -/
theorem receiver_outcomes :
    outcome .naive runA = some (1, 0) ∧ outcome .naive runB = some (1, 1) ∧
    outcome .blockAll runA = some (0, 0) ∧ outcome .blockAll runB = some (0, 0) ∧
    outcome .cached runA = some (1, 0) ∧ outcome .cached runB = some (1, 1) ∧
    outcome .cached (runB ++ [.sync]) = some (0, 0) ∧
    outcome .atomic runA = some (1, 0) ∧ outcome .atomic runB = some (0, 0) := by
  decide

end Remora
