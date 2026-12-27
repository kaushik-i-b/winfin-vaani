"""Versioned, configurable provider pricing and per-call cost estimation.

IMPORTANT: the default prices below are PLACEHOLDERS for demonstration. They are not
quotes from any provider. Replace them (Cost Analytics → Pricing, or the
provider_pricing table) with your contracted rates. Every estimate carries the pricing
version and an `is_placeholder` flag, and estimates are never presented as invoiced cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PLACEHOLDER_VERSION = "placeholder-2026-12"


@dataclass(frozen=True, slots=True)
class Price:
    provider: str
    kind: str
    metric: str
    unit: str
    unit_size: float
    price_inr: float
    note: str = "PLACEHOLDER — replace with your contracted rate"


DEFAULT_PRICES: list[Price] = [
    Price("sarvam", "stt", "audio_seconds", "hour", 3600, 30.0),
    Price("sarvam", "tts", "characters", "10k_chars", 10_000, 15.0),
    Price("sarvam", "translation", "characters", "10k_chars", 10_000, 20.0),
    Price("openai", "llm", "input_tokens", "1M_tokens", 1_000_000, 40.0),
    Price("openai", "llm", "output_tokens", "1M_tokens", 1_000_000, 160.0),
    Price("gemini", "llm", "input_tokens", "1M_tokens", 1_000_000, 25.0),
    Price("gemini", "llm", "output_tokens", "1M_tokens", 1_000_000, 210.0),
    Price("assemblyai", "stt", "audio_seconds", "hour", 3600, 13.0),
    Price("exotel", "telephony", "call_minutes", "minute", 60, 0.9),
    Price("infrastructure", "compute", "call_minutes", "minute", 60, 0.15),
]


def price_table(rows: list[dict[str, Any]] | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    if rows:
        return {(r["provider"], r["metric"]): r for r in rows}
    return {(p.provider, p.metric): {"provider": p.provider, "kind": p.kind, "metric": p.metric, "unit": p.unit,
                                     "unit_size": p.unit_size, "price": p.price_inr, "version": PLACEHOLDER_VERSION,
                                     "is_placeholder": True, "source_note": p.note} for p in DEFAULT_PRICES}


def estimate(usage: list[dict[str, Any]], table: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    """usage rows: {provider, kind, metric, quantity, unit, simulated} → adds estimated_cost_inr."""
    out = []
    for u in usage:
        p = table.get((u["provider"], u["metric"]))
        cost = None
        if p is not None:
            cost = round(float(u["quantity"]) / float(p["unit_size"]) * float(p["price"]), 4)
        out.append({**u, "estimated_cost_inr": cost, "pricing_version": p["version"] if p else None,
                    "is_placeholder": bool(p and p.get("is_placeholder"))})
    return out


def self_hosting_estimate(*, monthly_minutes: float, gpu_hourly_inr: float, gpus: int, concurrency_per_gpu: int,
                          engineering_monthly_inr: float, utilisation: float = 0.35,
                          managed_cost_per_min_inr: float) -> dict[str, Any]:
    """Simple comparison model; all inputs are user-provided assumptions."""
    hours = 730
    capacity_minutes = gpus * concurrency_per_gpu * hours * 60 * utilisation
    infra = gpu_hourly_inr * gpus * hours
    total = infra + engineering_monthly_inr
    per_min = total / monthly_minutes if monthly_minutes else None
    managed_total = managed_cost_per_min_inr * monthly_minutes
    breakeven = (total / managed_cost_per_min_inr) if managed_cost_per_min_inr else None
    return {
        "capacity_minutes": round(capacity_minutes), "capacity_sufficient": capacity_minutes >= monthly_minutes,
        "self_hosted_monthly_inr": round(total, 2), "self_hosted_per_minute_inr": per_min and round(per_min, 4),
        "managed_monthly_inr": round(managed_total, 2), "breakeven_minutes": breakeven and round(breakeven),
        "assumptions_note": "All inputs are assumptions supplied by the user; not a quotation.",
    }
