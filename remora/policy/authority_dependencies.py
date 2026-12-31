# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Typed authority dependencies with alternatives (X-22; LIAE).

An action's authorization rests on a set of dependencies. This module is the pure
core of that idea and nothing else: it holds no state, reads no store and is not yet
called by the execution path.

* a :class:`Dependency` is typed: authority (identity, mandate, approval), evidence
  (an evidence resolution) or policy (a policy or specification in force);
* a clause is a set of ALTERNATIVE dependencies, any one of which satisfies it
  (two qualified approvers, either of which will do);
* a requirement is a tuple of clauses, ALL of which must hold;
* validity is read through a callable at the moment of the check, never from a
  snapshot, so the caller decides which authoritative source answers.

An empty clause is unsatisfiable (no qualified authority exists) and is reported as
unmet. The empty requirement is met; its digest differs from every non-empty one, so a
binding that dropped every clause is detectable.

Correspondence to ``formal/LIAE.lean`` (reqCheck sound, alternatives survive) is tested,
not proved. The requirement must be derived server-side and never taken from the agent;
that derivation is not part of this module.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

__all__ = [
    "Clause",
    "DepKind",
    "Dependency",
    "Requirement",
    "clause",
    "requirement",
    "requirement_digest",
    "unmet_clauses",
]


class DepKind(str, Enum):
    AUTHORITY = "authority"
    EVIDENCE = "evidence"
    POLICY = "policy"


@dataclass(frozen=True, order=True)
class Dependency:
    kind: DepKind
    ref: str
    version: str = ""

    def _key(self) -> list[str]:
        return [self.kind.value, self.ref, self.version]


Clause = frozenset[Dependency]
Requirement = tuple[Clause, ...]


def clause(*alternatives: Dependency) -> Clause:
    return frozenset(alternatives)


def requirement(*clauses: Clause) -> Requirement:
    return tuple(clauses)


def unmet_clauses(req: Requirement, is_valid: Callable[[Dependency], bool]) -> tuple[Clause, ...]:
    """Clauses with no valid alternative right now, in the order given."""
    return tuple(c for c in req if not any(is_valid(d) for d in c))


def requirement_digest(req: Requirement) -> str:
    """Order-independent SHA-256 of the requirement, for binding to a review item or a lease."""
    canonical = sorted(sorted(d._key() for d in c) for c in req)
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
