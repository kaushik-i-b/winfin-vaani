"""Audit / live event contracts shared by backend, workers and the web client."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AuditEventType(StrEnum):
    CALL_REQUESTED = "CALL_REQUESTED"
    CONSENT_VALIDATED = "CONSENT_VALIDATED"
    CONSENT_REJECTED = "CONSENT_REJECTED"
    CALL_INITIATED = "CALL_INITIATED"
    CALL_RINGING = "CALL_RINGING"
    CALL_CONNECTED = "CALL_CONNECTED"
    AUDIO_STREAM_CONNECTED = "AUDIO_STREAM_CONNECTED"
    AI_DISCLOSURE_DELIVERED = "AI_DISCLOSURE_DELIVERED"
    CUSTOMER_SPEECH_STARTED = "CUSTOMER_SPEECH_STARTED"
    CUSTOMER_SPEECH_ENDED = "CUSTOMER_SPEECH_ENDED"
    LANGUAGE_DETECTED = "LANGUAGE_DETECTED"
    LANGUAGE_SWITCHED = "LANGUAGE_SWITCHED"
    TRANSCRIPT_PARTIAL = "TRANSCRIPT_PARTIAL"
    TRANSCRIPT_FINAL = "TRANSCRIPT_FINAL"
    CUSTOMER_FIELD_EXTRACTED = "CUSTOMER_FIELD_EXTRACTED"
    CUSTOMER_FIELD_CORRECTED = "CUSTOMER_FIELD_CORRECTED"
    STAGE_CHANGED = "STAGE_CHANGED"
    LLM_REQUEST_STARTED = "LLM_REQUEST_STARTED"
    LLM_RESPONSE_RECEIVED = "LLM_RESPONSE_RECEIVED"
    TOOL_EXECUTION_STARTED = "TOOL_EXECUTION_STARTED"
    TOOL_EXECUTION_COMPLETED = "TOOL_EXECUTION_COMPLETED"
    KNOWLEDGE_RETRIEVED = "KNOWLEDGE_RETRIEVED"
    POLICY_CHECK_PASSED = "POLICY_CHECK_PASSED"
    POLICY_CHECK_BLOCKED = "POLICY_CHECK_BLOCKED"
    PII_REDACTED = "PII_REDACTED"
    TTS_GENERATION_STARTED = "TTS_GENERATION_STARTED"
    AUDIO_PLAYBACK_STARTED = "AUDIO_PLAYBACK_STARTED"
    AUDIO_PLAYBACK_COMPLETED = "AUDIO_PLAYBACK_COMPLETED"
    CUSTOMER_INTERRUPTED = "CUSTOMER_INTERRUPTED"
    RESPONSE_CANCELLED = "RESPONSE_CANCELLED"
    CALLBACK_SCHEDULED = "CALLBACK_SCHEDULED"
    HUMAN_TRANSFER_REQUESTED = "HUMAN_TRANSFER_REQUESTED"
    CUSTOMER_OPTED_OUT = "CUSTOMER_OPTED_OUT"
    CALL_DISCONNECTED = "CALL_DISCONNECTED"
    REPORT_GENERATED = "REPORT_GENERATED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    OPERATOR_ACTION = "OPERATOR_ACTION"


class EventCategory(StrEnum):
    CALL = "call"
    COMPLIANCE = "compliance"
    AUDIO = "audio"
    SPEECH = "speech"
    TRANSCRIPT = "transcript"
    EXTRACTION = "extraction"
    LLM = "llm"
    TOOL = "tool"
    POLICY = "policy"
    PLAYBACK = "playback"
    WORKFLOW = "workflow"
    ERROR = "error"
    OPERATOR = "operator"


CATEGORY_BY_TYPE: dict[AuditEventType, EventCategory] = {
    AuditEventType.CALL_REQUESTED: EventCategory.CALL,
    AuditEventType.CONSENT_VALIDATED: EventCategory.COMPLIANCE,
    AuditEventType.CONSENT_REJECTED: EventCategory.COMPLIANCE,
    AuditEventType.CALL_INITIATED: EventCategory.CALL,
    AuditEventType.CALL_RINGING: EventCategory.CALL,
    AuditEventType.CALL_CONNECTED: EventCategory.CALL,
    AuditEventType.AUDIO_STREAM_CONNECTED: EventCategory.AUDIO,
    AuditEventType.AI_DISCLOSURE_DELIVERED: EventCategory.COMPLIANCE,
    AuditEventType.CUSTOMER_SPEECH_STARTED: EventCategory.SPEECH,
    AuditEventType.CUSTOMER_SPEECH_ENDED: EventCategory.SPEECH,
    AuditEventType.LANGUAGE_DETECTED: EventCategory.SPEECH,
    AuditEventType.LANGUAGE_SWITCHED: EventCategory.SPEECH,
    AuditEventType.TRANSCRIPT_PARTIAL: EventCategory.TRANSCRIPT,
    AuditEventType.TRANSCRIPT_FINAL: EventCategory.TRANSCRIPT,
    AuditEventType.CUSTOMER_FIELD_EXTRACTED: EventCategory.EXTRACTION,
    AuditEventType.CUSTOMER_FIELD_CORRECTED: EventCategory.EXTRACTION,
    AuditEventType.STAGE_CHANGED: EventCategory.LLM,
    AuditEventType.LLM_REQUEST_STARTED: EventCategory.LLM,
    AuditEventType.LLM_RESPONSE_RECEIVED: EventCategory.LLM,
    AuditEventType.TOOL_EXECUTION_STARTED: EventCategory.TOOL,
    AuditEventType.TOOL_EXECUTION_COMPLETED: EventCategory.TOOL,
    AuditEventType.KNOWLEDGE_RETRIEVED: EventCategory.TOOL,
    AuditEventType.POLICY_CHECK_PASSED: EventCategory.POLICY,
    AuditEventType.POLICY_CHECK_BLOCKED: EventCategory.POLICY,
    AuditEventType.PII_REDACTED: EventCategory.COMPLIANCE,
    AuditEventType.TTS_GENERATION_STARTED: EventCategory.PLAYBACK,
    AuditEventType.AUDIO_PLAYBACK_STARTED: EventCategory.PLAYBACK,
    AuditEventType.AUDIO_PLAYBACK_COMPLETED: EventCategory.PLAYBACK,
    AuditEventType.CUSTOMER_INTERRUPTED: EventCategory.SPEECH,
    AuditEventType.RESPONSE_CANCELLED: EventCategory.PLAYBACK,
    AuditEventType.CALLBACK_SCHEDULED: EventCategory.WORKFLOW,
    AuditEventType.HUMAN_TRANSFER_REQUESTED: EventCategory.WORKFLOW,
    AuditEventType.CUSTOMER_OPTED_OUT: EventCategory.COMPLIANCE,
    AuditEventType.CALL_DISCONNECTED: EventCategory.CALL,
    AuditEventType.REPORT_GENERATED: EventCategory.WORKFLOW,
    AuditEventType.PROVIDER_ERROR: EventCategory.ERROR,
    AuditEventType.OPERATOR_ACTION: EventCategory.OPERATOR,
}


def utcnow() -> datetime:
    return datetime.now(UTC)


class AuditEvent(BaseModel):
    """One observable system event. Never carries private model reasoning."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    call_id: str
    tenant_id: str
    session_id: str
    sequence: int = 0
    timestamp: datetime = Field(default_factory=utcnow)
    event_type: AuditEventType
    category: EventCategory | None = None
    component: str
    provider: str | None = None
    model_version: str | None = None
    duration_ms: float | None = None
    status: str = "ok"
    redacted_input: str | None = None
    redacted_output: str | None = None
    tool_name: str | None = None
    policy_reference: str | None = None
    evidence_reference: str | None = None
    error_details: str | None = None
    correlation_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    simulated: bool = False
    prev_hash: str | None = None
    hash: str | None = None

    def model_post_init(self, __context: Any) -> None:  # noqa: D401
        if self.category is None:
            self.category = CATEGORY_BY_TYPE.get(self.event_type, EventCategory.CALL)

    def iso_ts(self) -> str:
        return self.timestamp.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
