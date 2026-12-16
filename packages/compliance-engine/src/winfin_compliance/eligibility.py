"""Calling-eligibility checks executed before ANY outbound call (real or simulated).

Design reference (verify against current official text before production use):
- TRAI Telecom Commercial Communications Customer Preference Regulations (TCCCPR)
  2018 and amendments: preference registration (DND / NCPR), consent, calling
  hours for commercial communication.
- Digital Personal Data Protection Act 2023: purpose-bound consent, withdrawal.
- RBI guidance on outsourcing / recovery-agent style conduct for regulated entities.

This module does NOT certify compliance. It enforces configured controls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


@dataclass(slots=True)
class ConsentInfo:
    granted: bool
    purpose: str | None
    captured_at: datetime | None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    evidence_ref: str | None = None
    recording_consent: bool = False


@dataclass(slots=True)
class CallingPolicy:
    window_start: time = time(9, 0)
    window_end: time = time(21, 0)
    max_attempts_per_day: int = 3
    max_attempts_per_week: int = 7
    allowed_purposes: tuple[str, ...] = ("loan_marketing", "loan_servicing", "callback_requested")
    real_calls_enabled: bool = False
    allowlist: tuple[str, ...] = ()
    require_allowlist_for_real: bool = True


@dataclass(slots=True)
class EligibilityCheck:
    name: str
    passed: bool
    detail: str


@dataclass(slots=True)
class CallingEligibility:
    eligible: bool
    checks: list[EligibilityCheck] = field(default_factory=list)

    @property
    def failed(self) -> list[EligibilityCheck]:
        return [c for c in self.checks if not c.passed]

    def to_dict(self) -> dict:
        return {
            "eligible": self.eligible,
            "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in self.checks],
        }


def normalise_msisdn(number: str) -> str:
    digits = re.sub(r"\D", "", number or "")
    if len(digits) == 10:
        digits = "91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    return "+" + digits


def is_valid_indian_mobile(number: str) -> bool:
    n = normalise_msisdn(number)
    return bool(re.fullmatch(r"\+91[6-9]\d{9}", n))


def evaluate_calling_eligibility(
    *,
    number: str,
    consent: ConsentInfo | None,
    suppressed: bool,
    attempts_today: int,
    attempts_week: int,
    policy: CallingPolicy,
    real_call: bool,
    now: datetime | None = None,
    callback_requested_at: datetime | None = None,
) -> CallingEligibility:
    now = (now or datetime.now(IST)).astimezone(IST)
    checks: list[EligibilityCheck] = []

    checks.append(
        EligibilityCheck(
            "valid_number",
            is_valid_indian_mobile(number),
            "Valid Indian mobile number" if is_valid_indian_mobile(number) else "Not a valid Indian mobile number",
        )
    )
    checks.append(
        EligibilityCheck(
            "not_suppressed",
            not suppressed,
            "Not on internal suppression / opt-out list" if not suppressed else "Number is on suppression list",
        )
    )

    if consent is None or not consent.granted:
        checks.append(EligibilityCheck("consent_present", False, "No recorded consent for this purpose"))
    else:
        ok = consent.revoked_at is None and (consent.expires_at is None or consent.expires_at > now)
        checks.append(
            EligibilityCheck(
                "consent_present",
                ok,
                f"Consent captured {consent.captured_at:%Y-%m-%d} (evidence {consent.evidence_ref})"
                if ok and consent.captured_at
                else "Consent revoked or expired",
            )
        )
        checks.append(
            EligibilityCheck(
                "consent_purpose",
                consent.purpose in policy.allowed_purposes,
                f"Purpose '{consent.purpose}'",
            )
        )

    local = now.timetz().replace(tzinfo=None)
    in_window = policy.window_start <= local <= policy.window_end
    if not in_window and callback_requested_at is not None and abs(now - callback_requested_at) < timedelta(
        minutes=30
    ):
        in_window = True
    checks.append(
        EligibilityCheck(
            "calling_window",
            in_window,
            f"Local time {local:%H:%M} IST; window {policy.window_start:%H:%M}-{policy.window_end:%H:%M}",
        )
    )
    checks.append(
        EligibilityCheck(
            "frequency_daily",
            attempts_today < policy.max_attempts_per_day,
            f"{attempts_today}/{policy.max_attempts_per_day} attempts today",
        )
    )
    checks.append(
        EligibilityCheck(
            "frequency_weekly",
            attempts_week < policy.max_attempts_per_week,
            f"{attempts_week}/{policy.max_attempts_per_week} attempts this week",
        )
    )
    if real_call:
        checks.append(
            EligibilityCheck(
                "real_calls_enabled",
                policy.real_calls_enabled,
                "ENABLE_REAL_CALLS=true" if policy.real_calls_enabled else "Real calls disabled (ENABLE_REAL_CALLS=false)",
            )
        )
        if policy.require_allowlist_for_real:
            allowed = normalise_msisdn(number) in {normalise_msisdn(a) for a in policy.allowlist if a.strip()}
            checks.append(
                EligibilityCheck(
                    "test_number_allowlisted",
                    allowed,
                    "Number is in ALLOWED_TEST_NUMBERS" if allowed else "Number not in ALLOWED_TEST_NUMBERS",
                )
            )
    return CallingEligibility(all(c.passed for c in checks), checks)
