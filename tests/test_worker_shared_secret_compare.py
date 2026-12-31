# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""One constant-time comparison for the Workers that admit on a shared bearer.

rag-oracle and aromer each had their own loop, which returned at once on a
length difference. They use ``workers/shared/secret_compare.ts`` (#1106 P3-5).
The routes' own answers to missing, wrong and unset secrets are pinned by
``workers/rag-oracle/src/search_auth.test.ts`` and, for aromer, below.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_aromer_worker_routes import run  # noqa: F401  (fixture)

_WORKERS = Path(__file__).resolve().parents[1] / "workers"


@pytest.mark.parametrize("worker", ["rag-oracle", "aromer"])
def test_the_bearer_check_uses_the_shared_comparison(worker: str) -> None:
    source = (_WORKERS / worker / "src" / "index.ts").read_text(encoding="utf-8")
    assert 'from "../../shared/secret_compare"' in source.replace("'", '"')
    assert "secretEquals(token, secret)" in source
    assert "timingSafeEqual" not in source
    assert not re.search(r"[!=]==?\s*`Bearer", source)


def test_aromer_admits_each_secret_on_its_own_routes_only(run) -> None:  # noqa: F811
    got = run("""
const w = world("low");
const tokens = { write: "w", scan: "s", longer: "ww", empty: "", other: "x" };
for (const [name, token] of Object.entries(tokens)) {
  out[name] = [
    (await w.send("POST", "/episode", { id: name, verdict: "ACCEPT" }, token)).status,
    (await w.send("POST", "/scan-result", {}, token)).status];
}
""")
    assert got == {"write": [200, 401], "scan": [401, 200], "longer": [401, 401],
                   "empty": [401, 401], "other": [401, 401]}
