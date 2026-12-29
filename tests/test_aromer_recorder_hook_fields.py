# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The recorder hook sends /decide the field names the AROMER Worker reads."""
from __future__ import annotations

import importlib.util
import io
import json
import re


def test_every_decide_field_is_one_the_worker_reads(repo_root, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "aromer_recorder_hook", repo_root / "scripts" / "aromer_recorder_hook.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    sent = {}

    def capture(request, **_kwargs):
        sent[request.full_url.rsplit("/", 1)[-1]] = json.loads(request.data)
        raise OSError("no network in tests")

    monkeypatch.setattr(hook.urllib.request, "urlopen", capture)
    monkeypatch.setattr(hook.sys, "stdin", io.StringIO(json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}, "session_id": "s"})))
    hook.main()

    worker = (repo_root / "workers/aromer/src/index.ts").read_text(encoding="utf-8")
    body = sent["decide"]
    unread = [name for name in body if not re.search(rf"\b{name}\b", worker)]
    assert unread == []
    assert body["dissensus_d"] > 0.05
