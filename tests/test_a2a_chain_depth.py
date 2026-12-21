# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A2A delegation chains are bounded in depth.

Every link of a chain may be signed, bound to its parent and narrowing, and
the chain could still be re-delegated without end: ``verify`` counted nothing.
The capability path already caps re-delegation
(``remora.capabilities.delegation.MAX_DELEGATION_DEPTH``); these tests pin the
same bound on the A2A path, and the verifier's own tighter one.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from remora.capabilities.delegation import MAX_DELEGATION_DEPTH
from remora.governance.a2a_envelope import (
    A2AGovernanceEnvelope,
    AgentIdentity,
    DelegationLink,
    RegisteredKey,
    sign_delegation_link,
)

KEY = b"test-a2a-depth-envelope-key"
AUDIENCE = "control-plane://operator-remora"
TOOL_CALL_HASH = "d" * 64
MAX_LINKS = A2AGovernanceEnvelope.MAX_CHAIN_DEPTH


def _envelope(links: int) -> tuple[A2AGovernanceEnvelope, dict[str, RegisteredKey]]:
    """A chain p0 -> p1 -> ... of *links* signed, parent-bound links."""
    now = datetime.now(timezone.utc).isoformat()
    registry: dict[str, RegisteredKey] = {}
    chain: list[DelegationLink] = []
    for i in range(links):
        key = f"depth-link-key-{i}".encode()
        registry[f"kid-{i}"] = RegisteredKey(key=key, principal=f"p{i}")
        link = DelegationLink(delegator=f"p{i}", delegatee=f"p{i + 1}",
                              scope=("workorder:read",), issued_at=now)
        chain.append(sign_delegation_link(link, key=key, kid=f"kid-{i}",
                                          parent=chain[-1] if chain else None))
    envelope = A2AGovernanceEnvelope.issue(
        identity=AgentIdentity(agent_id=f"p{links}", agent_version="1",
                               issuer_org="operator-coe",
                               responsible_org="operator-asset-team"),
        delegation_chain=tuple(chain),
        requested_scope=("workorder:read",),
        policy_version="RemoraDecisionEngine-v3",
        audience=AUDIENCE,
        tool_call_hash=TOOL_CALL_HASH,
        signing_key=KEY,
    )
    return envelope, registry


def _verify(envelope: A2AGovernanceEnvelope, registry: dict[str, RegisteredKey], **extra):
    return envelope.verify(
        signing_key=KEY,
        expected_audience=AUDIENCE,
        expected_tool_call_hash=TOOL_CALL_HASH,
        link_keys=registry,
        replay_guard=lambda _nonce: False,
        expected_roots={"p0"},
        **extra,
    )


def test_the_bound_is_the_root_grant_plus_the_capability_paths_hops() -> None:
    assert MAX_LINKS == 1 + MAX_DELEGATION_DEPTH


def test_a_chain_at_the_bound_verifies() -> None:
    envelope, registry = _envelope(MAX_LINKS)
    result = _verify(envelope, registry)
    assert result.valid, result.failures


def test_a_chain_past_the_bound_is_refused_though_every_link_is_valid() -> None:
    envelope, registry = _envelope(MAX_LINKS + 1)
    result = _verify(envelope, registry)
    assert not result.valid
    assert result.failures == (f"delegation_chain_too_deep:{MAX_LINKS + 1}>{MAX_LINKS}",)


def test_the_verifier_can_set_a_tighter_bound() -> None:
    envelope, registry = _envelope(4)
    assert _verify(envelope, registry, max_chain_depth=4).valid
    result = _verify(envelope, registry, max_chain_depth=3)
    assert result.failures == ("delegation_chain_too_deep:4>3",)


def test_the_verifier_cannot_raise_the_bound() -> None:
    envelope, registry = _envelope(MAX_LINKS + 1)
    result = _verify(envelope, registry, max_chain_depth=MAX_LINKS + 10)
    assert result.failures == (f"delegation_chain_too_deep:{MAX_LINKS + 1}>{MAX_LINKS}",)


def test_the_bound_holds_outside_strict_mode() -> None:
    envelope, _registry = _envelope(MAX_LINKS + 1)
    result = envelope.verify(signing_key=KEY, strict=False)
    assert f"delegation_chain_too_deep:{MAX_LINKS + 1}>{MAX_LINKS}" in result.failures


@pytest.mark.parametrize("bad", [0, -1, True, 2.0, "3"])
def test_a_bound_that_is_not_a_positive_integer_is_an_error(bad: object) -> None:
    envelope, registry = _envelope(2)
    with pytest.raises((TypeError, ValueError)):
        _verify(envelope, registry, max_chain_depth=bad)
