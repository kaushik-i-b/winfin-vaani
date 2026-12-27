"""Conversation state: stages, extracted fields with provenance, objections."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class Stage(StrEnum):
    INTRODUCTION = "introduction"
    AI_DISCLOSURE = "ai_disclosure"
    PERMISSION = "permission"
    LANGUAGE_PREFERENCE = "language_preference"
    REQUIREMENT_DISCOVERY = "requirement_discovery"
    LOAN_AMOUNT = "loan_amount"
    EMPLOYMENT = "employment"
    INCOME = "income"
    OBLIGATIONS = "obligations"
    PRODUCT_MATCHING = "product_matching"
    EMI_CALCULATION = "emi_calculation"
    OBJECTION_HANDLING = "objection_handling"
    INTEREST_CONFIRMATION = "interest_confirmation"
    CALLBACK_OR_TRANSFER = "callback_or_transfer"
    CLOSURE = "closure"


class Basis(StrEnum):
    DECLARED = "customer_declared"
    VERIFIED = "verified"
    CALCULATED = "calculated"
    PRELIMINARY = "preliminary_eligibility"
    LENDER_APPROVAL = "formal_lender_approval"  # never set by the AI


@dataclass(slots=True)
class FieldValue:
    name: str
    value: Any
    basis: Basis = Basis.DECLARED
    source_utterance_id: str | None = None
    source_text: str | None = None
    confidence: float = 0.8
    updated_at: datetime | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["basis"] = str(self.basis)
        d["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        return d


TRACKED_FIELDS = (
    "loan_amount",
    "employment_type",
    "monthly_income",
    "existing_emi",
    "tenure_months",
    "loan_purpose",
    "preferred_language",
    "callback_preference",
    "competitor_rate",
    "current_rate",
    "outstanding_amount",
    "business_vintage_years",
)

REQUIRED_FOR_ELIGIBILITY = ("loan_amount", "employment_type", "monthly_income")


@dataclass(slots=True)
class Turn:
    utterance_id: str
    speaker: str  # customer | ai
    text: str
    language: str
    started_at: datetime
    interrupted: bool = False
    translation: str | None = None


@dataclass(slots=True)
class ConversationState:
    call_id: str
    customer_name: str
    product_code: str
    language: str = "en-IN"
    language_locked: bool = False  # customer explicitly asked for a language
    stage: Stage = Stage.INTRODUCTION
    fields: dict[str, FieldValue] = field(default_factory=dict)
    objections: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)  # customer questions and whether answered
    intents: list[str] = field(default_factory=list)
    disclosed: bool = False
    permission_granted: bool | None = None
    opted_out: bool = False
    human_requested: bool = False
    callback_at: datetime | None = None
    awaiting: str | None = None  # field currently being asked
    eligibility: dict[str, Any] | None = None
    last_emi: dict[str, Any] | None = None
    interest_confirmed: bool | None = None
    ended: bool = False
    end_reason: str | None = None
    turns: list[Turn] = field(default_factory=list)
    recent_ai_sentences: list[str] = field(default_factory=list)
    language_history: list[tuple[str, str]] = field(default_factory=list)  # (utterance_id, lang)
    clarification_count: int = 0
    silence_prompts: int = 0
    credential_warning_given: bool = False

    def get(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None

    def missing_for_eligibility(self) -> list[str]:
        return [f for f in REQUIRED_FOR_ELIGIBILITY if self.get(f) in (None, "")]

    def snapshot(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "stage": str(self.stage),
            "language": self.language,
            "fields": {k: v.to_dict() for k, v in self.fields.items()},
            "objections": self.objections,
            "questions": self.questions,
            "intent": self.intents[-1] if self.intents else None,
            "disclosed": self.disclosed,
            "permission_granted": self.permission_granted,
            "opted_out": self.opted_out,
            "human_requested": self.human_requested,
            "callback_at": self.callback_at.isoformat() if self.callback_at else None,
            "eligibility": self.eligibility,
            "last_emi": self.last_emi,
            "missing": self.missing_for_eligibility(),
            "ended": self.ended,
            "end_reason": self.end_reason,
        }
