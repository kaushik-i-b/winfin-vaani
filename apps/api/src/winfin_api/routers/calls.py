from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_contracts.events import AuditEventType
from winfin_contracts.providers import ProviderError

from ..db import models as m
from ..db.session import get_db
from ..deps import get_state, require
from ..security import Principal
from ..services.audit import append_event, row_to_dict
from ..services.calls import CallRejected, ProviderUnavailable
from ..services.reports import generate_and_store, report_csv, report_pdf
from ..services.scenarios import SCENARIOS

router = APIRouter(prefix="/api", tags=["calls"])


class CallIn(BaseModel):
    mode: Literal["simulation", "browser", "phone"]
    scenario_code: str | None = None
    product_code: str | None = None
    customer_id: str | None = None
    phone_number: str | None = None
    customer_name: str | None = None
    language: str | None = None
    voice_id: str | None = None
    speed: float = Field(1.0, ge=0.0, le=4.0)
    confirm_real_call: bool = False


@router.get("/scenarios")
async def scenarios(_: Principal = Depends(require("calls:read"))) -> list[dict[str, Any]]:
    return [{"code": s.code, "title": s.title, "language": s.language, "product": s.product,
             "customer_name": s.customer_name, "city": s.city, "description": s.description, "tags": list(s.tags),
             "llm_mode": s.llm_mode, "turns": len(s.lines),
             "script": [{"text": ln.text, "en": ln.en, "interrupt": ln.interrupt} for ln in s.lines]}
            for s in SCENARIOS]


@router.post("/calls", status_code=201)
async def create_call(body: CallIn, request: Request, user: Principal = Depends(require("calls:start"))) -> dict:
    st = get_state(request)
    if body.mode == "phone":
        if not user.can("calls:real"):
            raise HTTPException(403, "missing permission: calls:real")
        if not body.confirm_real_call:
            raise HTTPException(400, "Real calls require confirm_real_call=true (operator confirmation).")
        if not st.settings.enable_real_calls:
            raise HTTPException(403, "Real calls are disabled (ENABLE_REAL_CALLS=false).")
    if body.mode == "simulation" and not body.scenario_code:
        body.scenario_code = "S01"
    try:
        live = await st.manager.create_call(
            tenant_id=user.tenant_id, user_id=user.user_id, mode=body.mode, product_code=body.product_code,
            customer_id=body.customer_id, scenario_code=body.scenario_code, language=body.language,
            phone_number=body.phone_number, customer_name=body.customer_name, voice_id=body.voice_id,
            speed=body.speed)
    except CallRejected as exc:
        raise HTTPException(422, {"message": str(exc), "checks": exc.checks, "call_id": exc.call_id}) from exc
    except ProviderUnavailable as exc:
        raise HTTPException(409, {"message": str(exc)}) from exc
    if body.mode == "simulation":
        await st.manager.start_simulation(live, speed=body.speed)
    elif body.mode == "phone":
        try:
            await st.manager.start_phone(live)
        except ProviderError as exc:
            raise HTTPException(502, {"message": f"Exotel rejected the call: {exc}", "call_id": live.id}) from exc
    return {"call": live.summary(), "state": live.state_view()}


@router.get("/calls/live")
async def live_calls(request: Request, user: Principal = Depends(require("calls:read"))) -> list[dict]:
    st = get_state(request)
    return [c.summary() for c in st.manager.calls.values() if c.tenant_id == user.tenant_id and not c.finalized]


