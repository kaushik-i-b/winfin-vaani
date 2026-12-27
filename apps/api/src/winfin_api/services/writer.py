"""Asynchronous batching persistence. The voice path only enqueues; this task writes."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from winfin_contracts.events import AuditEvent, AuditEventType

from ..db import models as m
from ..telemetry import WRITER_BATCH_ITEMS, WRITER_BATCH_MS

log = logging.getLogger("winfin.writer")


@dataclass(slots=True)
class WriteItem:
    kind: str  # audit | transcript | callback | suppression | turn_metric | custom
    payload: Any
    call_id: str | None = None


class PersistenceWriter:
    def __init__(self, factory: async_sessionmaker[AsyncSession], *, batch: int = 500, interval_s: float = 0.25,
                 max_queue: int = 50_000):
        self.factory = factory
        self.batch = batch
        self.interval = interval_s
        self.queue: asyncio.Queue[WriteItem] = asyncio.Queue(maxsize=max_queue)
        self._task: asyncio.Task[None] | None = None
        self.written = 0
        self.failed_batches = 0
        self.dropped = 0
        # Items enqueued but not yet committed (or dropped), in total and per call. flush() waits on these, so
        # code that continues a call's audit chain from the DB never races items still in flight.
        self._pending = 0
        self._pending_by_call: dict[str, int] = {}

    @staticmethod
    def _call_of(payload: Any) -> str | None:
        cid = payload.get("call_id") if isinstance(payload, dict) else getattr(payload, "call_id", None)
        return str(cid) if cid else None

    def put(self, kind: str, payload: Any, *, call_id: str | None = None) -> None:
        """Enqueue a write. Pass call_id for payloads that do not carry one (e.g. 'custom' closures) so that
        flush(call_id=...) also waits for them."""
        cid = call_id or self._call_of(payload)
        try:
            self.queue.put_nowait(WriteItem(kind, payload, cid))
        except asyncio.QueueFull:
            self.dropped += 1
            log.error("persistence queue full; dropping %s item", kind)
            return
        self._pending += 1
        if cid is not None:
            self._pending_by_call[cid] = self._pending_by_call.get(cid, 0) + 1

    def _done(self, items: list[WriteItem]) -> None:
        for it in items:
            self._pending -= 1
            if (cid := it.call_id) is not None:
                left = self._pending_by_call.get(cid, 0) - 1
                if left > 0:
                    self._pending_by_call[cid] = left
                else:
                    self._pending_by_call.pop(cid, None)

    def pending(self, call_id: str | None = None) -> int:
        return self._pending if call_id is None else self._pending_by_call.get(call_id, 0)

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="persistence-writer")

    async def stop(self) -> None:
        await self.flush()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def flush(self, timeout: float = 30.0, *, call_id: str | None = None) -> bool:
        """Wait until every item enqueued so far (for one call, or all) is committed or dropped.

        Returns False on timeout. Unlike checking queue.empty(), this also covers a batch that is in flight.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while self.pending(call_id) > 0:
            if loop.time() >= deadline:
                log.warning("writer flush timed out (%d pending, call=%s)", self.pending(call_id), call_id)
                return False
            await asyncio.sleep(0.02)
        return True

    async def _run(self) -> None:
        while True:
            first = await self.queue.get()
            items = [first]
            try:
                # Wait to accumulate a batch only when idle-ish; under backlog, write back-to-back.
                if self.queue.qsize() < self.batch // 2:
                    await asyncio.sleep(self.interval)
                while len(items) < self.batch and not self.queue.empty():
                    items.append(self.queue.get_nowait())
                t0 = time.perf_counter()
                await self._write(items)
                WRITER_BATCH_MS.observe((time.perf_counter() - t0) * 1000)
                WRITER_BATCH_ITEMS.observe(len(items))
                self.written += len(items)
                self._done(items)
            except asyncio.CancelledError:
                try:
                    await self._write(items)
                finally:
                    self._done(items)
                raise
            except Exception:
                self.failed_batches += 1
                log.exception("persistence batch failed (%d items); retrying individually", len(items))
                for it in items:
                    try:
                        await self._write([it])
                        self.written += 1
                    except Exception:
                        self.dropped += 1
                        log.exception("dropping unpersistable item kind=%s", it.kind)
                    finally:
                        self._done([it])

    async def _write(self, items: list[WriteItem]) -> None:
        async with self.factory() as db:
            for it in items:
                await HANDLERS[it.kind](db, it.payload)
            await _apply_session_heads(db)
            await db.commit()


# --------------------------------------------------------------------- handlers
async def _apply_session_heads(db: AsyncSession) -> None:
    heads: dict[str, tuple[int, str]] = db.info.pop("session_heads", {})
    for sid, (seq, h) in heads.items():
        sess = await db.get(m.CallSession, sid)
        if sess is not None and seq > (sess.last_sequence or 0):
            sess.last_sequence, sess.last_hash = seq, h


def _dt(v: Any) -> datetime:
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v)) if v else datetime.now(UTC)


