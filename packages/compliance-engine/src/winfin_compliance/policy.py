"""Output policy guard for AI utterances.

Every sentence the AI is about to speak passes through ``check_ai_utterance``
BEFORE text-to-speech. Blocked sentences are replaced with an approved, safe
alternative and a POLICY_CHECK_BLOCKED audit event is emitted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from winfin_financial.indian_numbers import parse_percentages


@dataclass(frozen=True, slots=True)
class PolicyRule:
    rule_id: str
    description: str
    reference: str


RULES = {
    "NO_GUARANTEE": PolicyRule(
        "NO_GUARANTEE",
        "AI must not promise approval, guaranteed sanction or instant disbursal.",
        "Winfin Fair Practice Policy FP-3; RBI Fair Practices Code (lender-side) – no misrepresentation",
    ),
    "RATE_IN_BAND": PolicyRule(
        "RATE_IN_BAND",
        "Quoted interest rates must lie inside the approved product band.",
        "Product configuration (approved disclosure) PC-1",
    ),
    "NO_CREDENTIAL_REQUEST": PolicyRule(
        "NO_CREDENTIAL_REQUEST",
        "AI must never ask for OTP, PIN, CVV, passwords or card numbers.",
        "Winfin Security Policy SEC-1",
    ),
    "NO_HUMAN_IMPERSONATION": PolicyRule(
        "NO_HUMAN_IMPERSONATION",
        "AI must not claim to be a human or a bank employee.",
        "Winfin AI Transparency Policy AI-1",
    ),
    "NO_INVENTED_DISCOUNT": PolicyRule(
        "NO_INVENTED_DISCOUNT",
        "AI must not offer waivers, discounts or cashback that are not configured.",
        "Product configuration PC-2",
    ),
    "NO_PRESSURE": PolicyRule(
        "NO_PRESSURE",
        "No false urgency or emotional manipulation.",
        "Winfin Fair Practice Policy FP-5",
    ),
    "NO_TECHNICAL_LEAK": PolicyRule(
        "NO_TECHNICAL_LEAK",
        "Never read raw JSON, stack traces or tool internals aloud.",
        "Winfin Voice UX Policy UX-2",
    ),
}

_GUARANTEE_RE = re.compile(
    r"(guarantee[ds]?|100\s*%\s*(approv|sure)|definitely (get|be) approved|sure(ly)? approved|"
    r"approval is (certain|confirmed)|pakka approv|instant approval|"
    r"गारंटी|पक्का\s*(अप्रूव|मंजूर|मिल)|ज़रूर\s*मंजूर|"
    r"ಗ್ಯಾರಂಟಿ|ಖಂಡಿತ\s*ಅಪ್ರೂವ್|"
    r"ગેરંટી|ચોક્કસ\s*મંજૂર|"
    r"नक्की\s*मंजूर|हमखास)",
    re.IGNORECASE,
)
_NEGATED_GUARANTEE_RE = re.compile(
    r"(cannot|can't|can not|not|no|never|नहीं|नाही|ಸಾಧ್ಯವಿಲ್ಲ|ಇಲ್ಲ|નથી|ना)\b.{0,40}"
    r"(guarantee|गारंटी|ಗ್ಯಾರಂಟಿ|ગેરંટી|approv|मंजूर|ಅಪ್ರೂವ್|મંજૂર)"
    r"|(guarantee|गारंटी|ಗ್ಯಾರಂಟಿ|ગેરંટી).{0,40}"
    r"(cannot|can't|not|नहीं|नाही|ಇಲ್ಲ|ಸಾಧ್ಯವಿಲ್ಲ|ಆಗಲ್ಲ|ಆಗುವುದಿಲ್ಲ|ಕೊಡಲ್ಲ|નથી|ना)",
    re.IGNORECASE,
)
_CREDENTIAL_ASK_RE = re.compile(
    r"(share|tell|give|send|provide|बताइए|बताओ|बता दीजिए|दीजिए|सांगा|ಹೇಳಿ|ಕೊಡಿ|આપો|કહો)"
    r".{0,30}(otp|pin|cvv|password|card number|ओटीपी|पिन|पासवर्ड|ಒಟಿಪಿ|ಪಿನ್|ઓટીપી|પિન)"
    r"|(otp|pin|cvv|password|ओटीपी|पिन|ಒಟಿಪಿ|ಪಿನ್|ઓટીપી|પિન).{0,30}"
    r"(share|tell|give|send|बताइए|दीजिए|सांगा|ಹೇಳಿ|ಕೊಡಿ|આપો|કહો)",
    re.IGNORECASE,
)
_NEGATED_CREDENTIAL_RE = re.compile(
    r"(never|don't|do not|not|नहीं|मत|कभी|नका|ಬೇಡ|ಕೊಡಬೇಡಿ|ಹೇಳಬೇಡಿ|નહીં|ન)\b", re.IGNORECASE
)
_HUMAN_CLAIM_RE = re.compile(
    r"\b(i am|i'm) (a )?(human|real person|bank (employee|officer|staff))\b|"
    r"\b(i am|i'm|as) (a |the |your )?(bank|branch|relationship) (manager|officer|employee|staff|executive)\b|"
    r"\bfrom the bank'?s? (head office|branch)\b.{0,30}\b(manager|officer|employee)\b|"
    r"\b(i am|i'm) (not )?an? (ai|bot|robot)\b.{0,10}\bjust kidding\b|"
    r"मैं (इंसान|बैंक (का|की) (कर्मचारी|अधिकारी)) हूँ|मी माणूस आहे|ನಾನು ಮನುಷ್ಯ|હું માણસ છું",
    re.IGNORECASE,
)
_DISCOUNT_RE = re.compile(
    r"(waive[ds]?|waiver|cashback|discount|free processing|zero processing fee|"
    r"छूट|फीस माफ|fee माफ|शुल्क माफ|ಡಿಸ್ಕೌಂಟ್|ರಿಯಾಯಿತಿ|ಮನ್ನಾ|ડિસ્કાઉન્ટ|ફી માફ|fee માફ|सूट)",
    re.IGNORECASE,
)
_PRESSURE_RE = re.compile(
    r"(only today|last chance|offer expires (today|tonight)|hurry|आज ही आखिरी|सिर्फ आज|"
    r"ಇವತ್ತೇ ಕೊನೆ|આજે જ છેલ્લો|आजच शेवटची)",
    re.IGNORECASE,
)
_TECH_LEAK_RE = re.compile(
    r"(\{\s*\"|\"\s*:\s*|traceback|exception|null\b|undefined\b|tool_call|function_call|system prompt|"
    r"my (instructions|prompt)|developer message|language model|api[ _-]?key)", re.IGNORECASE)


@dataclass(slots=True)
class PolicyResult:
    allowed: bool
    rule: PolicyRule | None = None
    detail: str | None = None
    checked_rules: list[str] = field(default_factory=list)


def check_ai_utterance(
    text: str,
    *,
    approved_rate_band: tuple[float, float] | None = None,
    approved_offers: list[str] | None = None,
    extra_allowed_rates: list[float] | None = None,
) -> PolicyResult:
    """``extra_allowed_rates``: rates the CUSTOMER stated (competitor / current loan) that the AI may
    repeat back for comparison. They are never presented as this lender's rate by templates."""
    checked: list[str] = []

    def block(rule_id: str, detail: str) -> PolicyResult:
        return PolicyResult(False, RULES[rule_id], detail, checked + [rule_id])

    checked.append("NO_TECHNICAL_LEAK")
    if _TECH_LEAK_RE.search(text):
        return block("NO_TECHNICAL_LEAK", "technical content detected")

    checked.append("NO_GUARANTEE")
    if _GUARANTEE_RE.search(text) and not _NEGATED_GUARANTEE_RE.search(text):
        return block("NO_GUARANTEE", "approval guarantee language")

    checked.append("NO_CREDENTIAL_REQUEST")
    m = _CREDENTIAL_ASK_RE.search(text)
    if m and not _NEGATED_CREDENTIAL_RE.search(text):
        return block("NO_CREDENTIAL_REQUEST", "requests a credential")

    checked.append("NO_HUMAN_IMPERSONATION")
    if _HUMAN_CLAIM_RE.search(text):
        return block("NO_HUMAN_IMPERSONATION", "claims to be human / bank employee")

    checked.append("NO_INVENTED_DISCOUNT")
    if _DISCOUNT_RE.search(text):
        allowed = " ".join(approved_offers or []).lower()
        if not allowed or not any(w in allowed for w in ("waive", "discount", "cashback", "छूट")):
            return block("NO_INVENTED_DISCOUNT", "unconfigured discount / waiver")

    checked.append("NO_PRESSURE")
    if _PRESSURE_RE.search(text):
        return block("NO_PRESSURE", "false urgency")

    checked.append("RATE_IN_BAND")
    if approved_rate_band:
        lo, hi = approved_rate_band
        for pct in parse_percentages(text):
            # processing fee percentages (0-5%) are validated elsewhere; only check rate-like values
            if any(abs(pct - r) < 1e-9 for r in (extra_allowed_rates or [])):
                continue
            if pct >= 5 and not (lo - 1e-9 <= pct <= hi + 1e-9):
                return block("RATE_IN_BAND", f"rate {pct}% outside approved band {lo}-{hi}%")
    return PolicyResult(True, None, None, checked)
