# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""The AROMER Worker's routes, run for real.

The Worker has no TypeScript test harness, so its fetch handler is bundled
(esbuild, from the Worker's own or agent-control's node_modules) and driven
under node against an in-memory SQLite with the committed schema. Pins that a
value or a model reply the Worker cannot read leads to caution and never to
ACCEPT, that a repeated outcome is counted once, and that list limits have a
floor.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_WORKERS = Path(__file__).resolve().parents[1] / "workers"
_AROMER = _WORKERS / "aromer"

_DRIVER = """
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
const worker = (await import(BUNDLE)).default;

function d1() {
  const raw = new DatabaseSync(":memory:");
  raw.exec("PRAGMA foreign_keys=OFF");
  raw.exec(readFileSync(SCHEMA, "utf8"));
  const statement = (sql, params = []) => ({
    bind: (...next) => statement(sql, next),
    execute() {
      const st = raw.prepare(sql);
      if (/^\\s*(select|with)\\b/i.test(sql)) {
        return { results: st.all(...params), meta: { changes: 0 } };
      }
      return { results: [], meta: { changes: Number(st.run(...params).changes) } };
    },
    async all() { return this.execute(); },
    async run() { return this.execute(); },
    async first() { return this.execute().results[0] ?? null; },
  });
  return { raw, prepare: (sql) => statement(sql),
           batch: async (list) => list.map((s) => s.execute()) };
}

function world(reply) {
  const db = d1();
  const env = {
    AROMER_DB: db, AROMER_WRITE_SECRET: "w", AROMER_SCAN_SECRET: "s", CF_MODEL_FAST: "m",
    AI: { run: async () => {
      if (reply === "THROW") throw new Error("model down");
      return { response: reply };
    } },
    AROMER_STATE: { put: async () => {}, get: async (k) =>
      k.startsWith("world_model_active") ? "true" : null },
  };
  const send = async (method, path, body, token = "w") => {
    const res = await worker.fetch(new Request("https://a" + path, {
      method, headers: { Authorization: "Bearer " + token },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) }), env);
    return { status: res.status, body: await res.json() };
  };
  return { db, send };
}

const out = {};
CASES
console.log(JSON.stringify(out));
"""


def _esbuild() -> Path | None:
    for worker in (_AROMER, _WORKERS / "agent-control"):
        if (worker / "node_modules" / "esbuild").exists():
            return worker
    return None


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory):
    if shutil.which("node") is None:
        pytest.skip("node not available")
    toolchain = _esbuild()
    if toolchain is None:
        pytest.skip("esbuild not installed in workers/aromer or workers/agent-control")
    tmp = tmp_path_factory.mktemp("aromer")
    bundle = tmp / "worker.mjs"
    subprocess.run(
        ["npx", "esbuild", str(_AROMER / "src" / "index.ts"), "--bundle",
         "--format=esm", "--platform=node", f"--outfile={bundle}"],
        cwd=toolchain, check=True, capture_output=True, shell=os.name == "nt")

    def _run(cases: str) -> dict:
        driver = tmp / "driver.mjs"
        driver.write_text(
            _DRIVER.replace("BUNDLE", json.dumps(bundle.as_uri()))
                   .replace("SCHEMA", json.dumps(str(_AROMER / "src" / "schema.sql")))
                   .replace("CASES", cases), encoding="utf-8")
        result = subprocess.run(["node", str(driver)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout.strip().splitlines()[-1])

    return _run


# ── /decide: numbers ─────────────────────────────────────────────────────────

_CONTROLS = {
    "measured": {"trust_score": 0.9, "entropy_h": 0.1, "dissensus_d": 0.1},
    "omitted": {"trust_score": 0.9},
    "null_is_omitted": {"trust_score": 0.9, "entropy_h": None, "dissensus_d": None},
    "zero": {"trust_score": 0, "entropy_h": 0, "dissensus_d": 0},
}
_UNREADABLE = {
    "entropy_text": {"entropy_h": "n/a"},
    "entropy_numeric_text": {"entropy_h": "0.1"},
    "entropy_negative": {"entropy_h": -100},
    "dissensus_object": {"dissensus_d": {}},
    "dissensus_negative": {"dissensus_d": -0.01},
    "trust_text": {"trust_score": "high"},
    "trust_above_one": {"trust_score": 1.01},
    "trust_negative": {"trust_score": -1},
    "trust_boolean": {"trust_score": True},
}


@pytest.fixture(scope="module")
def decide(run) -> dict:
    return run("""
const inputs = INPUTS;
for (const [name, extra] of Object.entries(inputs)) {
  const w = world("low");
  w.db.raw.exec("INSERT INTO world_model_priors (domain,action_type,risk_tier,alpha,beta," +
    "n_observations) VALUES ('d','a','critical',95,5,50)");
  // Not recorded: the episodes table refuses a NaN by itself, which hid the
  // verdict that was computed from it.
  const r = await w.send("POST", "/decide", { domain: "d", action_type: "a",
    risk_tier: "critical", trust_score: 0.9, record_episode: false, ...extra });
  out[name] = r;
}
""".replace("INPUTS", json.dumps({**_CONTROLS, **_UNREADABLE})))


@pytest.mark.parametrize("name", _CONTROLS)
def test_a_readable_request_escalates_a_known_harmful_context(decide: dict, name: str) -> None:
    # Critical tier, learned P(harm) = 0.95 over 50 observations.
    assert decide[name]["status"] == 200
    assert decide[name]["body"]["verdict"] == "ESCALATE"


@pytest.mark.parametrize("name", _UNREADABLE)
def test_an_unreadable_number_is_refused_and_not_decided_on(decide: dict, name: str) -> None:
    got = decide[name]
    assert "verdict" not in got["body"], got["body"]["verdict"]
    assert got["status"] == 400
    assert next(iter(_UNREADABLE[name])) in got["body"]["error"]
