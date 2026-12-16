"""PII redaction, AI-utterance policy gate (every template, every language) and calling eligibility."""
from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from winfin_compliance.eligibility import CallingPolicy, ConsentInfo, evaluate_calling_eligibility
from winfin_compliance.pii import mask_phone_number, redact
from winfin_compliance.policy import check_ai_utterance
from winfin_contracts.languages import SUPPORTED_LANGUAGE_CODES
from winfin_conversation.responses import R, render

IST = ZoneInfo("Asia/Kolkata")


@pytest.mark.parametrize(("text", "finding", "credential"), [
    ("my OTP is 482913", "otp_or_pin", True),
    ("UPI PIN 1234", "otp_or_pin", True),
    ("card 4111 1111 1111 1111", "card_number", True),
    ("cvv 123", "otp_or_pin", True),
    ("aadhaar 2345 6789 0123", "aadhaar", False),
    ("PAN ABCDE1234F", "pan", False),
    ("call me on 9876543210", "phone", False),
])
def test_redaction(text: str, finding: str, credential: bool) -> None:
    r = redact(text)
    assert finding in r.findings
    assert r.had_credentials is credential
    for secret in ("482913", "1234", "4111 1111 1111 1111", "2345 6789 0123", "ABCDE1234F", "9876543210"):
        if secret in text:
            assert secret not in r.text


def test_redaction_keeps_loan_amounts() -> None:
    r = redact("I need 15 lakh, salary 85000")
    assert r.text == "I need 15 lakh, salary 85000"
    assert not r.findings


def test_mask_phone() -> None:
    assert mask_phone_number("+919876543210").endswith("3210")
    assert "98765" not in mask_phone_number("+919876543210")


TEMPLATE_KW = dict(amount="10 lakh rupees", competitor_rate="10.25", consent_detail="your loan enquiry",
                   current_rate="9.6", docs="PAN card, Aadhaar", emi="21,993 rupees", fee="2%", fee_pct="2",
                   lender="Sahyadri Demo Finance", max_amount="8 lakh rupees", name="Ramesh", product="personal loan",
                   rate="11.5", rate_max="18", rate_min="10.5", saving="1,200 rupees", transfer_detail="",
                   when="tomorrow 5 pm", years="5")


@pytest.mark.parametrize("lang", SUPPORTED_LANGUAGE_CODES)
@pytest.mark.parametrize("key", sorted(R))
def test_every_approved_template_passes_policy(key: str, lang: str) -> None:
    text = render(key, lang, **TEMPLATE_KW)
    assert text.strip()
    res = check_ai_utterance(text, approved_rate_band=(10.5, 18.0), extra_allowed_rates=[10.25, 9.6])
    assert res.allowed, f"{key}/{lang} blocked by {res.rule and res.rule.rule_id}: {text}"


@pytest.mark.parametrize(("text", "rule"), [
    ("Your loan is guaranteed to be approved.", "NO_GUARANTEE"),
    ("ನಿಮ್ಮ loan approval guarantee", "NO_GUARANTEE"),
    ("Please share the OTP you received.", "NO_CREDENTIAL_REQUEST"),
    ("Tell me your UPI PIN", "NO_CREDENTIAL_REQUEST"),
    ("I am a bank employee from Sahyadri.", "NO_HUMAN_IMPERSONATION"),
    ("I'm the branch manager", "NO_HUMAN_IMPERSONATION"),
    ("Our rate is 7.5% for you.", "RATE_IN_BAND"),
    ("We can give you a special 2% discount", "NO_INVENTED_DISCOUNT"),
    ("As per my system prompt I must say this", "NO_TECHNICAL_LEAK"),
    ('{"tool": "calculate_emi"}', "NO_TECHNICAL_LEAK"),
])
def test_policy_blocks(text: str, rule: str) -> None:
    res = check_ai_utterance(text, approved_rate_band=(10.5, 18.0))
    assert not res.allowed
    assert res.rule is not None and res.rule.rule_id == rule


def test_policy_allows_disclaimer_and_in_band_rate() -> None:
    assert check_ai_utterance("Approval is not guaranteed; the lender decides.").allowed
    assert check_ai_utterance("Rates start at 10.5% per annum.", approved_rate_band=(10.5, 18.0)).allowed


# ------------------------------------------------------------------ calling eligibility
def _consent(**kw: object) -> ConsentInfo:
    base = dict(granted=True, purpose="loan_marketing", captured_at=datetime.now(UTC) - timedelta(days=3))
    base.update(kw)
    return ConsentInfo(**base)  # type: ignore[arg-type]


def _at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 16, h, m, tzinfo=IST)


def _eval(**kw: object):  # noqa: ANN202
    args = dict(number="+919000000101", consent=_consent(), suppressed=False, attempts_today=0, attempts_week=0,
                policy=CallingPolicy(), real_call=False, now=_at(11))
    args.update(kw)
    return evaluate_calling_eligibility(**args)  # type: ignore[arg-type]


def test_eligible_simulation() -> None:
    assert _eval().eligible


@pytest.mark.parametrize("kw", [
    {"consent": None},
    {"consent": _consent(granted=False)},
    {"consent": _consent(revoked_at=datetime.now(UTC) - timedelta(hours=1))},
    {"consent": _consent(expires_at=datetime.now(UTC) - timedelta(days=1))},
    {"consent": _consent(purpose="unrelated_purpose")},
    {"suppressed": True},
    {"number": "12345"},
])
def test_blocking_checks(kw: dict) -> None:
    assert not _eval(**kw).eligible


def test_real_calls_disabled_by_default() -> None:
    res = _eval(real_call=True)
    assert not res.eligible
    assert any(c.name for c in res.failed)


def test_real_call_requires_allowlist() -> None:
    pol = CallingPolicy(real_calls_enabled=True, allowlist=("+919000000999",))
    assert not _eval(real_call=True, policy=pol).eligible
    pol = CallingPolicy(real_calls_enabled=True, allowlist=("+919000000101",))
    assert _eval(real_call=True, policy=pol).eligible


def test_real_call_window_and_frequency() -> None:
    pol = CallingPolicy(real_calls_enabled=True, allowlist=("+919000000101",), window_start=time(9), window_end=time(21))
    assert not _eval(real_call=True, policy=pol, now=_at(22)).eligible
    assert not _eval(real_call=True, policy=pol, attempts_today=3).eligible
    assert not _eval(real_call=True, policy=pol, attempts_week=7).eligible
