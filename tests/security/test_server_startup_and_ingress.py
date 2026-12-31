# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Regression tests for the review of the API server's start-up and ingress.

Start-up cases run ``import servers.api`` in a fresh interpreter, because the
checks under test run at import and must stop the process there.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from remora.governance.tenant_chain import TenantAuditChain  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]


def _clean_env(**settings: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("REMORA_")}
    env.update(PYTHONPATH=str(_REPO), PYTHONDONTWRITEBYTECODE="1", **settings)
    return env


def _python(code: str, cwd: Path, **settings: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], env=_clean_env(**settings), cwd=cwd,
                          capture_output=True, text=True, timeout=120)


def _start(cwd: Path, **settings: str) -> subprocess.CompletedProcess[str]:
    return _python("import servers.api; print('STARTED')", cwd, **settings)


def _production(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """A complete production configuration that starts."""
    return {
        "REMORA_ENV": "production",
        "REMORA_ENABLED_SURFACES": "execution",
        "REMORA_API_BEARER_TOKEN": secrets.token_hex(20),
        "REMORA_API_TOKENS": json.dumps(
            {"op-token": {"tenant": "acme", "role": "operator", "actor_id": "alice"}}),
        "REMORA_CONTROL_PLANE_DB": str(tmp_path / "cp.db"),
        "REMORA_CHAIN_DB": str(tmp_path / "chain.db"),
        "REMORA_ACCEPT_EPHEMERAL_STATE": "grants-become-replayable",
        "REMORA_PDP_SIGNING_KEY": secrets.token_hex(32),
        "REMORA_LEASE_SIGNING_KEY": secrets.token_hex(32),
        "REMORA_ENVELOPE_SIGNING_KEY": secrets.token_hex(32),
        **overrides,
    }


def test_the_production_configuration_these_tests_vary_starts(tmp_path):
    started = _start(tmp_path, **_production(tmp_path))
    assert started.returncode == 0, started.stderr[-2000:]


# ---------------------------------------------------------------------------
# A proxy prefix (ASGI root_path) must not switch a path rule off
# ---------------------------------------------------------------------------

_CALLERS = {"operator": ("operator", "alice"), "admin": ("admin", "carol")}


@pytest.fixture()
def api(monkeypatch, tmp_path):
    """The real app on a SQLite state file, with the real capability check."""
    monkeypatch.setenv("REMORA_ENV", "development")
    for name in ("REMORA_PG_DSN", "REMORA_STATE_ENDPOINT", "REMORA_WS1_ADMISSION",
                 "REMORA_FLOW_CONTROL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REMORA_CHAIN_DB", str(tmp_path / "state.db"))

    import servers.api as api_mod
    import servers.execution_api as exec_mod

    def caller(request):
        return _CALLERS[request.headers.get("X-Test-Caller", "operator")]

    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", caller(request)[0]))
    monkeypatch.setattr(api_mod, "_authenticated_principal", lambda request: caller(request)[1])
    monkeypatch.setattr(api_mod, "_rate_limiter", api_mod._InMemoryRateLimiter())
    monkeypatch.setattr(exec_mod, "_CHAIN", TenantAuditChain())
    monkeypatch.setattr(exec_mod, "_STOP_EPOCHS", None)
    # Put back afterwards: a principal revoked here stays revoked in the queue.
    monkeypatch.setattr(exec_mod, "_QUEUES", {})
    monkeypatch.setattr(exec_mod, "_ITEM_TENANT", {})
    exec_mod._reset_outbox()
    yield api_mod
    exec_mod._reset_outbox()


_DUPLICATE = '{"tool_call":{"tool_name":"a","tool_name":"b","arguments":{}}}'


@pytest.mark.parametrize("root_path,prefix", [
    ("", ""), ("/remora", "/remora"),
    # A proxy that strips the prefix and still announces it.
    ("/remora", ""),
])
@pytest.mark.parametrize("route", ["/v1/execution/assess", "/v1/assess"])
def test_strict_json_admission_applies_behind_a_proxy_prefix(api, root_path, prefix, route):
    client = TestClient(api.app, root_path=root_path)
    response = client.post(prefix + route, content=_DUPLICATE,
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "json_duplicate_member"


def test_a_proxy_prefix_does_not_move_the_stop_switch_to_the_tenant_budget(api, monkeypatch):
    monkeypatch.setenv("REMORA_EXECUTION_RATE_LIMIT_PER_MIN", "2")
    client = TestClient(api.app, root_path="/remora")
    call = {"tool_name": "lookup", "arguments": {}}
    statuses = [client.post("/remora/v1/execution/assess", json=call).status_code
                for _ in range(4)]
    assert statuses[-1] == 429, statuses        # the tenant's working budget is spent
    stopped = client.post("/remora/v1/execution/stop", json={"reason": "flooding"},
                          headers={"X-Test-Caller": "admin"})
    assert stopped.status_code == 200, stopped.text


# ---------------------------------------------------------------------------
# The token table (REMORA_API_TOKENS)
# ---------------------------------------------------------------------------

_SECRET = "sk-live-do-not-print-me"


@pytest.mark.parametrize("table", [
    {"ok-token-value": {"tenant": "acme", "role": "admin"},
     _SECRET: {"tenant": "acme", "role": "opperator"}},
    {_SECRET: {"tenant": "", "role": "operator"}},
    {_SECRET: _SECRET},
    {_SECRET: {"tenant": "acme", "role": _SECRET}},
    [_SECRET],
])
def test_a_refused_token_table_does_not_print_a_token(tmp_path, table):
    refused = _start(tmp_path, REMORA_API_TOKENS=json.dumps(table))
    assert refused.returncode != 0
    assert "REMORA_API_TOKENS" in refused.stderr
    assert _SECRET not in refused.stderr + refused.stdout
    assert "ok-token-value" not in refused.stderr + refused.stdout


def test_a_refused_token_table_names_the_entry_by_position(tmp_path):
    refused = _start(tmp_path, REMORA_API_TOKENS=json.dumps({
        "one": {"tenant": "acme", "role": "admin"},
        "two": {"tenant": "acme", "role": "opperator"}}))
    assert "entry 2" in refused.stderr and "'role'" in refused.stderr


@pytest.mark.parametrize("settings", [
    {"REMORA_ENV": "development", "REMORA_API_BEARER_TOKEN": "shared"},
    {"REMORA_ENV": "production"},
])
def test_a_token_table_that_names_no_credential_refuses_startup(tmp_path, settings):
    """An empty table is falsy, and so selected single-token mode, where the
    tenant and role come from request headers."""
    if settings["REMORA_ENV"] == "production":
        settings = _production(tmp_path)
    refused = _start(tmp_path, **{**settings, "REMORA_API_TOKENS": "{}"})
    assert refused.returncode != 0, refused.stdout
    assert "names no credential" in refused.stderr


def test_a_strict_profile_refuses_a_token_table_that_names_no_credential(tmp_path):
    code = (
        "import os, shlex\n"
        "from pathlib import Path\n"
        "from remora.scaffold import init_review\n"
        "root = Path('.remora')\n"
        "init_review(root)\n"
        "for line in (root / 'authority.env').read_text().splitlines():\n"
        "    if line.startswith('export '):\n"
        "        name, _, value = line[7:].partition('=')\n"
        "        os.environ[name] = shlex.split(value)[0]\n"
        "import sys; sys.path.insert(0, str(root.resolve()))\n"
        "if os.environ.pop('EMPTY', ''): os.environ['REMORA_API_TOKENS'] = '{}'\n"
        "import servers.api; print('STARTED')\n")
    control = _python(code, tmp_path)
    assert "STARTED" in control.stdout, control.stderr[-2000:]
    (tmp_path / "second").mkdir()
    refused = _python(code, tmp_path / "second", EMPTY="1")
    assert refused.returncode != 0, refused.stdout
    assert "names no credential" in refused.stderr


_GOOD = '{"tenant": "acme", "role": "operator", "actor_id": "alice"}'


@pytest.mark.parametrize("table,field", [
    ('{"t": {"tenant": null, "role": "operator"}}', "'tenant'"),
    ('{"t": {"tenant": ["acme"], "role": "operator"}}', "'tenant'"),
    ('{"t": {"tenant": 7, "role": "operator"}}', "'tenant'"),
    ('{"t": {"role": "operator"}}', "'tenant'"),
    ('{"t": {"tenant": "acme", "role": null}}', "'role'"),
    ('{"t": {"tenant": "acme", "role": "operator", "actor_id": null}}', "'actor_id'"),
    ('{"t": {"tenant": "acme", "role": "operator", "actor_id": 12}}', "'actor_id'"),
    ('{"t": {"tenant": "acme", "role": "operator", "actor_id": "  "}}', "'actor_id'"),
    # A misspelt member was ignored, and with it the identity separation of
    # duties compares.
    ('{"t": {"tenant": "acme", "role": "operator", "actorId": "alice"}}', "other than"),
    # The last of two members won, silently.
    ('{"t": ' + _GOOD + ', "t": {"tenant": "other", "role": "admin"}}', "more than once"),
    ('{"t": {"tenant": "acme", "tenant": "other", "role": "operator"}}', "more than once"),
])
def test_a_token_table_entry_of_the_wrong_shape_refuses_startup(monkeypatch, table, field):
    import servers.api as api_mod

    monkeypatch.setattr(api_mod, "_TOKEN_ACTOR_IDS", {})
    monkeypatch.setenv("REMORA_API_TOKENS", table)
    with pytest.raises(RuntimeError, match="REMORA_API_TOKENS") as refused:
        api_mod._load_token_table()
    assert field in str(refused.value)


def test_a_documented_token_table_still_loads(monkeypatch):
    import servers.api as api_mod

    monkeypatch.setattr(api_mod, "_TOKEN_ACTOR_IDS", {})
    monkeypatch.setenv("REMORA_API_TOKENS", json.dumps({
        "a": {"tenant": " acme ", "role": "Operator", "actor_id": " alice "},
        "b": {"tenant": "other", "role": "viewer"}}))
    assert api_mod._load_token_table() == {"a": ("acme", "operator"), "b": ("other", "viewer")}
    assert api_mod._TOKEN_ACTOR_IDS == {"a": "alice"}


# ---------------------------------------------------------------------------
# Boolean security settings
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("premise,name", [
    ("mandatory_limits", "REMORA_REQUIRE_LIMITS"),
    ("idempotency_contract_for_mutating_tools", "REMORA_REQUIRE_IDEMPOTENCY"),
])
def test_a_manifest_premise_does_not_hold_for_a_flag_set_to_off(monkeypatch, premise, name):
    from remora.governance.capability_activation import FLAG_AGREEMENTS, PREMISES

    monkeypatch.setenv(name, "0")
    assert PREMISES[premise].check() is False
    assert not any(a.check() for a in FLAG_AGREEMENTS if a.flag == name)
    monkeypatch.setenv(name, "1")
    assert PREMISES[premise].check() is True


_REQUIREMENT_FLAGS = [
    "REMORA_REQUIRE_LIMITS", "REMORA_REQUIRE_IDEMPOTENCY", "REMORA_REQUIRE_CAPABILITY_SET",
    "REMORA_REQUIRE_TASK_IDENTITY", "REMORA_REQUIRE_EXECUTION_CONTEXT",
    "REMORA_REQUIRE_DISTINCT_APPROVER", "REMORA_FLOW_CONTROL", "REMORA_ENVELOPE_V3_REQUIRED",
    "REMORA_CAM_REQUIRED",
]


@pytest.mark.parametrize("name", _REQUIREMENT_FLAGS)
def test_a_requirement_flag_that_is_neither_on_nor_off_refuses_startup(tmp_path, name):
    refused = _start(tmp_path, **{name: "ture"})
    assert refused.returncode != 0, f"{name}=ture started"
    assert name in refused.stderr


@pytest.mark.parametrize("name", ["REMORA_EVIDENCE_RESOLUTION", "REMORA_AUTHORITY_DEPENDENCIES"])
@pytest.mark.parametrize("value", ["1", "requierd"])
def test_an_unknown_mode_of_an_opt_in_gate_refuses_startup(tmp_path, name, value):
    refused = _start(tmp_path, **{name: value})
    assert refused.returncode != 0, f"{name}={value} started"
    assert name in refused.stderr


@pytest.mark.parametrize("value", ["", " ", "0", "false", "no", "OFF"])
def test_every_spelling_of_off_still_starts(tmp_path, value):
    started = _start(tmp_path, **dict.fromkeys(_REQUIREMENT_FLAGS, value),
                     REMORA_EVIDENCE_RESOLUTION=value, REMORA_AUTHORITY_DEPENDENCIES=value)
    assert started.returncode == 0, started.stderr[-1500:]


@pytest.mark.parametrize("name", ["REMORA_FLOW_CONTROL", "REMORA_CAM_REQUIRED"])
def test_a_flag_documented_as_1_does_not_read_true_as_off(tmp_path, name):
    """``true`` left both off without a word."""
    refused = _start(tmp_path, **{name: "true"})
    assert refused.returncode != 0, f"{name}=true started"
    assert name in refused.stderr


# ---------------------------------------------------------------------------
# Rate limits
# ---------------------------------------------------------------------------

def test_a_negative_rate_limit_does_not_disable_the_limiter(monkeypatch):
    import servers.api as api_mod

    limiter = api_mod._InMemoryRateLimiter()
    monkeypatch.setenv("REMORA_ASSESS_RATE_LIMIT_PER_MIN", "-1")
    assert [limiter.is_allowed("t", default=2) for _ in range(3)] == [True, True, False]
    # 0 is the documented way to switch it off.
    monkeypatch.setenv("REMORA_ASSESS_RATE_LIMIT_PER_MIN", "0")
    assert all(limiter.is_allowed("t", default=2) for _ in range(5))


# ---------------------------------------------------------------------------
# The control-plane store
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("settings", [
    {"REMORA_CONTROL_PLANE_DB": ":memory:"},
    {"REMORA_CONTROL_PLANE_DB": "file:cp?mode=memory&cache=shared"},
    {"REMORA_CONTROL_PLANE_DSN": "sqlite:"},
    {"REMORA_CONTROL_PLANE_DSN": "sqlite:///:memory:"},
])
def test_an_in_memory_control_plane_is_not_durable(tmp_path, settings):
    production = _production(tmp_path)
    del production["REMORA_CONTROL_PLANE_DB"]
    refused = _start(tmp_path, **production, **settings)
    assert refused.returncode != 0, refused.stdout
    assert "in-memory" in refused.stderr
    # Development keeps running, and says what it runs on.
    dev = _python("import servers.api as a; print(a._CONTROL_PLANE_BACKEND, "
                  "a._CONTROL_PLANE_DURABLE)", tmp_path, **settings)
    assert dev.stdout.strip() == "in_memory_fallback False", dev.stderr[-1500:]


# ---------------------------------------------------------------------------
# /v1/rerun
# ---------------------------------------------------------------------------

@pytest.fixture()
def rerun_api(monkeypatch):
    import servers.api as api_mod

    monkeypatch.setenv("REMORA_ENV", "development")
    monkeypatch.setattr(api_mod, "_authenticate", lambda request: ("acme", "operator"))
    monkeypatch.setattr(api_mod, "_rate_limiter", api_mod._InMemoryRateLimiter())
    seen: list[dict] = []
    make = api_mod._make_engine

    def engine():
        built = make()
        run = built.run

        def recorded(**kwargs):
            seen.append(kwargs)
            return run(**kwargs)

        monkeypatch.setattr(built, "run", recorded)
        return built

    monkeypatch.setattr(api_mod, "_make_engine", engine)
    return TestClient(api_mod.app, raise_server_exceptions=False), seen


@pytest.mark.parametrize("labels", [
    {}, {"risk_tier": "low"},
    {"risk_tier": "high", "action_type": "read", "domain": "it", "target_environment": "prod"},
])
def test_a_rerun_replays_the_labels_the_first_run_had(rerun_api, labels):
    """An absent label is stored as ``unspecified``. The rerun sent that text
    back as the label: a 500 for the risk tier, another input for the rest."""
    client, seen = rerun_api
    first = client.post("/v1/assess", json={"question": "Close the ticket?", **labels})
    assert first.status_code == 200, first.text
    again = client.post("/v1/rerun", json={"request_id": first.json()["request_id"]})
    assert again.status_code == 200, again.text
    names = ("domain", "risk_tier", "action_type", "target_environment")
    assert [seen[1][n] for n in names] == [seen[0][n] for n in names]


def test_a_rerun_draws_on_the_assess_budget(rerun_api, monkeypatch):
    """It runs the same oracles, and had no limit at all."""
    client, seen = rerun_api
    monkeypatch.setenv("REMORA_ASSESS_RATE_LIMIT_PER_MIN", "3")
    first = client.post("/v1/assess", json={"question": "Close it?", "risk_tier": "low"})
    body = {"request_id": first.json()["request_id"]}
    statuses = [client.post("/v1/rerun", json=body).status_code for _ in range(4)]
    assert statuses == [200, 200, 429, 429]
    assert len(seen) == 3
    refused = client.post("/v1/assess", json={"question": "Close it?", "risk_tier": "low"})
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "60"


# ---------------------------------------------------------------------------
# Text that cannot be encoded, on the governance routes
# ---------------------------------------------------------------------------

_LONE = "\\ud800"


@pytest.mark.parametrize("path,body", [
    ("/v1/review", '{"request_id":"ID","reviewer_id":"x","decision":"rejected","reason":"no %s"}'),
    # The 422 for another member echoes the body, and could not be sent either.
    ("/v1/review", '{"request_id":"ID","reviewer_id":"x","decision":"zz","reason":"no %s"}'),
    ("/v1/evidence", '{"request_id":"ID","evidence_type":"%s","payload":{}}'),
    ("/v1/evidence", '{"request_id":"ID","evidence_type":"log","payload":{"a":["%s"]}}'),
    ("/v1/follow-up", '{"request_id":"ID","follow_up_type":"incident","payload":{"%s":1}}'),
    ("/v1/rerun", '{"request_id":"ID-%s"}'),
])
def test_an_unpaired_surrogate_is_refused_not_a_500(api, path, body):
    client = TestClient(api.app, raise_server_exceptions=False)
    sent = body.replace("ID", "request-1234") % _LONE
    refused = client.post(path, content=sent, headers={"Content-Type": "application/json"})
    assert refused.status_code == 400, refused.text
    assert refused.json()["code"] == "json_unpaired_surrogate"


@pytest.mark.parametrize("body,code", [
    ('{"request_id":"request-1234","evidence_type":"log","payload":{"a":[NaN]}}', "json_non_finite_number"),
    ('{"request_id":"request-1234","evidence_type":"log","payload":{"a":1e999}}', "json_non_finite_number"),
    # The 422 for this one quoted NaN and could not be sent.
    ('{"request_id":"request-1234","evidence_type":NaN,"payload":{}}', "json_non_finite_number"),
    ('{"request_id":"request-1234","evidence_type":"log","payload":{"a":"\\u0000"}}', "json_null_character"),
    ('{"request_id":"request-1234","evidence_type":"log","payload":{"\\u0000":1}}', "json_null_character"),
])
def test_a_value_no_record_can_hold_is_refused_not_a_500(api, body, code):
    client = TestClient(api.app, raise_server_exceptions=False)
    refused = client.post("/v1/evidence", content=body, headers={"Content-Type": "application/json"})
    assert (refused.status_code, refused.json()["code"]) == (400, code)


def test_the_governance_routes_admit_every_other_body_as_before(api):
    client = TestClient(api.app, raise_server_exceptions=False)
    done = client.post("/v1/assess", json={"question": "Close it?", "risk_tier": "low"})
    request_id = done.json()["request_id"]
    for payload in ('{"a": "\\ud83d\\ude00"}', '{"a": 1, "a": 2}', '{"a": 1e300}'):
        sent = '{"request_id":"%s","evidence_type":"log","payload":%s}' % (request_id, payload)
        admitted = client.post("/v1/evidence", content=sent, headers={
            "Content-Type": "application/json", "X-Test-Caller": "admin"})
        assert admitted.status_code == 200, admitted.text


# ---------------------------------------------------------------------------
# The reference deployment
# ---------------------------------------------------------------------------

def _reference_api_environment(dotenv: dict[str, str]) -> dict[str, str]:
    """What the api container gets: compose passes on what it names, no more."""
    import re

    yaml = pytest.importorskip("yaml")
    compose = yaml.safe_load((_REPO / "deploy/reference/docker-compose.yml").read_text())
    return {name: re.sub(r"\$\{(\w+):-([^}]*)\}",
                         lambda m: dotenv.get(m[1]) or m[2], str(value))
            for name, value in compose["services"]["api"]["environment"].items()}


def _on_sqlite(environment: dict[str, str], tmp_path: Path) -> dict[str, str]:
    """The same settings on files: these tests have no database server."""
    assert environment["REMORA_PG_DSN"].startswith("postgresql://")
    assert environment["REMORA_CONTROL_PLANE_DSN"] == environment["REMORA_PG_DSN"]
    return {**environment, "REMORA_PG_DSN": "", "REMORA_CHAIN_DB": str(tmp_path / "chain.db"),
            "REMORA_ACCEPT_EPHEMERAL_STATE": "grants-become-replayable",
            "REMORA_CONTROL_PLANE_DSN": f"sqlite:{tmp_path / 'cp.db'}"}


_REPORT = ("import servers.api as a; print(a._get_env_mode(), a._CONTROL_PLANE_BACKEND, "
           "a._CONTROL_PLANE_DURABLE, *sorted(a.enabled_surfaces()))")


def test_the_reference_compose_can_run_in_production(tmp_path):
    """It named neither the bearer token, the control plane, the surfaces nor
    the oracle backend, so no .env could satisfy the production check."""
    dotenv = {k: v for k, v in _production(tmp_path).items()
              if k not in ("REMORA_CONTROL_PLANE_DB", "REMORA_CHAIN_DB")}
    settings = _on_sqlite(_reference_api_environment(dotenv), tmp_path)
    started = _python(_REPORT, tmp_path, **settings)
    assert started.stdout.split() == ["production", "sqlite", "True", "execution"], \
        started.stderr[-1500:]
    # The assess surface needs a real backend, and .env can name one.
    assert _reference_api_environment({"REMORA_ORACLE_BACKEND": "groq"})[
        "REMORA_ORACLE_BACKEND"] == "groq"


def test_the_reference_compose_keeps_envelopes_by_default(tmp_path):
    settings = _on_sqlite(_reference_api_environment({}), tmp_path)
    started = _python(_REPORT, tmp_path, **settings)
    assert started.stdout.split()[:3] == ["development", "sqlite", "True"], started.stderr[-1500:]
