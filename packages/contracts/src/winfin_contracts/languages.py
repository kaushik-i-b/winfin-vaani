"""Supported languages and script detection."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Language:
    code: str
    name: str
    native_name: str
    script: str


LANGUAGES: dict[str, Language] = {
    "kn-IN": Language("kn-IN", "Kannada", "ಕನ್ನಡ", "Knda"),
    "gu-IN": Language("gu-IN", "Gujarati", "ગુજરાતી", "Gujr"),
    "hi-IN": Language("hi-IN", "Hindi", "हिन्दी", "Deva"),
    "mr-IN": Language("mr-IN", "Marathi", "मराठी", "Deva"),
    "en-IN": Language("en-IN", "Indian English", "English", "Latn"),
}

SUPPORTED_LANGUAGE_CODES = tuple(LANGUAGES)

# Unicode block ranges
_RANGES = {
    "Knda": (0x0C80, 0x0CFF),
    "Gujr": (0x0A80, 0x0AFF),
    "Deva": (0x0900, 0x097F),
}

# Marathi-distinctive function words / forms (Devanagari is shared with Hindi)
_MARATHI_MARKERS = (
    "आहे", "आहेत", "नाही", "मला", "तुम्ही", "तुमचा", "तुमची", "पाहिजे", "हवं", "हवे", "करायचं", "करायचे",
    "आणि", "माझा", "माझी", "माझे", "काय", "कसं", "उद्या", "होय", "बोला", "बघू", "झालं", "आम्ही", "लाख रुपये हवे",
    "सध्या", "मध्ये", "चालेल", "नको",
)
_HINDI_MARKERS = (
    "है", "हैं", "नहीं", "मुझे", "आप", "आपका", "आपकी", "चाहिए", "करना", "और", "मेरा", "मेरी", "क्या",
    "कैसे", "कल", "हाँ", "हां", "बोलिए", "ठीक", "रहा", "रही", "वाला", "मैं", "अभी", "में", "बात",
)


def script_counts(text: str) -> dict[str, int]:
    counts = {"Knda": 0, "Gujr": 0, "Deva": 0, "Latn": 0}
    for ch in text:
        cp = ord(ch)
        if ch.isascii() and ch.isalpha():
            counts["Latn"] += 1
            continue
        for script, (lo, hi) in _RANGES.items():
            if lo <= cp <= hi:
                counts[script] += 1
                break
    return counts


def detect_language(text: str, *, hint: str | None = None) -> tuple[str, float, bool]:
    """Heuristic script-based language identification.

    Returns (language_code, confidence, is_code_mixed). Used as a deterministic
    complement to provider language-ID (Sarvam returns ``language_code``) and in
    simulation. Confidence is a heuristic, not a calibrated probability.
    """
    counts = script_counts(text)
    total = sum(counts.values())
    if total == 0:
        return (hint or "en-IN", 0.0, False)
    dominant = max(counts, key=lambda k: counts[k])
    share = counts[dominant] / total
    code_mixed = counts["Latn"] > 0 and dominant != "Latn" and counts["Latn"] / total > 0.08
    if dominant == "Knda":
        return ("kn-IN", share, code_mixed)
    if dominant == "Gujr":
        return ("gu-IN", share, code_mixed)
    if dominant == "Deva":
        mr = sum(1 for m in _MARATHI_MARKERS if m in text)
        hi = sum(1 for m in _HINDI_MARKERS if m in text)
        if mr > hi:
            return ("mr-IN", share * 0.9, code_mixed)
        if hi > mr:
            return ("hi-IN", share * 0.9, code_mixed)
        lang = hint if hint in ("hi-IN", "mr-IN") else "hi-IN"
        return (lang, share * 0.6, code_mixed)
    # Latin script: could be English or romanised Indic ("mujhe loan chahiye")
    lowered = f" {text.lower()} "
    romanised_hi = sum(w in lowered for w in (" mujhe ", " chahiye ", " nahi ", " hai ", " kya ", " aap ", " haan "))
    romanised_kn = sum(w in lowered for w in (" beku ", " illa ", " houdu ", " nanage ", " saar ", " swalpa "))
    if romanised_hi >= 2:
        return ("hi-IN", 0.55, True)
    if romanised_kn >= 2:
        return ("kn-IN", 0.55, True)
    return ("en-IN", share, False)


def normalise_language(code: str | None) -> str | None:
    if not code:
        return None
    code = code.strip()
    if code in LANGUAGES:
        return code
    short = code.split("-")[0].lower()
    for full in LANGUAGES:
        if full.startswith(short + "-"):
            return full
    return None
