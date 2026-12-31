# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A later A2A link may not state more than the links before it.

A widened scope was already refused. A later expiry and a looser argument
condition were not: the request still had to satisfy every link, so nothing
was gained, but a chain that declares more than its parent verified. These
tests pin that such a chain is refused as declared, that a link which states
nothing inherits, and that a link's ``not_before`` is checked without skew.
"""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest

from remora.governance.a2a_envelope import (
    A2AGovernanceEnvelope,
    AgentIdentity,
    DelegationLink,
    RegisteredKey,
    sign_delegation_link,
)

KEY = b"test-a2a-attenuation-envelope-key"
AUDIENCE = "control-plane://operator-remora"
TOOL_CALL_HASH = "e" * 64
NOW = datetime.now(timezone.utc)
RES = "fs://local/logs/a"


def _at(seconds: float) -> str:
    return (NOW + timedelta(seconds=seconds)).isoformat()


def _verify(links: list[dict], *, arguments: dict | None = None, now: datetime | None = None):
    """Sign p0 -> p1 -> ... with one link per dict of DelegationLink fields."""
    registry: dict[str, RegisteredKey] = {}
    chain: list[DelegationLink] = []
    for i, fields in enumerate(links):
        key = f"attenuation-link-key-{i}".encode()
        registry[f"kid-{i}"] = RegisteredKey(key=key, principal=f"p{i}")
        link = DelegationLink(delegator=f"p{i}", delegatee=f"p{i + 1}",
                              scope=("pay",), issued_at=_at(-60), **fields)
        chain.append(sign_delegation_link(link, key=key, kid=f"kid-{i}",
                                          parent=chain[-1] if chain else None))
    envelope = A2AGovernanceEnvelope.issue(
        identity=AgentIdentity(agent_id=f"p{len(links)}", agent_version="1",
                               issuer_org="org", responsible_org="org"),
        delegation_chain=tuple(chain), requested_scope=("pay",),
        policy_version="v1", audience=AUDIENCE, tool_call_hash=TOOL_CALL_HASH,
        signing_key=KEY)
    return envelope.verify(
        signing_key=KEY, now=now or NOW, expected_audience=AUDIENCE,
        expected_tool_call_hash=TOOL_CALL_HASH, link_keys=registry,
        replay_guard=lambda _nonce: False, expected_roots={"p0"},
        actual_arguments=arguments)


# -- expiry ------------------------------------------------------------------


def test_a_link_that_outlives_its_parent_is_refused() -> None:
    result = _verify([{"expires_at": _at(100)}, {"expires_at": _at(200)}])
    assert result.failures == ("expiry_widened_at_link:1",)


def test_a_link_that_ends_with_or_before_its_parent_verifies() -> None:
    assert _verify([{"expires_at": _at(100)}, {"expires_at": _at(100)}]).valid
    assert _verify([{"expires_at": _at(100)}, {"expires_at": _at(50)}]).valid


def test_a_link_without_an_expiry_inherits_and_is_not_a_widening() -> None:
    assert _verify([{"expires_at": _at(100)}, {}]).valid
    assert _verify([{}, {"expires_at": _at(100)}]).valid


def test_the_bound_is_the_earliest_expiry_so_far_not_only_the_parents() -> None:
    result = _verify([{"expires_at": _at(100)}, {}, {"expires_at": _at(200)}])
    assert result.failures == ("expiry_widened_at_link:2",)


# -- argument conditions -----------------------------------------------------


@pytest.mark.parametrize(("parent", "child"), [
    ({"lte": 20}, {"lte": 22}),
    ({"lt": 20}, {"lt": 21}),
    ({"gte": 3}, {"gte": 2}),
    ({"gt": 3}, {"gt": 2}),
    ({"in": [1, 2]}, {"in": [1, 2, 3]}),
    ({"not_in": [1, 2]}, {"not_in": [1]}),
    ({"eq": 5}, {"eq": 6}),
])
def test_a_looser_condition_on_the_same_argument_is_refused(parent, child) -> None:
    result = _verify([{"conditions": ({**parent, "argument": "amount"},)},
                      {"conditions": ({**child, "argument": "amount"},)}],
                     arguments={"amount": 5})
    assert "condition_widened_at_link:1:amount" in result.failures


@pytest.mark.parametrize(("parent", "child"), [
    ({"lte": 20}, {"lte": 20}),
    ({"lte": 20}, {"lte": 10}),
    ({"gte": 3}, {"gte": 4}),
    ({"in": [4, 5, 6]}, {"in": [5]}),
    ({"not_in": [1]}, {"not_in": [1, 2]}),
    ({"eq": 5}, {"eq": 5}),
    ({"lte": 20}, {"gte": 1}),  # another operator narrows, whatever it says
])
def test_an_equal_or_tighter_condition_verifies(parent, child) -> None:
    result = _verify([{"conditions": ({**parent, "argument": "amount"},)},
                      {"conditions": ({**child, "argument": "amount"},)}],
                     arguments={"amount": 5})
    assert result.valid, result.failures


def test_a_wider_resource_pattern_is_refused() -> None:
    result = _verify(
        [{"conditions": ({"within": [RES, RES + "/*"], "argument": "path"},)},
         {"conditions": ({"within": ["fs://local/logs", "fs://local/logs/*"],
                          "argument": "path"},)}],
        arguments={"path": RES})
    assert result.failures == ("condition_widened_at_link:1:path",)


def test_a_narrower_resource_pattern_verifies() -> None:
    result = _verify(
        [{"conditions": ({"within": [RES, RES + "/*"], "argument": "path"},)},
         {"conditions": ({"within": [RES + "/q", RES + "/q/*"], "argument": "path"},)}],
        arguments={"path": RES + "/q"})
    assert result.valid, result.failures


def test_a_link_that_states_no_condition_inherits_the_earlier_ones() -> None:
    links = [{"conditions": ({"lte": 20, "argument": "amount"},)}, {}]
    assert _verify(links, arguments={"amount": 5}).valid
    assert _verify(links, arguments={"amount": 21}).failures == (
        "argument_outside_delegation:0:amount",)


def test_the_comparison_is_with_every_earlier_link() -> None:
    result = _verify([{"conditions": ({"lte": 16, "argument": "amount"},)},
                      {},
                      {"conditions": ({"lte": 17, "argument": "amount"},)}],
                     arguments={"amount": 5})
    assert result.failures == ("condition_widened_at_link:2:amount",)


def test_a_widening_is_reported_without_arguments_too() -> None:
    result = _verify([{"conditions": ({"lte": 20, "argument": "amount"},)},
                      {"conditions": ({"lte": 22, "argument": "amount"},)}])
    assert set(result.failures) == {"condition_widened_at_link:1:amount",
                                    "link_conditions_unchecked"}


# -- not before --------------------------------------------------------------


def test_a_link_is_refused_before_its_not_before_without_skew() -> None:
    result = _verify([{}, {"not_before": _at(3)}])
    assert result.failures == ("delegation_link_not_yet_valid:1",)


def test_a_link_verifies_from_its_not_before() -> None:
    assert _verify([{}, {"not_before": NOW.isoformat()}]).valid
    assert _verify([{}, {"not_before": _at(-5)}]).valid


def test_a_malformed_not_before_is_a_failure_not_an_exception() -> None:
    result = _verify([{}, {"not_before": "soon"}])
    assert result.failures == ("malformed_timestamp:delegation_link_not_before:1",)


def test_a_link_without_not_before_signs_the_bytes_it_signed_before() -> None:
    link = DelegationLink(delegator="a", delegatee="b", scope=("pay",), issued_at="t")
    assert b"not_before" not in link.signable_payload()
    stamped = DelegationLink(delegator="a", delegatee="b", scope=("pay",), issued_at="t",
                             not_before="t2")
    assert b'"not_before":"t2"' in stamped.signable_payload()


def test_not_before_survives_json_and_a_changed_one_breaks_the_link() -> None:
    key = b"nb-key"
    registry = {"kid-0": RegisteredKey(key=key, principal="p0")}
    link = sign_delegation_link(
        DelegationLink(delegator="p0", delegatee="p1", scope=("pay",),
                       issued_at=_at(-60), not_before=_at(30)), key=key, kid="kid-0")
    envelope = A2AGovernanceEnvelope.issue(
        identity=AgentIdentity(agent_id="p1", agent_version="1", issuer_org="org",
                               responsible_org="org"),
        delegation_chain=(link,), requested_scope=("pay",), policy_version="v1",
        audience=AUDIENCE, tool_call_hash=TOOL_CALL_HASH, signing_key=KEY)
    parsed = A2AGovernanceEnvelope.from_json(envelope.to_json())
    assert parsed.delegation_chain[0].not_before == link.not_before
    moved = envelope.to_json().replace(link.not_before, _at(-30))
    result = A2AGovernanceEnvelope.from_json(moved).verify(
        signing_key=KEY, now=NOW, expected_audience=AUDIENCE,
        expected_tool_call_hash=TOOL_CALL_HASH, link_keys=registry,
        replay_guard=lambda _nonce: False, expected_roots={"p0"})
    assert "link_signature_mismatch:0" in result.failures


# -- the signed bytes of a chain without not_before (review 2026-12-29) -------


def _one_link_envelope(**link_fields):
    key = b"attenuation-link-key-compat"
    link = sign_delegation_link(
        DelegationLink(delegator="p0", delegatee="p1", scope=("pay",),
                       issued_at=_at(-60), **link_fields), key=key, kid="kid-0")
    envelope = A2AGovernanceEnvelope.issue(
        identity=AgentIdentity(agent_id="p1", agent_version="1", issuer_org="org",
                               responsible_org="org"),
        delegation_chain=(link,), requested_scope=("pay",), policy_version="v1",
        audience=AUDIENCE, tool_call_hash=TOOL_CALL_HASH, signing_key=KEY)

    def verify(e):
        return e.verify(signing_key=KEY, now=NOW, expected_audience=AUDIENCE,
                        expected_tool_call_hash=TOOL_CALL_HASH,
                        link_keys={"kid-0": RegisteredKey(key=key, principal="p0")},
                        replay_guard=lambda _nonce: False, expected_roots={"p0"})
    return envelope, verify


def test_an_absent_not_before_is_not_in_the_signed_bytes() -> None:
    envelope, verify = _one_link_envelope()
    assert b"not_before" not in envelope._signable_payload()
    assert "not_before" not in envelope.to_json()
    assert verify(envelope).valid
    stated, verify = _one_link_envelope(not_before=_at(-30))
    assert b"not_before" in stated._signable_payload() and verify(stated).valid


def test_an_envelope_signed_before_the_field_existed_verifies() -> None:
    envelope, verify = _one_link_envelope()
    old = json.loads(envelope.to_json())
    for name in ("signature", "is_signed", "display_name"):
        old.pop(name, None)
    old["delegation_chain"][0].pop("not_before", None)
    payload = json.dumps(old, sort_keys=True, separators=(",", ":")).encode()
    signature = hmac.new(KEY, payload, hashlib.sha256).hexdigest()
    wire = {**old, "signature": signature, "is_signed": True}
    assert verify(A2AGovernanceEnvelope.from_json(json.dumps(wire))).valid


# -- text that is not ASCII is a mismatch, not an exception --------------------


@pytest.mark.parametrize("text", ["\u00e9" * 64, "\ud800"])
def test_non_ascii_signatures_and_digests_are_refused(text) -> None:
    envelope, verify = _one_link_envelope()
    wire = json.loads(envelope.to_json())
    for name, failure in (("signature", "signature_mismatch"),
                          ("tool_call_hash", "tool_call_binding_mismatch")):
        result = verify(A2AGovernanceEnvelope.from_json(json.dumps({**wire, name: text})))
        assert not result.valid and failure in result.failures
    forged = json.loads(envelope.to_json())
    forged["delegation_chain"][0]["signature"] = text
    assert not verify(A2AGovernanceEnvelope.from_json(json.dumps(forged))).valid
    first = envelope.delegation_chain[0]
    second = DelegationLink(delegator="p1", delegatee="p2", scope=("pay",), issued_at=_at(-60),
                            parent_digest=text)
    chained = dataclasses.replace(envelope, delegation_chain=(first, second))
    assert "parent_mismatch_at_link:1" in verify(chained).failures
