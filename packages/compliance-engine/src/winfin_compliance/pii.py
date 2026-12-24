"""PII and credential redaction.

Applied to every customer transcript BEFORE it is logged, stored, broadcast to the
dashboard or sent to an LLM. Credentials (OTP, PIN, CVV, card numbers) are never
needed for a sales conversation; if a customer volunteers them we remove them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NATIVE_DIGITS = str.maketrans(
    "०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯૦૧૨૩૪૫૬૭૮૯",
    "012345678901234567890123456789",
)

# Words that, near a short digit run, mark it as a secret credential.
_SECRET_CONTEXT = (
    r"otp|o\.t\.p|one time password|pin|m-?pin|upi pin|atm pin|cvv|cvc|password|passcode|"
    r"ओटीपी|पिन|पासवर्ड|सीवीवी|"
    r"ಒಟಿಪಿ|ಓಟಿಪಿ|ಪಿನ್|ಪಾಸ್ವರ್ಡ್|ಪಾಸ್‌ವರ್ಡ್|"
    r"ઓટીપી|પિન|પાસવર્ડ"
)
_SECRET_RE = re.compile(
    rf"(?P<ctx>(?:{_SECRET_CONTEXT}))(?P<gap>[^\d]{{0,25}})(?P<digits>\d(?:[\s-]?\d){{2,7}})",
    re.IGNORECASE,
)
_SECRET_AFTER_RE = re.compile(
    rf"(?P<digits>\b\d(?:[\s-]?\d){{2,7}})(?P<gap>[^\d]{{0,12}})(?P<ctx>(?:{_SECRET_CONTEXT}))",
    re.IGNORECASE,
)
_CARD_RE = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_BANK_ACCT_RE = re.compile(r"(?:account|a/c|खाता|ಖಾತೆ|ખાતા)\D{0,15}(\d{9,18})", re.IGNORECASE)


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


@dataclass(slots=True)
class RedactionResult:
    text: str
    findings: list[str] = field(default_factory=list)

    @property
    def had_credentials(self) -> bool:
        return any(f in ("otp_or_pin", "card_number", "cvv") for f in self.findings)


def redact(text: str, *, mask_phone: bool = True) -> RedactionResult:
    findings: list[str] = []
    out = text.translate(_NATIVE_DIGITS) if any(ord(c) > 0x900 and c.isdigit() for c in text) else text

    def _secret(m: re.Match[str]) -> str:
        findings.append("otp_or_pin")
        return f"{m.group('ctx')}{m.group('gap')}[REDACTED-CREDENTIAL]"

    def _secret_after(m: re.Match[str]) -> str:
        findings.append("otp_or_pin")
        return f"[REDACTED-CREDENTIAL]{m.group('gap')}{m.group('ctx')}"

    def _card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            findings.append("card_number")
            return "[REDACTED-CARD]"
        return m.group(0)

    out = _CARD_RE.sub(_card, out)

    out = _SECRET_RE.sub(_secret, out)
    out = _SECRET_AFTER_RE.sub(_secret_after, out)


    def _aadhaar(m: re.Match[str]) -> str:
        findings.append("aadhaar")
        return "[REDACTED-AADHAAR]"

    out = _AADHAAR_RE.sub(_aadhaar, out)

    def _pan(m: re.Match[str]) -> str:
        findings.append("pan")
        return "[REDACTED-PAN]"

    out = _PAN_RE.sub(_pan, out)

    def _acct(m: re.Match[str]) -> str:
        findings.append("bank_account")
        return m.group(0).replace(m.group(1), "[REDACTED-ACCOUNT]")

    out = _BANK_ACCT_RE.sub(_acct, out)

    def _email(m: re.Match[str]) -> str:
        findings.append("email")
        return "[REDACTED-EMAIL]"

    out = _EMAIL_RE.sub(_email, out)
    if mask_phone:

        def _phone(m: re.Match[str]) -> str:
            findings.append("phone")
            return mask_phone_number(m.group(0))

        out = _PHONE_RE.sub(_phone, out)
    return RedactionResult(out if findings else text, findings)


def mask_phone_number(number: str) -> str:
    digits = re.sub(r"\D", "", number)
    if len(digits) < 6:
        return "*" * len(digits)
    return f"{digits[:2]}{'X' * (len(digits) - 6)}{digits[-4:]}" if len(digits) <= 10 else (
        f"+{digits[:2]} {digits[2:4]}XXXX{digits[-4:]}"
    )


def mask_name(name: str) -> str:
    parts = name.split()
    return " ".join(p[0] + "." if i > 0 else p for i, p in enumerate(parts))
