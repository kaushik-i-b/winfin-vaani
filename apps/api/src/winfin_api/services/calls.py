"""CallManager: binds engine, audit chain, event bus, persistence, telephony and the three modes.

Rules enforced here:
* every call passes consent / suppression / allowlist / window checks before any media;
* real modes never fall back to simulation: missing providers are a hard error;
* nothing on the audio path waits for the database (persistence is enqueued).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from winfin_compliance import (
    CallingPolicy,
    ConsentInfo,
    evaluate_calling_eligibility,
    mask_phone_number,
    normalise_msisdn,
)
from winfin_contracts.events import AuditEventType
from winfin_contracts.providers import OutboundCallRequest, ProviderError, ProviderStatus
from winfin_conversation import ConversationEngine, ConversationState, EngineConfig
from winfin_providers.exotel import chunk_bytes, clear_message, media_message, parse_inbound
from winfin_providers.registry import ProviderRegistry
from winfin_voice.pipeline import PipelineConfig, VoicePipeline

from ..config import Settings
from ..db import models as m
from ..security import (
    decrypt_field,
    encrypt_field,
    media_token,
    phone_hash,
    sign_webhook,
)
from ..telemetry import ACTIVE_CALLS, CALLS_ENDED, CALLS_STARTED
from .bus import GLOBAL, EventBus
from .catalog import PRODUCTS_BY_CODE
from .costs import estimate, price_table
from .live import LiveCall, disposition_for
from .scenarios import SCENARIOS_BY_CODE
from .simulator import SimulatedLLM, SimulationRunner
from .writer import PersistenceWriter

log = logging.getLogger("winfin.calls")
IST = ZoneInfo("Asia/Kolkata")

NON_BLOCKING_FOR_NON_REAL = {"calling_window", "frequency_daily", "frequency_weekly", "real_calls_enabled",
                             "test_number_allowlisted"}


class CallRejected(Exception):
    def __init__(self, message: str, checks: list[dict[str, Any]] | None = None, call_id: str | None = None):
        super().__init__(message)
        self.checks = checks or []
        self.call_id = call_id


class ProviderUnavailable(Exception):
    pass


def _hm(s: str) -> time:
    h, mi = s.split(":")
    return time(int(h), int(mi))


# ---------------------------------------------------------------------------- tool context
class AppToolContext:
    """Side effects requested by the engine. All writes are enqueued (off the audio path)."""

    def __init__(self, mgr: CallManager, live: LiveCall, consent_detail: str):
        self.mgr = mgr
        self.live = live
        self.consent_detail = consent_detail

    async def schedule_callback(self, call_id: str, when: datetime, reason: str) -> dict[str, Any]:
        self.mgr.writer.put("callback", {
            "id": str(uuid.uuid4()), "tenant_id": self.live.tenant_id, "call_id": call_id,
            "customer_id": self.live.customer.get("id"), "scheduled_for": when, "reason": reason,
            "kind": "ai_callback", "status": "scheduled", "priority": 3,
        })
        return {"scheduled_for": when.isoformat(), "reason": reason, "queued": True}

    async def request_human_transfer(self, call_id: str, reason: str) -> dict[str, Any]:
        # Exotel Connect Voice AI exposes no live warm transfer; a priority human callback is queued.
        when = datetime.now(UTC) + timedelta(minutes=15)
        self.mgr.writer.put("callback", {
            "id": str(uuid.uuid4()), "tenant_id": self.live.tenant_id, "call_id": call_id,
            "customer_id": self.live.customer.get("id"), "scheduled_for": when, "reason": reason,
            "kind": "human_executive", "status": "scheduled", "priority": 1,
        })
        return {"mode": "priority_human_callback", "within_minutes": 15, "reason": reason}

    async def register_opt_out(self, call_id: str, reason: str) -> dict[str, Any]:
        ph = self.live.customer.get("phone_hash")
        if ph:
            self.mgr.writer.put("suppression", {
                "id": str(uuid.uuid4()), "tenant_id": self.live.tenant_id, "phone_hash": ph,
                "phone_masked": self.live.customer.get("phone_masked", ""), "reason": reason,
                "source": "simulated_call" if self.live.simulated else "voice_call", "call_id": call_id,
            })
        return {"suppressed": bool(ph), "consents_revoked": bool(ph)}

    async def terminate_call(self, call_id: str, reason: str) -> dict[str, Any]:
        self.live.status = "ending"
        return {"terminated": True, "reason": reason}

    async def update_customer_information(self, call_id: str, field: str, value: Any) -> dict[str, Any]:
        return {"field": field, "value": value, "stored": "extracted_entities"}


# ---------------------------------------------------------------------------- transports
class BrowserTransport:
    name = "browser"

    def __init__(self, ws: WebSocket, rate: int = 16000):
        self.ws = ws
        self.input_rate = rate
        self.output_rate = rate
        self.closed = False

    async def send_audio(self, pcm16: bytes) -> None:
        if not self.closed:
            with contextlib.suppress(Exception):
                await self.ws.send_bytes(pcm16)

    async def clear(self) -> None:
        if not self.closed:
            with contextlib.suppress(Exception):
                await self.ws.send_json({"type": "clear"})

    async def close(self, reason: str) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                await self.ws.send_json({"type": "ended", "reason": reason})
                await self.ws.close()


class ExotelTransport:
    name = "exotel"

    def __init__(self, ws: WebSocket, rate: int = 8000):
        self.ws = ws
        self.input_rate = rate
        self.output_rate = rate
        self.stream_sid = ""
        self.closed = False
        self._buf = b""
        self._chunk = chunk_bytes(rate)

    async def send_audio(self, pcm16: bytes) -> None:
        if self.closed:
            return
        self._buf += pcm16
        while len(self._buf) >= self._chunk:
            part, self._buf = self._buf[: self._chunk], self._buf[self._chunk:]
            with contextlib.suppress(Exception):
                await self.ws.send_text(media_message(self.stream_sid, part))
        # flush a tail that is a multiple of 320 bytes so short sentences are not held back
        tail = len(self._buf) - len(self._buf) % 320
        if tail:
            part, self._buf = self._buf[:tail], self._buf[tail:]
            with contextlib.suppress(Exception):
                await self.ws.send_text(media_message(self.stream_sid, part))

    async def clear(self) -> None:
        self._buf = b""
        if not self.closed and self.stream_sid:
            with contextlib.suppress(Exception):
                await self.ws.send_text(clear_message(self.stream_sid))

    async def close(self, reason: str) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                await self.ws.close()  # closing the media socket ends the Exotel call


# ---------------------------------------------------------------------------- manager
class CallManager:
    def __init__(self, settings: Settings, registry: ProviderRegistry, bus: EventBus, writer: PersistenceWriter,
                 factory: async_sessionmaker[AsyncSession], post_call=None):  # noqa: ANN001
        self.settings = settings
        self.registry = registry
        self.bus = bus
        self.writer = writer
        self.factory = factory
        self.calls: dict[str, LiveCall] = {}
        self.post_call = post_call  # async callable(call_id) → report generation (Temporal or local)
        self._finalize_lock = asyncio.Lock()

    # -------------------------------------------------------------- lookups
    async def load_product(self, db: AsyncSession, tenant_id: str, code: str) -> dict[str, Any]:
        row = (await db.execute(select(m.LoanProduct).where(m.LoanProduct.tenant_id == tenant_id,
                                                            m.LoanProduct.code == code))).scalar_one_or_none()
        if row is None:
            if code in PRODUCTS_BY_CODE:
                return dict(PRODUCTS_BY_CODE[code])
            raise CallRejected(f"unknown product '{code}'")
        if not row.is_active:
            raise CallRejected(f"product '{code}' is inactive")
        ver = next((v for v in row.versions if v.version == row.current_version), row.versions[-1])
        cfg = dict(ver.config)
        cfg.update({"code": row.code, "name": row.name, "lender": row.lender, "kind": row.kind,
                    "version": ver.version})
        return cfg

    async def products_by_code(self, db: AsyncSession, tenant_id: str) -> dict[str, dict[str, Any]]:
        out = {}
        for row in (await db.execute(select(m.LoanProduct).where(m.LoanProduct.tenant_id == tenant_id))).scalars():
            with contextlib.suppress(Exception):
                out[row.code] = await self.load_product(db, tenant_id, row.code)
        return out or {k: dict(v) for k, v in PRODUCTS_BY_CODE.items()}

    async def _customer_for_phone(self, db: AsyncSession, tenant_id: str, e164: str, name: str,
                                  language: str | None, city: str | None = None) -> m.Customer:
        ph = phone_hash(e164)
        c = (await db.execute(select(m.Customer).where(m.Customer.tenant_id == tenant_id,
                                                       m.Customer.phone_hash == ph))).scalar_one_or_none()
        if c is None:
            c = m.Customer(tenant_id=tenant_id, full_name=name, phone_encrypted=encrypt_field(e164), phone_hash=ph,
                           phone_masked=mask_phone_number(e164), preferred_language=language, city=city,
                           is_synthetic=True)
            db.add(c)
            await db.flush()
        return c

    def policy(self) -> CallingPolicy:
        s = self.settings
        return CallingPolicy(window_start=_hm(s.calling_window_start), window_end=_hm(s.calling_window_end),
                             real_calls_enabled=s.enable_real_calls, allowlist=s.allowlist)

    # -------------------------------------------------------------- provider checks (no silent fallback)
    def _require_real_providers(self, mode: str) -> dict[str, Any]:
        problems = []
        stt = self.registry.stt()
        tts = self.registry.tts()
        llm = self.registry.llm()
        for kind, p in (("stt", stt), ("tts", tts), ("llm", llm)):
            st = p.info().status
            if st != ProviderStatus.READY:
                problems.append(f"{kind} provider '{p.info().name}' is {st}")
        if mode == "phone":
            tel = self.registry.telephony()
            if tel.info().status != ProviderStatus.READY:
                problems.append(f"telephony provider '{tel.info().name}' is {tel.info().status}")
            if not self.settings.public_websocket_url or not self.settings.public_base_url:
                problems.append("PUBLIC_WEBSOCKET_URL and PUBLIC_BASE_URL must be set (public HTTPS/WSS)")
        if problems:
            raise ProviderUnavailable(
                "Real mode cannot start: " + "; ".join(problems) +
                ". Configure the providers (see docs/SARVAM_SETUP.md, docs/EXOTEL_SETUP.md) or use Simulation mode. "
                "Winfin Vaani never falls back to simulation silently.")
        return {"stt": stt.info().name, "stt_model": stt.info().model, "tts": tts.info().name,
                "tts_model": tts.info().model, "llm": llm.info().name, "llm_model": llm.info().model,
                "vad": self.registry.cfg.vad_provider}

    # -------------------------------------------------------------- create
    async def create_call(self, *, tenant_id: str, user_id: str | None, mode: str, product_code: str | None = None,
                          customer_id: str | None = None, scenario_code: str | None = None,
                          language: str | None = None, phone_number: str | None = None,
                          customer_name: str | None = None, voice_id: str | None = None, speed: float = 1.0,
                          direction: str = "outbound", campaign_id: str | None = None,
                          lead_id: str | None = None) -> LiveCall:
        if mode not in ("simulation", "browser", "phone"):
            raise CallRejected(f"unknown mode '{mode}'")
        scenario = SCENARIOS_BY_CODE.get(scenario_code or "") if mode == "simulation" else None
        if mode == "simulation" and scenario is None and scenario_code:
            raise CallRejected(f"unknown scenario '{scenario_code}'")
        providers: dict[str, Any]
        if mode == "simulation":
            providers = {"stt": "simulation", "tts": "simulation", "telephony": "simulation",
                         "llm": "simulated-llm" if scenario and scenario.llm_mode == "simulated_timeout" else "rules"}
        else:
            providers = self._require_real_providers(mode)
            providers["telephony"] = "exotel" if mode == "phone" else "browser"

        async with self.factory() as db:
            if scenario:
                product_code = product_code or scenario.product
                language = language or scenario.language
            product = await self.load_product(db, tenant_id, product_code or "personal_loan")
            products = await self.products_by_code(db, tenant_id)
            # ---- customer
            if customer_id:
                cust = await db.get(m.Customer, customer_id)
                if cust is None or cust.tenant_id != tenant_id:
                    raise CallRejected("customer not found")
                e164 = decrypt_field(cust.phone_encrypted)
            elif scenario:
                e164 = scenario.phone
                cust = await self._customer_for_phone(db, tenant_id, e164, scenario.customer_name, scenario.language,
                                                      scenario.city)
            elif phone_number:
                e164 = normalise_msisdn(phone_number)
                cust = await self._customer_for_phone(db, tenant_id, e164, customer_name or "Test Customer", language)
            else:
                raise CallRejected("customer_id, phone_number or scenario_code is required")
            language = language or cust.preferred_language or "hi-IN"
            if phone_number and normalise_msisdn(phone_number) != e164:
                raise CallRejected("phone number does not match customer")

            # ---- consent, suppression, frequency
            ph = cust.phone_hash
            consent_row = (await db.execute(
                select(m.ConsentRecord).where(m.ConsentRecord.tenant_id == tenant_id, m.ConsentRecord.phone_hash == ph,
                                              m.ConsentRecord.granted.is_(True))
                .order_by(m.ConsentRecord.captured_at.desc()).limit(1))).scalar_one_or_none()
            sup_sources = set((await db.execute(select(m.SuppressionEntry.source).where(
                m.SuppressionEntry.tenant_id == tenant_id, m.SuppressionEntry.phone_hash == ph))).scalars())
            # Opt-outs captured during *simulated* calls of synthetic scenario customers do not block later
            # simulations (so demos are repeatable); any suppression blocks real calls.
            suppressed = bool(sup_sources - {"simulated_call"}) if mode == "simulation" else bool(sup_sources)
            now = datetime.now(UTC)
            q = select(func.count()).select_from(m.Call).where(m.Call.customer_id == cust.id, m.Call.mode == "phone")
            today = (await db.execute(q.where(m.Call.started_at >= now - timedelta(days=1)))).scalar_one()
            week = (await db.execute(q.where(m.Call.started_at >= now - timedelta(days=7)))).scalar_one()
            consent = None
            if consent_row:
                consent = ConsentInfo(consent_row.granted, consent_row.purpose, consent_row.captured_at,
                                      consent_row.expires_at, consent_row.revoked_at, consent_row.evidence_ref,
                                      consent_row.recording_consent)
            real = mode == "phone"
            if direction == "inbound":
                # Customer-initiated: consent to be called is not required; suppression still recorded.
                consent = ConsentInfo(True, "callback_requested", now, evidence_ref="inbound_call")
            elig = evaluate_calling_eligibility(number=e164, consent=consent, suppressed=suppressed and real,
                                                attempts_today=today, attempts_week=week, policy=self.policy(),
                                                real_call=real and direction == "outbound")
            if suppressed and not real:
                elig.checks.append(type(elig.checks[0])("not_suppressed", False, "Number is on suppression list"))
            blocking = [c for c in elig.checks if not c.passed and (real or c.name not in NON_BLOCKING_FOR_NON_REAL)]
            recording = bool(self.settings.enable_recording and consent and consent.recording_consent and real)

            call = m.Call(tenant_id=tenant_id, customer_id=cust.id, campaign_id=campaign_id, lead_id=lead_id,
                          product_code=product["code"], product_version=product.get("version"), mode=mode,
                          simulated=mode == "simulation", direction=direction,
                          status="rejected" if blocking else "requested", language_initial=language,
                          telephony_provider=providers.get("telephony"), scenario_code=scenario_code,
                          phone_masked=cust.phone_masked,
                          consent_snapshot={"purpose": consent.purpose if consent else None,
                                            "evidence": consent.evidence_ref if consent else None,
                                            "recording_consent": bool(consent and consent.recording_consent)},
                          eligibility_check=elig.to_dict(), recording_authorised=recording, created_by=user_id)
            db.add(call)
            await db.flush()
            sess = m.CallSession(tenant_id=tenant_id, call_id=call.id, transport=providers.get("telephony", mode),
                                 stt_provider=providers.get("stt"), tts_provider=providers.get("tts"),
                                 llm_provider=providers.get("llm"), llm_model=providers.get("llm_model"))
            db.add(sess)
            await db.commit()
            customer = {"id": cust.id, "full_name": cust.full_name, "phone_masked": cust.phone_masked,
                        "phone_hash": ph, "city": cust.city, "segment": cust.segment,
                        "synthetic": cust.is_synthetic}

        live = LiveCall(id=call.id, tenant_id=tenant_id, session_id=sess.id, mode=mode, customer=customer,
                        product=product, language=language, bus=self.bus, writer=self.writer,
                        simulated=mode == "simulation", scenario_code=scenario_code, created_by=user_id,
                        voice_id=voice_id, phone_e164=e164, providers=providers)
        live.direction = direction  # type: ignore[attr-defined]
        live.recording = recording  # type: ignore[attr-defined]
        live.campaign_id = campaign_id  # type: ignore[attr-defined]
        live.lead_id = lead_id  # type: ignore[attr-defined]
        await live.emit(AuditEventType.CALL_REQUESTED, component="call-manager", provider=providers.get("telephony"),
                        data={"mode": mode, "direction": direction, "product": product["code"],
                              "product_version": product.get("version"), "language": language,
                              "scenario": scenario_code, "customer": cust.phone_masked,
                              "providers": providers, "requested_by": user_id})
        if blocking:
            await live.emit(AuditEventType.CONSENT_REJECTED, component="compliance", status="blocked",
                            policy_reference="Winfin Calling Policy CP-1 (consent, DND/suppression, window, allowlist)",
                            data=elig.to_dict())
            live.status = "rejected"
            live.ended_at = datetime.now(UTC)
            await self.writer.flush(call_id=live.id)
            raise CallRejected("Call blocked by pre-call compliance checks: " +
                               "; ".join(f"{c.name}: {c.detail}" for c in blocking), elig.to_dict()["checks"], call.id)
        await live.emit(AuditEventType.CONSENT_VALIDATED, component="compliance",
                        policy_reference="Winfin Calling Policy CP-1", data=elig.to_dict())

        # ---- engine
        state = ConversationState(call_id=call.id, customer_name=customer["full_name"], product_code=product["code"],
                                  language=language)
        llm = None
        use_llm = False
        if mode == "simulation":
            if scenario and scenario.llm_mode == "simulated_timeout":
                llm, use_llm = SimulatedLLM(), True
        elif providers["llm"] != "rules":
            llm, use_llm = self.registry.llm(), True
        consent_detail = ""
        if consent and consent.evidence_ref:
            consent_detail = consent.evidence_ref
        live.engine = ConversationEngine(
            state=state, product=product, emit=live.emit, llm=llm,
            tool_ctx=AppToolContext(self, live, consent_detail),
            config=EngineConfig(recording_enabled=recording, use_llm=use_llm), products_by_code=products,
        )
        self.calls[live.id] = live
        CALLS_STARTED.labels(mode).inc()
        ACTIVE_CALLS.labels(mode).inc()
        await self.bus.publish(GLOBAL, {"type": "call_started", "call": live.summary()})
        return live

    # -------------------------------------------------------------- start per mode
    async def start_simulation(self, live: LiveCall, speed: float = 1.0) -> None:
        scenario = SCENARIOS_BY_CODE[live.scenario_code or "S01"]
        live.provider_call_id = f"SIM-{live.id[:8]}"
        runner = SimulationRunner(live, scenario, speed=speed, on_finish=self.finalize)
        live.task = asyncio.create_task(runner.run(), name=f"sim-{live.id}")

    async def start_phone(self, live: LiveCall) -> None:
        s = self.settings
        tel = self.registry.telephony("exotel")
        token = media_token(live.id, ttl_s=900)
        base_ws = s.public_websocket_url.rstrip("/")  # type: ignore[union-attr]
        stream_url = f"{base_ws}/ws/exotel/{live.id}?token={token}&sample-rate={s.exotel_sample_rate}"
        status_url = (f"{s.public_base_url.rstrip('/')}/api/webhooks/exotel/status/{live.id}"  # type: ignore[union-attr]
                      f"?sig={sign_webhook(live.id)}")
        await live.emit(AuditEventType.CALL_INITIATED, component="telephony", provider="exotel",
                        data={"stream_url_host": base_ws.split("/")[2] if "//" in base_ws else base_ws,
                              "record": getattr(live, "recording", False), "time_limit_s": s.max_call_duration_s})
        try:
            res = await tel.start_outbound_call(OutboundCallRequest(
                call_id=live.id, to_number=live.phone_e164 or "", stream_url=stream_url,
                status_callback_url=status_url, record=getattr(live, "recording", False),
                time_limit_s=s.max_call_duration_s, custom_field=live.id))
        except ProviderError as exc:
            await live.emit(AuditEventType.PROVIDER_ERROR, component="telephony", provider="exotel", status="error",
                            error_details=str(exc)[:500])
            live.status = "failed"
            await self.finalize(live, reason="telephony_error")
            raise
        live.provider_call_id = res.provider_call_id
        live.status = "ringing"
        await live.emit(AuditEventType.CALL_RINGING, component="telephony", provider="exotel",
                        data={"provider_call_id": res.provider_call_id, "provider_status": res.status})
        await live.publish("call", {"status": "ringing"})
        live.task = asyncio.create_task(self._phone_timeout(live, 90), name=f"ring-{live.id}")

    async def _phone_timeout(self, live: LiveCall, seconds: int) -> None:
        await asyncio.sleep(seconds)
        if live.pipeline is None and not live.finalized:
            await live.emit(AuditEventType.CALL_DISCONNECTED, component="telephony", provider="exotel",
                            status="timeout", data={"reason": "media stream did not connect"})
            await self.finalize(live, reason="no_answer")

    # -------------------------------------------------------------- media attachments
    def _pipeline(self, live: LiveCall, transport: Any, tts_rate: int) -> VoicePipeline:
        translator = None
        if self.settings.enable_translation:
            tr = self.registry.translation()

            async def translator(text: str, lang: str) -> str | None:
                return await tr.translate(text, source=lang, target="en-IN")

        return VoicePipeline(transport=transport, stt=self.registry.stt(), tts=self.registry.tts(),
                             vad=self.registry.vad(), engine=live.engine, emit=live.emit, publish=live.publish,
                             config=PipelineConfig(tts_rate=tts_rate, voice_id=live.voice_id or ""),
                             translator=translator)

    async def attach_browser(self, live: LiveCall, ws: WebSocket) -> None:
        transport = BrowserTransport(ws, 16000)
        live.pipeline = self._pipeline(live, transport, 16000)
        from datetime import datetime as _dt

        live.status = "connected"
        live.connected_at = _dt.now(UTC)
        await live.emit(AuditEventType.CALL_CONNECTED, component="telephony", provider="browser")
        await live.publish("call", {"status": "connected"})
        try:
            await live.pipeline.start()
        except ProviderError as exc:
            await ws.send_json({"type": "error", "message": f"STT connection failed: {exc}"})
            await self.finalize(live, reason="provider_error")
            return
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes"):
                    live.pipeline.push_audio(msg["bytes"])
                elif msg.get("text") == '{"type":"hangup"}':
                    break
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await live.pipeline.stop("browser_disconnected")
            await self.finalize(live, reason=live.engine.state.end_reason or "browser_disconnected")  # type: ignore[union-attr]

    async def attach_exotel(self, live: LiveCall | None, ws: WebSocket, sample_rate: int,
                            inbound_tenant: str | None = None) -> None:
        transport = ExotelTransport(ws, sample_rate)
        try:
            while True:
                raw = await ws.receive_text()
                ev = parse_inbound(raw)
                if ev is None:
                    continue
                if ev.event == "connected":
                    continue
                if ev.event == "start":
                    transport.stream_sid = ev.stream_sid or ""
                    if live is None:  # inbound call
                        live = await self.create_call(tenant_id=inbound_tenant or "", user_id=None, mode="phone",
                                                      phone_number=ev.from_number or "", direction="inbound",
                                                      customer_name="Inbound caller")
                        live.provider_call_id = ev.call_sid
                    live.status = "connected"
                    live.connected_at = datetime.now(UTC)
                    await live.emit(AuditEventType.CALL_CONNECTED, component="telephony", provider="exotel",
                                    data={"provider_call_id": ev.call_sid, "stream_sid": ev.stream_sid,
                                          "media_format": (ev.raw.get("start") or {}).get("media_format")})
                    await live.publish("call", {"status": "connected"})
                    live.pipeline = self._pipeline(live, transport, 16000)
                    await live.pipeline.start()
                elif ev.event == "media" and live and live.pipeline and ev.audio:
                    live.pipeline.push_audio(ev.audio)
                elif ev.event == "dtmf" and live:
                    await live.emit(AuditEventType.OPERATOR_ACTION, component="telephony", provider="exotel",
                                    data={"dtmf": ev.dtmf, "note": "DTMF received (no IVR menus are used)"})
                elif ev.event == "stop":
                    break
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if live is not None:
                if live.pipeline:
                    await live.pipeline.stop("telephony_stream_closed")
                await self.finalize(live, reason=(live.engine.state.end_reason if live.engine else None)
                                    or "customer_hung_up")

    # -------------------------------------------------------------- operator actions
    async def operator_action(self, live: LiveCall, action: str, user_id: str, payload: dict[str, Any]) -> dict:
        eng = live.engine
        assert eng is not None
        await live.emit(AuditEventType.OPERATOR_ACTION, component="operator-console",
                        data={"action": action, "user_id": user_id, **{k: v for k, v in payload.items()
                                                                      if k in ("when", "reason")}})
        p = live.pipeline
        if action in ("mute", "unmute"):
            if p:
                p.muted = action == "mute"
            return {"muted": action == "mute"}
        if action in ("pause", "resume"):
            if p:
                p.paused = action == "pause"
            return {"paused": action == "pause"}
        if action == "end":
            eng.state.ended, eng.state.end_reason = True, eng.state.end_reason or "operator_ended"
            if p:
                await p.stop("operator_ended")
            if live.task and not live.task.done():
                live.task.cancel()
            await self.finalize(live, reason="operator_ended")
            return {"ended": True}
        if action == "transfer":
            await eng.tools.run("request_human_transfer", {"reason": "operator_initiated"}, origin="operator")
            eng.state.human_requested = True
            await live.emit(AuditEventType.HUMAN_TRANSFER_REQUESTED, component="operator-console",
                            data={"mode": "priority_human_callback", "initiated_by": "operator"})
            return {"queued": True}
        if action == "callback":
            when = datetime.fromisoformat(payload["when"]) if payload.get("when") else datetime.now(IST) + timedelta(days=1)
            await eng.tools.run("schedule_callback", {"when": when, "reason": "operator_scheduled"}, origin="operator")
            await live.emit(AuditEventType.CALLBACK_SCHEDULED, component="operator-console",
                            data={"scheduled_for": when.isoformat(), "reason": "operator_scheduled"})
            return {"scheduled_for": when.isoformat()}
        if action == "dnc":
            await eng.tools.run("register_opt_out", {"reason": "operator_marked_dnc"}, origin="operator")
            eng.state.opted_out = True
            await live.emit(AuditEventType.CUSTOMER_OPTED_OUT, component="operator-console",
                            policy_reference="TRAI TCCCPR 2018 — honour opt-out; DPDP Act 2023 s.6(4) withdrawal",
                            data={"initiated_by": "operator"})
            return {"suppressed": True}
        raise CallRejected(f"unknown action '{action}'")

    # -------------------------------------------------------------- finalisation
    async def finalize(self, live: LiveCall, reason: str | None = None) -> None:
        async with self._finalize_lock:
            if live.finalized:
                return
            live.finalized = True
        eng = live.engine
        end_reason = (eng.state.end_reason if eng and eng.state.end_reason else None) or reason or "completed"
        live.ended_at = datetime.now(UTC)
        if live.status not in ("rejected", "failed"):
            live.status = "completed" if live.connected_at else "failed"
        interest = eng.state.interest_confirmed if eng else None
        disposition = disposition_for(end_reason, interest)
        live.disposition = disposition
        duration = (live.ended_at - live.connected_at).total_seconds() if live.connected_at else 0.0
        await live.emit(AuditEventType.CALL_DISCONNECTED, component="telephony",
                        provider=live.providers.get("telephony"),
                        data={"reason": end_reason, "disposition": disposition, "duration_s": round(duration, 1)})
        usage = self._usage_rows(live, duration)
        table = await self._pricing(live.tenant_id)
        priced = estimate(usage, table)
        metrics = {"turns": live.turn_metrics, "usage": priced, "simulated": live.simulated,
                   "estimated_cost_inr": round(sum(u["estimated_cost_inr"] or 0 for u in priced), 4),
                   "pricing_placeholder": any(u["is_placeholder"] for u in priced),
                   "speech": self._speech(live, duration)}
        snap = live.state_view() if eng else {}
        call_id = live.id

        async def _update(db: AsyncSession) -> None:
            call = await db.get(m.Call, call_id)
            if call is None:
                return
            call.status = live.status
            call.disposition = disposition
            call.language_final = eng.state.language if eng else live.language
            call.provider_call_id = live.provider_call_id
            call.connected_at = live.connected_at
            call.ended_at = live.ended_at
            call.duration_s = round(duration, 2)
            call.state_snapshot = _jsonable(snap)
            call.metrics = _jsonable(metrics)
            sess = (await db.execute(select(m.CallSession).where(m.CallSession.call_id == call_id))).scalar_one_or_none()
            if sess:
                sess.ended_at = live.ended_at
            for u in priced:
                db.add(m.ProviderUsage(tenant_id=live.tenant_id, call_id=call_id, provider=u["provider"],
                                       kind=u["kind"], metric=u["metric"], quantity=u["quantity"], unit=u["unit"],
                                       simulated=u["simulated"], estimated_cost_inr=u["estimated_cost_inr"],
                                       pricing_version=u["pricing_version"]))
            for t in live.turn_metrics:
                db.add(m.ConversationTurn(call_id=call_id, turn_index=t.get("turn", 0), language=t.get("language"),
                                          stt_ms=t.get("stt_ms"), llm_first_token_ms=t.get("llm_first_token_ms"),
                                          tts_first_audio_ms=t.get("tts_first_audio_ms"), e2e_ms=t.get("e2e_ms"),
                                          interrupted=bool(t.get("interrupted")), cancel_ms=t.get("cancel_ms"),
                                          simulated=bool(t.get("simulated"))))
            lead_id = getattr(live, "lead_id", None)
            if lead_id:
                lead = await db.get(m.Lead, lead_id)
                if lead:
                    lead.status = {"callback_scheduled": "callback", "opted_out": "opted_out",
                                   "not_interested": "not_interested", "interested": "qualified"}.get(disposition,
                                                                                                    "contacted")
                    lead.updated_at = datetime.now(UTC)

        self.writer.put("custom", _update, call_id=live.id)
        await live.publish("ended", {"reason": end_reason, "disposition": disposition, "duration_s": round(duration, 1)})
        await self.bus.publish(GLOBAL, {"type": "call_ended", "call": live.summary(), "disposition": disposition})
        CALLS_ENDED.labels(live.mode, disposition).inc()
        ACTIVE_CALLS.labels(live.mode).dec()
        if self.post_call and live.status != "rejected":
            asyncio.create_task(self._post_call(live))

    async def _post_call(self, live: LiveCall) -> None:
        try:
            # Post-call steps append to the call's audit chain from the DB, so every in-call event must be
            # committed first; otherwise sequence numbers would collide with events still in the writer queue.
            if not await self.writer.flush(call_id=live.id, timeout=120):
                log.error("post-call for %s deferred: audit events still pending after 120 s", live.id)
                await self.writer.flush(call_id=live.id, timeout=600)
            await self.post_call(live.id)
        except Exception:
            log.exception("post-call workflow failed for %s", live.id)
        finally:
            await asyncio.sleep(120)
            self.calls.pop(live.id, None)

    async def _pricing(self, tenant_id: str) -> dict[tuple[str, str], dict[str, Any]]:
        try:
            async with self.factory() as db:
                rows = (await db.execute(select(m.ProviderPricing).where(
                    m.ProviderPricing.tenant_id == tenant_id, m.ProviderPricing.effective_to.is_(None)))).scalars().all()
            return price_table([{"provider": r.provider, "kind": r.kind, "metric": r.metric, "unit": r.unit,
                                 "unit_size": r.unit_size, "price": float(r.price), "version": r.version,
                                 "is_placeholder": r.is_placeholder} for r in rows] or None)
        except Exception:
            return price_table(None)

    @staticmethod
    def _speech(live: LiveCall, duration_s: float) -> dict[str, Any]:
        if live.simulated:
            u = live.sim_usage or {}
            cust, ai = float(u.get("customer_speech_s", 0)), float(u.get("ai_speech_s", 0))
            # Simulated timings are nominal (independent of playback speed), so silence is the scripted pauses.
            return {"customer_s": round(cust, 1), "ai_s": round(ai, 1),
                    "silence_s": round(float(u.get("silence_s", 0)), 1), "measured": False}
        if live.pipeline is not None:
            cust, ai = live.pipeline.usage.customer_speech_s, live.pipeline.usage.ai_speech_s
        else:
            cust = ai = 0.0
        return {"customer_s": round(cust, 1), "ai_s": round(ai, 1),
                "silence_s": round(max(0.0, duration_s - cust - ai), 1),
                "measured": not live.simulated and live.pipeline is not None}

    def _usage_rows(self, live: LiveCall, duration_s: float) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        sim = live.simulated

        def add(provider: str, kind: str, metric: str, qty: float, unit: str) -> None:
            if qty:
                rows.append({"provider": provider, "kind": kind, "metric": metric, "quantity": round(qty, 3),
                             "unit": unit, "simulated": sim})

        eng = live.engine
        if sim:
            u = live.sim_usage
            # Simulation: what the same conversation WOULD consume on real providers (flagged simulated).
            add("sarvam", "stt", "audio_seconds", u.get("customer_speech_s", 0) + 2, "seconds")
            add("sarvam", "tts", "characters", u.get("tts_characters", 0), "characters")
            add("exotel", "telephony", "call_minutes", duration_s / 60, "minutes")
            add("infrastructure", "compute", "call_minutes", duration_s / 60, "minutes")
        else:
            p = live.pipeline
            if p is not None:
                add(live.providers.get("stt", "sarvam"), "stt", "audio_seconds", p.usage.stt_audio_s, "seconds")
                add(live.providers.get("tts", "sarvam"), "tts", "characters", p.usage.tts_characters, "characters")
            if live.mode == "phone":
                add("exotel", "telephony", "call_minutes", duration_s / 60, "minutes")
            add("infrastructure", "compute", "call_minutes", duration_s / 60, "minutes")
        if eng is not None and eng.usage["llm_requests"]:
            prov = live.providers.get("llm", "openai")
            add(prov, "llm", "input_tokens", eng.usage["input_tokens"], "tokens")
            add(prov, "llm", "output_tokens", eng.usage["output_tokens"], "tokens")
        return rows

    # -------------------------------------------------------------- webhooks
    async def exotel_status(self, call_id: str, form: dict[str, Any]) -> None:
        live = self.calls.get(call_id)
        status = str(form.get("Status") or form.get("CallStatus") or "").lower()
        data = {k: form.get(k) for k in ("CallSid", "Status", "CallStatus", "EventType", "Duration",
                                         "RecordingUrl", "DialCallStatus") if form.get(k) is not None}
        if live is not None:
            await live.emit(AuditEventType.OPERATOR_ACTION, component="telephony-webhook", provider="exotel",
                            data={"webhook": "status_callback", **data})
            if status in ("failed", "busy", "no-answer", "canceled") and not live.finalized:
                live.status = "failed"
                await self.finalize(live, reason=status.replace("-", "_"))
        if form.get("RecordingUrl"):
            async def _rec(db: AsyncSession) -> None:
                call = await db.get(m.Call, call_id)
                if call and call.recording_authorised:
                    db.add(m.CallRecording(call_id=call_id, storage_key=f"exotel:{form.get('CallSid')}",
                                           provider_url=str(form["RecordingUrl"]), authorised=True,
                                           delete_after=datetime.now(UTC) + timedelta(days=90)))
            self.writer.put("custom", _rec, call_id=call_id)


def _jsonable(obj: Any) -> Any:
    import json

    return json.loads(json.dumps(obj, default=str))
