"""Synthetic demo catalogue: FICTIONAL lenders and products. Never real offers.

Lender names deliberately include the word "Demo" so they cannot be mistaken for
real institutions in a demonstration recording.
"""

from __future__ import annotations

from typing import Any

_COMMON_DOCS_SAL = ["PAN card", "Aadhaar", "last 3 months' salary slips", "6 months' bank statement"]
_COMMON_DOCS_SE = ["PAN card", "Aadhaar", "2 years' ITR", "12 months' bank statement", "GST registration"]
_DISCLOSURES = [
    "Indicative figures only; final rate, amount and tenure are decided by the lender after verification.",
    "Interest rates are on a reducing-balance basis and depend on credit profile.",
    "This is an AI assistant; it cannot approve loans.",
]


def _p(code: str, name: str, kind: str, lender: str, **cfg: Any) -> dict[str, Any]:
    base = {
        "code": code, "name": name, "kind": kind, "lender": lender, "fictional": True,
        "employment_types": ["salaried", "self_employed", "professional"], "max_foir": 0.5,
        "documents": _COMMON_DOCS_SAL, "disclosures": _DISCLOSURES, "approved_offers": [],
        "valid_from": "2026-10-01", "valid_until": "2027-03-31", "version": 1,
        "eligibility_criteria": ["Age 21-60 at application", "Indian resident", "Minimum declared income as configured"],
        "faqs": [],
    }
    base.update(cfg)
    return base


PRODUCTS: list[dict[str, Any]] = [
    _p("personal_loan", "Personal Loan", "personal", "Sahyadri Demo Finance", min_amount=50_000, max_amount=2_500_000,
       min_rate=10.5, max_rate=18.0, indicative_rate=11.5, processing_fee_pct=2.0, min_tenure_months=12,
       max_tenure_months=60, default_tenure_months=60, min_income=25_000,
       faqs=[{"q": "Is there a prepayment charge?", "a": "Part-prepayment is allowed after 12 EMIs; charges as per lender schedule."},
             {"q": "How fast is disbursal?", "a": "After document verification and lender approval; timelines vary."}]),
    _p("home_loan", "Home Loan", "home", "Narmada Demo Home Finance", min_amount=500_000, max_amount=50_000_000,
       min_rate=8.5, max_rate=11.25, indicative_rate=8.75, processing_fee_pct=0.5, min_tenure_months=60,
       max_tenure_months=360, default_tenure_months=240, min_income=30_000,
       documents=["PAN card", "Aadhaar", "salary slips / ITR", "6 months' bank statement", "property documents"],
       faqs=[{"q": "What is the maximum funding?", "a": "Up to the lender's loan-to-value limits on the property value."}]),
    _p("business_loan", "Business Loan", "business", "Deccan Demo Business Capital", min_amount=200_000,
       max_amount=5_000_000, min_rate=14.0, max_rate=22.0, indicative_rate=15.5, processing_fee_pct=2.5,
       min_tenure_months=12, max_tenure_months=60, default_tenure_months=48, min_income=50_000,
       employment_types=["self_employed", "professional"], documents=_COMMON_DOCS_SE),
    _p("vehicle_loan", "Vehicle Loan", "vehicle", "Kaveri Demo Auto Finance", min_amount=100_000, max_amount=3_000_000,
       min_rate=9.0, max_rate=14.0, indicative_rate=9.75, processing_fee_pct=1.0, min_tenure_months=12,
       max_tenure_months=84, default_tenure_months=60, min_income=25_000),
    _p("used_car_loan", "Used Car Loan", "vehicle", "Kaveri Demo Auto Finance", min_amount=100_000,
       max_amount=2_000_000, min_rate=12.0, max_rate=17.0, indicative_rate=13.0, processing_fee_pct=1.5,
       min_tenure_months=12, max_tenure_months=60, default_tenure_months=48, min_income=25_000),
    _p("loan_against_property", "Loan Against Property", "lap", "Narmada Demo Home Finance", min_amount=1_000_000,
       max_amount=30_000_000, min_rate=9.5, max_rate=13.5, indicative_rate=10.25, processing_fee_pct=1.0,
       min_tenure_months=36, max_tenure_months=180, default_tenure_months=120, min_income=40_000),
    _p("balance_transfer", "Home Loan Balance Transfer", "balance_transfer", "Narmada Demo Home Finance",
       min_amount=1_000_000, max_amount=50_000_000, min_rate=8.35, max_rate=11.0, indicative_rate=8.6,
       processing_fee_pct=0.35, min_tenure_months=60, max_tenure_months=300, default_tenure_months=180,
       min_income=30_000, documents=["PAN card", "Aadhaar", "existing loan statement", "sanction letter",
                                     "property documents", "salary slips / ITR"]),
    _p("top_up_loan", "Top-Up Loan", "top_up", "Sahyadri Demo Finance", min_amount=100_000, max_amount=3_000_000,
       min_rate=10.0, max_rate=15.0, indicative_rate=10.75, processing_fee_pct=1.0, min_tenure_months=12,
       max_tenure_months=120, default_tenure_months=84, min_income=30_000),
    _p("debt_consolidation", "Debt Consolidation Loan", "debt_consolidation", "Sahyadri Demo Finance",
       min_amount=100_000, max_amount=2_000_000, min_rate=11.0, max_rate=19.0, indicative_rate=12.5,
       processing_fee_pct=2.0, min_tenure_months=12, max_tenure_months=60, default_tenure_months=48, min_income=30_000),
    _p("msme_loan", "MSME Loan", "msme", "Sabarmati Demo MSME Finance", min_amount=500_000, max_amount=20_000_000,
       min_rate=11.0, max_rate=18.0, indicative_rate=12.0, processing_fee_pct=1.5, min_tenure_months=12,
       max_tenure_months=84, default_tenure_months=60, min_income=75_000, employment_types=["self_employed"],
       documents=_COMMON_DOCS_SE + ["Udyam registration"]),
]

PRODUCTS_BY_CODE = {p["code"]: p for p in PRODUCTS}
