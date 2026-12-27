"""Deterministic, tested financial calculators.

The LLM never performs arithmetic: it calls these tools and speaks the results.
All money is handled as ``Decimal`` rupees and rounded half-up to whole rupees
for display.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal, getcontext
from typing import Any

getcontext().prec = 34

DISCLAIMER = (
    "Indicative calculation only, based on customer-declared information. "
    "Not a loan offer, sanction or approval. Final terms are decided by the lender."
)


def _d(x: float | int | str | Decimal) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def _rupees(x: Decimal) -> int:
    return int(x.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class FinancialInputError(ValueError):
    pass


def calculate_emi(principal: float | int | Decimal, annual_rate_pct: float | Decimal, tenure_months: int) -> int:
    """Reducing-balance EMI in whole rupees."""
    p = _d(principal)
    if p <= 0:
        raise FinancialInputError("principal must be positive")
    if tenure_months <= 0 or tenure_months > 480:
        raise FinancialInputError("tenure_months must be between 1 and 480")
    rate = _d(annual_rate_pct)
    if rate < 0 or rate > 60:
        raise FinancialInputError("annual rate must be between 0 and 60 percent")
    n = int(tenure_months)
    if rate == 0:
        return _rupees(p / n)
    r = rate / Decimal(1200)
    factor = (1 + r) ** n
    emi = p * r * factor / (factor - 1)
    return _rupees(emi)


def calculate_total_repayment(principal: float | int | Decimal, annual_rate_pct: float, tenure_months: int) -> int:
    return calculate_emi(principal, annual_rate_pct, tenure_months) * tenure_months


def calculate_total_interest(principal: float | int | Decimal, annual_rate_pct: float, tenure_months: int) -> int:
    return calculate_total_repayment(principal, annual_rate_pct, tenure_months) - _rupees(_d(principal))


def calculate_foir(monthly_income: float | int, existing_emi: float | int, proposed_emi: float | int = 0) -> float:
    """Fixed Obligation to Income Ratio as a fraction (0.42 == 42%)."""
    inc = _d(monthly_income)
    if inc <= 0:
        raise FinancialInputError("monthly income must be positive")
    obligations = _d(existing_emi) + _d(proposed_emi)
    if obligations < 0:
        raise FinancialInputError("obligations cannot be negative")
    return float((obligations / inc).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


@dataclass(slots=True)
class OfferComparison:
    current_emi: int
    proposed_emi: int
    monthly_saving: int
    total_saving: int
    current_total_interest: int
    proposed_total_interest: int
    processing_fee: int
    net_saving_after_fee: int
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_loan_offers(
    outstanding: float | int,
    current_rate_pct: float,
    proposed_rate_pct: float,
    remaining_months: int,
    processing_fee_pct: float = 0.0,
) -> OfferComparison:
    """Balance-transfer style comparison on the same outstanding and tenure."""
    cur = calculate_emi(outstanding, current_rate_pct, remaining_months)
    new = calculate_emi(outstanding, proposed_rate_pct, remaining_months)
    cur_int = cur * remaining_months - int(outstanding)
    new_int = new * remaining_months - int(outstanding)
    fee = _rupees(_d(outstanding) * _d(processing_fee_pct) / 100)
    total_saving = (cur - new) * remaining_months
    return OfferComparison(
        current_emi=cur,
        proposed_emi=new,
        monthly_saving=cur - new,
        total_saving=total_saving,
        current_total_interest=cur_int,
        proposed_total_interest=new_int,
        processing_fee=fee,
        net_saving_after_fee=total_saving - fee,
    )


@dataclass(slots=True)
class EligibilityResult:
    status: str  # "preliminarily_eligible" | "needs_review" | "not_eligible" | "insufficient_information"
    reasons: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    indicative_emi: int | None = None
    foir: float | None = None
    max_indicative_amount: int | None = None
    basis: str = "customer_declared"
    is_lender_approval: bool = False
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def max_amount_for_emi(emi_capacity: float, annual_rate_pct: float, tenure_months: int) -> int:
    if emi_capacity <= 0:
        return 0
    r = _d(annual_rate_pct) / Decimal(1200)
    n = tenure_months
    if r == 0:
        return _rupees(_d(emi_capacity) * n)
    factor = (1 + r) ** n
    return _rupees(_d(emi_capacity) * (factor - 1) / (r * factor))


def check_preliminary_eligibility(
    *,
    product: dict[str, Any],
    loan_amount: float | None,
    monthly_income: float | None,
    employment_type: str | None,
    existing_emi: float | None = 0,
    tenure_months: int | None = None,
) -> EligibilityResult:
    """Rule-based PRELIMINARY screen against a product's configured criteria.

    Never a credit decision: it does not consider bureau data, KYC, documents or
    lender policy beyond what is configured. ``is_lender_approval`` is always False.
    """
    missing = [
        name
        for name, val in (
            ("loan_amount", loan_amount),
            ("monthly_income", monthly_income),
            ("employment_type", employment_type),
        )
        if val in (None, "")
    ]
    if missing:
        return EligibilityResult(status="insufficient_information", missing=missing)

    assert loan_amount is not None and monthly_income is not None
    reasons: list[str] = []
    status = "preliminarily_eligible"
    min_amt, max_amt = product["min_amount"], product["max_amount"]
    if loan_amount < min_amt:
        reasons.append(f"Requested amount is below product minimum of {min_amt}")
        status = "not_eligible"
    if loan_amount > max_amt:
        reasons.append(f"Requested amount exceeds product maximum of {max_amt}")
        status = "needs_review"
    if monthly_income < product.get("min_income", 0):
        reasons.append(f"Declared income is below product minimum of {product.get('min_income')}")
        status = "not_eligible"
    allowed = [e.lower() for e in product.get("employment_types", [])]
    if allowed and employment_type and employment_type.lower() not in allowed:
        reasons.append(f"Employment type '{employment_type}' not in product criteria")
        status = "not_eligible"

    tenure = tenure_months or product["max_tenure_months"]
    tenure = max(product["min_tenure_months"], min(tenure, product["max_tenure_months"]))
    rate = product["max_rate"]  # conservative: use the top of the approved band
    emi = calculate_emi(min(loan_amount, max_amt), rate, tenure)
    foir = calculate_foir(monthly_income, existing_emi or 0, emi)
    max_foir = product.get("max_foir", 0.5)
    capacity = monthly_income * max_foir - (existing_emi or 0)
    max_amount = min(max_amount_for_emi(capacity, rate, tenure), int(max_amt))
    if foir > max_foir and status == "preliminarily_eligible":
        status = "needs_review"
        reasons.append(
            f"Total obligations would be {round(foir * 100)}% of income, above the {round(max_foir * 100)}% guideline"
        )
    if status == "preliminarily_eligible":
        reasons.append("Declared details fall within configured product criteria")
    return EligibilityResult(
        status=status,
        reasons=reasons,
        indicative_emi=emi,
        foir=foir,
        max_indicative_amount=max(0, max_amount),
    )
