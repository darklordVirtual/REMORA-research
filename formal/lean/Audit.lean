-- Author: Stian Skogbrott
-- SPDX-License-Identifier: BUSL-1.1
import Lean
import Remora
/-!
# Audit probe

Run by `scripts/check_lean_models.py` as `lake env lean Audit.lean`. It is not
part of the `Remora` library and proves nothing.

It asks the compiled environment, not the source text, what the `Remora`
modules declare: one JSON line per constant, with its kind, its module,
whether it is unsafe, whether a declaration in a source file introduced it,
and every axiom it rests on. A theorem that a text scan would miss (private,
behind an attribute, behind a `set_option ... in`) is in the environment all
the same.
-/
open Lean Elab Command

run_cmd do
  let env ← getEnv
  let mods := env.header.moduleNames
  for m in mods do
    if (`Remora).isPrefixOf m then
      IO.println (Json.mkObj [("module", toString m)]).compress
  let consts := env.constants.fold (init := #[]) fun acc n ci => acc.push (n, ci)
  for (name, info) in consts do
    let some idx := env.getModuleIdxFor? name | continue
    let mod := mods[idx.toNat]!
    unless (`Remora).isPrefixOf mod do continue
    let kind := match info with
      | .thmInfo _ => "theorem" | .axiomInfo _ => "axiom" | .defnInfo _ => "def"
      | .opaqueInfo _ => "opaque" | .inductInfo _ => "inductive" | .ctorInfo _ => "constructor"
      | .recInfo _ => "recursor" | .quotInfo _ => "quot"
    let axioms ← liftCoreM (collectAxioms name)
    let ranges ← findDeclarationRanges? name
    IO.println (Json.mkObj [
      ("name", toString name), ("kind", kind), ("module", toString mod),
      ("unsafe", info.isUnsafe), ("declared", ranges.isSome),
      ("axioms", toJson ((axioms.map toString).qsort (· < ·)))]).compress