@router.get("/calls")
async def list_calls(
    user: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db),
    mode: str | None = None, disposition: str | None = None, language: str | None = None,
    product: str | None = None, q: str | None = None, date_from: datetime | None = None,
    date_to: datetime | None = None, limit: int = Query(50, le=500), offset: int = 0,
) -> dict:
    stmt = select(m.Call, m.Customer.full_name).outerjoin(m.Customer, m.Customer.id == m.Call.customer_id).where(
        m.Call.tenant_id == user.tenant_id)
    if mode:
        stmt = stmt.where(m.Call.mode == mode)
    if disposition:
        stmt = stmt.where(m.Call.disposition == disposition)
    if language:
        stmt = stmt.where(or_(m.Call.language_final == language, m.Call.language_initial == language))
    if product:
        stmt = stmt.where(m.Call.product_code == product)
    if date_from:
        stmt = stmt.where(m.Call.started_at >= date_from)
    if date_to:
        stmt = stmt.where(m.Call.started_at <= date_to)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(m.Customer.full_name.ilike(like), m.Call.id.ilike(like), m.Call.phone_masked.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(m.Call.started_at.desc()).limit(limit).offset(offset))).all()
    return {"total": total, "items": [call_row(c, name) for c, name in rows]}


def call_row(c: m.Call, name: str | None) -> dict:
    metrics = c.metrics or {}
    return {"id": c.id, "mode": c.mode, "simulated": c.simulated, "status": c.status, "disposition": c.disposition,
            "direction": c.direction, "product_code": c.product_code, "language_initial": c.language_initial,
            "language_final": c.language_final, "customer_name": name, "phone_masked": c.phone_masked,
            "scenario_code": c.scenario_code, "started_at": c.started_at.isoformat(),
            "duration_s": c.duration_s, "estimated_cost_inr": metrics.get("estimated_cost_inr"),
            "eligibility": ((c.state_snapshot or {}).get("eligibility") or {}).get("status")}


@router.get("/calls/{call_id}")
async def call_detail(call_id: str, request: Request, user: Principal = Depends(require("calls:read")),
                      db: AsyncSession = Depends(get_db)) -> dict:
    st = get_state(request)
    live = st.manager.calls.get(call_id)
    call = await db.get(m.Call, call_id)
    if call is None or call.tenant_id != user.tenant_id:
        raise HTTPException(404, "call not found")
    cust = await db.get(m.Customer, call.customer_id) if call.customer_id else None
    transcripts = (await db.execute(select(m.Transcript).where(m.Transcript.call_id == call_id)
                                    .order_by(m.Transcript.started_at))).scalars().all()
    events = (await db.execute(select(m.AuditEventRow).where(m.AuditEventRow.call_id == call_id)
                               .order_by(m.AuditEventRow.sequence))).scalars().all()
    report = (await db.execute(select(m.CallReport).where(m.CallReport.call_id == call_id))).scalar_one_or_none()
    out: dict[str, Any] = {
        "call": {**call_row(call, cust.full_name if cust else None), "eligibility_check": call.eligibility_check,
                 "consent_snapshot": call.consent_snapshot, "metrics": call.metrics,
                 "provider_call_id": call.provider_call_id, "telephony_provider": call.telephony_provider,
                 "product_version": call.product_version, "connected_at": call.connected_at and call.connected_at.isoformat(),
                 "ended_at": call.ended_at and call.ended_at.isoformat(), "recording_authorised": call.recording_authorised},
        "customer": {"id": cust.id, "name": cust.full_name, "phone_masked": cust.phone_masked, "city": cust.city,
                     "segment": cust.segment, "synthetic": cust.is_synthetic} if cust else None,
        "transcript": [{"utterance_id": t.utterance_id, "speaker": t.speaker, "text": t.text_redacted,
                        "translation": t.translation_en, "language": t.language, "offset_ms": t.offset_ms,
                        "interrupted": t.interrupted, "source": t.source, "ts": t.started_at.isoformat()}
                       for t in transcripts],
        "events": [row_to_dict(e) for e in events],
        "state": call.state_snapshot,
        "report": report.report if report else None,
        "live": False,
    }
    if live is not None and not live.finalized:
        out.update(live=True, state=live.state_view(), events=live.events, transcript=live.transcript,
                   call={**out["call"], "status": live.status})
    return out


class ActionIn(BaseModel):
    when: str | None = None
    reason: str | None = None


