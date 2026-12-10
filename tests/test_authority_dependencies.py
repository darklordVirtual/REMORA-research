"""X-22 pure core: typed authority dependencies with alternatives (LIAE).

Written before the module. Mirrors formal/LIAE.lean (reqCheck sound, alternatives survive,
omitted clause gives nothing) at the level of the Python function; correspondence is tested
here, not proved.
"""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from remora.policy.authority_dependencies import (
    DepKind, Dependency, Requirement, clause, requirement, requirement_digest, unmet_clauses,
)

A = Dependency(DepKind.AUTHORITY, "approver-a")
B = Dependency(DepKind.AUTHORITY, "approver-b")
P = Dependency(DepKind.AUTHORITY, "principal")
E = Dependency(DepKind.EVIDENCE, "resolution")
POL = Dependency(DepKind.POLICY, "bundle", "v1")


def valid_set(*deps):
    s = set(deps)
    return lambda d: d in s


def test_a_requirement_is_a_conjunction_of_clauses():
    r = requirement(clause(P), clause(E), clause(POL))
    assert unmet_clauses(r, valid_set(P, E, POL)) == ()
    assert unmet_clauses(r, valid_set(P, POL)) == (clause(E),)


def test_a_clause_is_satisfied_by_any_alternative():
    r = requirement(clause(A, B))
    assert unmet_clauses(r, valid_set(A)) == ()
    assert unmet_clauses(r, valid_set(B)) == ()
    assert unmet_clauses(r, valid_set()) == (clause(A, B),)


def test_withdrawing_one_alternative_keeps_the_clause_met_withdrawing_all_breaks_it():
    r = requirement(clause(A, B))
    assert unmet_clauses(r, valid_set(B)) == ()
    assert len(unmet_clauses(r, valid_set())) == 1


def test_an_empty_clause_can_never_be_satisfied():
    # an empty set of alternatives is "no qualified authority exists": it must refuse, not pass
    assert unmet_clauses(requirement(clause()), valid_set(A, B, P)) == (clause(),)


def test_the_empty_requirement_is_met_and_is_distinguishable_by_its_digest():
    assert unmet_clauses(requirement(), valid_set()) == ()
    assert requirement_digest(requirement()) != requirement_digest(requirement(clause(P)))


def test_digest_ignores_order_and_binds_content():
    r1 = requirement(clause(A, B), clause(P))
    r2 = requirement(clause(P), clause(B, A))
    assert requirement_digest(r1) == requirement_digest(r2)
    assert requirement_digest(r1) != requirement_digest(requirement(clause(A, B)))          # clause dropped
    assert requirement_digest(r1) != requirement_digest(requirement(clause(A), clause(P)))  # alternative dropped
    assert requirement_digest(requirement(clause(POL))) != requirement_digest(
        requirement(clause(Dependency(DepKind.POLICY, "bundle", "v2"))))                   # version bound


def test_kind_is_part_of_identity():
    assert Dependency(DepKind.AUTHORITY, "x") != Dependency(DepKind.EVIDENCE, "x")


def test_the_check_reads_validity_now_not_a_snapshot():
    r = requirement(clause(P))
    live = {P}
    check = lambda d: d in live
    assert unmet_clauses(r, check) == ()
    live.discard(P)
    assert unmet_clauses(r, check) == (clause(P),)


_deps = st.sampled_from([A, B, P, E, POL])


@given(st.lists(st.frozensets(_deps, max_size=3), max_size=4), st.frozensets(_deps), _deps)
def test_adding_a_clause_never_turns_an_unmet_requirement_into_a_met_one(clauses, valid, extra):
    base = requirement(*[clause(*c) for c in clauses])
    bigger = requirement(*[clause(*c) for c in clauses], clause(extra))
    chk = lambda d: d in valid
    if unmet_clauses(base, chk):
        assert unmet_clauses(bigger, chk)


@given(st.lists(st.frozensets(_deps, max_size=3), max_size=4), st.frozensets(_deps))
def test_unmet_is_empty_exactly_when_every_clause_has_a_valid_alternative(clauses, valid):
    r = requirement(*[clause(*c) for c in clauses])
    expected = all(any(d in valid for d in c) for c in clauses)
    assert (unmet_clauses(r, lambda d: d in valid) == ()) is expected
