"""PersistenceWriter flush semantics.

Regression: flush() used to return once the queue *looked* empty, while a batch was still being committed.
Post-call steps then continued the audit chain from the DB and reused sequence numbers (found by the load
harness at 20 concurrent calls).
"""

from __future__ import annotations

import asyncio

import pytest

from winfin_api.services import writer as writer_mod
from winfin_api.services.writer import PersistenceWriter


class SlowDB:
    def __init__(self, log: list[str], delay: float) -> None:
        self.log, self.delay = log, delay
        self.info: dict = {}

    async def __aenter__(self) -> SlowDB:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def commit(self) -> None:
        await asyncio.sleep(self.delay)
        self.log.append("commit")


@pytest.fixture
def handler(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    seen: list[object] = []

    async def _h(db: SlowDB, payload: dict) -> None:
        if payload.get("boom"):
            raise RuntimeError("unpersistable")
        seen.append(payload)

    monkeypatch.setitem(writer_mod.HANDLERS, "test", _h)
    return seen


@pytest.mark.asyncio
async def test_flush_waits_for_in_flight_batch(handler: list[object]) -> None:
    commits: list[str] = []
    w = PersistenceWriter(lambda: SlowDB(commits, 0.3), interval_s=0.01)  # type: ignore[arg-type]
    await w.start()
    try:
        w.put("test", {"call_id": "a", "n": 1})
        w.put("test", {"call_id": "b", "n": 2})
        await asyncio.sleep(0.08)
        assert w.queue.empty(), "batch should have been taken off the queue"
        assert w.pending("a") == 1 and commits == [], "batch is in flight, not committed"
        assert await w.flush(call_id="a", timeout=5)
        assert commits and w.pending("a") == 0 and w.pending() == 0
    finally:
        await w.stop()


@pytest.mark.asyncio
async def test_flush_per_call_and_drop_accounting(handler: list[object]) -> None:
    w = PersistenceWriter(lambda: SlowDB([], 0.0), interval_s=0.01)  # type: ignore[arg-type]
    await w.start()
    try:
        w.put("test", {"call_id": "x", "n": 1})
        w.put("test", {"call_id": "x", "boom": True})
        w.put("test", {"call_id": "y", "n": 3})
        assert await w.flush(call_id="x", timeout=5)
        assert await w.flush(timeout=5)
        assert w.dropped == 1 and w.pending() == 0
        assert w.written == 2
        # The fake DB has no rollback, so item 1 is seen twice (failed batch, then individual retry).
        assert {p["n"] for p in handler if isinstance(p, dict)} == {1, 3}
    finally:
        await w.stop()


@pytest.mark.asyncio
async def test_flush_waits_for_custom_items_tagged_with_call_id(handler: list[object]) -> None:
    """'custom' closures carry no call_id; finalisation tags them so post-call work waits for them."""
    done: list[str] = []
    w = PersistenceWriter(lambda: SlowDB([], 0.3), interval_s=0.01)  # type: ignore[arg-type]

    async def _update(db: SlowDB) -> None:
        done.append("call-row-updated")

    await w.start()
    try:
        w.put("custom", _update, call_id="c1")
        await asyncio.sleep(0.05)
        assert w.pending("c1") == 1
        assert await w.flush(call_id="c1", timeout=5)
        assert done == ["call-row-updated"]
    finally:
        await w.stop()


@pytest.mark.asyncio
async def test_flush_times_out_and_reports_false(handler: list[object]) -> None:
    w = PersistenceWriter(lambda: SlowDB([], 1.0), interval_s=0.01)  # type: ignore[arg-type]
    await w.start()
    try:
        w.put("test", {"call_id": "z"})
        assert await w.flush(call_id="z", timeout=0.1) is False
        assert await w.flush(call_id="z", timeout=5) is True
    finally:
        await w.stop()