@router.post("/calls/{call_id}/actions/{action}")
async def call_action(call_id: str, action: str, body: ActionIn, request: Request,
                      user: Principal = Depends(require("calls:control"))) -> dict:
    st = get_state(request)
    live = st.manager.calls.get(call_id)
    if live is None or live.tenant_id != user.tenant_id or live.finalized:
        raise HTTPException(404, "no live call with this id")
    try:
        return await st.manager.operator_action(live, action, user.user_id, body.model_dump())
    except CallRejected as exc:
        raise HTTPException(400, str(exc)) from exc


async def _report(db: AsyncSession, call_id: str, user: Principal) -> dict:
    call = await db.get(m.Call, call_id)
    if call is None or call.tenant_id != user.tenant_id:
        raise HTTPException(404, "call not found")
    row = (await db.execute(select(m.CallReport).where(m.CallReport.call_id == call_id))).scalar_one_or_none()
    if row is None:
        if call.ended_at is None:
            raise HTTPException(409, "call still in progress")
        return await generate_and_store(db, call_id)
    return row.report


@router.get("/calls/{call_id}/report")
async def get_report(call_id: str, format: Literal["json", "csv", "pdf"] = "json",
                     user: Principal = Depends(require("reports:read")), db: AsyncSession = Depends(get_db)):  # noqa: ANN201
    rep = await _report(db, call_id, user)
    if format == "csv":
        return Response(report_csv(rep), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="call-{call_id}.csv"'})
    if format == "pdf":
        return Response(report_pdf(rep), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="call-{call_id}.pdf"'})
    return rep


@router.post("/calls/{call_id}/report")
async def regenerate_report(call_id: str, user: Principal = Depends(require("reports:read")),
                            db: AsyncSession = Depends(get_db)) -> dict:
    call = await db.get(m.Call, call_id)
    if call is None or call.tenant_id != user.tenant_id:
        raise HTTPException(404, "call not found")
    return await generate_and_store(db, call_id)


RECORDING_HOSTS = ("exotel.com", "exotel.in")


@router.get("/calls/{call_id}/recording")
async def recording(call_id: str, request: Request, user: Principal = Depends(require("recordings:play")),
                    db: AsyncSession = Depends(get_db)):  # noqa: ANN201
    """Stream an authorised call recording from the telephony provider. Every access is audited.

    Recordings exist only for real calls with recording consent and ENABLE_RECORDING=true;
    simulated calls never have audio recordings.
    """
    call = await db.get(m.Call, call_id)
    if call is None or call.tenant_id != user.tenant_id:
        raise HTTPException(404, "call not found")
    if not call.recording_authorised:
        raise HTTPException(404, "no authorised recording for this call")
    rec = (await db.execute(select(m.CallRecording).where(m.CallRecording.call_id == call_id,
                                                          m.CallRecording.authorised.is_(True))
                            .order_by(m.CallRecording.created_at.desc()))).scalars().first()
    if rec is None or not rec.provider_url:
        raise HTTPException(404, "recording not yet available from the telephony provider")
    host = (urlparse(rec.provider_url).hostname or "").lower()
    if urlparse(rec.provider_url).scheme != "https" or not any(host == h or host.endswith("." + h)
                                                                for h in RECORDING_HOSTS):
        raise HTTPException(502, "recording URL is not on an allowed telephony host")
    s = get_state(request).settings
    if not (s.exotel_api_key and s.exotel_api_token):
        raise HTTPException(409, "Exotel credentials not configured; cannot fetch recording")
    await append_event(db, call_id=call_id, event_type=AuditEventType.OPERATOR_ACTION, component="recordings",
                       provider="exotel", data={"action": "recording_played", "user_id": user.user_id})
    await db.commit()
    client = httpx.AsyncClient(timeout=30, follow_redirects=True)
    upstream = await client.send(client.build_request("GET", rec.provider_url,
                                                      auth=(s.exotel_api_key, s.exotel_api_token)), stream=True)
    if upstream.status_code != 200:
        await upstream.aclose()
        await client.aclose()
        raise HTTPException(502, f"telephony provider returned {upstream.status_code} for the recording")

    async def body():  # noqa: ANN202
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(body(), media_type=upstream.headers.get("content-type", "audio/mpeg"),
                             headers={"Cache-Control": "no-store"})
