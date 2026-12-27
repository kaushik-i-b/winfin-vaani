"""Indian numbering system: formatting, spoken forms and multilingual amount parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass

LAKH = 100_000
CRORE = 10_000_000

_NATIVE_DIGITS = str.maketrans(
    "०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯૦૧૨૩૪૫૬૭૮૯",
    "012345678901234567890123456789",
)


def format_inr(amount: float | int, *, symbol: bool = True) -> str:
    """12345678 -> '₹1,23,45,678' (Indian digit grouping)."""
    neg = amount < 0
    n = round(abs(amount))
    s = str(int(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-" if neg else "") + ("₹" if symbol else "") + s


_UNIT_WORDS = {
    "en-IN": {"lakh": "lakh", "crore": "crore", "rupees": "rupees", "thousand": "thousand"},
    "hi-IN": {"lakh": "लाख", "crore": "करोड़", "rupees": "रुपये", "thousand": "हज़ार"},
    "mr-IN": {"lakh": "लाख", "crore": "कोटी", "rupees": "रुपये", "thousand": "हजार"},
    "kn-IN": {"lakh": "ಲಕ್ಷ", "crore": "ಕೋಟಿ", "rupees": "ರೂಪಾಯಿ", "thousand": "ಸಾವಿರ"},
    "gu-IN": {"lakh": "લાખ", "crore": "કરોડ", "rupees": "રૂપિયા", "thousand": "હજાર"},
}


def _trim(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return s


def speak_amount(amount: float | int, language: str = "en-IN") -> str:
    """Natural spoken form for TTS: 1500000 -> '15 लाख रुपये'. Digits are kept as
    numerals (Sarvam Bulbul normalises numerals per language) but scaled to
    lakh/crore the way Indian customers say them."""
    w = _UNIT_WORDS.get(language, _UNIT_WORDS["en-IN"])
    a = float(amount)
    if a >= CRORE:
        return f"{_trim(a / CRORE)} {w['crore']} {w['rupees']}"
    if a >= LAKH:
        return f"{_trim(a / LAKH)} {w['lakh']} {w['rupees']}"
    if a >= 1000 and a % 1000 == 0:
        return f"{int(a // 1000)} {w['thousand']} {w['rupees']}"
    return f"{format_inr(a, symbol=False)} {w['rupees']}"


# ---------------------------------------------------------------- parsing
_NUMBER_WORDS: dict[str, float] = {}


def _add(words: str, value: float) -> None:
    for w in words.split("|"):
        _NUMBER_WORDS[w] = value


# English
for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split()
):
    _add(w, i)
_add("twenty five", 25), _add("thirty", 30), _add("forty", 40), _add("fifty", 50), _add("sixty", 60)
_add("seventy", 70), _add("seventy five", 75), _add("eighty", 80), _add("ninety", 90), _add("hundred", 100)
_add("half", 0.5), _add("one and a half|one and half|dedh", 1.5), _add("two and a half|dhai", 2.5)
# Hindi
_add("एक", 1), _add("दो", 2), _add("तीन", 3), _add("चार", 4), _add("पांच|पाँच", 5), _add("छह|छः", 6)
_add("सात", 7), _add("आठ", 8), _add("नौ", 9), _add("दस", 10), _add("ग्यारह", 11), _add("बारह", 12)
_add("पंद्रह|पन्द्रह", 15), _add("बीस", 20), _add("पच्चीस", 25), _add("तीस", 30), _add("चालीस", 40)
_add("पचास", 50), _add("साठ", 60), _add("पचहत्तर", 75), _add("अस्सी", 80), _add("सौ", 100)
_add("डेढ़|डेढ", 1.5), _add("ढाई", 2.5), _add("साढ़े तीन", 3.5)
# Marathi
_add("दोन", 2), _add("पाच", 5), _add("सहा", 6), _add("नऊ", 9), _add("अकरा", 11), _add("बारा", 12)
_add("पंधरा", 15), _add("वीस", 20), _add("पंचवीस", 25), _add("चाळीस", 40), _add("पन्नास", 50)
_add("साठ", 60), _add("ऐंशी", 80), _add("दीड", 1.5), _add("अडीच", 2.5)
# Kannada
_add("ಒಂದು", 1), _add("ಎರಡು", 2), _add("ಮೂರು", 3), _add("ನಾಲ್ಕು", 4), _add("ಐದು", 5), _add("ಆರು", 6)
_add("ಏಳು", 7), _add("ಎಂಟು", 8), _add("ಒಂಬತ್ತು", 9), _add("ಹತ್ತು", 10), _add("ಹನ್ನೆರಡು", 12)
_add("ಹದಿನೈದು", 15), _add("ಇಪ್ಪತ್ತು", 20), _add("ಇಪ್ಪತ್ತೈದು", 25), _add("ಮೂವತ್ತು", 30)
_add("ನಲವತ್ತು", 40), _add("ಐವತ್ತು", 50), _add("ಅರವತ್ತು", 60), _add("ಎಂಬತ್ತು", 80), _add("ನೂರು", 100)
_add("ಒಂದೂವರೆ", 1.5), _add("ಎರಡೂವರೆ", 2.5)
# Gujarati
_add("એક", 1), _add("બે", 2), _add("ત્રણ", 3), _add("ચાર", 4), _add("પાંચ", 5), _add("છ", 6)
_add("સાત", 7), _add("આઠ", 8), _add("નવ", 9), _add("દસ", 10), _add("બાર", 12), _add("પંદર", 15)
_add("વીસ", 20), _add("પચ્ચીસ", 25), _add("ત્રીસ", 30), _add("ચાલીસ", 40), _add("પચાસ", 50)
_add("સાઠ", 60), _add("એંસી", 80), _add("સો", 100), _add("દોઢ", 1.5), _add("અઢી", 2.5)

_UNITS: dict[str, int] = {}
for _w in "lakh|lakhs|lac|lacs|laakh|l|लाख|ಲಕ್ಷ|ಲಕ್ಷದ|ಲಕ್ಷ್|લાખ".split("|"):
    _UNITS[_w] = LAKH
for _w in "crore|crores|cr|करोड़|करोड|कोटी|ಕೋಟಿ|કરોડ".split("|"):
    _UNITS[_w] = CRORE
for _w in "thousand|k|हज़ार|हजार|ಸಾವಿರ|હજાર".split("|"):
    _UNITS[_w] = 1000

_num_alt = "|".join(sorted((re.escape(w) for w in _NUMBER_WORDS), key=len, reverse=True))
_unit_alt = "|".join(sorted((re.escape(w) for w in _UNITS), key=len, reverse=True))

_AMOUNT_RE = re.compile(
    rf"(?:₹|rs\.?|inr)?\s*(?<![A-Za-z0-9])(?P<num>\d+(?:[.,]\d+)*|{_num_alt})\s*(?P<unit>{_unit_alt})?(?![A-Za-z0-9])",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ParsedAmount:
    value: int
    text: str
    start: int
    end: int
    has_unit: bool
    has_currency: bool


def parse_amounts(text: str) -> list[ParsedAmount]:
    """Find money-like amounts: '10 lakh', '₹15,00,000', 'ದಸ ಲಕ್ಷ', 'पंधरा लाख', '1.5 cr'."""
    norm = text.translate(_NATIVE_DIGITS)
    out: list[ParsedAmount] = []
    for m in _AMOUNT_RE.finditer(norm):
        raw_num, unit = m.group("num"), m.group("unit")
        prefix = norm[max(0, m.start() - 4) : m.start("num")].lower()
        has_currency = "₹" in m.group(0) or "rs" in prefix or "inr" in prefix
        if raw_num.lower() in _NUMBER_WORDS:
            val = _NUMBER_WORDS[raw_num.lower()]
        else:
            cleaned = raw_num.replace(",", "")
            try:
                val = float(cleaned)
            except ValueError:
                continue
        # single-letter units only count right after a digit ("50k", "10l")
        if unit and len(unit) == 1 and not raw_num[-1:].isdigit():
            unit = None
        mult = _UNITS.get(unit.lower(), 1) if unit else 1
        value = int(round(val * mult))
        if not unit and not has_currency and value < 1000:
            continue  # bare small numbers are ages, tenures, percentages ...
        # skip phone-like digit strings
        if not unit and len(raw_num.replace(",", "")) >= 10:
            continue
        out.append(ParsedAmount(value, m.group(0).strip(), m.start(), m.end(), bool(unit), has_currency))
    return out


_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent|प्रतिशत|टक्के|ಶೇಕಡ|ಪರ್ಸೆಂಟ್|ટકા|pc\b)", re.IGNORECASE)


def parse_percentages(text: str) -> list[float]:
    norm = text.translate(_NATIVE_DIGITS)
    vals = [float(m.group(1)) for m in _PERCENT_RE.finditer(norm)]
    # "ಶೇಕಡ 11" / "11 ટકા" forms where the word precedes the number
    for m in re.finditer(r"(?:ಶೇಕಡ|ಶೇ\.?)\s*(\d+(?:\.\d+)?)", norm):
        vals.append(float(m.group(1)))
    return vals


_TENURE_RE = re.compile(
    r"(\d+)\s*(years?|yrs?|saal|sal|साल|वर्ष|वर्षं|वर्षे|ವರ್ಷ|ವರ್ಷಕ್ಕೆ|ವರ್ಷದ|વર્ષ|months?|महीने|महिने|ತಿಂಗಳು|મહિના)",
    re.IGNORECASE,
)


def parse_tenure_months(text: str) -> int | None:
    norm = text.translate(_NATIVE_DIGITS)
    m = _TENURE_RE.search(norm)
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith(("month", "मही", "महि", "ತಿಂ", "મહિ")):
        return n
    return n * 12
