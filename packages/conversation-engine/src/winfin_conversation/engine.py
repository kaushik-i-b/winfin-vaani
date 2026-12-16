"""Hybrid conversation engine: deterministic planner + optional LLM phrasing.

Per customer turn:
  redact PII -> language handling -> NLU -> state update (audited) ->
  planner chooses moves + runs deterministic tools -> phrasing (templates, or
  streamed LLM constrained by the plan) -> per-sentence policy gate -> yield.

Compliance-critical moves are always spoken from approved templates.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from winfin_compliance import check_ai_utterance, redact
from winfin_contracts.events import AuditEventType
from winfin_contracts.languages import LANGUAGES, detect_language, normalise_language
from winfin_contracts.providers import ChatMessage, ConversationModelProvider, ProviderError, ToolCall
from winfin_financial import speak_amount

from . import responses as T
from .nlu import NLUResult, understand
from .state import Basis, ConversationState, FieldValue, Stage, Turn
from .tools import LLM_TOOL_SPECS, NullToolContext, ToolContext, ToolRunner

QUESTION_INTENTS: dict[str, str] = {
    "guarantee_question": "guarantee_disclaimer", "how_got_number": "how_got_number", "is_genuine": "is_genuine",
    "documents_question": "documents", "rate_question": "rate_info", "clarification": "clarify",
}
QUESTION_MARK = re.compile(r"[?？]|\b(what|why|how|when|which|kya|kyun|kaise|kitna|kitni|kab)\b", re.I)
IST = ZoneInfo("Asia/Kolkata")
Emit = Callable[..., Awaitable[None]]

CRITICAL_KEYS = {
    "greeting_disclosure", "recording_notice", "opt_out_confirm", "guarantee_disclaimer", "credential_warning",
    "human_transfer", "callback_confirmed", "not_interested_close", "recovery", "recovery_failed",
    "silence_close", "how_got_number", "is_genuine",
}
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+")


@dataclass(slots=True, frozen=True)
class Amt:
    """Rupee amount rendered per language (so translations stay in English)."""

    value: float

    def resolve(self, lang: str) -> str:
        return speak_amount(self.value, lang)


@dataclass(slots=True, frozen=True)
class When:
    dt: datetime
    engine: Any

    def resolve(self, lang: str) -> str:
        return self.engine._when(self.dt, lang)


def _resolve(kwargs: dict[str, Any], lang: str) -> dict[str, Any]:
    return {k: (v.resolve(lang) if hasattr(v, "resolve") else v) for k, v in kwargs.items()}


@dataclass(slots=True)
class Move:
    key: str
    kwargs: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Reply:
    """One sentence ready for TTS."""

    utterance_id: str
    text: str
    language: str
    translation: str | None = None
    tags: set[str] = field(default_factory=set)
    source: str = "template"  # template | llm
    move: str | None = None


@dataclass(slots=True)
class EngineConfig:
    recording_enabled: bool = False
    use_llm: bool = False
    llm_timeout_s: float = 6.0
    llm_first_token_timeout_s: float = 3.5
    max_tool_rounds: int = 2


@dataclass(slots=True)
class TurnMetrics:
    llm_first_token_ms: float | None = None
    llm_total_ms: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class ConversationEngine:
    def __init__(
        self,
        *,
        state: ConversationState,
        product: dict[str, Any],
        emit: Emit,
        llm: ConversationModelProvider | None = None,
        tool_ctx: ToolContext | None = None,
        config: EngineConfig | None = None,
        products_by_code: dict[str, dict[str, Any]] | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self.state = state
        self.product = product
        self.products_by_code = products_by_code or {product["code"]: product}
        self.emit = emit
        self.llm = llm
        self.config = config or EngineConfig()
        self.tool_ctx = tool_ctx or NullToolContext()
        self.tools = ToolRunner(call_id=state.call_id, product=product, ctx=self.tool_ctx, emit=emit)
        self.now = now or (lambda: datetime.now(IST))
        self.metrics = TurnMetrics()
        self.usage = {"input_tokens": 0, "output_tokens": 0, "llm_requests": 0}
        self._last_moves: list[Move] = []

    # ------------------------------------------------------------------ helpers
    @property
    def lang(self) -> str:
        return self.state.language

    def _common(self, lang: str | None = None) -> dict[str, Any]:
        p = self.product
        lang = lang or self.lang
        return {
            "name": self.state.customer_name.split()[0] if self.state.customer_name else "",
            "lender": p["lender"],
            "product": T.product_label(p["code"], lang, p["name"]),
            "rate_min": _fmt_pct(p["min_rate"]),
            "rate_max": _fmt_pct(p["max_rate"]),
            "fee_pct": _fmt_pct(p.get("processing_fee_pct") or 0),
            "docs": ", ".join(p.get("documents", [])[:4]),
            "consent_detail": getattr(self.tool_ctx, "consent_detail", "") or "",
        }

    def _when(self, dt: datetime, lang: str | None = None) -> str:
        lang = lang or self.lang
        days = (dt.date() - self.now().date()).days
        words = T.DAY_WORDS.get(lang, T.DAY_WORDS["en-IN"])
        day = words[days] if 0 <= days <= 2 else dt.strftime("%d %b")
        if lang == "en-IN":
            t = dt.strftime("%I:%M %p").lstrip("0").replace(":00", "")
            return T.WHEN_FORMAT["en-IN"].format(day=day, time=t)
        period = T.PERIOD_WORDS[lang][0 if dt.hour < 12 else 1 if dt.hour < 16 else 2]
        t = dt.strftime("%I:%M").lstrip("0").replace(":00", "")
        return T.WHEN_FORMAT.get(lang, T.WHEN_FORMAT["en-IN"]).format(day=f"{day} {period}", time=t)

    async def _set_field(self, name: str, value: Any, *, utterance_id: str | None, text: str | None,
                         confidence: float = 0.8, basis: Basis = Basis.DECLARED, force_correction: bool = False) -> bool:
        existing = self.state.fields.get(name)
        if existing is not None and existing.value == value:
            return False
        now = self.now()
        if existing is not None:
            existing.history.append({"value": existing.value, "source_utterance_id": existing.source_utterance_id,
                                     "replaced_at": now.isoformat()})
            old = existing.value
            existing.value, existing.source_utterance_id, existing.source_text = value, utterance_id, text
            existing.confidence, existing.updated_at, existing.basis = confidence, now, basis
            await self.emit(
                AuditEventType.CUSTOMER_FIELD_CORRECTED, component="extraction",
                evidence_reference=utterance_id, redacted_input=text,
                data={"field": name, "old_value": old, "new_value": value, "basis": str(basis)},
            )
        else:
            self.state.fields[name] = FieldValue(name, value, basis, utterance_id, text, confidence, now)
            await self.emit(
                AuditEventType.CUSTOMER_FIELD_EXTRACTED, component="extraction",
                evidence_reference=utterance_id, redacted_input=text,
                data={"field": name, "value": value, "basis": str(basis), "confidence": confidence,
                      "correction_marker": force_correction},
            )
        return True

    async def _stage(self, stage: Stage) -> None:
        if self.state.stage != stage:
            prev = self.state.stage
            self.state.stage = stage
            await self.emit(AuditEventType.STAGE_CHANGED, component="state-machine",
                            data={"from": str(prev), "to": str(stage)})

    # ------------------------------------------------------------------ opening
    async def opening(self) -> list[Reply]:
        await self._stage(Stage.AI_DISCLOSURE)
        moves = [Move("greeting_disclosure")]
        if self.config.recording_enabled:
            moves.append(Move("recording_notice"))
        self.state.disclosed = True
        self.state.awaiting = "permission"
        replies = [r async for r in self._render_moves(moves, tags={"disclosure"})]
        await self._stage(Stage.PERMISSION)
        return replies

    # ------------------------------------------------------------------ main turn
    async def respond(
        self, raw_text: str, *, utterance_id: str | None = None, stt_language: str | None = None,
        stt_language_prob: float | None = None,
    ) -> AsyncIterator[Reply]:
        moves, text = await self.ingest(raw_text, utterance_id=utterance_id, stt_language=stt_language,
                                        stt_language_prob=stt_language_prob)
        async for reply in self.speak(moves, text):
            yield reply

    async def ingest(
        self, raw_text: str, *, utterance_id: str | None = None, stt_language: str | None = None,
        stt_language_prob: float | None = None,
    ) -> tuple[list[Move], str]:
        """Understand a customer utterance and commit its effects (fields, intents, stage) to state.

        Separate from speak() so callers can run it outside a cancellable response task: a barge-in that
        cancels the AI's reply must never discard what the customer just said.
        """
        utterance_id = utterance_id or str(uuid.uuid4())
        red = redact(raw_text)
        text = red.text
        if red.findings:
            await self.emit(AuditEventType.PII_REDACTED, component="pii-redactor", evidence_reference=utterance_id,
                            data={"findings": sorted(set(red.findings))})
        lang_moves = await self._handle_language(text, utterance_id, stt_language, stt_language_prob)
        self.state.turns.append(Turn(utterance_id, "customer", text, self.lang, self.now()))
        nlu = understand(text, awaiting=self.state.awaiting, now=self.now())
        self.state.intents.extend(i for i in nlu.intents if i not in ("affirm", "deny"))
        for ex in nlu.extractions:
            if ex.name == "callback_preference":
                continue
            if ex.name == "loan_purpose" and (
                (self.state.get("loan_purpose") and not ex.is_correction) or self.product.get("kind") == "balance_transfer"
            ):
                continue  # a later mention of another loan (e.g. "my car loan EMI") is not a new purpose
            await self._set_field(ex.name, ex.value, utterance_id=utterance_id, text=ex.text,
                                  confidence=ex.confidence, force_correction=ex.is_correction)
        moves = lang_moves + await self._plan(nlu, red.had_credentials, utterance_id)
        self._track_questions(text, nlu, moves, utterance_id)
        self._last_moves = moves
        return moves, text

    async def speak(self, moves: list[Move], text: str) -> AsyncIterator[Reply]:
        """Phrase planned moves (templates / constrained LLM) through the policy gate. Safe to cancel."""
        async for reply in self._phrase(moves, text):
            yield reply

    async def _handle_language(self, text: str, utterance_id: str, stt_lang: str | None,
                               stt_prob: float | None) -> list[Move]:
        detected, conf, mixed = detect_language(text, hint=self.lang)
        provider_lang = normalise_language(stt_lang)
        # Devanagari: script heuristics separate Hindi/Marathi better than nothing, but trust the provider when sure
        if provider_lang and (stt_prob is None or stt_prob >= 0.6):
            if not (provider_lang == "en-IN" and detected != "en-IN" and conf > 0.6):
                detected, conf = provider_lang, max(conf, stt_prob or 0.7)
        await self.emit(AuditEventType.LANGUAGE_DETECTED, component="language-id", evidence_reference=utterance_id,
                        data={"language": detected, "confidence": round(conf, 3), "code_mixed": mixed,
                              "provider_language": stt_lang, "provider_probability": stt_prob})
        self.state.language_history.append((utterance_id, detected))
        requested = None
        from .nlu import detect_language_request

        requested = detect_language_request(text)
        target = None
        if requested and requested != self.lang:
            target, self.state.language_locked = requested, True
        elif requested == self.lang:
            self.state.language_locked = True
        elif not self.state.language_locked and detected != self.lang and conf >= 0.6:
            customer_turns = sum(1 for t in self.state.turns if t.speaker == "customer")
            recent = [lang for _, lang in self.state.language_history[-2:]]
            # Follow a sustained change (2 consecutive turns) or the very first reply; a single
            # English phrase inside an Indic conversation is normal code-mixing, not a switch.
            if customer_turns == 0 or (len(recent) == 2 and recent[0] == recent[1] == detected):
                target = detected
        elif self.state.language_locked and detected != self.lang and conf >= 0.85:
            # customer clearly moved on to another language: follow them
            recent = [lang for _, lang in self.state.language_history[-2:]]
            if len(recent) == 2 and recent[0] == recent[1] == detected:
                target, self.state.language_locked = detected, False
        if target and target in LANGUAGES:
            prev = self.state.language
            self.state.language = target
            await self._set_field("preferred_language", target, utterance_id=utterance_id, text=None, confidence=conf)
            await self.emit(AuditEventType.LANGUAGE_SWITCHED, component="language-id", evidence_reference=utterance_id,
                            data={"from": prev, "to": target, "explicit_request": bool(requested)})
            if requested:
                return [Move("language_switch_ack")]
        elif "preferred_language" not in self.state.fields:
            await self._set_field("preferred_language", self.lang, utterance_id=utterance_id, text=None, confidence=conf)
        return []

    # ------------------------------------------------------------------ planner
    def _required_sequence(self) -> list[str]:
        if self.product.get("kind") == "balance_transfer" or self.product["code"] == "balance_transfer":
            return ["outstanding_amount", "current_rate", "employment_type", "monthly_income"]
        return ["loan_amount", "employment_type", "monthly_income", "existing_emi"]

    def _next_missing(self) -> str | None:
        for f in self._required_sequence():
            if self.state.get(f) is None:
                return f
        return None

    def _ask_move(self, field_name: str) -> Move:
        self.state.awaiting = field_name
        if field_name == "loan_amount":
            return Move("ask_loan_amount")
        if field_name == "employment_type":
            return Move("ask_employment")
        if field_name == "monthly_income":
            emp = self.state.get("employment_type")
            return Move("ask_income_business" if emp == "self_employed" else "ask_income_salaried")
        if field_name == "existing_emi":
            return Move("ask_existing_emi")
        if field_name in ("outstanding_amount", "current_rate"):
            return Move("ask_outstanding")
        return Move("clarify")

    async def _end(self, reason: str) -> None:
        self.state.ended = True
        self.state.end_reason = reason
        self.state.awaiting = None
        await self._stage(Stage.CLOSURE)
        await self.tools.run("terminate_call", {"reason": reason})

    async def _schedule(self, when: datetime, reason: str) -> list[Move]:
        out = await self.tools.run("schedule_callback", {"when": when, "reason": reason})
        self.state.callback_at = when
        await self._set_field("callback_preference", when.isoformat(), utterance_id=None, text=None)
        await self._stage(Stage.CALLBACK_OR_TRANSFER)
        await self.emit(AuditEventType.CALLBACK_SCHEDULED, component="workflow",
                        data={"scheduled_for": when.isoformat(), "reason": reason, "tool_ok": out.ok})
        await self._end("callback_scheduled")
        return [Move("callback_confirmed", {"when": When(when, self)})]

    def _track_questions(self, text: str, nlu: NLUResult, moves: list[Move], utterance_id: str) -> None:
        """Record customer questions and whether an approved answer was given (for post-call intelligence)."""
        names = {mv.key for mv in moves}
        found = False
        for intent, move in QUESTION_INTENTS.items():
            if nlu.has(intent):
                found = True
                self.state.questions.append({"type": intent, "utterance_id": utterance_id, "text": text,
                                             "answered": move in names, "answer_move": move})
        if not found and QUESTION_MARK.search(text) and not nlu.extractions and not nlu.language_request:
            # A question the deterministic engine has no approved answer for: flag for human follow-up.
            answered_by_llm = self.config.use_llm and self.llm is not None
            self.state.questions.append({"type": "other", "utterance_id": utterance_id, "text": text,
                                         "answered": False, "answer_move": None,
                                         "note": "LLM may have responded; verify" if answered_by_llm
                                         else "no approved answer; human follow-up"})

    async def _plan(self, nlu: NLUResult, had_credentials: bool, utterance_id: str) -> list[Move]:
        s = self.state
        moves: list[Move] = []
        if had_credentials and not s.credential_warning_given:
            s.credential_warning_given = True
            moves.append(Move("credential_warning"))

        # 1. Hard stops: refusal and human requests are honoured immediately.
        if nlu.has("opt_out"):
            await self.tools.run("register_opt_out", {"reason": "customer_requested_no_calls"})
            s.opted_out = True
            await self.emit(AuditEventType.CUSTOMER_OPTED_OUT, component="compliance", evidence_reference=utterance_id,
                            policy_reference="TCCCPR preference / Winfin opt-out policy OPT-1")
            await self._end("opted_out")
            return moves + [Move("opt_out_confirm")]
        if nlu.has("human_request"):
            out = await self.tools.run("request_human_transfer", {"reason": "customer_requested_human"})
            s.human_requested = True
            await self.emit(AuditEventType.HUMAN_TRANSFER_REQUESTED, component="workflow",
                            evidence_reference=utterance_id, data=out.result or {})
            detail = T.render("transfer_callback_detail", self.lang)
            await self._end("human_transfer_requested")
            return moves + [Move("human_transfer", {"transfer_detail": detail})]

        callback_time = nlu.callback_time
        if nlu.has("busy") or nlu.has("callback_request") or s.awaiting == "callback_preference":
            if callback_time and s.awaiting == "interest" and nlu.has("affirm"):
                s.interest_confirmed = True
                await self._set_field("customer_intent", "interested", utterance_id=utterance_id, text=None)
            if callback_time:
                return moves + await self._schedule(callback_time, "customer_requested_callback")
            if nlu.has("busy") or nlu.has("callback_request"):
                s.awaiting = "callback_preference"
                await self._stage(Stage.CALLBACK_OR_TRANSFER)
                return moves + [Move("busy_ack")]

        if s.awaiting == "permission_followup":
            if nlu.has("not_interested") or nlu.has("deny"):
                await self._end("not_interested")
                return moves + [Move("not_interested_close")]

        if nlu.has("not_interested") and not nlu.extractions:
            s.objections.append({"type": "not_interested", "utterance_id": utterance_id})
            await self._end("not_interested")
            return moves + [Move("not_interested_close")]

        # 2. Permission
        if s.awaiting == "permission":
            only_questions = not nlu.has("affirm") and not nlu.extractions and any(
                i in nlu.intents for i in ("guarantee_question", "how_got_number", "is_genuine"))
            if only_questions:
                info_only = []
                if nlu.has("how_got_number"):
                    info_only.append(Move("how_got_number"))
                if nlu.has("is_genuine"):
                    info_only.append(Move("is_genuine"))
                if nlu.has("guarantee_question"):
                    info_only.append(Move("guarantee_disclaimer"))
                return moves + info_only
            if nlu.has("deny") and not nlu.extractions and not any(
                i in nlu.intents for i in ("guarantee_question", "how_got_number", "is_genuine")
            ):
                s.permission_granted = False
                s.awaiting = "permission_followup"
                return moves + [Move("permission_declined")]
            s.permission_granted = True
            await self._stage(Stage.REQUIREMENT_DISCOVERY)
            s.awaiting = None

        # 3. Informational answers and objections (answer, then continue)
        info: list[Move] = []
        if nlu.has("guarantee_question"):
            info.append(Move("guarantee_disclaimer"))
        if nlu.has("how_got_number"):
            info.append(Move("how_got_number"))
        if nlu.has("is_genuine"):
            info.append(Move("is_genuine"))
        objection_moves = await self._objections(nlu, utterance_id)
        info.extend(objection_moves)
        if nlu.has("documents_question"):
            info.append(Move("documents"))
        if nlu.has("rate_question") and not objection_moves:
            info.append(Move("rate_info"))

        # 4. Interest confirmation step
        if s.awaiting == "interest":
            asked = any(nlu.has(q) for q in QUESTION_INTENTS)  # "tell me the rate" is a question, not a yes
            if nlu.has("affirm") and not nlu.has("deny") and not asked:
                s.interest_confirmed = True
                await self._set_field("customer_intent", "interested", utterance_id=utterance_id, text=None)
                if callback_time:
                    return moves + info + [Move("interest_yes")] + await self._schedule(callback_time, "qualified_lead")
                s.awaiting = "callback_preference"
                await self._stage(Stage.CALLBACK_OR_TRANSFER)
                return moves + info + [Move("interest_yes"), Move("ask_callback_time")]
            business_update = any(e.name not in ("preferred_language", "callback_preference") for e in nlu.extractions)
            if (nlu.has("deny") or nlu.has("not_interested")) and not business_update:
                s.interest_confirmed = False
                await self._end("not_interested_after_offer")
                return moves + info + [Move("not_interested_close")]

        # 5. Progression through required information
        corrected = any(e.is_correction for e in nlu.extractions)
        missing = self._next_missing()
        if missing:
            await self._stage({
                "loan_amount": Stage.LOAN_AMOUNT, "employment_type": Stage.EMPLOYMENT,
                "monthly_income": Stage.INCOME, "existing_emi": Stage.OBLIGATIONS,
                "outstanding_amount": Stage.LOAN_AMOUNT, "current_rate": Stage.LOAN_AMOUNT,
            }[missing])
            progressed = bool(nlu.extractions) or nlu.has("affirm") or bool(info) or bool(nlu.language_request)
            if not progressed and s.awaiting == missing:
                s.clarification_count += 1
                if s.clarification_count >= 2:
                    s.clarification_count = 0
                    return moves + info + [Move("rephrase_simple")]
                return moves + info + [Move("clarify"), self._ask_move(missing)]
            if nlu.has("clarification"):
                return moves + info + [Move("clarify"), self._ask_move(missing)]
            return moves + info + [self._ask_move(missing)]

        # 6. All information present: compute (or recompute after a correction) and present
        if s.last_emi is None or corrected or any(
            e.name in ("loan_amount", "tenure_months", "existing_emi", "monthly_income", "outstanding_amount",
                       "current_rate") for e in nlu.extractions
        ) or (s.awaiting not in ("interest", "callback_preference") and not info):
            return moves + info + await self._present_offer()
        if info:
            return moves + info + [Move("ask_interest")]
        s.clarification_count += 1
        return moves + [Move("clarify"), Move("ask_interest")]

    async def _objections(self, nlu: NLUResult, utterance_id: str) -> list[Move]:
        s = self.state
        out: list[Move] = []

        def note(kind: str, **extra: Any) -> None:
            s.objections.append({"type": kind, "utterance_id": utterance_id, **extra})

        if nlu.has("competitor_offer"):
            rate = s.get("competitor_rate")
            note("competitor_offer", competitor_rate=rate)
            out.append(Move("competitor_objection", {"competitor_rate": _fmt_pct(rate) if rate else "a lower"}))
        elif nlu.has("rate_too_high"):
            note("rate_too_high")
            out.append(Move("rate_objection"))
        if nlu.has("low_credit_score"):
            note("low_credit_score")
            out.append(Move("low_credit_objection"))
        if nlu.has("balance_transfer") and self.product["code"] != "balance_transfer":
            note("balance_transfer_interest")
            bt = self.products_by_code.get("balance_transfer")
            if bt:
                self.product = bt
                self.tools.product = bt
                s.product_code = bt["code"]
                await self.emit(AuditEventType.KNOWLEDGE_RETRIEVED, component="product-matching",
                                evidence_reference=f"product:{bt['code']}@v{bt.get('version')}",
                                data={"reason": "customer requested balance transfer"})
        elif nlu.has("already_have_loan") and not nlu.has("balance_transfer"):
            note("already_have_loan")
            out.append(Move("existing_loan_objection"))
        if out:
            await self._stage(Stage.OBJECTION_HANDLING)
        return out

    async def _present_offer(self) -> list[Move]:
        s, p = self.state, self.product
        await self._stage(Stage.PRODUCT_MATCHING)
        await self.tools.run("retrieve_product_information", {"topic": "rates"})
        rate = p.get("indicative_rate", p["min_rate"])
        tenure = s.get("tenure_months") or p.get("default_tenure_months") or p["max_tenure_months"]
        tenure = max(p["min_tenure_months"], min(int(tenure), p["max_tenure_months"]))
        moves: list[Move] = []
        await self._stage(Stage.EMI_CALCULATION)
        if p["code"] == "balance_transfer":
            outstanding = s.get("outstanding_amount")
            current = s.get("current_rate")
            remaining = s.get("tenure_months") or p.get("default_tenure_months", 180)
            cmp = await self.tools.run("compare_loan_offers", {
                "outstanding": outstanding, "current_rate_pct": current, "proposed_rate_pct": rate,
                "remaining_months": remaining, "processing_fee_pct": p.get("processing_fee_pct", 0)})
            r = cmp.result or {}
            s.last_emi = {"type": "balance_transfer", **r, "rate": rate, "tenure_months": remaining,
                          "basis": "calculated"}
            if cmp.ok and r.get("net_saving_after_fee", 0) > 0 and r.get("monthly_saving", 0) > 0:
                moves.append(Move("bt_saving", {
                    "amount": Amt(outstanding), "current_rate": _fmt_pct(current),
                    "rate": _fmt_pct(rate), "years": _years(remaining),
                    "saving": Amt(r["monthly_saving"]), "fee": Amt(r["processing_fee"])}))
            else:
                moves.append(Move("bt_no_saving", {"current_rate": _fmt_pct(current)}))
            loan_amount = outstanding
        else:
            loan_amount = s.get("loan_amount")
            emi = await self.tools.run("calculate_emi", {"principal": loan_amount, "annual_rate_pct": rate,
                                                          "tenure_months": tenure})
            if not emi.ok:
                return [Move("clarify")]
            s.last_emi = {"type": "emi", "principal": loan_amount, "rate": rate, "tenure_months": tenure,
                          "emi": emi.result["emi"], "basis": "calculated"}
            await self._set_field("indicative_emi", emi.result["emi"], utterance_id=None, text=None,
                                  basis=Basis.CALCULATED, confidence=1.0)
            moves.append(Move("present_emi", {
                "amount": Amt(loan_amount), "years": _years(tenure), "rate": _fmt_pct(rate),
                "emi": Amt(emi.result["emi"])}))
        elig = await self.tools.run("check_preliminary_eligibility", {
            "loan_amount": loan_amount, "monthly_income": s.get("monthly_income"),
            "employment_type": s.get("employment_type"), "existing_emi": s.get("existing_emi") or 0,
            "tenure_months": tenure})
        if elig.ok:
            s.eligibility = elig.result
            status = elig.result["status"]
            await self._set_field("preliminary_eligibility", status, utterance_id=None, text=None,
                                  basis=Basis.PRELIMINARY, confidence=1.0)
            if status == "preliminarily_eligible":
                moves.append(Move("eligible_preliminary"))
            elif status == "needs_review":
                moves.append(Move("eligible_review", {
                    "amount": Amt(loan_amount), "max_amount": Amt(elig.result.get("max_indicative_amount") or 0)}))
            elif status == "not_eligible":
                moves.append(Move("not_eligible"))
        s.awaiting = "interest"
        await self._stage(Stage.INTEREST_CONFIRMATION)
        moves.append(Move("ask_interest"))
        return moves

    # ------------------------------------------------------------------ phrasing
    async def _phrase(self, moves: list[Move], customer_text: str) -> AsyncIterator[Reply]:
        if not self.config.use_llm or self.llm is None:
            async for r in self._render_moves(moves):
                yield r
            return
        # Critical moves keep approved wording; the rest is phrased by the LLM.
        prefix: list[Move] = []
        flexible: list[Move] = []
        suffix: list[Move] = []
        for m in moves:
            if m.key in CRITICAL_KEYS:
                (suffix if flexible else prefix).append(m)
            else:
                flexible.append(m)
        async for r in self._render_moves(prefix):
            yield r
        if flexible:
            async for r in self._llm_moves(flexible, customer_text):
                yield r
        async for r in self._render_moves(suffix):
            yield r

    async def _render_moves(self, moves: list[Move], tags: set[str] | None = None) -> AsyncIterator[Reply]:
        for m in moves:
            text = T.render(m.key, self.lang, **{**self._common(self.lang), **_resolve(m.kwargs, self.lang)})
            sents = split_sentences(text)
            trans: list[str | None] = [None] * len(sents)
            if self.lang != "en-IN":
                en = T.render(m.key, "en-IN", **{**self._common("en-IN"), **_resolve(m.kwargs, "en-IN")})
                en_s = split_sentences(en)
                if len(en_s) == len(sents):
                    trans = list(en_s)
                elif sents:
                    trans[0] = en
            for sent, tr in zip(sents, trans, strict=True):
                reply = await self._gate(sent, source="template", move=m.key, tags=set(tags or ()),
                                         extra_rates=self._extra_rates(m))
                if reply:
                    reply.translation = tr
                    yield reply

    def _extra_rates(self, m: Move) -> list[float]:
        out = []
        for k in ("competitor_rate", "current_rate"):
            v = self.state.get(k)
            if v is not None and k in m.kwargs:
                out.append(float(v))
        return out

    async def _gate(self, sentence: str, *, source: str, move: str | None, tags: set[str],
                    extra_rates: list[float] | None = None) -> Reply | None:
        sentence = sentence.strip()
        if not sentence:
            return None
        norm = _norm(sentence)
        if source == "llm" and norm in self.state.recent_ai_sentences[-8:]:
            return None  # duplicate / repetition prevention
        p = self.product
        res = check_ai_utterance(sentence, approved_rate_band=(p["min_rate"], p["max_rate"]),
                                 approved_offers=p.get("approved_offers"), extra_allowed_rates=extra_rates)
        if not res.allowed:
            await self.emit(AuditEventType.POLICY_CHECK_BLOCKED, component="policy-guard", status="blocked",
                            policy_reference=res.rule.reference if res.rule else None,
                            redacted_output=sentence, data={"rule": res.rule.rule_id if res.rule else None,
                                                            "detail": res.detail, "source": source})
            if source == "template":
                return None
            safe = T.render("guarantee_disclaimer" if res.rule and res.rule.rule_id == "NO_GUARANTEE" else "recovery",
                            self.lang, **self._common())
            sentence = split_sentences(safe)[0]
            norm = _norm(sentence)
        else:
            await self.emit(AuditEventType.POLICY_CHECK_PASSED, component="policy-guard",
                            data={"rules": res.checked_rules, "source": source, "move": move})
        self.state.recent_ai_sentences.append(norm)
        uid = str(uuid.uuid4())
        self.state.turns.append(Turn(uid, "ai", sentence, self.lang, self.now()))
        return Reply(uid, sentence, self.lang, tags=tags, source=source, move=move)

    def _system_prompt(self) -> str:
        p = self.product
        lang = LANGUAGES[self.lang]
        facts = self.tools.product_facts()
        return (
            "You are Vaani, an AI voice assistant from Winfin Technologies speaking on a phone call on behalf of "
            f"the lender '{p['lender']}'. You have ALREADY disclosed that you are an AI. Never claim to be human or a "
            "bank employee.\n"
            f"Speak {lang.name} the way people in India actually talk on the phone: short, warm, natural, "
            "code-mixed with common English banking words (loan, EMI, rate, salary) where natural. "
            f"Write in {lang.script} script for {lang.name} words. No textbook-formal language.\n"
            "Rules: max 2 short sentences per point; ask at most ONE question; do not repeat details the customer "
            "just said; do not overuse 'sir'/'madam'; no emojis, lists, markdown, JSON or technical words.\n"
            "NEVER invent numbers. Use only figures given in FACTS or returned by tools. Never promise approval, "
            "discounts, waivers or a rate outside the approved band. Never ask for OTP, PIN, CVV, passwords or "
            "card numbers. Eligibility is preliminary only; the lender decides.\n"
            f"FACTS (approved product configuration): {json.dumps(facts, ensure_ascii=False, default=str)}\n"
            f"CUSTOMER STATE: {json.dumps(self._state_for_prompt(), ensure_ascii=False, default=str)}"
        )

    def _state_for_prompt(self) -> dict[str, Any]:
        s = self.state
        return {
            "known_fields": {k: v.value for k, v in s.fields.items()},
            "stage": str(s.stage),
            "objections": [o["type"] for o in s.objections][-3:],
            "last_calculation": s.last_emi,
            "eligibility": s.eligibility and {k: s.eligibility[k] for k in ("status", "reasons")},
        }

    def _directive(self, moves: list[Move]) -> str:
        parts = []
        for m in moves:
            approved = T.render(m.key, self.lang, **{**self._common(), **m.kwargs})
            parts.append(f"- {m.key}: convey this (you may rephrase naturally, keep every number exact): {approved}")
        return ("Respond to the customer's last message now. Cover, in order:\n" + "\n".join(parts) +
                "\nKeep it brief and conversational. Output only the words to be spoken.")

    async def _llm_moves(self, moves: list[Move], customer_text: str) -> AsyncIterator[Reply]:
        assert self.llm is not None
        messages = [ChatMessage("system", self._system_prompt())]
        for t in self.state.turns[-12:-1]:
            messages.append(ChatMessage("user" if t.speaker == "customer" else "assistant", t.text))
        messages.append(ChatMessage("user", customer_text))
        messages.append(ChatMessage("system", self._directive(moves)))
        info = self.llm.info()
        started = time.perf_counter()
        await self.emit(AuditEventType.LLM_REQUEST_STARTED, component="llm", provider=info.name,
                        model_version=info.model, data={"moves": [m.key for m in moves],
                                                        "message_count": len(messages)})
        buffer = ""
        produced = False
        first_token_ms = None
        in_tok = out_tok = 0
        try:
            for _round in range(self.config.max_tool_rounds + 1):
                tool_calls: list[ToolCall] = []
                stream = self.llm.stream(messages, tools=LLM_TOOL_SPECS)
                deadline = self.config.llm_first_token_timeout_s
                it = stream.__aiter__()
                while True:
                    try:
                        delta = await asyncio.wait_for(it.__anext__(), timeout=deadline)
                    except StopAsyncIteration:
                        break
                    deadline = self.config.llm_timeout_s
                    if delta.input_tokens:
                        in_tok += delta.input_tokens
                    if delta.output_tokens:
                        out_tok += delta.output_tokens
                    if delta.tool_calls:
                        tool_calls.extend(delta.tool_calls)
                    if delta.text:
                        if first_token_ms is None:
                            first_token_ms = (time.perf_counter() - started) * 1000
                        buffer += delta.text
                        *complete, buffer = _split_keep_tail(buffer)
                        for sent in complete:
                            r = await self._gate(sent, source="llm", move="llm", tags=set())
                            if r:
                                produced = True
                                yield r
                if not tool_calls:
                    break
                messages.append(ChatMessage("assistant", "", tool_calls=tool_calls))
                for tc in tool_calls:
                    out = await self.tools.run(tc.name, tc.arguments, origin="llm")
                    messages.append(ChatMessage("tool", json.dumps(out.result if out.ok else {"error": out.error},
                                                                   default=str), tool_call_id=tc.id, name=tc.name))
            if buffer.strip():
                r = await self._gate(buffer, source="llm", move="llm", tags=set())
                if r:
                    produced = True
                    yield r
            total = (time.perf_counter() - started) * 1000
            self.metrics = TurnMetrics(first_token_ms, total, in_tok, out_tok)
            self.usage["input_tokens"] += in_tok
            self.usage["output_tokens"] += out_tok
            self.usage["llm_requests"] += 1
            await self.emit(AuditEventType.LLM_RESPONSE_RECEIVED, component="llm", provider=info.name,
                            model_version=info.model, duration_ms=round(total, 1),
                            data={"first_token_ms": first_token_ms and round(first_token_ms, 1),
                                  "input_tokens": in_tok, "output_tokens": out_tok})
            if not produced:
                async for r in self._render_moves(moves):
                    yield r
        except (TimeoutError, ProviderError, Exception) as exc:  # noqa: B014 - explicit degraded path
            await self.emit(AuditEventType.PROVIDER_ERROR, component="llm", provider=info.name,
                            model_version=info.model, status="degraded",
                            error_details=f"{type(exc).__name__}: {exc}"[:500],
                            data={"recovery": "approved_template_response", "moves": [m.key for m in moves]})
            if not produced:
                async for r in self._render_moves(moves):
                    yield r

    # ------------------------------------------------------------------ silence
    async def on_silence(self) -> list[Reply]:
        self.state.silence_prompts += 1
        if self.state.silence_prompts >= 3:
            await self._end("no_response")
            return [r async for r in self._render_moves([Move("silence_close")])]
        return [r async for r in self._render_moves([Move("silence_prompt")])]

    async def recovery_reply(self) -> list[Reply]:
        return [r async for r in self._render_moves([Move("recovery")])]


# ---------------------------------------------------------------------- utils
def split_sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text.strip()) if s.strip()]


def _split_keep_tail(buf: str) -> list[str]:
    parts = _SENTENCE_END.split(buf)
    if len(parts) == 1:
        # also split on a clause boundary when the buffer gets long (lower first-audio latency)
        if len(buf) > 140:
            idx = max(buf.rfind(", ", 0, 140), buf.rfind("، ", 0, 140))
            if idx > 40:
                return [buf[: idx + 1], buf[idx + 2 :]]
        return [buf]
    return parts


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def _fmt_pct(x: float | None) -> str:
    if x is None:
        return ""
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _years(months: int) -> str:
    y = months / 12
    return str(int(y)) if y == int(y) else f"{y:.1f}"
