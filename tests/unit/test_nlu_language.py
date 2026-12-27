"""Language identification, language-switch requests, callback-time parsing (IST) and intents."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from winfin_contracts.languages import detect_language
from winfin_conversation.nlu import detect_language_request, parse_callback_time, understand

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 16, 11, 0, tzinfo=IST)


@pytest.mark.parametrize(("text", "lang", "mixed"), [
    ("ನನಗೆ ಹತ್ತು ಲಕ್ಷ ಬೇಕು", "kn-IN", False),
    ("મારે 25 લાખ જોઈએ", "gu-IN", False),
    ("मला पाच लाख हवे आहेत", "mr-IN", False),
    ("I need a loan", "en-IN", False),
    ("मुझे loan चाहिए", "hi-IN", True),          # code-mixed Hindi-English
    ("haan bolo, loan chahiye", "hi-IN", True),   # romanised Hindi
])
def test_detect_language(text: str, lang: str, mixed: bool) -> None:
    code, conf, code_mixed = detect_language(text)
    assert code == lang
    assert 0 < conf <= 1
    assert code_mixed is mixed


@pytest.mark.parametrize(("text", "lang"), [
    ("can we talk in Hindi", "hi-IN"), ("ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡಿ", "kn-IN"), ("मराठीत बोला", "mr-IN"),
    ("ગુજરાતીમાં વાત કરો", "gu-IN"), ("Actually, can we continue in English please?", "en-IN"),
])
def test_language_switch_request(text: str, lang: str) -> None:
    assert detect_language_request(text) == lang


@pytest.mark.parametrize(("text", "expected"), [
    ("कल शाम 5 बजे", datetime(2026, 12, 17, 17, 0, tzinfo=IST)),
    ("tomorrow at 11 am", datetime(2026, 12, 17, 11, 0, tzinfo=IST)),
    ("ನಾಳೆ ಸಂಜೆ 6 ಗಂಟೆಗೆ", datetime(2026, 12, 17, 18, 0, tzinfo=IST)),
    ("उद्या सकाळी 10 वाजता", datetime(2026, 12, 17, 10, 0, tzinfo=IST)),
    ("પરમ દિવસે બપોરે 3 વાગ્યે", datetime(2026, 12, 18, 15, 0, tzinfo=IST)),
])
def test_callback_time(text: str, expected: datetime) -> None:
    assert parse_callback_time(text, NOW) == expected


def test_callback_time_clamped_into_calling_window() -> None:
    t = parse_callback_time("tomorrow at 11 pm", NOW)
    assert t is not None and 9 <= t.hour <= 20


@pytest.mark.parametrize(("text", "intent"), [
    ("please don't call me again", "opt_out"),
    ("मुझे किसी इंसान से बात करनी है", "human_request"),
    ("नाही, आत्ता वेळ नाही", "busy"),
    ("rate कितना पड़ेगा सीधा बताइए?", "rate_question"),
    ("What documents would I need?", "documents_question"),
    ("Can you guarantee that my loan will be approved?", "guarantee_question"),
    ("माझा नंबर कुठून मिळाला तुम्हाला?", "how_got_number"),
])
def test_intents(text: str, intent: str) -> None:
    assert intent in understand(text).intents


def test_correction_detected() -> None:
    n = understand("Actually not 5 lakh, make it 15 lakh")
    ex = [e for e in n.extractions if e.name == "loan_amount"]
    assert ex and ex[0].value == 1_500_000 and ex[0].is_correction
