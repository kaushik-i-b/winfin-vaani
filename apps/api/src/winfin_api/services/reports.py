"""Post-call intelligence: deterministic report from stored, redacted call data.

Runs after the call (Temporal workflow or local fallback), never on the audio path.
The summary is generated from structured facts (extracted fields, tools, events), so it
cannot introduce claims that did not happen in the call.
"""

from __future__ import annotations

import csv
import io
import statistics
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from winfin_contracts.events import AuditEventType
from winfin_contracts.languages import LANGUAGES
from winfin_financial import format_inr

from ..db import models as m
from .audit import append_event, row_to_dict, verify_call

GENERATOR = "winfin-report-v1 (deterministic)"


def pct(values: list[float], p: float) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = (len(vals) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(vals) - 1)
    return round(vals[f] + (vals[c] - vals[f]) * (k - f), 1)


def latency_stats(turns: list[dict[str, Any]], key: str) -> dict[str, Any]:
    vals = [t[key] for t in turns if t.get(key) is not None]
    return {"n": len(vals), "p50": pct(vals, 50), "p95": pct(vals, 95), "p99": pct(vals, 99),
            "mean": round(statistics.fmean(vals), 1) if vals else None}


def _fmt_value(field: str, v: Any) -> str:
    if v is None:
        return "—"
    if field in ("loan_amount", "monthly_income", "existing_emi", "outstanding_amount") and isinstance(v, int | float):
        return format_inr(v)
    if field in ("current_rate", "competitor_rate") and isinstance(v, int | float):
        return f"{v}%"
    return str(v)


