"""LiveCall: one in-progress conversation (any mode) and its audited event stream."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from winfin_audit import AuditChain
from winfin_contracts.events import AuditEvent, AuditEventType
from winfin_conversation import ConversationEngine

from ..telemetry import AUDIT_EVENTS, PROVIDER_ERRORS

if TYPE_CHECKING:
    from .bus import EventBus
    from .writer import PersistenceWriter

MAX_EVENTS_IN_MEMORY = 3000


@dataclass
class LiveCall:
    id: str
    tenant_id: str
    session_id: str
    mode: str  # simulation | browser | phone
    customer: dict[str, Any]
    product: dict[str, Any]
    language: str
    bus: EventBus
    writer: PersistenceWriter
    simulated: bool = False
    scenario_code: str | None = None
    created_by: str | None = None
    voice_id: str | None = None
    phone_e164: str | None = None  # kept in memory only, never logged
    status: str = "requested"
    chain: AuditChain = field(default_factory=AuditChain)
    engine: ConversationEngine | None = None
    pipeline: Any = None
    task: Any = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_mono: float = field(default_factory=time.monotonic)
    connected_at: datetime | None = None
    ended_at: datetime | None = None
    disposition: str | None = None
    provider_call_id: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    turn_metrics: list[dict[str, Any]] = field(default_factory=list)
    sim_usage: dict[str, float] = field(default_factory=dict)
    providers: dict[str, Any] = field(default_factory=dict)
    finalized: bool = False
    correlation_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])

    def offset_ms(self) -> float:
        return round((time.monotonic() - self.started_mono) * 1000, 1)

    async def emit(self, event_type: AuditEventType, **fields: Any) -> AuditEvent:
        fields.setdefault("component", "system")
        ev = AuditEvent(
            call_id=self.id, tenant_id=self.tenant_id, session_id=self.session_id, event_type=event_type,
            simulated=self.simulated, correlation_id=fields.pop("correlation_id", self.correlation_id), **fields,
        )
        ev.data.setdefault("offset_ms", self.offset_ms())
        self.chain.seal(ev)
        self.writer.put("audit", ev)
        payload = ev.model_dump(mode="json")
        payload["timestamp"] = ev.iso_ts()
        self.events.append(payload)
        if len(self.events) > MAX_EVENTS_IN_MEMORY:
            del self.events[: len(self.events) - MAX_EVENTS_IN_MEMORY]
        AUDIT_EVENTS.labels(str(event_type), str(self.simulated)).inc()
        if event_type == AuditEventType.PROVIDER_ERROR:
            PROVIDER_ERRORS.labels(fields.get("component", "?"), fields.get("provider") or "?").inc()
        await self.bus.publish(self.id, {"type": "audit", "call_id": self.id, "event": payload})
        if event_type in (AuditEventType.CUSTOMER_FIELD_EXTRACTED, AuditEventType.CUSTOMER_FIELD_CORRECTED,
                          AuditEventType.STAGE_CHANGED, AuditEventType.LANGUAGE_SWITCHED,
                          AuditEventType.CALLBACK_SCHEDULED, AuditEventType.CUSTOMER_OPTED_OUT,
                          AuditEventType.HUMAN_TRANSFER_REQUESTED, AuditEventType.TOOL_EXECUTION_COMPLETED):
            await self.publish_state()
        return ev

    async def publish(self, kind: str, payload: dict[str, Any]) -> None:
        msg = {"type": kind, "call_id": self.id, "simulated": self.simulated, **payload}
        if kind == "transcript" and payload.get("final"):
            entry = {
                "utterance_id": payload.get("utterance_id") or str(uuid.uuid4()),
                "speaker": payload["speaker"], "text": payload["text"], "language": payload.get("language"),
                "translation": payload.get("translation"), "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "offset_ms": self.offset_ms(), "interrupted": False, "source": payload.get("source"),
                "stt_ms": payload.get("stt_ms"),
            }
            msg.update(entry)
            self.transcript.append(entry)
            self.writer.put("transcript", {
                "call_id": self.id, "utterance_id": entry["utterance_id"], "speaker": entry["speaker"],
                "text": entry["text"], "translation_en": entry["translation"], "language": entry["language"],
                "source": entry["source"], "offset_ms": entry["offset_ms"], "ts": entry["ts"],
            })
        elif kind == "translation":
            for t in self.transcript:
                if t["utterance_id"] == payload.get("utterance_id"):
                    t["translation"] = payload.get("translation")
            self.writer.put("transcript", {"call_id": self.id, "utterance_id": payload.get("utterance_id"),
                                           "translation_en": payload.get("translation"), "speaker": "customer",
                                           "text": ""})
        elif kind == "interrupted":
            for t in self.transcript:
                if t["utterance_id"] == payload.get("utterance_id"):
                    t["interrupted"] = True
                    self.writer.put("transcript", {"call_id": self.id, "utterance_id": t["utterance_id"],
                                                   "interrupted": True, "speaker": "ai", "text": t["text"]})
        await self.bus.publish(self.id, msg)

    async def publish_state(self) -> None:
        if self.engine is None:
            return
        await self.bus.publish(self.id, {"type": "state", "call_id": self.id, "state": self.state_view()})

    def state_view(self) -> dict[str, Any]:
        assert self.engine is not None
        snap = self.engine.state.snapshot()
        snap["product"] = {"code": self.product["code"], "name": self.product["name"], "lender": self.product["lender"],
                           "version": self.product.get("version")}
        snap["recommended_next_action"] = recommend_next_action(snap)
        return snap

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id, "mode": self.mode, "simulated": self.simulated, "status": self.status,
            "scenario_code": self.scenario_code, "customer_name": self.customer.get("full_name"),
            "phone_masked": self.customer.get("phone_masked"), "product_code": self.product["code"],
            "product_name": self.product["name"], "language": self.engine.state.language if self.engine else self.language,
            "started_at": self.started_at.isoformat(), "connected_at": self.connected_at.isoformat() if self.connected_at else None,
            "stage": str(self.engine.state.stage) if self.engine else None, "providers": self.providers,
            "disposition": self.disposition,
            "duration_s": round((self.ended_at - self.connected_at).total_seconds(), 1)
            if self.ended_at and self.connected_at else None,
        }


def recommend_next_action(snap: dict[str, Any]) -> str:
    if snap.get("opted_out"):
        return "Do not contact. Number suppressed."
    if snap.get("human_requested"):
        return "Assign to a human loan executive (priority callback queued)."
    if snap.get("callback_at"):
        return f"Callback scheduled for {snap['callback_at'][:16].replace('T', ' ')} IST."
    elig = (snap.get("eligibility") or {}).get("status")
    if elig == "needs_review":
        return "Specialist review: amount high relative to declared income/obligations."
    if elig == "preliminarily_eligible":
        return "Confirm interest and schedule document collection with a specialist."
    if snap.get("missing"):
        return "Collect: " + ", ".join(m.replace("_", " ") for m in snap["missing"])
    return "Continue conversation."


def disposition_for(end_reason: str | None, interest: bool | None) -> str:
    mapping = {
        "callback_scheduled": "qualified_callback" if interest else "callback_scheduled",
        "opted_out": "opted_out",
        "human_transfer_requested": "human_transfer",
        "not_interested": "not_interested",
        "not_interested_after_offer": "not_interested",
        "no_response": "no_response",
        "operator_ended": "operator_ended",
        "do_not_call": "opted_out",
        "provider_failure": "technical_failure",
        "internal_error": "technical_failure",
    }
    return mapping.get(end_reason or "", "incomplete")


def ist_now() -> datetime:
    return datetime.now(UTC) + timedelta(hours=5, minutes=30)
