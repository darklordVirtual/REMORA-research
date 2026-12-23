-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
/-!
# One operation, from admission to the controller write

One operation, one ticket, one tenant. The events are `admit`, `permit` (the
check just before the send), `dispatch`, `revoke`, `sync` (the receiver
refreshes its cached version) and `deliver` (the receiver decides and, if it
accepts, writes).

Not modelled: the identity an action is bound to (principal, tenant, tool,
arguments, target, policy revision), reinstatement, crashes, retries, clocks
and expiry, reports and effect verification. A statement about this model is
a statement about this abstraction. It says nothing about the Python, the
database or a controller.
-/
namespace Remora

/-- How the receiver decides at delivery. -/
inductive Receiver
  | naive     -- trusts the grant that travelled with the command
  | cached    -- compares the grant's version with its own cached version
  | atomic    -- reads the authoritative version and writes in one step
  | blockAll  -- refuses everything
  deriving DecidableEq, Repr

inductive Event
  | admit | permit | dispatch | revoke | sync | deliver
  deriving DecidableEq, Repr

structure State where
  epoch : Nat := 0                 -- authoritative permission version
  revoked : Bool := false
  ticketSpent : Bool := false
  admits : Nat := 0                -- ghost: successful admissions
  permitted : Option Nat := none   -- version seen at the final check
  dispatched : Bool := false
  msg : Option Nat := none         -- command in transit, with the version it was permitted under
  cache : Nat := 0                 -- receiver's cached version
  writes : Nat := 0
  revokedWrites : Nat := 0         -- ghost: writes committed while revoked
  deriving DecidableEq, Repr

def accepts (r : Receiver) (s : State) (e : Nat) : Bool :=
  match r with
  | .naive => true
  | .cached => e == s.cache
  | .atomic => e == s.epoch
  | .blockAll => false

/-- One event. `none` means the event is not enabled in this state. -/
def step (r : Receiver) (s : State) : Event → Option State
  | .admit =>
      if s.ticketSpent || s.revoked then none
      else some { s with ticketSpent := true, admits := s.admits + 1 }
  | .permit =>
      if s.ticketSpent && s.permitted.isNone && !s.revoked
      then some { s with permitted := some s.epoch } else none
  | .dispatch =>
      match s.permitted with
      | some e => if s.dispatched then none else some { s with dispatched := true, msg := some e }
      | none => none
  | .revoke => some { s with revoked := true, epoch := s.epoch + 1 }
  | .sync => some { s with cache := s.epoch }
  | .deliver =>
      match s.msg with
      | none => none
      | some e =>
          if accepts r s e then
            some { s with msg := none, writes := s.writes + 1,
                          revokedWrites := s.revokedWrites + (if s.revoked then 1 else 0) }
          else some { s with msg := none }

def run (r : Receiver) (s : State) : List Event → Option State
  | [] => some s
  | e :: es => (step r s e).bind (fun s' => run r s' es)

def init : State := {}

end Remora
