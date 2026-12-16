"""Deterministic multilingual understanding: intents, objections and entities.

Rules run on every final transcript (in all modes) so that compliance-critical
signals (opt-out, human request, credential sharing) never depend on an LLM.
The LLM, when enabled, adds nuance on top but cannot override these signals.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from winfin_financial.indian_numbers import parse_amounts, parse_percentages, parse_tenure_months

IST = ZoneInfo("Asia/Kolkata")


def _kw(*words: str) -> re.Pattern[str]:
    parts = []
    for w in words:
        if w.startswith("="):  # whole-token match for short Indic words ("ना", "हो")
            parts.append(rf"(?<![\w\u0900-\u0DFF]){re.escape(w[1:])}(?![\w\u0900-\u0DFF])")
            continue
        if re.fullmatch(r"[A-Za-z' ]+", w):
            parts.append(rf"\b{re.escape(w)}\b")
        else:
            parts.append(re.escape(w))
    return re.compile("|".join(parts), re.IGNORECASE)


INTENT_PATTERNS: dict[str, re.Pattern[str]] = {
    "opt_out": _kw(
        "don't call", "do not call", "dont call", "stop calling", "never call", "remove my number",
        "no more calls", "unsubscribe",
        "call मत", "कॉल मत", "फ़ोन मत", "फोन मत", "दोबारा मत", "दुबारा कॉल मत", "नंबर हटा",
        "call करू नका", "कॉल करू नका", "फोन करू नका", "परत call करू नका", "परत फोन करू नका",
        "ಕಾಲ್ ಮಾಡಬೇಡಿ", "ಕರೆ ಮಾಡಬೇಡಿ", "call ಮಾಡಬೇಡಿ", "ಮತ್ತೆ ಕಾಲ್ ಮಾಡ್ಬೇಡಿ", "ಫೋನ್ ಮಾಡಬೇಡಿ",
        "call ન કરતા", "કૉલ ન કરશો", "ફોન ન કરશો", "ફરી ફોન ન", "call ના કરશો", "કોલ ન કરશો",
    ),
    "human_request": _kw(
        "human", "real person", "speak to someone", "talk to a person", "executive", "agent", "manager",
        "insaan", "इंसान", "किसी आदमी से", "असली व्यक्ति", "executive से बात", "मनुष्य",
        "माणसाशी", "माणसाशी बोलायचं", "executive शी",
        "ಮನುಷ್ಯರ ಜೊತೆ", "ಯಾರಾದ್ರೂ ವ್ಯಕ್ತಿ", "executive ಜೊತೆ", "ನಿಜವಾದ ವ್ಯಕ್ತಿ",
        "માણસ સાથે", "કોઈ વ્યક્તિ સાથે", "executive સાથે",
    ),
    "busy": _kw(
        "busy", "in a meeting", "driving", "call later", "call me later", "call back later", "not now",
        "बिज़ी", "बिजी", "व्यस्त", "बाद में", "अभी नहीं", "मीटिंग में",
        "नंतर", "आत्ता नाही", "आत्ता वेळ नाही", "वेळ नाही", "गडबडीत", "अभी time नहीं", "अभी समय नहीं",
        "ಬ್ಯುಸಿ", "ಆಮೇಲೆ", "ಈಗ ಆಗಲ್ಲ", "ಮೀಟಿಂಗ್",
        "પછી", "અત્યારે નહીં", "બિઝી", "વ્યસ્ત",
    ),
    "callback_request": _kw(
        "call me tomorrow", "call tomorrow", "call back", "callback",
        "कल call", "कल कॉल", "कल फोन", "उद्या call", "उद्या फोन", "उद्या कॉल",
        "ನಾಳೆ ಕಾಲ್", "ನಾಳೆ call", "ನಾಳೆ ಫೋನ್", "કાલે call", "કાલે ફોન", "કાલે કૉલ",
    ),
    "not_interested": _kw(
        "not interested", "no need", "don't want", "dont want", "no thanks",
        "interest नहीं", "इंटरेस्ट नहीं", "नहीं चाहिए", "ज़रूरत नहीं", "जरूरत नहीं",
        "नको", "गरज नाही", "interest नाही",
        "ಬೇಡ", "ಅವಶ್ಯಕತೆ ಇಲ್ಲ", "interest ಇಲ್ಲ",
        "નથી જોઈતું", "જરૂર નથી", "interest નથી", "ના જોઈએ",
    ),
    "how_got_number": _kw(
        "how did you get my number", "where did you get my number", "how you got my number",
        "मेरा नंबर कहाँ से", "नंबर कहां से", "माझा नंबर कुठून", "नंबर कुठून",
        "ನನ್ನ ನಂಬರ್ ಎಲ್ಲಿಂದ", "ನಂಬರ್ ಹೇಗೆ ಸಿಕ್ತು", "મારો નંબર ક્યાંથી", "નંબર ક્યાંથી",
    ),
    "is_genuine": _kw(
        "genuine", "fraud", "scam", "fake", "real call", "is this real",
        "फ्रॉड", "असली है", "सच में", "फसवणूक", "खरा आहे",
        "ಫ್ರಾಡ್", "ನಿಜವಾದ ಕಾಲ್", "ಮೋಸ", "ಜೆನ್ಯೂನ್",
        "ફ્રોડ", "સાચો કોલ", "છેતરપિંડી",
    ),
    "guarantee_question": _kw(
        "guarantee", "guaranteed", "sure approval", "will i get approved", "100%",
        "गारंटी", "पक्का मिलेगा", "पक्का", "नक्की मिळेल", "नक्की",
        "ಗ್ಯಾರಂಟಿ", "ಖಂಡಿತ ಸಿಗುತ್ತಾ", "ಪಕ್ಕಾ", "ગેરંટી", "ચોક્કસ મળશે", "પાક્કું",
    ),
    "rate_too_high": _kw(
        "too high", "very high", "rate is high", "interest is high", "expensive", "costly",
        "बहुत ज़्यादा", "बहुत ज्यादा", "ज़्यादा है", "ज्यादा है", "महंगा", "जास्त आहे", "खूप जास्त", "महाग",
        "ತುಂಬಾ ಜಾಸ್ತಿ", "ಜಾಸ್ತಿ ಆಯ್ತು", "ದುಬಾರಿ", "ಬಹಳ ಜಾಸ್ತಿ", "ಜಾಸ್ತಿ",
        "બહુ વધારે", "વધારે છે", "મોંઘું",
    ),
    "competitor_offer": _kw(
        "other bank", "another bank", "offering me", "better rate", "already offered",
        "दूसरा बैंक", "दूसरे बैंक", "दूसरी बैंक", "दे रहा है", "दे रही है", "ऑफर दे",
        "दुसरी बँक", "दुसऱ्या बँकेत", "देत आहे", "ಬೇರೆ ಬ್ಯಾಂಕ್", "ಕೊಡ್ತಾ ಇದೆ", "ಬೇರೆ bank",
        "બીજી બેંક", "બીજી bank", "આપે છે", "ઓફર આપી",
    ),
    "already_have_loan": _kw(
        "already have a loan", "existing loan", "running loan", "already have loan", "already have",
        "already running", "already paying",
        "पहले से लोन", "already loan", "लोन चल रहा", "आधीच loan", "loan चालू आहे",
        "ಈಗಾಗಲೇ ಲೋನ್", "ಲೋನ್ ಇದೆ", "already loan ಇದೆ", "પહેલેથી loan", "loan ચાલુ છે",
    ),
    "low_credit_score": _kw(
        "low credit score", "low cibil", "bad cibil", "cibil is low", "credit score is low", "poor credit",
        "सिबिल कम", "cibil कम", "सिबिल खराब", "cibil कमी", "सिबिल कमी",
        "cibil ಕಡಿಮೆ", "ಸಿಬಿಲ್ ಕಡಿಮೆ", "cibil ઓછો", "સિબિલ ઓછો", "credit score कम",
    ),
    "balance_transfer": _kw(
        "balance transfer", "transfer my loan", "shift my loan", "move my loan",
        "बैलेंस ट्रांसफर", "लोन ट्रांसफर", "loan transfer", "loan shift", "बॅलन्स ट्रान्सफर",
        "ಬ್ಯಾಲೆನ್ಸ್ ಟ್ರಾನ್ಸ್‌ಫರ್", "ಲೋನ್ ಟ್ರಾನ್ಸ್‌ಫರ್", "બેલેન્સ ટ્રાન્સફર",
    ),
    "clarification": _kw(
        "what?", "pardon", "didn't understand", "didn't get", "repeat", "come again", "say again",
        "समझ नहीं", "समझा नहीं", "फिर से बोलिए", "क्या बोला", "कळलं नाही", "परत सांगा", "समजलं नाही",
        "ಅರ್ಥ ಆಗ್ಲಿಲ್ಲ", "ಅರ್ಥ ಆಗಲಿಲ್ಲ", "ಮತ್ತೆ ಹೇಳಿ", "ಏನು?", "સમજાયું નહીં", "ફરીથી કહો",
    ),
    "documents_question": _kw(
        "documents", "document", "papers", "kya kya chahiye", "कागज़", "दस्तावेज", "कागदपत्र",
        "ಡಾಕ್ಯುಮೆಂಟ್", "ದಾಖಲೆ", "ડોક્યુમેન્ટ", "કાગળ",
    ),
    "rate_question": _kw(
        "interest rate", "rate of interest", "what is the rate", "what rate", "which rate", "kitna rate",
        "rate kitna", "rate kya", "rate कितना", "rate कितनी", "कितना rate", "rate क्या", "rate किती", "किती rate",
        "rate ಎಷ್ಟು", "ಎಷ್ಟು rate", "rate કેટલો", "કેટલો rate", "ब्याज दर", "ब्याज",
        "व्याज दर", "व्याजदर", "ಬಡ್ಡಿ ದರ", "ಬಡ್ಡಿ", "વ્યાજ દર", "વ્યાજ",
    ),
    "affirm": _kw(
        "yes", "yeah", "yep", "sure", "okay", "ok", "go ahead", "please continue", "tell me",
        "हाँ", "हां", "जी हाँ", "ठीक है", "बोलिए", "बताइए", "चलेगा", "=हो", "होय", "=बोला", "सांगा", "चालेल",
        "ಹೌದು", "ಸರಿ", "ಹೇಳಿ", "ಓಕೆ", "ಆಯ್ತು", "હા", "બરાબર", "બોલો", "ચાલશે", "ઠીક છે",
    ),
    "deny": _kw(
        "no", "nope", "not really", "=नहीं", "=नही", "=ना", "=नाही", "=ಇಲ್ಲ", "=ಇಲ್ಲಾ", "=ના", "=નહીં", "=નથી",
    ),
}

LANGUAGE_REQUEST_PATTERNS: dict[str, re.Pattern[str]] = {
    "kn-IN": _kw("kannada", "ಕನ್ನಡ", "कन्नड़", "કન્નડ"),
    "hi-IN": _kw("hindi", "हिंदी", "हिन्दी", "ಹಿಂದಿ", "હિન્દી"),
    "mr-IN": _kw("marathi", "मराठी", "ಮರಾಠಿ", "મરાઠી"),
    "gu-IN": _kw("gujarati", "ગુજરાતી", "गुजराती", "ಗುಜರಾತಿ"),
    "en-IN": _kw("english", "इंग्लिश", "अंग्रेज़ी", "अंग्रेजी", "ಇಂಗ್ಲಿಷ್", "ઇંગ્લિશ", "इंग्रजी"),
}
_LANGUAGE_REQUEST_VERB = _kw(
    "speak", "talk", "continue", "in ", "please", "बोलिए", "बात कीजिए", "में बात", "में बोलो", "बोला", "मध्ये",
    "ಮಾತಾಡಿ", "ಅಲ್ಲಿ", "ನಲ್ಲಿ", "માં બોલો", "માં વાત", "बोलो", "में",
)

EMPLOYMENT_PATTERNS: dict[str, re.Pattern[str]] = {
    "salaried": _kw(
        "salaried", "salary", "job", "employed", "working in", "work at", "private company", "government job",
        "naukri", "नौकरी", "सैलरी", "तनख्वाह", "पगार", "नोकरी", "जॉब",
        "ಸಂಬಳ", "ಕೆಲಸ ಮಾಡ್ತೀನಿ", "ಕೆಲಸ ಮಾಡುತ್ತೇನೆ", "ನೌಕರಿ", "ಜಾಬ್", "ಕಂಪನಿಯಲ್ಲಿ", "company ಲ್ಲಿ",
        "નોકરી", "પગાર", "જોબ", "સેલેરી",
    ),
    "self_employed": _kw(
        "business", "self employed", "self-employed", "shop", "own firm", "proprietor", "trader",
        "manufacturing", "msme", "बिज़नेस", "बिजनेस", "व्यापार", "धंधा", "दुकान", "व्यवसाय", "धंदा",
        "ಬಿಸಿನೆಸ್", "ವ್ಯಾಪಾರ", "ಅಂಗಡಿ", "ಸ್ವಂತ", "ಉದ್ಯಮ",
        "બિઝનેસ", "ધંધો", "વેપાર", "દુકાન", "ફેક્ટરી", "ઉદ્યોગ",
    ),
    "professional": _kw("doctor", "chartered accountant", "lawyer", "architect", "डॉक्टर", "ಡಾಕ್ಟರ್", "ડૉક્ટર"),
}

PURPOSE_PATTERNS: dict[str, re.Pattern[str]] = {
    "renovation": _kw("renovation", "repair", "interior", "मरम्मत", "दुरुस्ती", "ರಿಪೇರಿ", "રિનોવેશન"),
    "home_purchase": _kw("house", "home", "flat", "apartment", "घर", "फ्लैट", "ಮನೆ", "ઘર", "फ्लॅट"),
    "vehicle": _kw("car", "bike", "vehicle", "गाड़ी", "गाडी", "कार", "ಕಾರು", "ಗಾಡಿ", "ગાડી", "કાર"),
    "education": _kw("education", "studies", "college", "पढ़ाई", "शिक्षण", "ಓದು", "ವಿದ್ಯಾಭ್ಯಾಸ", "ભણતર"),
    "medical": _kw("medical", "hospital", "treatment", "इलाज", "अस्पताल", "उपचार", "ಆಸ್ಪತ್ರೆ", "ಚಿಕಿತ್ಸೆ", "સારવાર"),
    "wedding": _kw("wedding", "marriage", "शादी", "लग्न", "ಮದುವೆ", "લગ્ન"),
    "business_expansion": _kw(
        "expansion", "machinery", "working capital", "stock", "inventory", "मशीन", "विस्तार", "ಯಂತ್ರ",
        "ವಿಸ್ತರಣೆ", "મશીનરી", "વિસ્તાર", "માલ", "स्टॉक",
    ),
    "debt_consolidation": _kw("consolidate", "credit card bills", "close other loans", "कर्ज चुका", "ಸಾಲ ತೀರಿಸ"),
}

_INCOME_CTX = _kw(
    "salary", "income", "earn", "per month", "monthly", "a month", "take home", "in hand",
    "सैलरी", "तनख्वाह", "कमाई", "आमदनी", "महीना", "महीने", "पगार", "उत्पन्न", "महिन्याला", "महिना",
    "ಸಂಬಳ", "ಆದಾಯ", "ತಿಂಗಳಿಗೆ", "ತಿಂಗಳು", "ಸಂಪಾದನೆ", "પગાર", "આવક", "મહિને", "કમાણી",
    "turnover", "टर्नओवर", "ಟರ್ನೋವರ್", "ટર્નઓવર",
)
_EMI_CTX = _kw(
    "emi", "installment", "instalment", "किस्त", "क़िस्त", "हप्ता", "हफ्ता", "ಕಂತು", "ಇಎಂಐ", "હપ્તો", "ઈએમઆઈ",
)
_OUTSTANDING_CTX = _kw("outstanding", "balance", "बाकी", "बकाया", "थकबाकी", "शिल्लक", "ಬಾಕಿ", "બાકી")
_CORRECTION_CTX = _kw(
    "actually", "sorry", "i mean", "not ", "correction", "no no", "नहीं,", "नहीं नहीं", "मतलब", "माफ़",
    "नाही,", "म्हणजे", "चुकलं", "ಅಲ್ಲ", "ಕ್ಷಮಿಸಿ", "ಅಂದ್ರೆ", "નહીં,", "એટલે", "માફ કરજો", "नहीं",
)
_ZERO_EMI = _kw(
    "no emi", "no loan", "no existing", "nothing", "zero", "कोई emi नहीं", "कोई लोन नहीं", "कोई नहीं",
    "कुठलाही नाही", "कोणताही नाही", "काही नाही", "ಯಾವುದೂ ಇಲ್ಲ", "ಏನೂ ಇಲ್ಲ", "ಯಾವ ಲೋನ್ ಇಲ್ಲ", "કોઈ નથી", "કંઈ નથી",
)

_TOMORROW = _kw("tomorrow", "कल", "उद्या", "ನಾಳೆ", "કાલે")
_DAY_AFTER = _kw("day after tomorrow", "परसों", "परवा", "ನಾಡಿದ್ದು", "પરમદિવસે", "પરમ દિવસે", "પરમ દિવસ")
_EVENING = _kw("evening", "शाम", "संध्याकाळ", "ಸಂಜೆ", "સાંજે")
_MORNING = _kw("morning", "सुबह", "सकाळी", "ಬೆಳಿಗ್ಗೆ", "ಬೆಳಗ್ಗೆ", "સવારે")
_AFTERNOON = _kw("afternoon", "दोपहर", "दुपारी", "ಮಧ್ಯಾಹ್ನ", "બપોરે")
_HOUR_RE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|baje|बजे|वाजता|ಗಂಟೆ|ವಾಗ್ಗೆ|વાગ્યે|o'clock)?", re.IGNORECASE
)
_NATIVE_DIGITS = str.maketrans(
    "०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯૦૧૨૩૪૫૬૭૮૯", "012345678901234567890123456789"
)


@dataclass(slots=True)
class Extraction:
    name: str
    value: object
    text: str
    confidence: float
    is_correction: bool = False


@dataclass(slots=True)
class NLUResult:
    intents: list[str] = field(default_factory=list)
    extractions: list[Extraction] = field(default_factory=list)
    language_request: str | None = None
    callback_time: datetime | None = None

    def has(self, intent: str) -> bool:
        return intent in self.intents


def detect_intents(text: str) -> list[str]:
    found = [name for name, pat in INTENT_PATTERNS.items() if pat.search(text)]
    # priority / disambiguation
    if "opt_out" in found:
        found = [i for i in found if i not in ("busy", "callback_request", "not_interested")]
        found.insert(0, found.pop(found.index("opt_out")))
    if "not_interested" in found and "affirm" in found:
        found.remove("affirm")
    if "deny" in found and "affirm" in found:
        # "हाँ, कोई नहीं" -> treat as affirm; plain "no" only when no affirm token
        found.remove("deny")
    return found


def detect_language_request(text: str) -> str | None:
    hits = [code for code, pat in LANGUAGE_REQUEST_PATTERNS.items() if pat.search(text)]
    if len(hits) == 1 and _LANGUAGE_REQUEST_VERB.search(text):
        return hits[0]
    return None


def parse_callback_time(text: str, now: datetime | None = None) -> datetime | None:
    now = (now or datetime.now(IST)).astimezone(IST)
    norm = text.translate(_NATIVE_DIGITS)
    day = None
    if _DAY_AFTER.search(norm):
        day = (now + timedelta(days=2)).date()
    elif _TOMORROW.search(norm):
        day = (now + timedelta(days=1)).date()
    hour = None
    for m in _HOUR_RE.finditer(norm):
        h = int(m.group(1))
        if not 1 <= h <= 23:
            continue
        suffix = (m.group(3) or "").lower()
        if not suffix and not (_EVENING.search(norm) or _MORNING.search(norm) or _AFTERNOON.search(norm)):
            continue
        if suffix.startswith("p") or (_EVENING.search(norm) and h < 12) or (_AFTERNOON.search(norm) and h < 7):
            h = h + 12 if h < 12 else h
        hour = (h, int(m.group(2) or 0))
        break
    if hour is None:
        if _EVENING.search(norm):
            hour = (18, 0)
        elif _MORNING.search(norm):
            hour = (10, 30)
        elif _AFTERNOON.search(norm):
            hour = (14, 0)
    if day is None and hour is None:
        return None
    if day is None:
        day = now.date()
        if hour and datetime.combine(day, time(*hour), IST) < now:
            day = (now + timedelta(days=1)).date()
    hh, mm = hour or (11, 0)
    hh = max(9, min(hh, 20))  # clamp into the permitted calling window
    return datetime.combine(day, time(hh, mm), IST)


_PRODUCT_MENTION = re.compile(r"(business|बिज़नेस|बिजनेस|ಬಿಸಿನೆಸ್|બિઝનેસ|msme)\s*(loan|लोन|ಲೋನ್|લોન)", re.IGNORECASE)


def _employment(text: str) -> str | None:
    text = _PRODUCT_MENTION.sub(" ", text)  # "business loan" names a product, not an occupation
    for name in ("professional", "self_employed", "salaried"):
        if EMPLOYMENT_PATTERNS[name].search(text):
            return name
    return None


def understand(text: str, *, awaiting: str | None = None, now: datetime | None = None) -> NLUResult:
    res = NLUResult()
    res.intents = detect_intents(text)
    res.language_request = detect_language_request(text)
    if res.language_request:
        res.intents.append("language_switch")
    res.callback_time = parse_callback_time(text, now) if (
        "busy" in res.intents or "callback_request" in res.intents
        or awaiting in ("callback_preference", "interest") or "human_request" in res.intents
    ) else None

    emp = _employment(text)
    if emp:
        res.extractions.append(Extraction("employment_type", emp, text, 0.85))

    skip_purpose = res.has("already_have_loan") or res.has("balance_transfer")
    for name, pat in PURPOSE_PATTERNS.items():
        if not skip_purpose and pat.search(text):
            res.extractions.append(Extraction("loan_purpose", name, text, 0.75))
            break

    amounts = parse_amounts(text)
    correction = bool(_CORRECTION_CTX.search(text)) and len(amounts) >= 2
    if amounts:
        income_ctx = bool(_INCOME_CTX.search(text))
        emi_ctx = bool(_EMI_CTX.search(text))
        outstanding_ctx = bool(_OUTSTANDING_CTX.search(text))
        # When several amounts appear with a correction marker, the last one wins.
        chosen = amounts[-1] if correction else amounts[0]
        if emi_ctx and not income_ctx:
            target = "existing_emi"
        elif income_ctx and not emi_ctx:
            target = "monthly_income"
        elif outstanding_ctx:
            target = "outstanding_amount"
        elif awaiting in ("monthly_income", "existing_emi", "outstanding_amount"):
            target = awaiting
        else:
            target = "loan_amount"
        if income_ctx and emi_ctx and len(amounts) >= 2:
            res.extractions.append(Extraction("monthly_income", amounts[0].value, amounts[0].text, 0.7))
            res.extractions.append(Extraction("existing_emi", amounts[1].value, amounts[1].text, 0.7))
        else:
            res.extractions.append(Extraction(target, chosen.value, chosen.text, 0.85, is_correction=correction))
            # A loan amount mentioned alongside an outstanding (balance transfer) etc.
            if target == "outstanding_amount" and len(amounts) >= 2 and not correction:
                res.extractions.append(Extraction("loan_amount", amounts[1].value, amounts[1].text, 0.6))
    elif awaiting == "existing_emi" and (_ZERO_EMI.search(text) or res.has("deny")):
        res.extractions.append(Extraction("existing_emi", 0, text, 0.8))

    pcts = parse_percentages(text)
    if pcts:
        if res.has("competitor_offer"):
            res.extractions.append(Extraction("competitor_rate", min(pcts), text, 0.8))
        elif (res.has("balance_transfer") or awaiting in ("current_rate", "outstanding_amount")
              or "current" in text.lower()):
            res.extractions.append(Extraction("current_rate", pcts[0], text, 0.75))
        elif res.has("rate_too_high"):
            pass
    tenure = parse_tenure_months(text)
    if tenure and 3 <= tenure <= 360:
        res.extractions.append(Extraction("tenure_months", tenure, text, 0.8))
    if res.callback_time:
        res.extractions.append(Extraction("callback_preference", res.callback_time.isoformat(), text, 0.8))
    return res
