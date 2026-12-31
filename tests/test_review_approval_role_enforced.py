"""The approval-role rule itself, called without a stand-in.

``_enforce_review_approval_role`` is what the ``/v1/execution/approve`` hook
uses to decide who may approve at a risk tier. Most route tests replace it so
they can exercise something else; this file pins the rule they replace.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi import HTTPException  # noqa: E402

import servers.api as api_mod  # noqa: E402

REVIEWERS = ["reviewer", "domain_expert", "senior_authority", "admin"]


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(api_mod, "_tenant_access_policy",
                        lambda tenant_id: {"reviewer_roles": REVIEWERS})

    def call(role: str, approval_role: str | None, decision: str = "approved") -> None:
        api_mod._enforce_review_approval_role(
            role=role, tenant_id="t", decision=decision,
            review_requirements={"approval_role": approval_role})

    return call


def test_a_reviewer_without_the_required_role_is_refused(enforce):
    with pytest.raises(HTTPException) as refused:
        enforce("reviewer", "senior_authority")
    assert refused.value.status_code == 403
    assert "senior_authority" in refused.value.detail


def test_the_required_role_is_admitted(enforce):
    enforce("senior_authority", "senior_authority")


@pytest.mark.parametrize("role", ["admin", "domain_expert"])
def test_no_other_role_stands_in_for_it(enforce, role):
    """Membership is exact: neither admin nor another reviewer role approves in its place."""
    with pytest.raises(HTTPException) as refused:
        enforce(role, "senior_authority")
    assert refused.value.status_code == 403


def test_admin_approves_where_the_profile_names_it(enforce):
    enforce("admin", "senior_authority,admin")


def test_the_required_role_is_compared_case_insensitively(enforce):
    enforce("senior_authority", " Senior_Authority ")


def test_a_role_outside_the_tenants_reviewer_roles_is_refused_first(enforce):
    with pytest.raises(HTTPException) as refused:
        enforce("operator", None)
    assert refused.value.status_code == 403


def test_any_reviewer_role_passes_where_the_profile_names_no_approval_role(enforce):
    enforce("reviewer", None)


def test_only_an_approval_is_subject_to_the_rule(enforce):
    enforce("operator", "senior_authority", decision="rejected")
