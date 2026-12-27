"""Backend tools. All arithmetic and all side effects happen here, never in the LLM."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from winfin_contracts.events import AuditEventType
from winfin_contracts.providers import ToolSpec
from winfin_financial import (
    calculate_emi,
    calculate_foir,
    calculate_total_interest,
    calculate_total_repayment,
    check_preliminary_eligibility,
    compare_loan_offers,
)

Emit = Callable[..., Awaitable[None]]


class ToolContext(Protocol):
    """Side-effectful operations implemented by the application layer."""

    consent_detail: str

    async def schedule_callback(self, call_id: str, when: datetime, reason: str) -> dict[str, Any]: ...

    async def request_human_transfer(self, call_id: str, reason: str) -> dict[str, Any]: ...

    async def register_opt_out(self, call_id: str, reason: str) -> dict[str, Any]: ...

    async def terminate_call(self, call_id: str, reason: str) -> dict[str, Any]: ...

    async def update_customer_information(self, call_id: str, field: str, value: Any) -> dict[str, Any]: ...


class NullToolContext:
    consent_detail = ""

    async def schedule_callback(self, call_id: str, when: datetime, reason: str) -> dict[str, Any]:
        return {"scheduled_for": when.isoformat(), "reason": reason}

    async def request_human_transfer(self, call_id: str, reason: str) -> dict[str, Any]:
        return {"mode": "callback_queue", "reason": reason}

    async def register_opt_out(self, call_id: str, reason: str) -> dict[str, Any]:
        return {"suppressed": True}

    async def terminate_call(self, call_id: str, reason: str) -> dict[str, Any]:
        return {"terminated": True, "reason": reason}

    async def update_customer_information(self, call_id: str, field: str, value: Any) -> dict[str, Any]:
        return {"field": field, "value": value}


_NUM = {"type": "number"}
_INT = {"type": "integer"}

LLM_TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        "calculate_emi",
        "Indicative monthly EMI in rupees for a principal, annual interest rate (percent) and tenure in months.",
        {"type": "object", "properties": {"principal": _NUM, "annual_rate_pct": _NUM, "tenure_months": _INT},
         "required": ["principal", "annual_rate_pct", "tenure_months"]},
    ),
    ToolSpec(
        "calculate_total_interest",
        "Total interest payable over the tenure.",
        {"type": "object", "properties": {"principal": _NUM, "annual_rate_pct": _NUM, "tenure_months": _INT},
         "required": ["principal", "annual_rate_pct", "tenure_months"]},
    ),
    ToolSpec(
        "calculate_total_repayment",
        "Total amount repaid over the tenure (principal + interest).",
        {"type": "object", "properties": {"principal": _NUM, "annual_rate_pct": _NUM, "tenure_months": _INT},
         "required": ["principal", "annual_rate_pct", "tenure_months"]},
    ),
    ToolSpec(
        "calculate_foir",
        "Fixed-obligation-to-income ratio (fraction).",
        {"type": "object", "properties": {"monthly_income": _NUM, "existing_emi": _NUM, "proposed_emi": _NUM},
         "required": ["monthly_income", "existing_emi"]},
    ),
    ToolSpec(
        "compare_loan_offers",
        "Compare EMI and savings when moving an outstanding loan between two rates over the same tenure.",
        {"type": "object", "properties": {"outstanding": _NUM, "current_rate_pct": _NUM, "proposed_rate_pct": _NUM,
                                          "remaining_months": _INT, "processing_fee_pct": _NUM},
         "required": ["outstanding", "current_rate_pct", "proposed_rate_pct", "remaining_months"]},
    ),
    ToolSpec(
        "retrieve_product_information",
        "Approved facts for the current loan product: rate band, fees, tenure, documents, FAQs.",
        {"type": "object", "properties": {"topic": {"type": "string"}}, "required": []},
    ),
]

ALL_TOOL_NAMES = [
    "calculate_emi", "calculate_total_interest", "calculate_total_repayment", "calculate_foir",
    "compare_loan_offers", "check_preliminary_eligibility", "retrieve_product_information",
    "schedule_callback", "request_human_transfer", "update_customer_information", "register_opt_out",
    "terminate_call",
]


@dataclass(slots=True)
class ToolOutcome:
    name: str
    ok: bool
    result: Any
    duration_ms: float
    error: str | None = None


class ToolRunner:
    def __init__(self, *, call_id: str, product: dict[str, Any], ctx: ToolContext, emit: Emit):
        self.call_id = call_id
        self.product = product
        self.ctx = ctx
        self.emit = emit

    def product_facts(self, topic: str | None = None) -> dict[str, Any]:
        p = self.product
        facts = {
            "product": p["name"],
            "lender": p["lender"],
            "rate_band_pct": [p["min_rate"], p["max_rate"]],
            "indicative_rate_pct": p.get("indicative_rate", p["min_rate"]),
            "processing_fee_pct": p.get("processing_fee_pct"),
            "amount_range": [p["min_amount"], p["max_amount"]],
            "tenure_months": [p["min_tenure_months"], p["max_tenure_months"]],
            "min_monthly_income": p.get("min_income"),
            "employment_types": p.get("employment_types"),
            "documents": p.get("documents"),
            "disclosures": p.get("disclosures"),
            "product_version": p.get("version"),
            "valid_until": p.get("valid_until"),
        }
        faqs = p.get("faqs") or []
        if topic:
            t = topic.lower()
            faqs = [f for f in faqs if t in (f.get("q", "") + f.get("a", "")).lower()] or faqs[:3]
        facts["faqs"] = faqs[:5]
        return facts

    async def run(self, name: str, args: dict[str, Any], *, origin: str = "planner") -> ToolOutcome:
        started = time.perf_counter()
        await self.emit(
            AuditEventType.TOOL_EXECUTION_STARTED, component="tool-runner", tool_name=name,
            redacted_input=_short(args), data={"origin": origin},
        )
        try:
            result = await self._dispatch(name, args)
            ok, err = True, None
        except Exception as exc:  # deterministic tools validate inputs and raise
            result, ok, err = None, False, f"{type(exc).__name__}: {exc}"
        dur = (time.perf_counter() - started) * 1000
        await self.emit(
            AuditEventType.TOOL_EXECUTION_COMPLETED, component="tool-runner", tool_name=name,
            duration_ms=round(dur, 2), status="ok" if ok else "error", redacted_output=_short(result),
            error_details=err, data={"origin": origin},
        )
        if name == "retrieve_product_information" and ok:
            await self.emit(
                AuditEventType.KNOWLEDGE_RETRIEVED, component="knowledge", evidence_reference=
                f"product:{self.product.get('code')}@v{self.product.get('version')}",
                data={"topic": args.get("topic")},
            )
        return ToolOutcome(name, ok, result, dur, err)

    async def _dispatch(self, name: str, a: dict[str, Any]) -> Any:
        p = self.product
        if name == "calculate_emi":
            return {"emi": calculate_emi(a["principal"], a["annual_rate_pct"], int(a["tenure_months"])),
                    "basis": "calculated"}
        if name == "calculate_total_interest":
            return {"total_interest": calculate_total_interest(a["principal"], a["annual_rate_pct"], int(a["tenure_months"]))}
        if name == "calculate_total_repayment":
            return {"total_repayment": calculate_total_repayment(a["principal"], a["annual_rate_pct"], int(a["tenure_months"]))}
        if name == "calculate_foir":
            return {"foir": calculate_foir(a["monthly_income"], a.get("existing_emi", 0), a.get("proposed_emi", 0))}
        if name == "compare_loan_offers":
            return compare_loan_offers(
                a["outstanding"], a["current_rate_pct"], a["proposed_rate_pct"], int(a["remaining_months"]),
                a.get("processing_fee_pct", p.get("processing_fee_pct", 0) or 0),
            ).to_dict()
        if name == "check_preliminary_eligibility":
            return check_preliminary_eligibility(
                product=p, loan_amount=a.get("loan_amount"), monthly_income=a.get("monthly_income"),
                employment_type=a.get("employment_type"), existing_emi=a.get("existing_emi") or 0,
                tenure_months=a.get("tenure_months"),
            ).to_dict()
        if name == "retrieve_product_information":
            return self.product_facts(a.get("topic"))
        if name == "schedule_callback":
            when = a["when"] if isinstance(a["when"], datetime) else datetime.fromisoformat(a["when"])
            return await self.ctx.schedule_callback(self.call_id, when, a.get("reason", "customer_request"))
        if name == "request_human_transfer":
            return await self.ctx.request_human_transfer(self.call_id, a.get("reason", "customer_request"))
        if name == "register_opt_out":
            return await self.ctx.register_opt_out(self.call_id, a.get("reason", "customer_request"))
        if name == "terminate_call":
            return await self.ctx.terminate_call(self.call_id, a.get("reason", "completed"))
        if name == "update_customer_information":
            return await self.ctx.update_customer_information(self.call_id, a["field"], a["value"])
        raise KeyError(f"unknown tool {name}")


def _short(obj: Any, limit: int = 600) -> str | None:
    if obj is None:
        return None
    import json

    s = json.dumps(obj, default=str, ensure_ascii=False)
    return s if len(s) <= limit else s[: limit - 3] + "..."
