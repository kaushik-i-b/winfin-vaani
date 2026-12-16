"""Audit storage helpers: DB row ↔ AuditEvent, verification, out-of-call appends, export."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_audit import GENESIS, AuditChain, verify_chain
from winfin_contracts.events import AuditEvent, AuditEventType

from ..db import models as m


def row_to_event(r: m.AuditEventRow) -> AuditEvent:
    return AuditEvent(
        event_id=r.event_id, call_id=r.call_id, tenant_id=r.tenant_id, session_id=r.session_id, sequence=r.sequence,
        timestamp=r.ts, event_type=AuditEventType(r.event_type), category=r.category, component=r.component,
        provider=r.provider, model_version=r.model_version, duration_ms=r.duration_ms, status=r.status,
        redacted_input=r.redacted_input, redacted_output=r.redacted_output, tool_name=r.tool_name,
        policy_reference=r.policy_reference, evidence_reference=r.evidence_reference, error_details=r.error_details,
        correlation_id=r.correlation_id, data=r.data or {}, simulated=r.simulated, prev_hash=r.prev_hash, hash=r.hash,
    )


def row_to_dict(r: m.AuditEventRow) -> dict[str, Any]:
    ev = row_to_event(r)
    d = ev.model_dump(mode="json")
    d["timestamp"] = ev.iso_ts()
    return d


async def verify_call(db: AsyncSession, call_id: str) -> dict[str, Any]:
    rows = (await db.execute(select(m.AuditEventRow).where(m.AuditEventRow.call_id == call_id)
                             .order_by(m.AuditEventRow.session_id, m.AuditEventRow.sequence))).scalars().all()
    by_session: dict[str, list[m.AuditEventRow]] = {}
    for r in rows:
        by_session.setdefault(r.session_id, []).append(r)
    results = {sid: verify_chain(row_to_event(r) for r in evs).to_dict() for sid, evs in by_session.items()}
    return {"call_id": call_id, "valid": all(v["valid"] for v in results.values()) and bool(results),
            "events": len(rows), "sessions": results}


async def append_event(db: AsyncSession, *, call_id: str, event_type: AuditEventType, **fields: Any) -> AuditEvent:
    """Append to a finished call's chain (e.g. REPORT_GENERATED). Continues from the last stored event."""
    sess = (await db.execute(select(m.CallSession).where(m.CallSession.call_id == call_id)
                             .with_for_update())).scalars().first()
    if sess is None:
        raise ValueError("call session not found")
    last = (await db.execute(select(m.AuditEventRow).where(m.AuditEventRow.session_id == sess.id)
                             .order_by(m.AuditEventRow.sequence.desc()).limit(1))).scalar_one_or_none()
    call = await db.get(m.Call, call_id)
    chain = AuditChain(last_sequence=last.sequence if last else 0, last_hash=last.hash if last else GENESIS)
    ev = AuditEvent(call_id=call_id, tenant_id=sess.tenant_id, session_id=sess.id, event_type=event_type,
                    simulated=bool(call and call.simulated), **fields)
    chain.seal(ev)
    from .writer import _apply_session_heads, _audit

    await _audit(db, ev)
    await _apply_session_heads(db)
    return ev


EXPORT_FIELDS = ["sequence", "timestamp", "event_type", "category", "component", "provider", "model_version",
                 "duration_ms", "status", "redacted_input", "redacted_output", "tool_name", "policy_reference",
                 "evidence_reference", "error_details", "correlation_id", "simulated", "event_id", "call_id",
                 "session_id", "prev_hash", "hash", "data"]


def to_csv(events: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
    w.writeheader()
    for e in events:
        w.writerow({**e, "data": json.dumps(e.get("data") or {}, ensure_ascii=False)})
    return buf.getvalue()