async def build_report(db: AsyncSession, call_id: str) -> dict[str, Any]:
    call = await db.get(m.Call, call_id)
    if call is None:
        raise ValueError("call not found")
    cust = await db.get(m.Customer, call.customer_id) if call.customer_id else None
    transcripts = (await db.execute(select(m.Transcript).where(m.Transcript.call_id == call_id)
                                    .order_by(m.Transcript.started_at))).scalars().all()
    events = (await db.execute(select(m.AuditEventRow).where(m.AuditEventRow.call_id == call_id)
                               .order_by(m.AuditEventRow.sequence))).scalars().all()
    entities = (await db.execute(select(m.ExtractedEntity).where(m.ExtractedEntity.call_id == call_id))).scalars().all()
    corrections = (await db.execute(select(m.CustomerCorrection).where(
        m.CustomerCorrection.call_id == call_id))).scalars().all()
    usage = (await db.execute(select(m.ProviderUsage).where(m.ProviderUsage.call_id == call_id))).scalars().all()
    callbacks = (await db.execute(select(m.Callback).where(m.Callback.call_id == call_id))).scalars().all()

    snap = call.state_snapshot or {}
    metrics = call.metrics or {}
    turns = metrics.get("turns") or []
    types = Counter(e.event_type for e in events)
    langs = Counter(t.language for t in transcripts if t.language)
    cust_words = sum(len(t.text_redacted.split()) for t in transcripts if t.speaker == "customer")
    ai_words = sum(len(t.text_redacted.split()) for t in transcripts if t.speaker == "ai")
    fields = {e.field: {"value": e.value, "basis": e.basis, "source_utterance_id": e.source_utterance_id,
                        "source_text": e.source_text} for e in entities}
    objections = snap.get("objections") or []
    policy_blocks = [row_to_dict(e) for e in events if e.event_type == AuditEventType.POLICY_CHECK_BLOCKED]
    provider_errors = [row_to_dict(e) for e in events if e.event_type == AuditEventType.PROVIDER_ERROR]
    pii = [row_to_dict(e) for e in events if e.event_type == AuditEventType.PII_REDACTED]
    disclosure = any(e.event_type == AuditEventType.AI_DISCLOSURE_DELIVERED for e in events)
    consent_ok = any(e.event_type == AuditEventType.CONSENT_VALIDATED for e in events)
    integrity = await verify_call(db, call_id)

    eligibility = snap.get("eligibility") or {}
    from .catalog import PRODUCTS_BY_CODE

    product = (PRODUCTS_BY_CODE.get(call.product_code) or {}).get("name") or call.product_code.replace("_", " ")
    lang = LANGUAGES.get(call.language_final or "")
    lang_name = lang.name if lang else (call.language_final or "unknown language")
    parts = [f"{'SIMULATED ' if call.simulated else ''}{call.mode} call about {product}"
             f" conducted in {lang_name}."]
    if fields.get("loan_amount"):
        parts.append(f"Customer declared a requirement of {_fmt_value('loan_amount', fields['loan_amount']['value'])}.")
    if fields.get("employment_type"):
        parts.append(f"Employment: {str(fields['employment_type']['value']).replace('_', ' ')}.")
    if fields.get("monthly_income"):
        parts.append(f"Declared monthly income {_fmt_value('monthly_income', fields['monthly_income']['value'])}.")
    if snap.get("last_emi"):
        e = snap["last_emi"]
        if isinstance(e, dict) and e.get("emi"):
            parts.append(f"Indicative EMI calculated by the backend tool: {format_inr(e['emi'])} "
                         f"at {e.get('rate')}% for {e.get('tenure_months')} months (calculated, not an offer).")
    if eligibility.get("status"):
        parts.append(f"Preliminary assessment: {eligibility['status'].replace('_', ' ')} (not a lender approval).")
    if objections:
        parts.append("Objections raised: " + ", ".join(sorted({o.get("type") or o.get("kind", "?") for o in objections})) + ".")
    if corrections:
        parts.append(f"{len(corrections)} customer correction(s) applied.")
    parts.append(f"Outcome: {(call.disposition or 'incomplete').replace('_', ' ')}.")

    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "generator": GENERATOR,
        "simulated": call.simulated,
        "simulation_notice": "SIMULATION MODE — timings for speech/audio are simulated; engine processing times are "
                             "measured." if call.simulated else None,
        "call": {"id": call.id, "mode": call.mode, "direction": call.direction, "status": call.status,
                 "disposition": call.disposition, "product": call.product_code, "product_version": call.product_version,
                 "scenario": call.scenario_code, "started_at": call.started_at.isoformat(),
                 "connected_at": call.connected_at.isoformat() if call.connected_at else None,
                 "ended_at": call.ended_at.isoformat() if call.ended_at else None, "duration_s": call.duration_s,
                 "language_initial": call.language_initial, "language_final": call.language_final,
                 "telephony_provider": call.telephony_provider, "provider_call_id": call.provider_call_id},
        "customer": {"name": cust.full_name if cust else None, "phone": call.phone_masked,
                     "synthetic": cust.is_synthetic if cust else None},
        "summary": " ".join(parts),
        "customer_intent": snap.get("intent"),
        "interest_confirmed": (snap.get("fields") or {}).get("customer_intent") is not None or None,
        "eligibility": eligibility,
        "fields": fields,
        "corrections": [{"field": c.field, "old": c.old_value, "new": c.new_value} for c in corrections],
        "objections": objections,
        "callbacks": [{"scheduled_for": c.scheduled_for.isoformat(), "kind": c.kind, "reason": c.reason,
                       "priority": c.priority} for c in callbacks],
        "recommended_next_action": _next_action(call, snap, callbacks),
        "language_distribution": dict(langs),
        "talk_ratio": {"customer_words": cust_words, "ai_words": ai_words,
                       "customer_share": round(cust_words / (cust_words + ai_words), 2) if cust_words + ai_words else None},
        "latency_ms": {k: latency_stats(turns, k) for k in ("stt_ms", "engine_ms", "llm_first_token_ms",
                                                              "tts_first_audio_ms", "e2e_ms", "cancel_ms")},
        "latency_measured": not call.simulated,
        "speech": metrics.get("speech"),
        "questions_asked": [q for q in (snap.get("questions") or [])],
        "unanswered_questions": [q for q in (snap.get("questions") or []) if not q.get("answered")],
        "follow_up_recommendations": _follow_ups(call, snap, callbacks),
        "interruptions": types.get(AuditEventType.CUSTOMER_INTERRUPTED, 0),
        "event_counts": dict(types),
        "usage": [{"provider": u.provider, "kind": u.kind, "metric": u.metric, "quantity": u.quantity,
                   "unit": u.unit, "estimated_cost_inr": float(u.estimated_cost_inr) if u.estimated_cost_inr is not None
                   else None, "pricing_version": u.pricing_version, "simulated": u.simulated} for u in usage],
        "estimated_cost_inr": metrics.get("estimated_cost_inr"),
        "cost_is_estimate": True,
        "pricing_placeholder": metrics.get("pricing_placeholder", True),
        "compliance": {
            "consent_validated": consent_ok, "ai_disclosure_delivered": disclosure,
            "policy_blocks": len(policy_blocks), "pii_redactions": len(pii), "opted_out": snap.get("opted_out"),
            "provider_errors": len(provider_errors), "audit_integrity": integrity,
            "findings": [f"{b.get('data', {}).get('rules')}: {b.get('redacted_output')}" for b in policy_blocks],
        },
        "transcript": [{"speaker": t.speaker, "text": t.text_redacted, "translation_en": t.translation_en,
                        "language": t.language, "offset_ms": t.offset_ms, "interrupted": t.interrupted,
                        "utterance_id": t.utterance_id} for t in transcripts],
    }
    return report


