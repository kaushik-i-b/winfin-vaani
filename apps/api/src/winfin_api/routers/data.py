"""Products, customers, leads, callbacks, compliance (consent & suppression), campaigns, webhooks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_compliance import RULES, is_valid_indian_mobile, mask_phone_number, normalise_msisdn

from ..db import models as m
from ..db.session import get_db
from ..deps import get_state, require
from ..security import Principal, decrypt_field, encrypt_field, phone_hash, verify_webhook
from ..services.campaigns import import_csv

router = APIRouter(prefix="/api", tags=["data"])


# ------------------------------------------------------------------ products
def product_out(p: m.LoanProduct) -> dict[str, Any]:
    cur = next((v for v in p.versions if v.version == p.current_version), p.versions[-1] if p.versions else None)
    return {"id": p.id, "code": p.code, "name": p.name, "kind": p.kind, "lender": p.lender, "is_active": p.is_active,
            "current_version": p.current_version, "config": cur.config if cur else {},
            "versions": [{"version": v.version, "created_at": v.created_at.isoformat(), "approved_by": v.approved_by}
                         for v in p.versions]}


@router.get("/products")
async def list_products(user: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.LoanProduct).where(m.LoanProduct.tenant_id == user.tenant_id)
                             .order_by(m.LoanProduct.name))).scalars().all()
    return [product_out(p) for p in rows]


class ProductUpdate(BaseModel):
    config: dict[str, Any]
    is_active: bool | None = None
    approved_by: str | None = None


PRODUCT_REQUIRED = ("min_amount", "max_amount", "min_rate", "max_rate", "min_tenure_months", "max_tenure_months")


@router.put("/products/{code}")
async def update_product(code: str, body: ProductUpdate, user: Principal = Depends(require("products:manage")),
                         db: AsyncSession = Depends(get_db)) -> dict:
    p = (await db.execute(select(m.LoanProduct).where(m.LoanProduct.tenant_id == user.tenant_id,
                                                      m.LoanProduct.code == code))).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "product not found")
    cfg = body.config
    missing = [k for k in PRODUCT_REQUIRED if k not in cfg]
    if missing:
        raise HTTPException(422, f"missing fields: {missing}")
    if not (0 < cfg["min_rate"] <= cfg["max_rate"] < 60) or cfg["min_amount"] > cfg["max_amount"]:
        raise HTTPException(422, "invalid rate or amount band")
    ind = cfg.get("indicative_rate", cfg["min_rate"])
    if not cfg["min_rate"] <= ind <= cfg["max_rate"]:
        raise HTTPException(422, "indicative_rate must be within the approved band")
    new_v = p.current_version + 1
    cfg = {**cfg, "version": new_v, "code": code}
    db.add(m.LoanProductVersion(product_id=p.id, version=new_v, config=cfg,
                                approved_by=body.approved_by or user.email))
    p.current_version = new_v
    if body.is_active is not None:
        p.is_active = body.is_active
    await db.commit()
    await db.refresh(p)
    return product_out(p)


# ------------------------------------------------------------------ customers / leads
@router.get("/customers")
async def customers(user: Principal = Depends(require("customers:read")), db: AsyncSession = Depends(get_db),
                    q: str | None = None, limit: int = Query(100, le=500)) -> list:
    stmt = select(m.Customer).where(m.Customer.tenant_id == user.tenant_id)
    if q:
        stmt = stmt.where(m.Customer.full_name.ilike(f"%{q}%"))
    rows = (await db.execute(stmt.order_by(m.Customer.created_at.desc()).limit(limit))).scalars().all()
    suppressed = {s.phone_hash for s in (await db.execute(select(m.SuppressionEntry).where(
        m.SuppressionEntry.tenant_id == user.tenant_id))).scalars()}
    consents = {}
    for c in (await db.execute(select(m.ConsentRecord).where(m.ConsentRecord.tenant_id == user.tenant_id,
                                                             m.ConsentRecord.revoked_at.is_(None)))).scalars():
        consents[c.phone_hash] = c.purpose
    allow = set(get_settings_allowlist())
    out = []
    for c in rows:
        e164 = None
        try:
            e164 = decrypt_field(c.phone_encrypted)
        except ValueError:
            pass
        out.append({"id": c.id, "name": c.full_name, "phone_masked": c.phone_masked,
                    "phone": e164 if user.can("customers:pii") else None, "language": c.preferred_language,
                    "city": c.city, "segment": c.segment, "synthetic": c.is_synthetic,
                    "suppressed": c.phone_hash in suppressed, "consent_purpose": consents.get(c.phone_hash),
                    "allowlisted": bool(e164 and e164 in allow), "created_at": c.created_at.isoformat()})
    return out


def get_settings_allowlist() -> tuple[str, ...]:
    from ..config import get_settings

    return get_settings().allowlist


class CustomerIn(BaseModel):
    name: str
    phone: str
    language: str = "hi-IN"
    city: str | None = None
    consent_purpose: str | None = None
    consent_evidence: str | None = None
    recording_consent: bool = False


@router.post("/customers", status_code=201)
async def create_customer(body: CustomerIn, user: Principal = Depends(require("compliance:manage")),
                          db: AsyncSession = Depends(get_db)) -> dict:
    e164 = normalise_msisdn(body.phone)
    if not is_valid_indian_mobile(e164):
        raise HTTPException(422, "invalid Indian mobile number")
    ph = phone_hash(e164)
    exists = (await db.execute(select(m.Customer).where(m.Customer.tenant_id == user.tenant_id,
                                                        m.Customer.phone_hash == ph))).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "customer with this number exists")
    c = m.Customer(tenant_id=user.tenant_id, full_name=body.name, phone_encrypted=encrypt_field(e164), phone_hash=ph,
                   phone_masked=mask_phone_number(e164), preferred_language=body.language, city=body.city,
                   is_synthetic=False)
    db.add(c)
    await db.flush()
    if body.consent_purpose and body.consent_evidence:
        db.add(m.ConsentRecord(tenant_id=user.tenant_id, customer_id=c.id, phone_hash=ph, purpose=body.consent_purpose,
                               evidence_ref=body.consent_evidence, channel="operator_entry", source="operator",
                               recording_consent=body.recording_consent))
    await db.commit()
    return {"id": c.id, "phone_masked": c.phone_masked}


@router.get("/leads")
async def leads(user: Principal = Depends(require("customers:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.Lead, m.Customer).join(m.Customer, m.Customer.id == m.Lead.customer_id)
                             .where(m.Lead.tenant_id == user.tenant_id).order_by(m.Lead.updated_at.desc())
                             .limit(500))).all()
    return [{"id": lead.id, "status": lead.status, "product_code": lead.product_code, "source": lead.source,
             "customer": c.full_name, "phone_masked": c.phone_masked, "language": c.preferred_language,
             "updated_at": lead.updated_at.isoformat()} for lead, c in rows]


@router.get("/callbacks")
async def callbacks(user: Principal = Depends(require("calls:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.Callback, m.Customer).outerjoin(m.Customer, m.Customer.id == m.Callback.customer_id)
                             .where(m.Callback.tenant_id == user.tenant_id).order_by(m.Callback.scheduled_for)
                             .limit(500))).all()
    return [{"id": cb.id, "call_id": cb.call_id, "scheduled_for": cb.scheduled_for.isoformat(), "reason": cb.reason,
             "kind": cb.kind, "status": cb.status, "priority": cb.priority,
             "customer": c.full_name if c else None, "phone_masked": c.phone_masked if c else None,
             "created_at": cb.created_at.isoformat()} for cb, c in rows]


class CallbackUpdate(BaseModel):
    status: str
    assigned_to: str | None = None


@router.patch("/callbacks/{cb_id}")
async def update_callback(cb_id: str, body: CallbackUpdate, user: Principal = Depends(require("calls:control")),
                          db: AsyncSession = Depends(get_db)) -> dict:
    cb = await db.get(m.Callback, cb_id)
    if cb is None or cb.tenant_id != user.tenant_id:
        raise HTTPException(404, "not found")
    if body.status not in ("scheduled", "due", "completed", "cancelled", "assigned"):
        raise HTTPException(422, "invalid status")
    cb.status = body.status
    cb.assigned_to = body.assigned_to or cb.assigned_to
    await db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ compliance
@router.get("/compliance/consents")
async def consents(user: Principal = Depends(require("audit:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.ConsentRecord, m.Customer).outerjoin(m.Customer, m.Customer.id == m.ConsentRecord.customer_id)
                             .where(m.ConsentRecord.tenant_id == user.tenant_id)
                             .order_by(m.ConsentRecord.captured_at.desc()).limit(500))).all()
    return [{"id": r.id, "customer": c.full_name if c else None, "phone_masked": c.phone_masked if c else None,
             "purpose": r.purpose, "channel": r.channel, "evidence_ref": r.evidence_ref, "granted": r.granted,
             "recording_consent": r.recording_consent, "captured_at": r.captured_at.isoformat(),
             "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None, "source": r.source} for r, c in rows]


@router.post("/compliance/consents/{cid}/revoke")
async def revoke_consent(cid: str, user: Principal = Depends(require("compliance:manage")),
                         db: AsyncSession = Depends(get_db)) -> dict:
    r = await db.get(m.ConsentRecord, cid)
    if r is None or r.tenant_id != user.tenant_id:
        raise HTTPException(404, "not found")
    r.revoked_at = datetime.now(UTC)
    await db.commit()
    return {"ok": True}


@router.get("/compliance/suppression")
async def suppression(user: Principal = Depends(require("audit:read")), db: AsyncSession = Depends(get_db)) -> list:
    rows = (await db.execute(select(m.SuppressionEntry).where(m.SuppressionEntry.tenant_id == user.tenant_id)
                             .order_by(m.SuppressionEntry.created_at.desc()))).scalars().all()
    return [{"id": r.id, "phone_masked": r.phone_masked, "reason": r.reason, "source": r.source, "call_id": r.call_id,
             "created_at": r.created_at.isoformat()} for r in rows]


class SuppressIn(BaseModel):
    phone: str
    reason: str = "manual"


@router.post("/compliance/suppression", status_code=201)
async def add_suppression(body: SuppressIn, user: Principal = Depends(require("compliance:manage")),
                          db: AsyncSession = Depends(get_db)) -> dict:
    e164 = normalise_msisdn(body.phone)
    if not is_valid_indian_mobile(e164):
        raise HTTPException(422, "invalid Indian mobile number")
    st_writer_payload = {"tenant_id": user.tenant_id, "phone_hash": phone_hash(e164),
                         "phone_masked": mask_phone_number(e164), "reason": body.reason, "source": "operator",
                         "call_id": None}
    from ..services.writer import _suppression

    await _suppression(db, st_writer_payload)
    await db.commit()
    return {"ok": True, "phone_masked": st_writer_payload["phone_masked"]}


@router.delete("/compliance/suppression/{sid}")
async def remove_suppression(sid: str, user: Principal = Depends(require("compliance:manage")),
                             db: AsyncSession = Depends(get_db)) -> dict:
    r = await db.get(m.SuppressionEntry, sid)
    if r is None or r.tenant_id != user.tenant_id:
        raise HTTPException(404, "not found")
    await db.delete(r)
    await db.commit()
    return {"ok": True, "note": "Removed from suppression. Consent must be re-captured before calling."}


@router.get("/compliance/rules")
async def rules(_: Principal = Depends(require("calls:read"))) -> list:
    return [{"id": r.rule_id, "description": r.description, "reference": r.reference} for r in RULES.values()]


@router.get("/compliance/overview")
async def compliance_overview(request: Request, user: Principal = Depends(require("audit:read")),
                              db: AsyncSession = Depends(get_db)) -> dict:
    s = get_state(request).settings

    async def count(stmt: Any) -> int:
        return (await db.execute(stmt)).scalar_one()

    ev = select(func.count()).select_from(m.AuditEventRow).where(m.AuditEventRow.tenant_id == user.tenant_id)
    return {
        "real_calls_enabled": s.enable_real_calls, "bulk_calls_enabled": s.enable_bulk_calls,
        "recording_enabled": s.enable_recording, "allowlist_count": len(s.allowlist),
        "calling_window": f"{s.calling_window_start}–{s.calling_window_end} IST",
        "consents_active": await count(select(func.count()).select_from(m.ConsentRecord).where(
            m.ConsentRecord.tenant_id == user.tenant_id, m.ConsentRecord.revoked_at.is_(None))),
        "suppressed_numbers": await count(select(func.count()).select_from(m.SuppressionEntry).where(
            m.SuppressionEntry.tenant_id == user.tenant_id)),
        "calls_blocked_precheck": await count(ev.where(m.AuditEventRow.event_type == "CONSENT_REJECTED")),
        "policy_blocks": await count(ev.where(m.AuditEventRow.event_type == "POLICY_CHECK_BLOCKED")),
        "pii_redactions": await count(ev.where(m.AuditEventRow.event_type == "PII_REDACTED")),
        "opt_outs": await count(ev.where(m.AuditEventRow.event_type == "CUSTOMER_OPTED_OUT")),
        "disclosures": await count(ev.where(m.AuditEventRow.event_type == "AI_DISCLOSURE_DELIVERED")),
        "statement": "Controls are designed with TRAI TCCCPR, RBI digital-lending/fair-practices guidance and the DPDP "
                     "Act 2023 in mind. This is not a certification or legal opinion.",
    }


# ------------------------------------------------------------------ campaigns
class CampaignIn(BaseModel):
    name: str
    product_code: str
    mode: str = "simulation"
    language: str | None = None
    concurrency: int = 2
    max_retries: int = 1
    window_start: str = "10:00"
    window_end: str = "19:00"


def campaign_out(c: m.Campaign, counts: dict[str, int] | None = None, running: bool = False) -> dict:
    return {"id": c.id, "name": c.name, "product_code": c.product_code, "mode": c.mode, "status": c.status,
            "concurrency": c.concurrency, "max_retries": c.max_retries, "window": f"{c.window_start}–{c.window_end}",
            "created_at": c.created_at.isoformat(), "stats": c.stats, "lead_counts": counts or {}, "running": running}


@router.get("/campaigns")
async def list_campaigns(request: Request, user: Principal = Depends(require("calls:read")),
                         db: AsyncSession = Depends(get_db)) -> list:
    st = get_state(request)
    rows = (await db.execute(select(m.Campaign).where(m.Campaign.tenant_id == user.tenant_id)
                             .order_by(m.Campaign.created_at.desc()))).scalars().all()
    out = []
    for c in rows:
        counts = dict((await db.execute(select(m.CampaignLead.status, func.count()).where(
            m.CampaignLead.campaign_id == c.id).group_by(m.CampaignLead.status))).all())
        out.append(campaign_out(c, counts, st.campaigns.is_running(c.id)))
    return out


@router.post("/campaigns", status_code=201)
async def create_campaign(body: CampaignIn, request: Request, user: Principal = Depends(require("campaigns:manage")),
                          db: AsyncSession = Depends(get_db)) -> dict:
    if body.mode not in ("simulation", "phone"):
        raise HTTPException(422, "mode must be simulation or phone")
    c = m.Campaign(tenant_id=user.tenant_id, name=body.name, product_code=body.product_code, mode=body.mode,
                   language=body.language, concurrency=max(1, min(body.concurrency, 10)),
                   max_retries=max(0, min(body.max_retries, 3)), window_start=body.window_start,
                   window_end=body.window_end, created_by=user.user_id)
    db.add(c)
    await db.commit()
    return campaign_out(c)


@router.post("/campaigns/{cid}/import")
async def import_leads(cid: str, file: UploadFile = File(...), user: Principal = Depends(require("campaigns:manage")),
                       db: AsyncSession = Depends(get_db)) -> dict:
    c = await db.get(m.Campaign, cid)
    if c is None or c.tenant_id != user.tenant_id:
        raise HTTPException(404, "campaign not found")
    raw = await file.read()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "file too large (5 MB max)")
    try:
        res = await import_csv(db, tenant_id=user.tenant_id, campaign=c, content=raw.decode("utf-8-sig"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return res.__dict__


@router.post("/campaigns/{cid}/{action}")
async def campaign_action(cid: str, action: str, request: Request,
                          user: Principal = Depends(require("campaigns:manage"))) -> dict:
    st = get_state(request)
    try:
        if action == "start":
            await st.campaigns.start(cid, user.tenant_id, user.user_id)
        elif action in ("pause", "terminate"):
            await st.campaigns.stop(cid, terminate=action == "terminate")
        else:
            raise HTTPException(400, "unknown action")
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "action": action}


# ------------------------------------------------------------------ webhooks
@router.post("/webhooks/exotel/status/{call_id}", include_in_schema=False)
async def exotel_status(call_id: str, request: Request, sig: str = "") -> dict:
    if not verify_webhook(call_id, sig):
        raise HTTPException(403, "invalid signature")
    ctype = request.headers.get("content-type", "")
    if "json" in ctype:
        form: dict[str, Any] = await request.json()
    else:
        form = dict((await request.form()).items())
    await get_state(request).manager.exotel_status(call_id, form)
    return {"ok": True}
