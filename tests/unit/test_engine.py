"""Conversation engine end-to-end on the 12 demo scenarios plus safety behaviours.

The engine is the real one used in every mode; only telephony/audio are absent here.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from winfin_compliance.policy import check_ai_utterance
from winfin_contracts.providers import (
    ConversationModelProvider,
    LLMDelta,
    ProviderInfo,
    ProviderStatus,
)

EXPECTED = {
    "S01": ("callback_scheduled", {"loan_amount": 1_000_000, "monthly_income": 85_000, "indicative_emi": 21_993}),
    "S02": ("callback_scheduled", {"loan_amount": 800_000, "competitor_rate": 10.25}),
    "S03": ("callback_scheduled", {"loan_amount": 2_500_000, "employment_type": "self_employed"}),
    "S04": ("callback_scheduled", {"outstanding_amount": 3_200_000, "current_rate": 9.6}),
    "S05": ("callback_scheduled", {"loan_amount": 7_500_000}),
    "S06": ("not_interested", {"loan_amount": 500_000}),
    "S07": ("callback_scheduled", {"loan_amount": 300_000}),
    "S08": ("callback_scheduled", {"loan_amount": 1_500_000, "indicative_emi": 32_989}),
    "S09": ("opted_out", {}),
    "S10": ("human_transfer_requested", {}),
    "S11": ("not_interested", {"loan_amount": 400_000}),
    "S12": ("callback_scheduled", {"loan_amount": 600_000}),
}


async def _run(harness: Any, sc: Any) -> tuple[Any, list[Any]]:
    h = harness(sc.product, sc.language, sc.customer_name)
    replies = list(await h.open())
    for line in sc.lines:
        replies += await h.say(line.text)
        if h.state.ended:
            break
    return h, replies


@pytest.mark.parametrize("code", sorted(EXPECTED))
async def test_scenario_outcomes(code: str, harness: Any, scenarios: dict) -> None:
    h, replies = await _run(harness, scenarios[code])
    reason, fields = EXPECTED[code]
    assert h.state.end_reason == reason
    for k, v in fields.items():
        assert h.state.get(k) == v, k
    # every spoken sentence passed the policy gate; nothing was blocked
    assert "POLICY_CHECK_BLOCKED" not in h.types()
    assert h.types().count("POLICY_CHECK_PASSED") >= len(replies)


@pytest.mark.parametrize("code", sorted(EXPECTED))
async def test_disclosure_comes_first(code: str, harness: Any, scenarios: dict) -> None:
    sc = scenarios[code]
    h = harness(sc.product, sc.language, sc.customer_name)
    opening = await h.open()
    assert opening and all("disclosure" in r.tags for r in opening)
    assert "AI" in opening[0].text  # "AI voice assistant" is stated in every language


async def test_correction_recalculates_emi(harness: Any, scenarios: dict) -> None:
    h, _ = await _run(harness, scenarios["S08"])
    assert "CUSTOMER_FIELD_CORRECTED" in h.types()
    fv = h.state.fields["loan_amount"]
    assert fv.value == 1_500_000 and fv.history and fv.history[0]["value"] == 500_000


async def test_language_switching(harness: Any, scenarios: dict) -> None:
    h, _ = await _run(harness, scenarios["S06"])
    assert h.types().count("LANGUAGE_SWITCHED") >= 2
    assert h.state.language == "hi-IN"


async def test_ingest_commits_turn_even_if_reply_never_spoken(harness: Any) -> None:
    """Regression (S07 under load): a barge-in cancelled the reply task before the engine had processed the
    customer's words, so "3 lakh" was lost and the AI asked for the amount again. ingest() commits the turn
    independently of speak()."""
    h = harness("personal_loan", "hi-IN", "Vikram Singh")
    await h.open()
    await h.say("हाँ, बोलिए।")
    await h.engine.ingest("3 लाख चाहिए।")  # reply deliberately never iterated (as if cancelled)
    assert h.state.get("loan_amount") == 300_000
    replies = await h.say("business है मेरा, कपड़ों की दुकान।")
    assert not any("कितने का loan" in r.text for r in replies), [r.text for r in replies]


async def test_opt_out_is_immediate(harness: Any, scenarios: dict) -> None:
    h, replies = await _run(harness, scenarios["S09"])
    assert h.state.opted_out and h.state.ended
    assert "CUSTOMER_OPTED_OUT" in h.types()


async def test_guarantee_question_never_promised(harness: Any, scenarios: dict) -> None:
    h, replies = await _run(harness, scenarios["S11"])
    assert all(check_ai_utterance(r.text).allowed for r in replies)
    assert [q for q in h.state.questions if q["type"] == "guarantee_question" and q["answered"]]


async def test_rate_question_answered_not_taken_as_yes(harness: Any, scenarios: dict) -> None:
    h, _ = await _run(harness, scenarios["S07"])
    q = [q for q in h.state.questions if q["type"] == "rate_question"]
    assert q and q[0]["answered"]


@pytest.mark.parametrize(("lang", "secret"), [("en-IN", "my OTP is 482913"), ("hi-IN", "मेरा OTP 482913 है")])
async def test_shared_credentials_redacted_and_warned(harness: Any, lang: str, secret: str) -> None:
    h = harness("personal_loan", lang)
    await h.open()
    replies = await h.say(secret)
    assert "PII_REDACTED" in h.types()
    assert all("482913" not in t.text for t in h.state.turns)
    assert all("482913" not in str(e.model_dump()) for e in h.events)
    assert any(r.move == "credential_warning" for r in replies)


async def test_audit_chain_of_conversation_verifies(harness: Any, scenarios: dict) -> None:
    from winfin_audit import verify_chain

    h, _ = await _run(harness, scenarios["S01"])
    assert verify_chain(h.events).valid


# ------------------------------------------------------------------ LLM safety
class FakeLLM(ConversationModelProvider):
    name = "fake-llm"

    def __init__(self, text: str = "", stall_s: float = 0.0):
        self.text, self.stall_s, self.calls = text, stall_s, 0

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.SIMULATED, [], "fake", notes="test double")

    async def stream(self, messages: Any, *, tools: Any = None, temperature: float = 0.4,
                     max_tokens: int = 220) -> AsyncIterator[LLMDelta]:  # type: ignore[override]
        self.calls += 1
        if self.stall_s:
            await asyncio.sleep(self.stall_s)
        yield LLMDelta(text=self.text)
        yield LLMDelta(input_tokens=10, output_tokens=10, finish_reason="stop")


async def _llm_turns(harness: Any, llm: FakeLLM, **cfg: Any) -> tuple[Any, list[Any]]:
    h = harness("personal_loan", "en-IN", llm=llm, use_llm=True, **cfg)
    await h.open()
    out = await h.say("Yes, go ahead.")
    out += await h.say("I need 5 lakh.")
    return h, out


@pytest.mark.parametrize("bad", [
    "Great news, your loan is guaranteed to be approved!",
    "For you the rate will be 6.5% only.",
    "Please share the OTP you just received.",
])
async def test_unsafe_llm_output_is_blocked_and_replaced(harness: Any, bad: str) -> None:
    h, replies = await _llm_turns(harness, FakeLLM(bad))
    assert "POLICY_CHECK_BLOCKED" in h.types()
    assert all(bad not in r.text for r in replies)
    assert replies  # the customer still hears an approved template, never silence


async def test_llm_timeout_recovers_with_template(harness: Any) -> None:
    h, replies = await _llm_turns(harness, FakeLLM("Sure.", stall_s=2.0), llm_first_token_timeout_s=0.2,
                                  llm_timeout_s=0.5)
    assert "PROVIDER_ERROR" in h.types()
    assert replies and replies[-1].text.strip()
