"""Campaigns: CSV import (validation, dedupe, consent, suppression), and a bounded runner.

Real (phone) campaigns require BOTH ENABLE_REAL_CALLS and ENABLE_BULK_CALLS, plus the
allowlist. Simulation campaigns replay demo scenarios for each lead.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_compliance import is_valid_indian_mobile, mask_phone_number, normalise_msisdn
from winfin_contracts.languages import SUPPORTED_LANGUAGE_CODES

from ..db import models as m
from ..security import encrypt_field, phone_hash

log = logging.getLogger("winfin.campaigns")

REQUIRED_COLUMNS = ("name", "phone", "language", "consent_purpose", "consent_evidence")
LANG_TO_SCENARIO = {"kn-IN": "S01", "hi-IN": "S02", "gu-IN": "S03", "mr-IN": "S04", "en-IN": "S07"}


@dataclass
class ImportResult:
    total: int = 0
    imported: int = 0
    duplicates: int = 0
    invalid: int = 0
    suppressed: int = 0
    no_consent: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)


async def import_csv(db: AsyncSession, *, tenant_id: str, campaign: m.Campaign, content: str) -> ImportResult:
    reader = csv.DictReader(io.StringIO(content))
    res = ImportResult()
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(missing)}")
    seen: set[str] = set()
    for i, row in enumerate(reader, start=2):
        res.total += 1
        errors: list[str] = []
        raw_phone = (row.get("phone") or "").strip()
        e164 = normalise_msisdn(raw_phone) if raw_phone else ""
        if not is_valid_indian_mobile(e164):
            errors.append("invalid_phone")
        lang = (row.get("language") or "").strip()
        if lang not in SUPPORTED_LANGUAGE_CODES:
            errors.append("unsupported_language")
        name = (row.get("name") or "").strip()
        if not name:
            errors.append("missing_name")
        status = "pending"
        if errors:
            res.invalid += 1
            res.rows.append({"line": i, "status": "invalid", "errors": errors, "phone": mask_phone_number(raw_phone)})
            continue
        ph = phone_hash(e164)
        if ph in seen:
            res.duplicates += 1
            res.rows.append({"line": i, "status": "duplicate", "phone": mask_phone_number(e164)})
            continue
        seen.add(ph)
        suppressed = (await db.execute(select(m.SuppressionEntry).where(
            m.SuppressionEntry.tenant_id == tenant_id, m.SuppressionEntry.phone_hash == ph))).scalar_one_or_none()
        cust = (await db.execute(select(m.Customer).where(m.Customer.tenant_id == tenant_id,
                                                          m.Customer.phone_hash == ph))).scalar_one_or_none()
        if cust is None:
            cust = m.Customer(tenant_id=tenant_id, full_name=name, phone_encrypted=encrypt_field(e164), phone_hash=ph,
                              phone_masked=mask_phone_number(e164), preferred_language=lang,
                              city=(row.get("city") or None), is_synthetic=(row.get("synthetic", "true").lower() != "false"))
            db.add(cust)
            await db.flush()
        purpose = (row.get("consent_purpose") or "").strip()
        evidence = (row.get("consent_evidence") or "").strip()
        if purpose and evidence:
            exists = (await db.execute(select(m.ConsentRecord).where(
                m.ConsentRecord.tenant_id == tenant_id, m.ConsentRecord.phone_hash == ph,
                m.ConsentRecord.evidence_ref == evidence))).scalar_one_or_none()
            if not exists:
                db.add(m.ConsentRecord(tenant_id=tenant_id, customer_id=cust.id, phone_hash=ph, purpose=purpose,
                                       evidence_ref=evidence, channel=row.get("consent_channel") or "csv_import",
                                       source="csv_import",
                                       recording_consent=(row.get("recording_consent", "").lower() == "true")))
        else:
            res.no_consent += 1
            errors.append("no_consent_evidence")
            status = "blocked"
        if suppressed:
            res.suppressed += 1
            errors.append("suppressed")
            status = "blocked"
        lead = m.Lead(tenant_id=tenant_id, customer_id=cust.id, source="csv_import", product_code=campaign.product_code)
        db.add(lead)
        await db.flush()
        db.add(m.CampaignLead(campaign_id=campaign.id, lead_id=lead.id, status=status, validation_errors=errors))
        if status == "pending":
            res.imported += 1
        res.rows.append({"line": i, "status": status, "errors": errors, "phone": mask_phone_number(e164)})
    campaign.stats = {**(campaign.stats or {}), "import": {k: v for k, v in res.__dict__.items() if k != "rows"}}
    await db.commit()
    return res


class CampaignRunner:
    def __init__(self, manager: Any):
        self.manager = manager
        self.tasks: dict[str, asyncio.Task[None]] = {}

    def is_running(self, campaign_id: str) -> bool:
        t = self.tasks.get(campaign_id)
        return bool(t and not t.done())

    async def start(self, campaign_id: str, tenant_id: str, user_id: str, speed: float = 0.25) -> None:
        s = self.manager.settings
        async with self.manager.factory() as db:
            camp = await db.get(m.Campaign, campaign_id)
            if camp is None or camp.tenant_id != tenant_id:
                raise ValueError("campaign not found")
            if camp.mode == "phone" and not (s.enable_real_calls and s.enable_bulk_calls):
                raise PermissionError("Bulk real calling is disabled. Set ENABLE_REAL_CALLS=true and "
                                      "ENABLE_BULK_CALLS=true (and an allowlist) to run phone campaigns.")
            if camp.mode == "browser":
                raise ValueError("browser mode is interactive and cannot be used for campaigns")
            camp.status = "running"
            camp.started_at = datetime.now(UTC)
            await db.commit()
        self.tasks[campaign_id] = asyncio.create_task(self._run(campaign_id, tenant_id, user_id, speed))

    async def stop(self, campaign_id: str, terminate: bool = False) -> None:
        t = self.tasks.get(campaign_id)
        if t:
            t.cancel()
        async with self.manager.factory() as db:
            camp = await db.get(m.Campaign, campaign_id)
            if camp:
                camp.status = "terminated" if terminate else "paused"
                await db.commit()

    async def _run(self, campaign_id: str, tenant_id: str, user_id: str, speed: float) -> None:
        sem = None
        try:
            async with self.manager.factory() as db:
                camp = await db.get(m.Campaign, campaign_id)
                sem = asyncio.Semaphore(max(1, min(camp.concurrency, 10)))
                items = (await db.execute(select(m.CampaignLead, m.Lead, m.Customer)
                                          .join(m.Lead, m.Lead.id == m.CampaignLead.lead_id)
                                          .join(m.Customer, m.Customer.id == m.Lead.customer_id)
                                          .where(m.CampaignLead.campaign_id == campaign_id,
                                                 m.CampaignLead.status.in_(("pending", "failed")),
                                                 m.CampaignLead.attempts < camp.max_retries + 1))).all()
                mode, product, max_retries = camp.mode, camp.product_code, camp.max_retries

            async def one(cl_id: str, lead_id: str, cust: m.Customer) -> None:
                async with sem:
                    status, disp = "done", None
                    try:
                        lang = cust.preferred_language or "hi-IN"
                        live = await self.manager.create_call(
                            tenant_id=tenant_id, user_id=user_id, mode=mode, product_code=product,
                            customer_id=cust.id, language=lang, campaign_id=campaign_id, lead_id=lead_id,
                            scenario_code=LANG_TO_SCENARIO.get(lang, "S07") if mode == "simulation" else None)
                        if mode == "simulation":
                            await self.manager.start_simulation(live, speed=speed)
                            await live.task
                        else:
                            await self.manager.start_phone(live)
                            while not live.finalized:
                                await asyncio.sleep(2)
                        disp = live.engine.state.end_reason if live.engine else None
                    except Exception as exc:
                        log.warning("campaign %s lead %s failed: %s", campaign_id, lead_id, exc)
                        status, disp = ("blocked" if "compliance" in str(exc) else "failed"), str(exc)[:40]
                    async with self.manager.factory() as db2:
                        cl = await db2.get(m.CampaignLead, cl_id)
                        cl.attempts += 1
                        cl.last_attempt_at = datetime.now(UTC)
                        cl.status = status
                        cl.disposition = disp
                        if status == "failed" and cl.attempts <= max_retries:
                            cl.next_attempt_at = datetime.now(UTC) + timedelta(minutes=30)
                        await db2.commit()

            await asyncio.gather(*(one(cl.id, lead.id, cust) for cl, lead, cust in items))
            async with self.manager.factory() as db:
                camp = await db.get(m.Campaign, campaign_id)
                camp.status = "completed"
                camp.ended_at = datetime.now(UTC)
                rows = (await db.execute(select(m.CampaignLead).where(m.CampaignLead.campaign_id == campaign_id))).scalars().all()
                camp.stats = {**(camp.stats or {}), "results": {s: sum(1 for r in rows if r.status == s)
                                                                for s in {r.status for r in rows}}}
                await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("campaign %s crashed", campaign_id)
