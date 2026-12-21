# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Several processes on one anchor file (security review of 2026-12-21).

``record`` read the newest head and then wrote, under a thread lock only. A
second process could write a later head in between; the file then moved back and
was refused as rolled back from there on, with no attacker involved.
"""
from __future__ import annotations

import multiprocessing as mp

import pytest

from remora.governance.chain_anchor import (
    ChainAnchor,
    ChainAnchorInvalid,
    ChainAnchorSuperseded,
)
from remora.governance.tenant_chain import SQLiteTenantChain

KEY = "k" * 48
WRITERS, APPENDS = 6, 25


def _write(db: str, path: str, start) -> None:
    chain = SQLiteTenantChain(db, anchor=ChainAnchor(path, KEY))
    start.wait()
    for i in range(APPENDS):
        chain.append("t", {"i": i})


def test_concurrent_processes_leave_a_valid_anchor(tmp_path):
    ctx = mp.get_context("spawn")
    db, path = str(tmp_path / "c.db"), str(tmp_path / "heads.jsonl")
    SQLiteTenantChain(db)
    start = ctx.Barrier(WRITERS)
    workers = [ctx.Process(target=_write, args=(db, path, start)) for _ in range(WRITERS)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(60)
        assert worker.exitcode == 0
    chain = SQLiteTenantChain(db, anchor=ChainAnchor(path, KEY))
    assert chain.verify("t") == (True, [])
    # Nothing is left unanchored: whoever wrote last held the newest head.
    assert chain.verify_report("t")["anchor_lag"] == 0
    assert chain.verify_report("t")["anchored_sequence"] == WRITERS * APPENDS - 1


def test_the_check_and_the_write_exclude_another_writer(tmp_path):
    """Deterministic form: a rival file handle cannot take the lock in between."""
    fcntl = pytest.importorskip("fcntl")
    path = tmp_path / "heads.jsonl"
    anchor = ChainAnchor(str(path), KEY)
    sign, blocked = anchor._sign, []

    def rival(record):
        with open(path, "a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                blocked.append(True)
        return sign(record)

    anchor._sign = rival
    anchor.record("c", "t", 0, "a" * 64)
    assert blocked == [True]


def test_an_older_head_is_superseded_and_leaves_the_file_valid(tmp_path):
    first, second = (ChainAnchor(str(tmp_path / "h"), KEY) for _ in range(2))
    second.record("c", "t", 5, "b" * 64)
    with pytest.raises(ChainAnchorSuperseded):
        first.record("c", "t", 4, "a" * 64)
    assert first.latest("c", "t") == (5, "b" * 64)


def test_a_second_hash_at_the_anchored_position_is_never_written(tmp_path):
    anchor = ChainAnchor(str(tmp_path / "h"), KEY)
    anchor.record("c", "t", 1, "a" * 64)
    with pytest.raises(ChainAnchorInvalid) as refused:
        anchor.record("c", "t", 1, "b" * 64)
    assert not isinstance(refused.value, ChainAnchorSuperseded)
    assert anchor.latest("c", "t") == (1, "a" * 64)


def test_record_does_not_recreate_a_removed_file(tmp_path):
    anchor = ChainAnchor(str(tmp_path / "h"), KEY)
    anchor.path.unlink()
    with pytest.raises(ChainAnchorInvalid):
        anchor.record("c", "t", 0, "a" * 64)
    assert not anchor.path.exists()
