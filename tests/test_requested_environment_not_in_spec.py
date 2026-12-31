# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""A signed ToolSpec judges the environment as asked as well as the one bound.

Binding replaces the caller's word with the declared environment before the
ToolSpec check. Without a check on the word itself, a request the spec refused
before the binding was accepted with a grant.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from tests.test_bounded_write_accept_api import _call  # noqa: E402
from tests.test_target_environment_binding import (  # noqa: E402,F401
    _bounded_host,
    _fresh_metadata_cache,
)


def _ask(client, target, **extra):
    return client.post("/v1/execution/assess",
                       json={**_call(), "target_environment": target, **extra})


@pytest.mark.parametrize("target", [
    "dev", "test", "prd", "production-eu", "PROD\u200b", ""])
def test_an_environment_the_spec_does_not_list_is_refused(monkeypatch, tmp_path, target):
    client = _bounded_host(monkeypatch, tmp_path, "staging")
    answer = _ask(client, target)
    assert answer.status_code == 409, answer.text
    assert answer.json()["detail"] == "toolspec_target_not_allowed"


def test_the_declared_environment_is_still_accepted(monkeypatch, tmp_path):
    client = _bounded_host(monkeypatch, tmp_path, "staging")
    answer = _ask(client, "staging")
    assert answer.status_code == 200, answer.text
    assert answer.json()["decision"] == "accept"


def test_a_refusal_leaves_the_idempotency_key_free(monkeypatch, tmp_path):
    client = _bounded_host(monkeypatch, tmp_path, "staging")
    for _ in range(2):
        assert _ask(client, "dev", idempotency_key="k-1").status_code == 409
