# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The environment a call is judged under is the one it is signed and run under.

Two defects of the security review of 2026-12-21. (1) A bounded write whose
tool declared no environment was accepted without a person when the caller wrote
``staging`` and not when it wrote ``prod``; the tool never sees the word.
(2) The decision used the declared environment while the capability check, the
lease and the ``assessed`` event used the caller's, so an agent granted a tool
only in staging ran it although the deployment declares the tool production.
"""
from __future__ import annotations

import json
import sys
import types

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from tests.test_bounded_write_accept_api import (  # noqa: E402
    _assess,
    _call,
    _entry,
    _host,
    _metadata,
    _policy,
    _redeem,
    _specs,
    ran,
)
from tests.test_toolspec_execution_wiring import _client  # noqa: E402

TOOL = "update_work_order"


@pytest.fixture(autouse=True)
def _fresh_metadata_cache():
    from remora.toolcall.deployment_registry import reset_deployment_tool_metadata

    reset_deployment_tool_metadata()
    yield
    reset_deployment_tool_metadata()


def _bounded_host(monkeypatch, tmp_path, declared: str | None, **host):
    from remora.toolcall.deployment_registry import reset_deployment_tool_metadata

    client = _host(monkeypatch, tmp_path, policy=_policy(), **host)
    entry = _entry()
    entry.pop("target_environment")
    if declared:
        entry["target_environment"] = declared
    monkeypatch.setenv("REMORA_TOOL_METADATA_FILE",
                       str(_metadata(tmp_path, run_fan_minutes=entry, start_fan=_entry())))
    reset_deployment_tool_metadata()
    return client


@pytest.mark.parametrize("target", ["staging", "dev", "prod"])
def test_an_environment_only_the_caller_named_does_not_bound_a_write(
        monkeypatch, tmp_path, target):
    specs = [{**s, "allowed_targets": ["prod", "staging", "dev"]} for s in _specs()]
    client = _bounded_host(monkeypatch, tmp_path, None, specs=specs)
    answer = _assess(client, _call(target=target))
    assert "bounded_write_accept" not in answer["reasons"]
    assert answer["decision"] != "accept"
    assert "execution_token" not in answer
    assert ran(tmp_path) == []


def test_a_declared_environment_still_bounds_a_write(monkeypatch, tmp_path):
    client = _bounded_host(monkeypatch, tmp_path, "staging")
    call = _call(target="staging")
    answer = _assess(client, call)
    assert answer["reasons"] == ["bounded_write_accept"]
    assert _redeem(client, answer, call)["tool_execution"]["executed"] is True


def test_a_spec_that_allows_no_production_target_is_a_declaration(monkeypatch, tmp_path):
    specs = [{**s, "allowed_targets": ["staging"]} for s in _specs()]
    client = _bounded_host(monkeypatch, tmp_path, None, specs=specs)
    assert _assess(client, _call(target="staging"))["reasons"] == ["bounded_write_accept"]


@pytest.mark.parametrize(("declared", "requested", "effective"), [
    ("prod", "staging", "prod"),
    ("prod", "live", "prod"),
    ("staging", "dev", "staging"),
    ("staging", "prod", "prod"),
    (None, "Staging", "staging"),
])
def test_the_bound_call_carries_the_effective_environment(
        monkeypatch, declared, requested, effective):
    import servers.execution_api as exec_mod
    from servers.execution_contracts import ToolCallRequest

    entry = {"target_environment": declared} if declared else {}
    monkeypatch.setattr(exec_mod, "resolve_tool_metadata", lambda name: (entry, True))
    call = ToolCallRequest(tool_name=TOOL, arguments={"id": "W1"}, target_environment=requested)
    bound = exec_mod._bind_target_environment(call)
    assert bound.target_environment == effective
    assert exec_mod._bind_target_environment(bound) is bound
    assert bound.model_dump(exclude={"target_environment"}) == \
        call.model_dump(exclude={"target_environment"})
    untyped = types.SimpleNamespace(tool_name=TOOL, arguments={}, target_environment=requested)
    assert exec_mod._bind_target_environment(untyped).target_environment == effective
    assert untyped.target_environment == requested


@pytest.fixture
def host(monkeypatch, tmp_path):
    """``update_work_order`` declared production by REMORA's own registry."""
    import servers.api as api_mod
    import servers.execution_api as exec_mod

    def build(environments: dict[str, list[str]]):
        monkeypatch.delenv("REMORA_TOOL_METADATA_FILE", raising=False)
        policy = {"policy_version": "1", "registry_version": "1",
                  "registry": {TOOL: sorted(environments)},
                  "principals": {"agent-1": [TOOL]}, "tasks": {"m": [TOOL]},
                  "tenants": {"acme": [TOOL]}, "environments": environments}
        path = tmp_path / "capabilities.json"
        path.write_text(json.dumps(policy), encoding="utf-8")
        monkeypatch.setenv("REMORA_CAPABILITY_POLICY_FILE", str(path))
        client = _client(monkeypatch, tmp_path)
        monkeypatch.setattr(exec_mod, "_CAPABILITY_RESOLVER", None)
        who = ["agent-1"]
        monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: who[0])
        seen: list[dict] = []

        def tool(arguments):
            seen.append(arguments)
            return {"ok": 1}

        module = types.ModuleType("environment_binding_registry")
        module.register_tools = lambda register: register(TOOL, tool)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        monkeypatch.setenv("REMORA_TOOL_REGISTRY_MODULE", module.__name__)
        exec_mod._reset_tool_dispatcher()
        return client, who, seen

    yield build
    exec_mod._CAPABILITY_RESOLVER = None
    exec_mod._reset_tool_dispatcher()


def _proposal(target: str) -> dict:
    return {"tool_name": TOOL, "arguments": {"id": "W1"}, "target_environment": target,
            "task_type": "m", "context_id": "c1", "task_id": "t1"}


def test_a_staging_grant_does_not_reach_a_production_tool(host):
    client, _who, _seen = host({"staging": [TOOL], "dev": [TOOL]})
    for target in ("prod", "staging", "dev"):
        answer = client.post("/v1/execution/assess", json=_proposal(target)).json()
        assert answer["capability"]["refusal"] == "capability_not_allowed", target
        assert "review_item_id" not in answer or answer["decision"] != "accept"


def test_the_record_and_the_dispatched_hash_name_the_same_environment(host):
    import servers.execution_api as exec_mod
    from remora.policy.observation import canonical_tool_call_hash

    client, who, seen = host({"prod": [TOOL]})
    answer = client.post("/v1/execution/assess", json=_proposal("staging")).json()
    assessed = [e.payload for e in exec_mod._CHAIN.entries("acme")
                if e.payload.get("event") == "assessed"][-1]
    assert assessed["target_environment"] == "prod"
    assert answer["tool_call_hash"] == canonical_tool_call_hash(
        name=TOOL, arguments={"id": "W1"}, tenant="acme", target=assessed["target_environment"])

    who[0] = "boss"
    item = answer["review_item_id"]
    assert client.post("/v1/execution/approve", json={"item_id": item}).status_code == 200
    who[0] = "agent-1"
    done = client.post("/v1/execution/execute",
                       json={"item_id": item, "tool_call": _proposal("staging")})
    assert done.status_code == 200, done.text
    assert done.json()["tool_execution"]["executed"] is True
    assert seen == [{"id": "W1"}]