async def _audit(db: AsyncSession, ev: AuditEvent) -> None:
    db.add(m.AuditEventRow(
        event_id=ev.event_id, tenant_id=ev.tenant_id, call_id=ev.call_id, session_id=ev.session_id,
        sequence=ev.sequence, ts=ev.timestamp, event_type=str(ev.event_type), category=str(ev.category),
        component=ev.component, provider=ev.provider, model_version=ev.model_version, duration_ms=ev.duration_ms,
        status=ev.status, redacted_input=ev.redacted_input, redacted_output=ev.redacted_output,
        tool_name=ev.tool_name, policy_reference=ev.policy_reference, evidence_reference=ev.evidence_reference,
        error_details=ev.error_details, correlation_id=ev.correlation_id,
        data=ev.model_dump(mode="json")["data"], simulated=ev.simulated, prev_hash=ev.prev_hash or "",
        hash=ev.hash or "",
    ))
    # The session's chain head is updated once per batch (see _apply_session_heads): a per-event lookup here
    # forced an autoflush per audit row and capped writer throughput.
    heads: dict[str, tuple[int, str]] = db.info.setdefault("session_heads", {})
    if ev.session_id not in heads or ev.sequence > heads[ev.session_id][0]:
        heads[ev.session_id] = (ev.sequence, ev.hash or "")
    t, d = ev.event_type, ev.data
    if t in (AuditEventType.CUSTOMER_FIELD_EXTRACTED, AuditEventType.CUSTOMER_FIELD_CORRECTED):
        field = d.get("field")
        value = d.get("value", d.get("new_value"))
        existing = (await db.execute(select(m.ExtractedEntity).where(
            m.ExtractedEntity.call_id == ev.call_id, m.ExtractedEntity.field == field))).scalar_one_or_none()
        if existing:
            existing.value, existing.basis = value, d.get("basis", existing.basis)
            existing.source_utterance_id, existing.source_text = ev.evidence_reference, ev.redacted_input
            existing.updated_at = ev.timestamp
        else:
            db.add(m.ExtractedEntity(tenant_id=ev.tenant_id, call_id=ev.call_id, field=field, value=value,
                                     basis=d.get("basis", "customer_declared"), confidence=d.get("confidence"),
                                     source_utterance_id=ev.evidence_reference, source_text=ev.redacted_input,
                                     updated_at=ev.timestamp))
        if t == AuditEventType.CUSTOMER_FIELD_CORRECTED:
            db.add(m.CustomerCorrection(call_id=ev.call_id, field=field, old_value=d.get("old_value"),
                                        new_value=d.get("new_value"), source_utterance_id=ev.evidence_reference,
                                        created_at=ev.timestamp))
    elif t == AuditEventType.TOOL_EXECUTION_COMPLETED:
        db.add(m.ToolExecution(call_id=ev.call_id, tool_name=ev.tool_name or "", origin=d.get("origin", "planner"),
                               input=ev.redacted_input, output=ev.redacted_output, status=ev.status,
                               duration_ms=ev.duration_ms, created_at=ev.timestamp))
    elif t in (AuditEventType.POLICY_CHECK_PASSED, AuditEventType.POLICY_CHECK_BLOCKED):
        db.add(m.PolicyEvaluation(call_id=ev.call_id, rule_id=d.get("rule"),
                                  result="blocked" if t == AuditEventType.POLICY_CHECK_BLOCKED else "passed",
                                  detail=d.get("detail") or ",".join(d.get("rules", [])),
                                  text_redacted=ev.redacted_output, reference=ev.policy_reference,
                                  created_at=ev.timestamp))


async def _transcript(db: AsyncSession, p: dict[str, Any]) -> None:
    existing = (await db.execute(select(m.Transcript).where(
        m.Transcript.call_id == p["call_id"], m.Transcript.utterance_id == p["utterance_id"]))).scalar_one_or_none()
    if existing:
        for k in ("translation_en", "interrupted"):
            if p.get(k) is not None:
                setattr(existing, k, p[k])
        return
    db.add(m.Transcript(call_id=p["call_id"], utterance_id=p["utterance_id"], speaker=p["speaker"],
                        text_redacted=p["text"], translation_en=p.get("translation_en"), language=p.get("language"),
                        is_final=True, interrupted=p.get("interrupted", False), source=p.get("source"),
                        offset_ms=p.get("offset_ms"), started_at=_dt(p.get("ts"))))


async def _callback(db: AsyncSession, p: dict[str, Any]) -> None:
    db.add(m.Callback(**p))


async def _suppression(db: AsyncSession, p: dict[str, Any]) -> None:
    dialect = db.bind.dialect.name if db.bind else "postgresql"
    if dialect == "postgresql":
        await db.execute(pg_insert(m.SuppressionEntry).values(**p).on_conflict_do_nothing(
            index_elements=["tenant_id", "phone_hash"]))
    else:
        exists = (await db.execute(select(m.SuppressionEntry).where(
            m.SuppressionEntry.tenant_id == p["tenant_id"], m.SuppressionEntry.phone_hash == p["phone_hash"])
        )).scalar_one_or_none()
        if not exists:
            db.add(m.SuppressionEntry(**p))
    if p.get("source") == "simulated_call":
        return  # simulated opt-outs of synthetic demo customers do not revoke their demo consent
    for c in (await db.execute(select(m.ConsentRecord).where(
        m.ConsentRecord.tenant_id == p["tenant_id"], m.ConsentRecord.phone_hash == p["phone_hash"],
        m.ConsentRecord.revoked_at.is_(None)))).scalars():
        c.revoked_at = datetime.now(UTC)


async def _turn_metric(db: AsyncSession, p: dict[str, Any]) -> None:
    db.add(m.ConversationTurn(**p))


async def _custom(db: AsyncSession, fn: Callable[[AsyncSession], Awaitable[None]]) -> None:
    await fn(db)


HANDLERS: dict[str, Callable[[AsyncSession, Any], Awaitable[None]]] = {
    "audit": _audit,
    "transcript": _transcript,
    "callback": _callback,
    "suppression": _suppression,
    "turn_metric": _turn_metric,
    "custom": _custom,
}
