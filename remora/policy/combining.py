# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Opt-in rule-combining algorithms with three-valued applicability.

``remora.policy.composition.meet`` narrows a decision: it takes caps and
returns the least executable. It has no combining algorithm and no
"indeterminate" answer, and that is intended (``docs/07-api-reference.md``,
"`meet` is a meet, not a combining algorithm"). This module does not change
``meet``. It is a separate, library-only evaluator for a deployment that
states its policy as rules with effects and wants one of the standard
combining algorithms over them:

* ``deny_overrides``: DENY if a DENY rule applies, else PERMIT if a PERMIT
  rule applies, else DENY;
* ``permit_overrides``: PERMIT if a PERMIT rule applies, else DENY;
* ``first_applicable``: the effect of the first rule that applies, in the
  order given; DENY when none applies.

The default when nothing applies is DENY in every algorithm. XACML answers
"NotApplicable" there and leaves the default to the enforcement point; here
the default is fixed and fail-closed.

A rule's applicability is ``YES``, ``NO`` or ``INDETERMINATE`` (the rule's
condition could not be evaluated: a missing attribute, an error). The answer
is the decision every way of settling the indeterminate rules agrees on; when
two settlements disagree the answer is ``INDETERMINATE``. An indeterminate
rule is never read as not applying, so an evaluation error cannot turn a DENY
into a PERMIT.

Only ``binding`` rules decide. ``advisory`` rules are counted (how many apply)
and returned for the record; they cannot change the decision.

Nothing in ``servers/`` or the decision engine calls this module. A caller
that wants the result inside a REMORA decision has to map it to a cap and put
that cap into ``meet``, where it can only lower the decision. Mapping
INDETERMINATE to anything above a refusal is the caller's decision and is not
made here.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

__all__ = [
    "ALGORITHMS",
    "Applicability",
    "CombinedDecision",
    "CombiningError",
    "Effect",
    "Enforcement",
    "Outcome",
    "Rule",
    "combine",
]


class Effect(str, Enum):
    PERMIT = "PERMIT"
    DENY = "DENY"


class Applicability(str, Enum):
    YES = "yes"
    NO = "no"
    INDETERMINATE = "indeterminate"


class Enforcement(str, Enum):
    BINDING = "binding"
    ADVISORY = "advisory"


class Outcome(str, Enum):
    PERMIT = "PERMIT"
    DENY = "DENY"
    INDETERMINATE = "INDETERMINATE"


ALGORITHMS: Final = ("deny_overrides", "permit_overrides", "first_applicable")


class CombiningError(ValueError):
    """The input is not a rule set this module evaluates."""


@dataclass(frozen=True)
class Rule:
    rule_id: str
    effect: Effect
    applies: Applicability
    enforcement: Enforcement = Enforcement.BINDING

    def __post_init__(self) -> None:
        if not isinstance(self.rule_id, str) or not self.rule_id:
            raise CombiningError("rule_id is a non-empty string")
        for name, kind in (("effect", Effect), ("applies", Applicability),
                           ("enforcement", Enforcement)):
            if not isinstance(getattr(self, name), kind):
                raise CombiningError(f"rule {self.rule_id!r}: {name} must be a {kind.__name__}")


@dataclass(frozen=True)
class CombinedDecision:
    outcome: Outcome
    algorithm: str
    #: The binding rules whose applicability decided the outcome, in order.
    #: Empty for a default DENY (nothing applied).
    deciding_rules: tuple[str, ...]
    #: Binding rules whose applicability is INDETERMINATE.
    indeterminate_rules: tuple[str, ...]
    #: Advisory rules that apply. They are recorded, never counted as votes.
    advisory_applicable: tuple[str, ...]


def _ids(rules: Iterable[Rule]) -> tuple[str, ...]:
    return tuple(r.rule_id for r in rules)


def combine(rules: Sequence[Rule], algorithm: str) -> CombinedDecision:
    """Combine ``rules`` under ``algorithm``. See the module docstring."""
    if algorithm not in ALGORITHMS:
        raise CombiningError(f"unknown combining algorithm {algorithm!r}; one of {ALGORITHMS}")
    rules = tuple(rules)
    if any(not isinstance(r, Rule) for r in rules):
        raise CombiningError("rules must be Rule objects")
    if len({r.rule_id for r in rules}) != len(rules):
        raise CombiningError("rule ids must be distinct")
    binding = [r for r in rules if r.enforcement is Enforcement.BINDING]
    advisory = _ids(r for r in rules
                    if r.enforcement is Enforcement.ADVISORY and r.applies is Applicability.YES)
    unknown = _ids(r for r in binding if r.applies is Applicability.INDETERMINATE)

    def select(effect: Effect, state: Applicability) -> list[Rule]:
        return [r for r in binding if r.effect is effect and r.applies is state]

    deny_yes, deny_unk = select(Effect.DENY, Applicability.YES), select(
        Effect.DENY, Applicability.INDETERMINATE)
    permit_yes, permit_unk = select(Effect.PERMIT, Applicability.YES), select(
        Effect.PERMIT, Applicability.INDETERMINATE)

    def done(outcome: Outcome, deciding: Iterable[Rule]) -> CombinedDecision:
        return CombinedDecision(outcome, algorithm, _ids(deciding), unknown, advisory)

    if algorithm == "deny_overrides":
        if deny_yes:
            return done(Outcome.DENY, deny_yes)
        if deny_unk:
            # Settled as applying, a DENY wins; settled as not applying, the
            # permits decide. They disagree only if some permit may apply.
            if permit_yes or permit_unk:
                return done(Outcome.INDETERMINATE, deny_unk + permit_yes + permit_unk)
            return done(Outcome.DENY, ())
        if permit_yes:
            return done(Outcome.PERMIT, permit_yes)
        if permit_unk:
            return done(Outcome.INDETERMINATE, permit_unk)
        return done(Outcome.DENY, ())
    if algorithm == "permit_overrides":
        if permit_yes:
            return done(Outcome.PERMIT, permit_yes)
        if permit_unk:
            return done(Outcome.INDETERMINATE, permit_unk)
        return done(Outcome.DENY, deny_yes)
    # first_applicable: walk the binding rules in order. An indeterminate rule
    # may or may not be the first that applies, so its effect is a possible
    # answer and the walk goes on; the first rule that surely applies ends it.
    possible: set[Outcome] = set()
    touched: list[Rule] = []
    for r in binding:
        if r.applies is Applicability.NO:
            continue
        touched.append(r)
        possible.add(Outcome.PERMIT if r.effect is Effect.PERMIT else Outcome.DENY)
        if r.applies is Applicability.YES:
            break
    else:
        possible.add(Outcome.DENY)  # every applicable rule may be absent: the default
    if len(possible) == 1:
        (only,) = possible
        return done(only, touched)
    return done(Outcome.INDETERMINATE, touched)
