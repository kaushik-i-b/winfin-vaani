"""Idempotent demo seed: tenant, RBAC, demo users, fictional products, synthetic customers and
consents, placeholder pricing, voice profiles, AI agent. Run: `python -m winfin_api.seed`."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_compliance import mask_phone_number, normalise_msisdn

from .config import get_settings
from .db import models as m
from .security import PERMISSIONS, ROLE_PERMISSIONS, encrypt_field, hash_password, phone_hash
from .services.catalog import PRODUCTS
from .services.costs import DEFAULT_PRICES, PLACEHOLDER_VERSION
from .services.scenarios import SCENARIOS

log = logging.getLogger("winfin.seed")

DEMO_USERS = [
    ("admin@winfin.demo", "Asha Admin", "admin"),
    ("supervisor@winfin.demo", "Suresh Supervisor", "supervisor"),
    ("operator@winfin.demo", "Om Operator", "operator"),
    ("compliance@winfin.demo", "Chitra Compliance", "compliance_officer"),
    ("viewer@winfin.demo", "Vikram Viewer", "viewer"),
]

EXTRA_CUSTOMERS = [
    ("Anil Kulkarni", "+919000000201", "mr-IN", "Pune", "salaried"),
    ("Kavya Rao", "+919000000202", "kn-IN", "Mysuru", "salaried"),
    ("Bhavesh Shah", "+919000000203", "gu-IN", "Ahmedabad", "self_employed"),
    ("Neha Verma", "+919000000204", "hi-IN", "Lucknow", "salaried"),
    ("Rahul Menon", "+919000000205", "en-IN", "Kochi", "professional"),
    ("Pooja Joshi (no consent)", "+919000000206", "mr-IN", "Nashik", "salaried"),
    ("Imran Khan (DND)", "+919000000207", "hi-IN", "Bhopal", "self_employed"),
]


async def seed(db: AsyncSession) -> None:
    s = get_settings()
    tenant = (await db.execute(select(m.Tenant).where(m.Tenant.slug == s.default_tenant_slug))).scalar_one_or_none()
    if tenant is None:
        tenant = m.Tenant(name="Winfin Demo Tenant", slug=s.default_tenant_slug, settings={"demo": True})
        db.add(tenant)
        await db.flush()
        await _rbac_and_users(db, tenant.id, s.demo_password)
        await _products(db, tenant.id)
        await _customers(db, tenant.id)
        await _pricing(db, tenant.id)
        await _voices_and_agent(db, tenant.id)
        await db.commit()
        log.info("seeded demo tenant %s", tenant.slug)
    await sync_rbac(db)
    await _allowlisted(db, tenant.id, s.allowlist)
    await db.commit()


async def sync_rbac(db: AsyncSession) -> None:
    """Add permissions / role grants introduced by newer releases (never removes grants)."""
    perms = {p.code: p for p in (await db.execute(select(m.Permission))).scalars()}
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = m.Permission(code=code, description=desc)
            db.add(perms[code])
    await db.flush()
    for name, codes in ROLE_PERMISSIONS.items():
        r = (await db.execute(select(m.Role).where(m.Role.name == name))).scalar_one_or_none()
        if r is None:
            continue
        have = set((await db.execute(select(m.RolePermission.permission_id)
                                     .where(m.RolePermission.role_id == r.id))).scalars())
        for c in codes:
            if perms[c].id not in have:
                db.add(m.RolePermission(role_id=r.id, permission_id=perms[c].id))
    await db.flush()


async def _rbac_and_users(db: AsyncSession, tenant_id: str, password: str) -> None:
    perms = {}
    for code, desc in PERMISSIONS.items():
        p = (await db.execute(select(m.Permission).where(m.Permission.code == code))).scalar_one_or_none()
        if p is None:
            p = m.Permission(code=code, description=desc)
            db.add(p)
        perms[code] = p
    await db.flush()
    roles = {}
    for name, codes in ROLE_PERMISSIONS.items():
        r = (await db.execute(select(m.Role).where(m.Role.name == name))).scalar_one_or_none()
        if r is None:
            r = m.Role(name=name, description=name.replace("_", " ").title())
            db.add(r)
            await db.flush()
            for c in codes:
                db.add(m.RolePermission(role_id=r.id, permission_id=perms[c].id))
        roles[name] = r
    await db.flush()
    pw = hash_password(password)
    for email, name, role in DEMO_USERS:
        db.add(m.User(tenant_id=tenant_id, email=email, full_name=name, password_hash=pw, role_id=roles[role].id))


async def _products(db: AsyncSession, tenant_id: str) -> None:
    for p in PRODUCTS:
        row = m.LoanProduct(tenant_id=tenant_id, code=p["code"], name=p["name"], kind=p["kind"], lender=p["lender"],
                            current_version=1)
        db.add(row)
        await db.flush()
        cfg = {k: v for k, v in p.items() if k not in ("code", "name", "kind", "lender")}
        db.add(m.LoanProductVersion(product_id=row.id, version=1, config=cfg, approved_by="seed (fictional demo product)"))


async def _customer(db: AsyncSession, tenant_id: str, name: str, phone: str, lang: str, city: str | None,
                    segment: str | None, consent: bool = True, synthetic: bool = True,
                    evidence: str | None = None) -> m.Customer:
    e164 = normalise_msisdn(phone)
    ph = phone_hash(e164)
    c = (await db.execute(select(m.Customer).where(m.Customer.tenant_id == tenant_id,
                                                   m.Customer.phone_hash == ph))).scalar_one_or_none()
    if c is None:
        c = m.Customer(tenant_id=tenant_id, full_name=name, phone_encrypted=encrypt_field(e164), phone_hash=ph,
                       phone_masked=mask_phone_number(e164), preferred_language=lang, city=city, segment=segment,
                       is_synthetic=synthetic)
        db.add(c)
        await db.flush()
        if consent:
            db.add(m.ConsentRecord(tenant_id=tenant_id, customer_id=c.id, phone_hash=ph, purpose="loan_marketing",
                                   channel="web_form", evidence_ref=evidence or f"DEMO-CONSENT-{e164[-4:]}",
                                   recording_consent=False, captured_at=datetime.now(UTC) - timedelta(days=12),
                                   expires_at=datetime.now(UTC) + timedelta(days=353), source="synthetic_demo"))
    return c


async def _customers(db: AsyncSession, tenant_id: str) -> None:
    for sc in SCENARIOS:
        c = await _customer(db, tenant_id, sc.customer_name, sc.phone, sc.language, sc.city, "scenario")
        db.add(m.Lead(tenant_id=tenant_id, customer_id=c.id, source="demo_scenario", product_code=sc.product))
    for name, phone, lang, city, seg in EXTRA_CUSTOMERS:
        c = await _customer(db, tenant_id, name, phone, lang, city, seg, consent="no consent" not in name)
        if "DND" in name:
            db.add(m.SuppressionEntry(tenant_id=tenant_id, phone_hash=c.phone_hash, phone_masked=c.phone_masked,
                                      reason="customer_requested_dnd", source="seed"))
        db.add(m.Lead(tenant_id=tenant_id, customer_id=c.id, source="seed", product_code="personal_loan"))


async def _allowlisted(db: AsyncSession, tenant_id: str, numbers: tuple[str, ...]) -> None:
    """Allowlisted test numbers (from ALLOWED_TEST_NUMBERS) become customers with test-consent records."""
    for i, n in enumerate(numbers, start=1):
        try:
            await _customer(db, tenant_id, f"Allowlisted test number {i}", n, "hi-IN", None, "test", consent=True,
                            synthetic=False, evidence=f"ALLOWLIST-TEST-CONSENT-{i}")
        except Exception as exc:
            log.warning("skipping invalid allowlist entry %d: %s", i, exc)


async def _pricing(db: AsyncSession, tenant_id: str) -> None:
    for p in DEFAULT_PRICES:
        db.add(m.ProviderPricing(tenant_id=tenant_id, provider=p.provider, kind=p.kind, metric=p.metric, unit=p.unit,
                                 unit_size=p.unit_size, price=p.price_inr, version=PLACEHOLDER_VERSION,
                                 source_note=p.note, is_placeholder=True))


async def _voices_and_agent(db: AsyncSession, tenant_id: str) -> None:
    from winfin_providers.sarvam import BULBUL_V4_FLASH_VOICES, DEFAULT_VOICE_BY_LANG

    defaults = set(DEFAULT_VOICE_BY_LANG.values())
    for v in BULBUL_V4_FLASH_VOICES:
        db.add(m.VoiceProfileRow(tenant_id=tenant_id, provider="sarvam", voice_id=v.voice_id,
                                 display_name=v.display_name, languages=v.languages, gender=v.gender,
                                 model="bulbul:v4-flash", style=v.style, is_default=v.voice_id in defaults))
    s = get_settings()
    db.add(m.AIAgent(
        tenant_id=tenant_id, name="Vaani", default_language="hi-IN", llm_provider=s.llm_provider,
        llm_model=s.openai_model if s.llm_provider == "openai" else s.gemini_model, stt_provider=s.stt_provider,
        tts_provider=s.tts_provider,
        persona="Vaani is Winfin's AI voice assistant. She always discloses that she is an AI, speaks the customer's "
                "language naturally, never claims to be a bank employee, never promises approval, rates or discounts, "
                "and hands over to a human on request.",
        config={"end_of_turn_silence_ms": 300, "barge_in_min_speech_ms": 120, "silence_timeout_s": 9,
                "max_clarifications": 2},
    ))


async def _main() -> None:
    from .db.session import dispose, session_factory

    async with session_factory()() as db:
        await seed(db)
    await dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_main())
