# SPDX-License-Identifier: BUSL-1.1
from dataclasses import replace
from datetime import timedelta

import pytest

from remora.governance.action_binding import CappedApproval
from remora.governance.quorum import QuorumVote, Vote
from remora.governance.site_review import SiteMandate, SiteReview
from remora.policy.combining import Applicability, Effect, Rule
from tests import test_ws7_server_path as ws7

client = ws7.client


def current(subject, now):
    return SiteReview(
        subject, now + timedelta(seconds=30),
        (Rule("local", Effect.PERMIT, Applicability.YES),),
        (QuorumVote("reviewer", Vote.APPROVE, now, "operator"),),
        1, timedelta(minutes=1), "operator", "plant", 1,
        (CappedApproval(subject.tool, "plant", 1),),
    )


@pytest.mark.parametrize("change,expected", [
    (lambda x: x, None),
    (lambda x: replace(x, votes=()), "site_quorum_refused"),
    (lambda x: replace(x, approvals=()), "site_coverage_refused"),
    (lambda x: replace(x, rules=()), "site_policy_refused"),
    (lambda x: replace(x, expires=x.expires-timedelta(seconds=30)), "site_review_stale"),
    (lambda x: replace(x, subject=replace(x.subject, tenant="other")), "site_review_stale"),
    (lambda x: replace(x, mandate=SiteMandate((), (), "read", {}, {})), "site_mandate_refused"),
])
def test_site_review_at_dispatch(client, monkeypatch, change, expected):
    monkeypatch.setenv("REMORA_SITE_REVIEW", "required")
    monkeypatch.setattr(ws7._mod(), "site_review_provider", lambda s, t: change(current(s, t)))
    result = ws7._execute(client)
    assert result["executed"] is (expected is None)
    if expected:
        assert result["refusal_reason"] == expected


@pytest.mark.parametrize("mode", ["required", "unknown"])
def test_no_provider(client, monkeypatch, mode):
    monkeypatch.setenv("REMORA_SITE_REVIEW", mode)
    assert ws7._execute(client)["refusal_reason"] == "site_review_unavailable"


def test_a_provider_that_raises_refuses(client, monkeypatch):
    def broken(subject, now):
        raise RuntimeError("site store down")

    monkeypatch.setenv("REMORA_SITE_REVIEW", "required")
    monkeypatch.setattr(ws7._mod(), "site_review_provider", broken)
    assert ws7._execute(client)["refusal_reason"] == "site_review_unavailable"


@pytest.mark.parametrize("mode", [None, "off", " OFF ", ""])
def test_off_never_asks_the_provider(client, monkeypatch, mode):
    def never(subject, now):
        raise AssertionError("provider called while site review is off")

    if mode is None:
        monkeypatch.delenv("REMORA_SITE_REVIEW", raising=False)
    else:
        monkeypatch.setenv("REMORA_SITE_REVIEW", mode)
    monkeypatch.setattr(ws7._mod(), "site_review_provider", never)
    assert ws7._execute(client)["executed"] is True


def test_the_subject_is_the_proposer_when_someone_else_dispatches(client, monkeypatch):
    """Review path: a reviewer dispatches the proposer's call. The proposer's own
    vote must not satisfy the site quorum."""
    from datetime import UTC, datetime

    mod = ws7._mod()
    seen = []

    def proposer_only(subject, now):
        seen.append(subject)
        snapshot = current(subject, now)
        return replace(snapshot, votes=(QuorumVote("agent-1", Vote.APPROVE, now, "operator"),))

    monkeypatch.setenv("REMORA_SITE_REVIEW", "required")
    monkeypatch.setattr(mod, "site_review_provider", proposer_only)
    result = mod._with_flow_principal("agent-1", lambda: mod._dispatch_under_lease(
        tenant="acme", principal="reviewer-1",
        tool_call=mod.ToolCallRequest(**ws7.READ), semantic={},
        now=datetime.now(UTC), proposal_id="p-review-1",
    ))
    assert [s.principal for s in seen] == ["agent-1"]
    assert (result["executed"], result["refusal_reason"]) == (False, "site_quorum_refused")
