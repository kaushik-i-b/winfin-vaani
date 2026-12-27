"""EMI / FOIR / eligibility calculators and Indian number handling (lakh/crore, five languages)."""
from __future__ import annotations

import pytest

from winfin_api.services.catalog import PRODUCTS_BY_CODE
from winfin_financial import (
    FinancialInputError,
    calculate_emi,
    calculate_foir,
    calculate_total_interest,
    calculate_total_repayment,
    check_preliminary_eligibility,
    compare_loan_offers,
    format_inr,
    parse_amounts,
    parse_percentages,
    parse_tenure_months,
    speak_amount,
)


@pytest.mark.parametrize(("p", "r", "n", "emi"), [
    (1_000_000, 11.5, 60, 21_993),   # standard reducing-balance formula
    (500_000, 10.5, 60, 10_747),
    (7_500_000, 8.5, 240, 65_087),
    (500_000, 0, 10, 50_000),        # zero-rate edge case
])
def test_emi(p: int, r: float, n: int, emi: int) -> None:
    assert calculate_emi(p, r, n) == emi


def test_emi_rejects_bad_input() -> None:
    for args in [(-1, 10, 12), (100_000, -1, 12), (100_000, 10, 0)]:
        with pytest.raises(FinancialInputError):
            calculate_emi(*args)


def test_totals_consistent() -> None:
    emi = calculate_emi(1_000_000, 11.5, 60)
    assert calculate_total_repayment(1_000_000, 11.5, 60) == emi * 60
    assert calculate_total_interest(1_000_000, 11.5, 60) == emi * 60 - 1_000_000


def test_foir() -> None:
    assert calculate_foir(100_000, 20_000, 10_000) == pytest.approx(0.30)


def test_preliminary_eligibility_is_never_approval() -> None:
    res = check_preliminary_eligibility(product=PRODUCTS_BY_CODE["personal_loan"], loan_amount=1_000_000,
                                        monthly_income=85_000, employment_type="salaried", existing_emi=4_000)
    assert res.status == "preliminarily_eligible"
    assert res.is_lender_approval is False
    assert res.basis == "customer_declared"
    assert "Not a loan offer" in res.disclaimer


def test_eligibility_high_obligations_needs_review() -> None:
    res = check_preliminary_eligibility(product=PRODUCTS_BY_CODE["personal_loan"], loan_amount=2_000_000,
                                        monthly_income=40_000, employment_type="salaried", existing_emi=15_000)
    assert res.status in ("needs_review", "not_eligible")


def test_eligibility_missing_information() -> None:
    res = check_preliminary_eligibility(product=PRODUCTS_BY_CODE["personal_loan"], loan_amount=None,
                                        monthly_income=None, employment_type=None)
    assert res.status == "insufficient_information"


def test_balance_transfer_comparison_saving_positive_when_rate_lower() -> None:
    c = compare_loan_offers(outstanding=3_200_000, current_rate_pct=9.6, proposed_rate_pct=8.75, remaining_months=180)
    assert c.monthly_saving > 0


@pytest.mark.parametrize(("amount", "text"), [
    (1_234_567, "₹12,34,567"), (15_000_000, "₹1,50,00,000"), (999, "₹999"), (100_000, "₹1,00,000"),
])
def test_format_inr_indian_grouping(amount: int, text: str) -> None:
    assert format_inr(amount) == text


@pytest.mark.parametrize(("text", "value"), [
    ("मुझे 15 लाख चाहिए", 1_500_000),          # Hindi digits + लाख
    ("ನನಗೆ ಹತ್ತು ಲಕ್ಷ ಬೇಕು", 1_000_000),        # Kannada number word
    ("મારે 25 લાખ જોઈએ", 2_500_000),            # Gujarati
    ("मला पाच लाख हवे", 500_000),               # Marathi number word
    ("I need 2.5 crore", 25_000_000),           # English crore
    ("salary 1.1 lakh", 110_000),
    ("60 हज़ार महीना", 60_000),
    ("₹3,50,000", 350_000),
])
def test_parse_amounts_multilingual(text: str, value: int) -> None:
    assert [a.value for a in parse_amounts(text)][0] == value


def test_parse_percent_and_tenure() -> None:
    assert parse_percentages("rate is 10.5 percent") == [10.5]
    assert parse_tenure_months("5 years") == 60
    assert parse_tenure_months("36 months") == 36


@pytest.mark.parametrize(("lang", "word"), [
    ("en-IN", "lakh"), ("hi-IN", "लाख"), ("kn-IN", "ಲಕ್ಷ"), ("gu-IN", "લાખ"), ("mr-IN", "लाख"),
])
def test_speak_amount_uses_lakh_in_every_language(lang: str, word: str) -> None:
    assert word in speak_amount(1_500_000, lang)