def _follow_ups(call: m.Call, snap: dict[str, Any], callbacks: list[m.Callback]) -> list[str]:
    out: list[str] = []
    fields = snap.get("fields") or {}
    if snap.get("opted_out"):
        return ["Customer opted out: number suppressed; no further contact."]
    for q in snap.get("questions") or []:
        if not q.get("answered"):
            out.append(f"Answer customer question: \"{q.get('text')}\" (no approved answer given on the call).")
    if any((o.get("type") or o.get("kind")) == "competitor_offer" for o in snap.get("objections") or []):
        out.append("Customer cited a competitor offer: human executive to review the lender's actual pricing.")
    elig = (snap.get("eligibility") or {}).get("status")
    if elig == "insufficient_information":
        out.append("Collect missing information before any eligibility assessment.")
    elif elig == "needs_review":
        out.append("Preliminary check flagged for human review (e.g. obligations vs income) before any lender step.")
    if fields.get("monthly_income") and fields["monthly_income"].get("basis") in ("declared", "customer_declared"):
        out.append("Verify declared income with documents before any lender submission (declared, not verified).")
    if not callbacks and call.disposition in ("qualified_callback", "callback_scheduled", "interested"):
        out.append("Schedule a callback: customer was interested but no callback is booked.")
    return out


def _next_action(call: m.Call, snap: dict[str, Any], callbacks: list[m.Callback]) -> str:
    from .live import recommend_next_action

    if callbacks:
        cb = callbacks[0]
        from zoneinfo import ZoneInfo

        who = "Human loan executive callback" if cb.kind == "human_executive" else "AI callback"
        when = cb.scheduled_for.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p")
        return f"{who} scheduled for {when} IST."
    return recommend_next_action(snap) if snap else "Review call."


async def generate_and_store(db: AsyncSession, call_id: str) -> dict[str, Any]:
    report = await build_report(db, call_id)
    call = await db.get(m.Call, call_id)
    # Upsert: the post-call workflow and an on-demand GET can race to create the same report.
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    now = datetime.now(UTC)
    stmt = pg_insert(m.CallReport).values(id=str(uuid.uuid4()), tenant_id=call.tenant_id, call_id=call_id,
                                          summary=report["summary"], report=report, generator=GENERATOR,
                                          generated_at=now)
    await db.execute(stmt.on_conflict_do_update(
        index_elements=[m.CallReport.call_id],
        set_={"summary": report["summary"], "report": report, "generator": GENERATOR, "generated_at": now}))
    await append_event(db, call_id=call_id, event_type=AuditEventType.REPORT_GENERATED, component="post-call",
                       provider="winfin-report", data={"generator": GENERATOR,
                                                       "disposition": report["call"]["disposition"],
                                                       "audit_integrity_valid": report["compliance"]["audit_integrity"]["valid"]})
    await db.commit()
    return report


def report_csv(report: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "key", "value"])
    for k, v in report["call"].items():
        w.writerow(["call", k, v])
    w.writerow(["summary", "text", report["summary"]])
    for f, d in report["fields"].items():
        w.writerow(["field", f, d["value"]])
    for k, s in report["latency_ms"].items():
        w.writerow(["latency_ms" + ("" if report["latency_measured"] else " (simulated call)"), k,
                    f"p50={s['p50']} p95={s['p95']} p99={s['p99']} n={s['n']}"])
    for u in report["usage"]:
        w.writerow(["usage", f"{u['provider']}:{u['metric']}", f"{u['quantity']} {u['unit']} ≈ ₹{u['estimated_cost_inr']}"])
    for k, v in report["compliance"].items():
        if k != "audit_integrity":
            w.writerow(["compliance", k, v])
    w.writerow(["compliance", "audit_integrity_valid", report["compliance"]["audit_integrity"]["valid"]])
    w.writerow([])
    w.writerow(["offset_ms", "speaker", "language", "text", "translation_en", "interrupted"])
    for t in report["transcript"]:
        w.writerow([t["offset_ms"], t["speaker"], t["language"], t["text"], t["translation_en"], t["interrupted"]])
    return buf.getvalue()


