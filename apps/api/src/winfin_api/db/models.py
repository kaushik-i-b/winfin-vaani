"""PostgreSQL schema (SQLAlchemy 2.0). Every business table carries ``tenant_id``."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


def _id() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=uid)


def _tenant() -> Mapped[str]:
    return mapped_column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


def _ts(nullable: bool = False) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=None if nullable else now, nullable=nullable)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[str] = _id()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = _ts()


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[str] = _id()
    name: Mapped[str] = mapped_column(String(60), unique=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    permissions: Mapped[list[Permission]] = relationship(secondary="role_permissions", lazy="selectin")


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[str] = _id()
    code: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(String(300), default="")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[str] = mapped_column(String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[str] = mapped_column(String(36), ForeignKey("permissions.id", ondelete="CASCADE"),
                                               primary_key=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    email: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    role_id: Mapped[str] = mapped_column(String(36), ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _ts()
    last_login_at: Mapped[datetime | None] = _ts(nullable=True)
    role: Mapped[Role] = relationship(lazy="selectin")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "phone_hash"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    full_name: Mapped[str] = mapped_column(String(200))
    phone_encrypted: Mapped[str] = mapped_column(Text)
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    phone_masked: Mapped[str] = mapped_column(String(32))
    preferred_language: Mapped[str | None] = mapped_column(String(8))
    city: Mapped[str | None] = mapped_column(String(80))
    segment: Mapped[str | None] = mapped_column(String(60))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = _ts()


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    customer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("customers.id", ondelete="SET NULL"))
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    purpose: Mapped[str] = mapped_column(String(60))
    granted: Mapped[bool] = mapped_column(Boolean, default=True)
    channel: Mapped[str] = mapped_column(String(40), default="web_form")
    evidence_ref: Mapped[str] = mapped_column(String(200))
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime | None] = _ts(nullable=True)
    revoked_at: Mapped[datetime | None] = _ts(nullable=True)
    source: Mapped[str] = mapped_column(String(80), default="synthetic_demo")


class SuppressionEntry(Base):
    __tablename__ = "suppression_list"
    __table_args__ = (UniqueConstraint("tenant_id", "phone_hash"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    phone_hash: Mapped[str] = mapped_column(String(64))
    phone_masked: Mapped[str] = mapped_column(String(32), default="")
    reason: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(60))
    call_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _ts()


class LoanProduct(Base):
    __tablename__ = "loan_products"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(60))
    lender: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    versions: Mapped[list[LoanProductVersion]] = relationship(back_populates="product", lazy="selectin",
                                                              order_by="LoanProductVersion.version")


class LoanProductVersion(Base):
    __tablename__ = "loan_product_versions"
    __table_args__ = (UniqueConstraint("product_id", "version"),)
    id: Mapped[str] = _id()
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("loan_products.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType)
    valid_from: Mapped[datetime] = _ts()
    valid_until: Mapped[datetime | None] = _ts(nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _ts()
    product: Mapped[LoanProduct] = relationship(back_populates="versions")


class AIAgent(Base):
    __tablename__ = "ai_agents"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    name: Mapped[str] = mapped_column(String(120))
    persona: Mapped[str] = mapped_column(Text)
    default_language: Mapped[str] = mapped_column(String(8), default="hi-IN")
    llm_provider: Mapped[str] = mapped_column(String(40))
    llm_model: Mapped[str | None] = mapped_column(String(80))
    stt_provider: Mapped[str] = mapped_column(String(40))
    tts_provider: Mapped[str] = mapped_column(String(40))
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _ts()


class VoiceProfileRow(Base):
    __tablename__ = "voice_profiles"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    provider: Mapped[str] = mapped_column(String(40))
    voice_id: Mapped[str] = mapped_column(String(80))
    display_name: Mapped[str] = mapped_column(String(120))
    languages: Mapped[list[str]] = mapped_column(JSONType, default=list)
    gender: Mapped[str | None] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(60))
    style: Mapped[str | None] = mapped_column(String(60))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    name: Mapped[str] = mapped_column(String(160))
    product_code: Mapped[str] = mapped_column(String(60))
    mode: Mapped[str] = mapped_column(String(20), default="simulation")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|scheduled|running|paused|completed|terminated
    language: Mapped[str | None] = mapped_column(String(8))
    concurrency: Mapped[int] = mapped_column(Integer, default=2)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    daily_limit: Mapped[int] = mapped_column(Integer, default=100)
    window_start: Mapped[str] = mapped_column(String(5), default="10:00")
    window_end: Mapped[str] = mapped_column(String(5), default="19:00")
    scheduled_for: Mapped[datetime | None] = _ts(nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _ts()
    started_at: Mapped[datetime | None] = _ts(nullable=True)
    ended_at: Mapped[datetime | None] = _ts(nullable=True)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(60), default="csv_import")
    status: Mapped[str] = mapped_column(String(30), default="new")  # new|contacted|qualified|callback|not_interested|opted_out
    product_code: Mapped[str | None] = mapped_column(String(60))
    score: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class CampaignLead(Base):
    __tablename__ = "campaign_leads"
    __table_args__ = (UniqueConstraint("campaign_id", "lead_id"),)
    id: Mapped[str] = _id()
    campaign_id: Mapped[str] = mapped_column(String(36), ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[str] = mapped_column(String(36), ForeignKey("leads.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(30), default="pending")  # pending|blocked|in_progress|done|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None] = _ts(nullable=True)
    next_attempt_at: Mapped[datetime | None] = _ts(nullable=True)
    disposition: Mapped[str | None] = mapped_column(String(40))
    validation_errors: Mapped[list[str]] = mapped_column(JSONType, default=list)


class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (Index("ix_calls_tenant_started", "tenant_id", "started_at"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    customer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("customers.id", ondelete="SET NULL"),
                                                    index=True)
    campaign_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("campaigns.id", ondelete="SET NULL"))
    lead_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("leads.id", ondelete="SET NULL"))
    product_code: Mapped[str] = mapped_column(String(60))
    product_version: Mapped[int | None] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(20))  # simulation|browser|phone
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    status: Mapped[str] = mapped_column(String(30), default="requested")
    disposition: Mapped[str | None] = mapped_column(String(40))
    language_initial: Mapped[str | None] = mapped_column(String(8))
    language_final: Mapped[str | None] = mapped_column(String(8))
    provider_call_id: Mapped[str | None] = mapped_column(String(80), index=True)
    telephony_provider: Mapped[str | None] = mapped_column(String(40))
    scenario_code: Mapped[str | None] = mapped_column(String(40))
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    consent_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    eligibility_check: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    state_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    recording_authorised: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(36))
    started_at: Mapped[datetime] = _ts()
    connected_at: Mapped[datetime | None] = _ts(nullable=True)
    ended_at: Mapped[datetime | None] = _ts(nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float)


class CallSession(Base):
    __tablename__ = "call_sessions"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    transport: Mapped[str] = mapped_column(String(30))
    stt_provider: Mapped[str | None] = mapped_column(String(40))
    tts_provider: Mapped[str | None] = mapped_column(String(40))
    llm_provider: Mapped[str | None] = mapped_column(String(40))
    llm_model: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime] = _ts()
    ended_at: Mapped[datetime | None] = _ts(nullable=True)
    last_sequence: Mapped[int] = mapped_column(Integer, default=0)
    last_hash: Mapped[str | None] = mapped_column(String(64))


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    turn_index: Mapped[int] = mapped_column(Integer)
    language: Mapped[str | None] = mapped_column(String(8))
    stt_ms: Mapped[float | None] = mapped_column(Float)
    llm_first_token_ms: Mapped[float | None] = mapped_column(Float)
    tts_first_audio_ms: Mapped[float | None] = mapped_column(Float)
    e2e_ms: Mapped[float | None] = mapped_column(Float)
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    cancel_ms: Mapped[float | None] = mapped_column(Float)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()


class Transcript(Base):
    __tablename__ = "transcripts"
    __table_args__ = (Index("ix_transcripts_call_ts", "call_id", "started_at"),)
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"))
    utterance_id: Mapped[str] = mapped_column(String(36))
    speaker: Mapped[str] = mapped_column(String(10))
    text_redacted: Mapped[str] = mapped_column(Text)
    translation_en: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(8))
    is_final: Mapped[bool] = mapped_column(Boolean, default=True)
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(20))
    offset_ms: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime] = _ts()


class ExtractedEntity(Base):
    __tablename__ = "extracted_entities"
    __table_args__ = (UniqueConstraint("call_id", "field"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    value: Mapped[Any] = mapped_column(JSONType)
    basis: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(Float)
    source_utterance_id: Mapped[str | None] = mapped_column(String(36))
    source_text: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _ts()


class CustomerCorrection(Base):
    __tablename__ = "customer_corrections"
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    old_value: Mapped[Any] = mapped_column(JSONType)
    new_value: Mapped[Any] = mapped_column(JSONType)
    source_utterance_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = _ts()


class ToolExecution(Base):
    __tablename__ = "tool_executions"
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    tool_name: Mapped[str] = mapped_column(String(60))
    origin: Mapped[str] = mapped_column(String(20))
    input: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = _ts()


class PolicyEvaluation(Base):
    __tablename__ = "policy_evaluations"
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[str | None] = mapped_column(String(60))
    result: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(Text)
    text_redacted: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _ts()


class AuditEventRow(Base):
    """Append-only (enforced by a PostgreSQL trigger in the migration) and hash-chained."""

    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("session_id", "sequence"),
        Index("ix_audit_tenant_ts", "tenant_id", "ts"),
        Index("ix_audit_call_seq", "call_id", "sequence"),
        Index("ix_audit_type", "event_type"),
    )
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str] = mapped_column(String(36))
    session_id: Mapped[str] = mapped_column(String(36))
    sequence: Mapped[int] = mapped_column(Integer)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event_type: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    component: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str | None] = mapped_column(String(40))
    model_version: Mapped[str | None] = mapped_column(String(80))
    duration_ms: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))
    redacted_input: Mapped[str | None] = mapped_column(Text)
    redacted_output: Mapped[str | None] = mapped_column(Text)
    tool_name: Mapped[str | None] = mapped_column(String(60))
    policy_reference: Mapped[str | None] = mapped_column(String(300))
    evidence_reference: Mapped[str | None] = mapped_column(String(200))
    error_details: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Callback(Base):
    __tablename__ = "callbacks"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("calls.id", ondelete="SET NULL"))
    customer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("customers.id", ondelete="SET NULL"))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    reason: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(30), default="ai_callback")  # ai_callback|human_executive
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    priority: Mapped[int] = mapped_column(Integer, default=3)
    assigned_to: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = _ts()


class CallRecording(Base):
    __tablename__ = "call_recordings"
    id: Mapped[str] = _id()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    storage_key: Mapped[str] = mapped_column(String(300))
    provider_url: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None] = mapped_column(Float)
    authorised: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_ref: Mapped[str | None] = mapped_column(String(200))
    delete_after: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts()


class ProviderUsage(Base):
    __tablename__ = "provider_usage"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))
    metric: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    estimated_cost_inr: Mapped[float | None] = mapped_column(Numeric(12, 4))
    pricing_version: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _ts()


class ProviderPricing(Base):
    __tablename__ = "provider_pricing"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    provider: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))
    metric: Mapped[str] = mapped_column(String(40))
    unit: Mapped[str] = mapped_column(String(20))
    unit_size: Mapped[float] = mapped_column(Float, default=1)
    price: Mapped[float] = mapped_column(Numeric(12, 6))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    version: Mapped[str] = mapped_column(String(40))
    effective_from: Mapped[datetime] = _ts()
    effective_to: Mapped[datetime | None] = _ts(nullable=True)
    source_note: Mapped[str] = mapped_column(Text, default="")
    is_placeholder: Mapped[bool] = mapped_column(Boolean, default=True)


class CallReport(Base):
    __tablename__ = "call_reports"
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    call_id: Mapped[str] = mapped_column(String(36), ForeignKey("calls.id", ondelete="CASCADE"), unique=True)
    summary: Mapped[str] = mapped_column(Text)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType)
    generator: Mapped[str] = mapped_column(String(60))
    generated_at: Mapped[datetime] = _ts()


class ApplicationSetting(Base):
    __tablename__ = "application_settings"
    __table_args__ = (UniqueConstraint("tenant_id", "key"),)
    id: Mapped[str] = _id()
    tenant_id: Mapped[str] = _tenant()
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[Any] = mapped_column(JSONType)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = _ts()
