# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Opt-in after-the-fact check: can every executed action be covered by a distinct approval?

``action_authorizations.evaluate_action_authorization`` is the rule REMORA
applies before a step: an authorization holds only for these exact
arguments, once, and the first one that holds is used. It has no amount
ceiling, and that is intended (``docs/07-api-reference.md``). This module does
not change it.

This is a different measurement point: an auditor holds a set of approvals,
each with a tool, a target and an amount **cap**, and the list of actions
that were executed, and asks whether the approvals account for them.

* An approval **covers** an action iff tool and target are equal and the
  action's amount is at most the approval's cap.
* Each approval covers at most one action.
* **VERIFIED** iff all executed actions can be covered at once by distinct
  approvals; otherwise **VIOLATION**.

"Can be covered at once" is a maximum bipartite matching. Taking, for each
action in turn, the first approval that fits is not enough: it can spend a
large cap on a small action and leave a larger action uncovered when another
assignment covers both. The result reports the largest number of actions
covered together, the actions left over in one maximum assignment, and that
assignment.

Amounts are integers or ``Decimal``; a ``float`` or ``bool`` is refused, so no
rounding decides a boundary. Library only: no route or execution path calls
it, and a VIOLATION blocks nothing by itself.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

__all__ = [
    "ActionCoverage",
    "ActionCoverageError",
    "CappedApproval",
    "CoverageOutcome",
    "ExecutedAction",
    "verify_action_coverage",
]

Amount = int | Decimal


class ActionCoverageError(ValueError):
    """The input is not something this check evaluates."""


class CoverageOutcome(str, Enum):
    VERIFIED = "VERIFIED"
    VIOLATION = "VIOLATION"


def _amount(value: object, what: str) -> Amount:
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise ActionCoverageError(f"{what} is an int or Decimal, not {type(value).__name__}")
    if isinstance(value, Decimal) and not value.is_finite():
        raise ActionCoverageError(f"{what} is finite")
    if value < 0:
        raise ActionCoverageError(f"{what} is not negative")
    return value


@dataclass(frozen=True)
class CappedApproval:
    tool: str
    target: str
    cap: Amount

    def __post_init__(self) -> None:
        _amount(self.cap, "cap")


@dataclass(frozen=True)
class ExecutedAction:
    tool: str
    target: str
    amount: Amount

    def __post_init__(self) -> None:
        _amount(self.amount, "amount")


@dataclass(frozen=True)
class ActionCoverage:
    outcome: CoverageOutcome
    #: The largest number of executed actions distinct approvals cover at once.
    covered: int
    #: Executed actions left over: ``len(executed) - covered``.
    uncovered: int
    #: One maximum assignment: executed action index -> approval index.
    assignment: tuple[tuple[int, int], ...]
    #: Indices of executed actions uncovered in that assignment.
    uncovered_actions: tuple[int, ...]


def _covers(a: CappedApproval, x: ExecutedAction) -> bool:
    return a.tool == x.tool and a.target == x.target and x.amount <= a.cap


def verify_action_coverage(approvals: Sequence[CappedApproval],
                           executed: Sequence[ExecutedAction]) -> ActionCoverage:
    """Whether ``approvals`` account for ``executed``. See the module docstring."""
    approvals, executed = tuple(approvals), tuple(executed)
    if any(not isinstance(a, CappedApproval) for a in approvals):
        raise ActionCoverageError("approvals must be CappedApproval objects")
    if any(not isinstance(x, ExecutedAction) for x in executed):
        raise ActionCoverageError("executed must be ExecutedAction objects")
    fits = [[i for i, a in enumerate(approvals) if _covers(a, x)] for x in executed]
    owner: dict[int, int] = {}  # approval index -> executed index

    def augment(j: int, seen: set[int]) -> bool:
        # Kuhn's augmenting path: give action j an approval, moving the
        # action that holds it to another approval if that one can move.
        for i in fits[j]:
            if i in seen:
                continue
            seen.add(i)
            if i not in owner or augment(owner[i], seen):
                owner[i] = j
                return True
        return False

    covered = sum(augment(j, set()) for j in range(len(executed)))
    assignment = tuple(sorted((j, i) for i, j in owner.items()))
    matched = {j for j, _ in assignment}
    left = tuple(j for j in range(len(executed)) if j not in matched)
    return ActionCoverage(
        CoverageOutcome.VIOLATION if left else CoverageOutcome.VERIFIED,
        covered, len(left), assignment, left)
