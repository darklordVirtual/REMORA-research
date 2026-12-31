# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""``remora.policy.combining``: three combining algorithms, three-valued applicability.

The closed form in ``combine`` is checked against a brute force that settles
every indeterminate rule both ways and asks whether all settlements agree.
The brute force is the definition; the closed form is what runs.
"""
from __future__ import annotations

import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from remora.policy.combining import (
    ALGORITHMS,
    Applicability,
    CombiningError,
    Effect,
    Enforcement,
    Outcome,
    Rule,
    combine,
)

Y, N, U = Applicability.YES, Applicability.NO, Applicability.INDETERMINATE
P, D = Effect.PERMIT, Effect.DENY


def _rule(i: int, effect: Effect, applies: Applicability,
          enforcement: Enforcement = Enforcement.BINDING) -> Rule:
    return Rule(f"r{i}", effect, applies, enforcement)


def _settled(rules: list[Rule], algorithm: str) -> Outcome:
    """The decision when no rule is indeterminate."""
    binding = [r for r in rules if r.enforcement is Enforcement.BINDING and r.applies is Y]
    if algorithm == "deny_overrides":
        if any(r.effect is D for r in binding):
            return Outcome.DENY
        return Outcome.PERMIT if any(r.effect is P for r in binding) else Outcome.DENY
    if algorithm == "permit_overrides":
        return Outcome.PERMIT if any(r.effect is P for r in binding) else Outcome.DENY
    for r in [r for r in rules if r.enforcement is Enforcement.BINDING]:
        if r.applies is Y:
            return Outcome.PERMIT if r.effect is P else Outcome.DENY
    return Outcome.DENY


def _brute(rules: list[Rule], algorithm: str) -> Outcome:
    unknown = [i for i, r in enumerate(rules) if r.applies is U]
    seen = set()
    for choice in itertools.product((Y, N), repeat=len(unknown)):
        settled = list(rules)
        for i, applies in zip(unknown, choice, strict=True):
            settled[i] = Rule(rules[i].rule_id, rules[i].effect, applies, rules[i].enforcement)
        seen.add(_settled(settled, algorithm))
    return seen.pop() if len(seen) == 1 else Outcome.INDETERMINATE


_RULES = st.lists(
    st.tuples(st.sampled_from([P, D]), st.sampled_from([Y, N, U]),
              st.sampled_from([Enforcement.BINDING, Enforcement.ADVISORY])),
    max_size=8,
).map(lambda xs: [_rule(i, *x) for i, x in enumerate(xs)])


@settings(max_examples=600, deadline=None)
@given(rules=_RULES, algorithm=st.sampled_from(ALGORITHMS))
def test_closed_form_agrees_with_every_settlement(rules: list[Rule], algorithm: str) -> None:
    assert combine(rules, algorithm).outcome is _brute(rules, algorithm)


@settings(max_examples=300, deadline=None)
@given(rules=_RULES, algorithm=st.sampled_from(ALGORITHMS))
def test_advisory_rules_never_change_the_outcome(rules: list[Rule], algorithm: str) -> None:
    binding_only = [r for r in rules if r.enforcement is Enforcement.BINDING]
    result = combine(rules, algorithm)
    assert result.outcome is combine(binding_only, algorithm).outcome
    assert result.advisory_applicable == tuple(
        r.rule_id for r in rules if r.enforcement is Enforcement.ADVISORY and r.applies is Y)


@settings(max_examples=300, deadline=None)
@given(rules=_RULES, algorithm=st.sampled_from(ALGORITHMS))
def test_an_indeterminate_rule_never_yields_a_permit_its_absence_would_not(
        rules: list[Rule], algorithm: str) -> None:
    """Fail-closed: if a settlement of the unknowns denies, the answer is not PERMIT."""
    outcome = combine(rules, algorithm).outcome
    if outcome is Outcome.PERMIT:
        assert _brute(rules, algorithm) is Outcome.PERMIT


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_nothing_applies_is_deny(algorithm: str) -> None:
    result = combine([_rule(0, P, N), _rule(1, D, N)], algorithm)
    assert result.outcome is Outcome.DENY
    assert combine([], algorithm).outcome is Outcome.DENY


def test_deny_overrides_examples() -> None:
    assert combine([_rule(0, P, Y), _rule(1, D, Y)], "deny_overrides").outcome is Outcome.DENY
    assert combine([_rule(0, P, Y), _rule(1, D, U)], "deny_overrides").outcome \
        is Outcome.INDETERMINATE
    assert combine([_rule(0, D, U)], "deny_overrides").outcome is Outcome.DENY
    assert combine([_rule(0, P, U)], "deny_overrides").outcome is Outcome.INDETERMINATE
    assert combine([_rule(0, P, Y)], "deny_overrides").deciding_rules == ("r0",)


def test_permit_overrides_examples() -> None:
    assert combine([_rule(0, P, Y), _rule(1, D, Y)], "permit_overrides").outcome is Outcome.PERMIT
    assert combine([_rule(0, P, U), _rule(1, D, Y)], "permit_overrides").outcome \
        is Outcome.INDETERMINATE


def test_first_applicable_examples() -> None:
    rules = [_rule(0, D, N), _rule(1, P, Y), _rule(2, D, Y)]
    result = combine(rules, "first_applicable")
    assert result.outcome is Outcome.PERMIT and result.deciding_rules == ("r1",)
    # An indeterminate DENY before the first PERMIT that applies.
    assert combine([_rule(0, D, U), _rule(1, P, Y)], "first_applicable").outcome \
        is Outcome.INDETERMINATE
    # An indeterminate rule with the same effect as the one after it.
    assert combine([_rule(0, D, U), _rule(1, D, Y)], "first_applicable").outcome is Outcome.DENY
    # Only an indeterminate DENY: both settlements deny.
    assert combine([_rule(0, D, U)], "first_applicable").outcome is Outcome.DENY


def test_indeterminate_rules_are_reported() -> None:
    result = combine([_rule(0, P, U), _rule(1, D, U, Enforcement.ADVISORY)], "deny_overrides")
    assert result.indeterminate_rules == ("r0",)


def test_invalid_input_is_refused() -> None:
    with pytest.raises(CombiningError):
        combine([], "only_one_applicable")
    with pytest.raises(CombiningError):
        combine([_rule(0, P, Y), _rule(0, D, Y)], "deny_overrides")
    with pytest.raises(CombiningError):
        Rule("r", "PERMIT", Y)  # type: ignore[arg-type]
    with pytest.raises(CombiningError):
        Rule("", P, Y)


def test_meet_is_untouched() -> None:
    """The module is separate: ``meet`` still has no algorithm setting."""
    import inspect

    from remora.policy.composition import meet

    assert list(inspect.signature(meet).parameters) == ["caps"]