def report_pdf(report: dict[str, Any]) -> bytes:
    """PDF rendering. Indic scripts need a Unicode font; when none is installed, the PDF shows the
    English translation and notes that the native-script transcript is in the JSON/CSV exports."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font, has_unicode = _unicode_font()
    styles = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=styles["BodyText"], fontName=font, fontSize=9, leading=12)
    h = ParagraphStyle("h", parent=styles["Heading2"], textColor=colors.HexColor("#0B1F3A"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title=f"Winfin Vaani call report {report['call']['id']}")
    els: list[Any] = [Paragraph("WINFIN <font color='#2F6FDE'>Vaani</font> — Post-call report", styles["Title"])]
    if report["simulated"]:
        els.append(Paragraph("<b>SIMULATION MODE</b> — not a real customer call. Speech timings simulated.", body))
    c = report["call"]
    rows = [["Call ID", c["id"]], ["Mode", f"{c['mode']} ({c['direction']})"], ["Product", f"{c['product']} v{c['product_version']}"],
            ["Disposition", c["disposition"]], ["Duration (s)", c["duration_s"]],
            ["Language", f"{c['language_initial']} → {c['language_final']}"], ["Customer", f"{report['customer']['name']} {report['customer']['phone']}"],
            ["Estimated cost", f"INR {report['estimated_cost_inr']} (estimate{', placeholder pricing' if report['pricing_placeholder'] else ''})"]]
    t = Table([[Paragraph(str(a), body), Paragraph(str(b), body)] for a, b in rows], colWidths=[40 * mm, 130 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C5CCD6")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F4F7"))]))
    els += [t, Spacer(1, 6), Paragraph("Summary", h), Paragraph(report["summary"], body),
            Paragraph("Recommended next action", h), Paragraph(report["recommended_next_action"], body),
            Paragraph("Extracted information", h)]
    frows = [["Field", "Value", "Basis"]] + [[f, str(d["value"]), d["basis"]] for f, d in report["fields"].items()]
    ft = Table(frows, colWidths=[50 * mm, 70 * mm, 50 * mm])
    ft.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C5CCD6")),
                            ("FONTNAME", (0, 0), (-1, -1), font), ("FONTSIZE", (0, 0), (-1, -1), 8),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1F3A")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]))
    els += [ft, Paragraph("Latency (ms)" + ("" if report["latency_measured"] else " — engine measured, speech simulated"), h)]
    lrows = [["Stage", "n", "P50", "P95", "P99"]] + [[k, s["n"], s["p50"], s["p95"], s["p99"]]
                                                      for k, s in report["latency_ms"].items()]
    lt = Table(lrows)
    lt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C5CCD6")), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    comp = report["compliance"]
    els += [lt, Paragraph("Compliance", h),
            Paragraph(f"Consent validated: {comp['consent_validated']} · AI disclosure delivered: "
                      f"{comp['ai_disclosure_delivered']} · Policy blocks: {comp['policy_blocks']} · PII redactions: "
                      f"{comp['pii_redactions']} · Audit chain valid: {comp['audit_integrity']['valid']} "
                      f"({comp['audit_integrity']['events']} events)", body),
            Paragraph("Transcript" + ("" if has_unicode else " (English translation; native script in JSON/CSV export)"), h)]
    for tr in report["transcript"]:
        text = tr["text"] if has_unicode else (tr["translation_en"] or (tr["text"] if tr["text"].isascii() else "[native script — see JSON export]"))
        who = "Customer" if tr["speaker"] == "customer" else "Vaani (AI)"
        els.append(Paragraph(f"<b>{who}</b> [{tr['language']}]{' (interrupted)' if tr['interrupted'] else ''}: "
                             f"{_esc(text)}", body))
    els.append(Spacer(1, 8))
    els.append(Paragraph(f"Generated {report['generated_at']} by {report['generator']}. Indicative figures only; "
                         "not a lender approval or offer.", body))
    if not has_unicode:
        for el in els:
            if isinstance(el, Paragraph):
                el.text = el.text.replace("₹", "INR ")
    doc.build(els)
    return buf.getvalue()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _unicode_font() -> tuple[str, bool]:
    import os

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in (os.environ.get("REPORT_FONT_PATH", ""), "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"):
        if path and os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("ReportUnicode", path))
                return "ReportUnicode", False  # Latin-only Noto still can't shape Indic; keep translation fallback
            except Exception:
                pass
    return "Helvetica", False
