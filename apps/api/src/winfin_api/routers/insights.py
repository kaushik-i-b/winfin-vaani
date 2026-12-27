"""Audit explorer, analytics, cost analytics, providers/integrations, settings, playground."""

from __future__ import annotations

import base64
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_contracts.events import AuditEventType, EventCategory
from winfin_contracts.providers import ProviderError
from winfin_conversation.responses import R, render
from winfin_financial import calculate_emi, speak_amount
from winfin_voice.audio import pcm_to_wav

from ..db import models as m
from ..db.session import get_db
from ..deps import get_state, require
from ..security import Principal, hash_password, media_token
from ..services.audit import row_to_dict, to_csv, verify_call
from ..services.costs import self_hosting_estimate
from ..services.reports import latency_stats

router = APIRouter(prefix="/api", tags=["insights"])


# ------------------------------------------------------------------ audit
@router.get("/audit/events")
async def audit_events(
    user: Principal = Depends(require("audit:read")), db: AsyncSession = Depends(get_db),
    call_id: str | None = None, event_type: list[str] | None = Query(None), category: str | None = None,
    status: str | None = None, provider: str | None = None, q: str | None = None,
    date_from: datetime | None = None, date_to: datetime | None = None, simulated: bool | None = None,
    limit: int = Query(200, le=5000), offset: int = 0,
) -> dict:
    stmt = select(m.AuditEventRow).where(m.AuditEventRow.tenant_id == user.tenant_id)
    if call_id:
        stmt = stmt.where(m.AuditEventRow.call_id == call_id)
    if event_type:
        stmt = stmt.where(m.AuditEventRow.event_type.in_(event_type))
    if category:
        stmt = stmt.where(m.AuditEventRow.category == category)
    if status:
        stmt = stmt.where(m.AuditEventRow.status == status)
    if provider:
        stmt = stmt.where(m.AuditEventRow.provider == provider)
    if simulated is not None:
        stmt = stmt.where(m.AuditEventRow.simulated.is_(simulated))
    if date_from:
        stmt = stmt.where(m.AuditEventRow.ts >= date_from)
    if date_to:
        stmt = stmt.where(m.AuditEventRow.ts <= date_to)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(m.AuditEventRow.redacted_input.ilike(like), m.AuditEventRow.redacted_output.ilike(like),
                              m.AuditEventRow.tool_name.ilike(like), m.AuditEventRow.error_details.ilike(like),
                              m.AuditEventRow.event_type.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    order = (m.AuditEventRow.sequence.asc(),) if call_id else (m.AuditEventRow.ts.desc(), m.AuditEventRow.sequence.desc())
    rows = (await db.execute(stmt.order_by(*order).limit(limit).offset(offset))).scalars().all()
    return {"total": total, "items": [row_to_dict(r) for r in rows],
            "event_types": [e.value for e in AuditEventType], "categories": [c.value for c in EventCategory]}


@router.get("/audit/verify/{call_id}")
async def audit_verify(call_id: str, user: Principal = Depends(require("audit:read")),
                       db: AsyncSession = Depends(get_db)) -> dict:
    call = await db.get(m.Call, call_id)
    if call is None or call.tenant_id != user.tenant_id:
        raise HTTPException(404, "call not found")
    return await verify_call(db, call_id)


@router.get("/audit/export")
async def audit_export(call_id: str | None = None, format: str = "json",
                       user: Principal = Depends(require("audit:export")), db: AsyncSession = Depends(get_db)):  # noqa: ANN201
    stmt = select(m.AuditEventRow).where(m.AuditEventRow.tenant_id == user.tenant_id)
    if call_id:
        stmt = stmt.where(m.AuditEventRow.call_id == call_id)
    rows = (await db.execute(stmt.order_by(m.AuditEventRow.call_id, m.AuditEventRow.sequence).limit(100_000))).scalars().all()
    events = [row_to_dict(r) for r in rows]
    name = f"audit-{call_id or 'all'}-{datetime.now(UTC):%Y%m%d%H%M}"
    if format == "csv":
        return Response(to_csv(events), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    import json

    body = {"exported_at": datetime.now(UTC).isoformat(), "exported_by": user.email, "count": len(events),
            "verification": (await verify_call(db, call_id)) if call_id else None, "events": events}
    return Response(json.dumps(body, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}.json"'})


# ------------------------------------------------------------------ analytics
@router.get("/analytics/overview")
async def overview(request: Request, days: int = 30, user: Principal = Depends(require("reports:read")),
                   db: AsyncSession = Depends(get_db)) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    calls = (await db.execute(select(m.Call).where(m.Call.tenant_id == user.tenant_id, m.Call.started_at >= since)
                              .order_by(m.Call.started_at))).scalars().all()
    st = get_state(request)
    real = [c for c in calls if not c.simulated]
    sim = [c for c in calls if c.simulated]

    def summarise(cs: list[m.Call]) -> dict[str, Any]:
        turns = [t for c in cs for t in ((c.metrics or {}).get("turns") or [])]
        durations = [c.duration_s for c in cs if c.duration_s]
        return {
            "calls": len(cs),
            "connected": sum(1 for c in cs if c.connected_at),
            "dispositions": dict(Counter(c.disposition or c.status for c in cs)),
            "languages": dict(Counter(c.language_final or c.language_initial for c in cs)),
            "products": dict(Counter(c.product_code for c in cs)),
            "modes": dict(Counter(c.mode for c in cs)),
            "avg_duration_s": round(sum(durations) / len(durations), 1) if durations else None,
            "latency_ms": {k: latency_stats(turns, k) for k in ("stt_ms", "engine_ms", "llm_first_token_ms",
                                                                  "tts_first_audio_ms", "e2e_ms", "cancel_ms")},
            "interruptions": sum(1 for t in turns if t.get("interrupted")),
            "qualified": sum(1 for c in cs if c.disposition in ("qualified_callback", "human_transfer")),
            "opted_out": sum(1 for c in cs if c.disposition == "opted_out"),
            "estimated_cost_inr": round(sum((c.metrics or {}).get("estimated_cost_inr") or 0 for c in cs), 2),
            "objections": dict(Counter(o.get("type") or o.get("kind") or "other" for c in cs
                                       for o in ((c.state_snapshot or {}).get("objections") or []))),
            "eligibility": dict(Counter(((c.state_snapshot or {}).get("eligibility") or {}).get("status")
                                        for c in cs if ((c.state_snapshot or {}).get("eligibility") or {}).get("status"))),
        }

    daily: dict[str, dict[str, int]] = {}
    for c in calls:
        d = c.started_at.astimezone(UTC).strftime("%Y-%m-%d")
        daily.setdefault(d, {"real": 0, "simulated": 0})["simulated" if c.simulated else "real"] += 1
    return {"days": days, "real": summarise(real), "simulated": summarise(sim), "daily": daily,
            "live_now": sum(1 for lc in st.manager.calls.values() if lc.tenant_id == user.tenant_id and not lc.finalized),
            "note": "Real and simulated calls are reported separately. Simulated latency covers engine processing "
                    "only; speech timings in simulation are synthetic."}


@router.get("/analytics/costs")
async def costs(days: int = 30, user: Principal = Depends(require("costs:read")),
                db: AsyncSession = Depends(get_db)) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (await db.execute(select(m.ProviderUsage, m.Call.mode).join(m.Call, m.Call.id == m.ProviderUsage.call_id)
                             .where(m.ProviderUsage.tenant_id == user.tenant_id, m.ProviderUsage.created_at >= since))).all()
    calls = (await db.execute(select(m.Call).where(m.Call.tenant_id == user.tenant_id, m.Call.started_at >= since,
                                                   m.Call.connected_at.is_not(None)))).scalars().all()
    by: dict[str, dict[str, Any]] = {}
    for u, _mode in rows:
        key = "simulated" if u.simulated else "real"
        b = by.setdefault(key, {"total_inr": 0.0, "by_provider": {}, "by_kind": {}})
        cost = float(u.estimated_cost_inr or 0)
        b["total_inr"] += cost
        b["by_provider"][u.provider] = round(b["by_provider"].get(u.provider, 0) + cost, 4)
        b["by_kind"][u.kind] = round(b["by_kind"].get(u.kind, 0) + cost, 4)
    for key, cs in (("real", [c for c in calls if not c.simulated]), ("simulated", [c for c in calls if c.simulated])):
        b = by.setdefault(key, {"total_inr": 0.0, "by_provider": {}, "by_kind": {}})
        minutes = sum((c.duration_s or 0) for c in cs) / 60
        b["calls"] = len(cs)
        b["minutes"] = round(minutes, 2)
        b["per_call_inr"] = round(b["total_inr"] / len(cs), 4) if cs else None
        b["per_minute_inr"] = round(b["total_inr"] / minutes, 4) if minutes else None
        qualified = sum(1 for c in cs if c.disposition in ("qualified_callback", "human_transfer"))
        b["per_qualified_lead_inr"] = round(b["total_inr"] / qualified, 2) if qualified else None
        b["total_inr"] = round(b["total_inr"], 4)
    pricing = (await db.execute(select(m.ProviderPricing).where(m.ProviderPricing.tenant_id == user.tenant_id)
                                .order_by(m.ProviderPricing.provider))).scalars().all()
    return {"days": days, "breakdown": by, "invoiced": None,
            "pricing": [{"id": p.id, "provider": p.provider, "kind": p.kind, "metric": p.metric, "unit": p.unit,
                         "unit_size": p.unit_size, "price": float(p.price), "currency": p.currency, "version": p.version,
                         "is_placeholder": p.is_placeholder, "source_note": p.source_note,
                         "effective_from": p.effective_from.isoformat(),
                         "effective_to": p.effective_to.isoformat() if p.effective_to else None} for p in pricing],
            "note": "All figures are ESTIMATES from measured usage × configured prices. Placeholder prices are "
                    "not provider quotes. Invoiced cost is not available until provider invoices are imported."}


class PriceIn(BaseModel):
    provider: str
    kind: str
    metric: str
    unit: str
    unit_size: float = Field(gt=0)
    price: float = Field(ge=0)
    version: str
    source_note: str = ""


@router.post("/analytics/pricing", status_code=201)
async def set_price(body: PriceIn, user: Principal = Depends(require("admin:manage")),
                    db: AsyncSession = Depends(get_db)) -> dict:
    """Creates a new pricing version; the previous one is closed (history kept)."""
    now = datetime.now(UTC)
    for old in (await db.execute(select(m.ProviderPricing).where(
            m.ProviderPricing.tenant_id == user.tenant_id, m.ProviderPricing.provider == body.provider,
            m.ProviderPricing.metric == body.metric, m.ProviderPricing.effective_to.is_(None)))).scalars():
        old.effective_to = now
    db.add(m.ProviderPricing(tenant_id=user.tenant_id, provider=body.provider, kind=body.kind, metric=body.metric,
                             unit=body.unit, unit_size=body.unit_size, price=body.price, version=body.version,
                             source_note=body.source_note or f"entered by {user.email}", is_placeholder=False,
                             effective_from=now))
    await db.commit()
    return {"ok": True}


class SelfHostIn(BaseModel):
    monthly_minutes: float = 100_000
    gpu_hourly_inr: float = 250
    gpus: int = 2
    concurrency_per_gpu: int = 20
    engineering_monthly_inr: float = 600_000
    utilisation: float = 0.35
    managed_cost_per_min_inr: float = 4.0


@router.post("/analytics/self-hosting")
async def self_hosting(body: SelfHostIn, _: Principal = Depends(require("costs:read"))) -> dict:
    return self_hosting_estimate(**body.model_dump())


# ------------------------------------------------------------------ providers / integrations / system
@router.get("/providers")
async def providers(request: Request, _: Principal = Depends(require("calls:read"))) -> dict:
    st = get_state(request)
    s = st.settings
    return {
        "providers": st.registry.status(),
        "active": {"stt": s.stt_provider, "tts": s.tts_provider, "llm": s.llm_provider, "telephony": s.telephony_provider,
                   "vad": s.vad_provider},
        "models": {"sarvam_stt": s.sarvam_stt_model, "sarvam_tts": s.sarvam_tts_model, "openai": s.openai_model,
                   "gemini": s.gemini_model},
        "infrastructure": {"database": "postgresql" if s.database_url.startswith("postgresql") else "other",
                           "redis": st.bus.redis_connected, "temporal": st.workflows.executor,
                           "temporal_error": st.workflows.temporal_error,
                           "public_websocket_url": bool(s.public_websocket_url), "public_base_url": bool(s.public_base_url)},
        "flags": {"app_mode": s.app_mode, "enable_real_calls": s.enable_real_calls, "enable_bulk_calls": s.enable_bulk_calls,
                  "enable_recording": s.enable_recording, "enable_translation": s.enable_translation,
                  "allowlisted_numbers": len(s.allowlist)},
        "note": "Provider selection is configured via environment variables (see .env.example) and requires an API "
                "restart. Live verification of each real provider is pending until credentials are supplied.",
    }


@router.post("/providers/{kind}/test")
async def test_provider(kind: str, request: Request, _: Principal = Depends(require("agents:manage"))) -> dict:
    """Lightweight connectivity test against the real provider (never simulated)."""
    st = get_state(request)
    t0 = time.perf_counter()
    try:
        if kind == "tts":
            tts = st.registry.tts()
            pcm = await tts.synthesize_rest("Namaste.", language="hi-IN", voice_id=tts.default_voice("hi-IN"),
                                            sample_rate=16000)
            detail = f"{len(pcm)} bytes of audio"
        elif kind == "llm":
            from winfin_contracts.providers import ChatMessage

            llm = st.registry.llm()
            text = ""
            async for d in llm.stream([ChatMessage("user", "Reply with the single word: ok")], max_tokens=10):
                text += d.text or ""
            detail = f"reply: {text[:40]!r}"
        elif kind == "stt":
            stt = st.registry.stt()
            stream = await stt.open_stream(sample_rate=16000, language=None)
            await stream.close()
            detail = "streaming socket opened and closed"
        elif kind == "translation":
            out = await st.registry.translation().translate("नमस्ते", source="hi-IN", target="en-IN")
            detail = f"translation: {out!r}"
        else:
            raise HTTPException(400, "kind must be stt, tts, llm or translation")
    except ProviderError as exc:
        return {"ok": False, "kind": kind, "error": str(exc), "ms": round((time.perf_counter() - t0) * 1000)}
    except (AttributeError, TypeError) as exc:
        return {"ok": False, "kind": kind, "error": f"not supported by this provider: {exc}"}
    return {"ok": True, "kind": kind, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000)}


# ------------------------------------------------------------------ playground
@router.get("/playground/voices")
async def voices(request: Request, _: Principal = Depends(require("calls:read"))) -> dict:
    tts = get_state(request).registry.tts()
    return {"provider": tts.info().name, "model": tts.info().model, "status": str(tts.info().status),
            "voices": [{"voice_id": v.voice_id, "display_name": v.display_name, "languages": v.languages,
                        "gender": v.gender, "style": v.style} for v in tts.voices()],
            "defaults": {lang: getattr(tts, "default_voice", lambda _l: None)(lang)
                         for lang in ("kn-IN", "gu-IN", "hi-IN", "mr-IN", "en-IN")}}


@router.get("/playground/templates")
async def templates(language: str = "hi-IN", _: Principal = Depends(require("calls:read"))) -> dict:
    sample = {"name": "Ramesh", "lender": "Sahyadri Demo Finance", "product": "Personal Loan", "rate_min": "10.5",
              "rate_max": "18", "fee_pct": "2", "amount": speak_amount(1_000_000, language),
              "emi": speak_amount(calculate_emi(1_000_000, 11.5, 60), language), "rate": "11.5", "years": "5",
              "when": "", "docs": "PAN, Aadhaar", "consent_detail": "web form"}
    return {"language": language, "templates": {k: render(k, language, **sample) for k in R}}


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "hi-IN"
    voice_id: str | None = None
    pace: float = Field(1.0, ge=0.5, le=2.0)
    sample_rate: int = 22050


@router.post("/playground/tts")
async def tts_preview(body: TTSIn, request: Request, _: Principal = Depends(require("calls:start"))) -> dict:
    tts = get_state(request).registry.tts()
    voice = body.voice_id or tts.default_voice(body.language)
    t0 = time.perf_counter()
    try:
        pcm = await tts.synthesize_rest(body.text, language=body.language, voice_id=voice,
                                        sample_rate=body.sample_rate, pace=body.pace)
    except ProviderError as exc:
        raise HTTPException(409, {"message": f"TTS unavailable: {exc}. Configure SARVAM_API_KEY. No simulated audio "
                                             "is returned in place of real synthesis."}) from exc
    ms = round((time.perf_counter() - t0) * 1000)
    return {"audio_wav_b64": base64.b64encode(pcm_to_wav(pcm, body.sample_rate)).decode(), "voice": voice,
            "latency_ms": ms, "characters": len(body.text), "model": tts.info().model}


# ------------------------------------------------------------------ settings / admin
@router.get("/settings")
async def get_settings_api(user: Principal = Depends(require("admin:manage")), db: AsyncSession = Depends(get_db)) -> dict:
    rows = (await db.execute(select(m.ApplicationSetting).where(m.ApplicationSetting.tenant_id == user.tenant_id))).scalars()
    return {r.key: r.value for r in rows}


class SettingIn(BaseModel):
    value: Any


EDITABLE_SETTINGS = {"agent_persona_name", "default_language", "silence_timeout_s", "end_of_turn_silence_ms",
                     "barge_in_min_speech_ms", "tts_pace", "translation_display", "report_retention_days"}


@router.put("/settings/{key}")
async def put_setting(key: str, body: SettingIn, user: Principal = Depends(require("admin:manage")),
                      db: AsyncSession = Depends(get_db)) -> dict:
    if key not in EDITABLE_SETTINGS:
        raise HTTPException(400, f"'{key}' is not editable here. Secrets and provider keys are set via environment.")
    row = (await db.execute(select(m.ApplicationSetting).where(m.ApplicationSetting.tenant_id == user.tenant_id,
                                                               m.ApplicationSetting.key == key))).scalar_one_or_none()
    if row is None:
        db.add(m.ApplicationSetting(tenant_id=user.tenant_id, key=key, value=body.value, updated_by=user.user_id))
    else:
        row.value, row.updated_by, row.updated_at = body.value, user.user_id, datetime.now(UTC)
    await db.commit()
    return {"ok": True}


@router.get("/users")
async def users(user: Principal = Depends(require("admin:manage")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.User).where(m.User.tenant_id == user.tenant_id))).scalars().all()
    return [{"id": u.id, "email": u.email, "name": u.full_name, "role": u.role.name, "active": u.is_active,
             "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None} for u in rows]


class UserIn(BaseModel):
    email: str
    name: str
    role: str
    password: str = Field(min_length=10)


@router.post("/users", status_code=201)
async def create_user(body: UserIn, user: Principal = Depends(require("admin:manage")),
                      db: AsyncSession = Depends(get_db)) -> dict:
    role = (await db.execute(select(m.Role).where(m.Role.name == body.role))).scalar_one_or_none()
    if role is None:
        raise HTTPException(422, "unknown role")
    u = m.User(tenant_id=user.tenant_id, email=body.email.lower().strip(), full_name=body.name,
               password_hash=hash_password(body.password), role_id=role.id)
    db.add(u)
    await db.commit()
    return {"id": u.id}


@router.get("/roles")
async def roles(_: Principal = Depends(require("admin:manage")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.Role))).scalars().all()
    return [{"name": r.name, "description": r.description, "permissions": sorted(p.code for p in r.permissions)}
            for r in rows]


@router.get("/agents")
async def agents(user: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.AIAgent).where(m.AIAgent.tenant_id == user.tenant_id))).scalars().all()
    return [{"id": a.id, "name": a.name, "persona": a.persona, "default_language": a.default_language,
             "llm_provider": a.llm_provider, "llm_model": a.llm_model, "stt_provider": a.stt_provider,
             "tts_provider": a.tts_provider, "config": a.config, "is_active": a.is_active} for a in rows]


@router.get("/telephony/inbound-url")
async def inbound_url(request: Request, user: Principal = Depends(require("admin:manage")),
                      db: AsyncSession = Depends(get_db)) -> dict:
    st = get_state(request)
    tenant = await db.get(m.Tenant, user.tenant_id)
    token = media_token(f"inbound:{tenant.slug}", ttl_s=180 * 24 * 3600)
    base = (st.settings.public_websocket_url or "wss://<your-public-host>").rstrip("/")
    return {"url": f"{base}/ws/exotel-inbound/{tenant.slug}?token={token}&sample-rate={st.settings.exotel_sample_rate}",
            "valid_days": 180, "note": "Paste into an Exotel App Bazaar Voicebot applet. Rotate by regenerating."}
