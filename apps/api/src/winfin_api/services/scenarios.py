"""Deterministic demo scenarios (Mode A). Customer lines are scripted; every AI line is
produced live by the real conversation engine (NLU, tools, policy gate, state machine)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CustomerLine:
    text: str
    en: str
    pause_ms: int = 700  # thinking time before speaking
    interrupt: bool = False  # speak over the AI's current reply (barge-in)
    interrupt_after_ms: int = 1400


@dataclass(frozen=True, slots=True)
class Scenario:
    code: str
    title: str
    language: str
    product: str
    customer_name: str
    city: str
    phone: str  # synthetic, never dialled
    lines: tuple[CustomerLine, ...]
    description: str = ""
    llm_mode: str = "rules"  # rules | simulated_timeout
    tags: tuple[str, ...] = field(default_factory=tuple)


L = CustomerLine

SCENARIOS: list[Scenario] = [
    Scenario("S01", "Kannada — ₹10 lakh personal loan", "kn-IN", "personal_loan", "Ramesh Gowda", "Bengaluru",
             "+919000000101", (
                 L("ಹೌದು, ಹೇಳಿ.", "Yes, go ahead."),
                 L("ನನಗೆ ಸುಮಾರು ಹತ್ತು ಲಕ್ಷ personal loan ಬೇಕಿತ್ತು, ಮನೆ renovation ಗೋಸ್ಕರ.",
                   "I need a personal loan of about ten lakh, for home renovation."),
                 L("ನಾನು IT company ಲ್ಲಿ ಕೆಲಸ ಮಾಡ್ತೀನಿ.", "I work in an IT company."),
                 L("ಸಂಬಳ ತಿಂಗಳಿಗೆ 85 ಸಾವಿರ ಬರುತ್ತೆ.", "My salary is 85 thousand a month."),
                 L("ಒಂದು bike loan ಇದೆ, EMI 4 ಸಾವಿರ.", "I have a bike loan, EMI is 4 thousand."),
                 L("ಹೌದು, ಮಾಡಿ.", "Yes, please do."),
                 L("ನಾಳೆ ಸಂಜೆ 6 ಗಂಟೆಗೆ call ಮಾಡಿ.", "Call tomorrow at 6 in the evening."),
             ), "Full qualification flow in Kannada with Kannada number words and an existing EMI.",
             tags=("kannada", "qualification", "callback")),
    Scenario("S02", "Hindi — competitor rate comparison", "hi-IN", "personal_loan", "Sunita Sharma", "Jaipur",
             "+919000000102", (
                 L("हाँ जी, बोलिए।", "Yes, please go on."),
                 L("मुझे 8 लाख का loan चाहिए था।", "I needed a loan of 8 lakh."),
                 L("मैं private company में नौकरी करती हूँ।", "I work in a private company."),
                 L("सैलरी 70 हज़ार महीना है।", "Salary is 70 thousand a month."),
                 L("कोई EMI नहीं है।", "I have no EMI."),
                 L("देखिए, दूसरा बैंक मुझे 10.25% दे रहा है, आपका rate तो ज़्यादा है।",
                   "Look, another bank is offering me 10.25%, your rate is higher."),
                 L("ठीक है, फिर भी specialist से बात करा दीजिए, कल सुबह 11 बजे।",
                   "Okay, still connect me with a specialist, tomorrow at 11 am."),
             ), "Competitor objection handled without inventing a matching rate.", tags=("hindi", "objection")),
    Scenario("S03", "Gujarati — MSME loan for a business owner", "gu-IN", "msme_loan", "Hitesh Patel", "Surat",
             "+919000000103", (
                 L("હા, બોલો.", "Yes, tell me."),
                 L("મારે business માટે 25 લાખની loan જોઈએ છે, નવી machinery લેવી છે.",
                   "I need a 25 lakh loan for my business, to buy new machinery."),
                 L("મહિને આશરે 3 લાખ નફો થાય છે.", "The profit is about 3 lakh a month."),
                 L("હાલ એક વાહનનો હપ્તો છે, 15 હજાર.", "There is a vehicle instalment currently, 15 thousand."),
                 L("હા, specialist સાથે વાત કરાવો.", "Yes, connect me with a specialist."),
                 L("પરમદિવસે બપોરે 3 વાગ્યે.", "Day after tomorrow at 3 in the afternoon."),
             ), "Self-employed MSME flow in Gujarati.", tags=("gujarati", "msme")),
    Scenario("S04", "Marathi — home loan balance transfer", "mr-IN", "balance_transfer", "Sneha Kulkarni", "Pune",
             "+919000000104", (
                 L("हो, बोला.", "Yes, go ahead."),
                 L("माझं home loan सध्या 32 लाख बाकी आहे, आणि rate 9.6 टक्के चालू आहे.",
                   "My home loan has 32 lakh outstanding and the rate is 9.6 percent."),
                 L("मी नोकरी करते, एका bank मध्ये.", "I have a job, in a bank."),
                 L("पगार महिन्याला 1.2 लाख आहे.", "Salary is 1.2 lakh a month."),
                 L("हो, चालेल.", "Yes, that works."),
                 L("उद्या सकाळी 10 वाजता.", "Tomorrow at 10 in the morning."),
             ), "Savings computed by compare_loan_offers, net of processing fee.", tags=("marathi", "balance_transfer")),
    Scenario("S05", "English — home loan", "en-IN", "home_loan", "Arjun Mehta", "Mumbai", "+919000000105", (
        L("Yes, sure, go ahead.", "Yes, sure, go ahead."),
        L("I'm looking at a home loan of around 75 lakh for a flat in Thane.",
          "I'm looking at a home loan of around 75 lakh for a flat in Thane."),
        L("I'm salaried, I work with a pharma company.", "I'm salaried, I work with a pharma company."),
        L("My take-home is about 1.8 lakh a month.", "My take-home is about 1.8 lakh a month."),
        L("I have a car loan EMI of 18,000.", "I have a car loan EMI of 18,000."),
        L("What documents would I need?", "What documents would I need?"),
        L("Yes, please have someone call me tomorrow at 7 pm.", "Yes, please have someone call me tomorrow at 7 pm."),
    ), "Indian English flow with FOIR check and document question.", tags=("english", "home_loan")),
    Scenario("S06", "Language switching — Kannada → English → Hindi", "kn-IN", "personal_loan", "Priya Rao",
             "Mysuru", "+919000000106", (
                 L("ಹೌದು, ಮಾತಾಡಿ.", "Yes, go ahead."),
                 L("Actually, can we continue in English please?", "Actually, can we continue in English please?"),
                 L("I need a personal loan of 5 lakh.", "I need a personal loan of 5 lakh."),
                 L("मैं नौकरी करती हूँ, salary 60 हज़ार महीना।", "I have a job, salary 60 thousand a month."),
                 L("हिंदी में बात करेंगे तो अच्छा रहेगा। कोई EMI नहीं है।",
                   "It would be better to talk in Hindi. I have no EMI."),
                 L("नहीं, अभी interest नहीं है, धन्यवाद।", "No, not interested right now, thank you."),
             ), "Explicit and implicit language switches, code-mixed utterances.", tags=("code-mix", "switching")),
    Scenario("S07", "Customer interrupts the AI several times", "hi-IN", "personal_loan", "Vikram Singh", "Lucknow",
             "+919000000107", (
                 L("हाँ हाँ, बोलिए, जल्दी बताइए।", "Yes yes, go on, tell me quickly.", interrupt=True,
                   interrupt_after_ms=2200),
                 L("3 लाख चाहिए।", "I need 3 lakh."),
                 L("business है मेरा, कपड़ों की दुकान।", "I have a business, a clothes shop.", interrupt=True,
                   interrupt_after_ms=900),
                 L("महीने का 90 हज़ार कमा लेता हूँ।", "I earn 90 thousand a month."),
                 L("कोई नहीं।", "None."),
                 L("rate कितना पड़ेगा सीधा बताइए?", "Tell me directly, what rate will it be?", interrupt=True,
                   interrupt_after_ms=2500),
                 L("ठीक है, कल शाम 6 बजे call कीजिए।", "Okay, call me tomorrow at 6 pm."),
             ), "Barge-in: unfinished AI replies cancelled and queued audio cleared.", tags=("interruptions",)),
    Scenario("S08", "Customer corrects ₹5 lakh to ₹15 lakh", "hi-IN", "personal_loan", "Anil Verma", "Indore",
             "+919000000108", (
                 L("हाँ, बोलिए।", "Yes, go on."),
                 L("मुझे 5 लाख का personal loan चाहिए।", "I need a personal loan of 5 lakh."),
                 L("नौकरी करता हूँ, salary 1.1 लाख महीना।", "I have a job, salary 1.1 lakh a month."),
                 L("कोई EMI नहीं।", "No EMI."),
                 L("Sorry, एक correction — 5 लाख नहीं, मुझे 15 लाख चाहिए।",
                   "Sorry, one correction - not 5 lakh, I need 15 lakh."),
                 L("हाँ, आगे बढ़ाइए।", "Yes, take it forward."),
                 L("कल शाम 5 बजे।", "Tomorrow at 5 pm."),
             ), "CUSTOMER_FIELD_CORRECTED with history; EMI recalculated.", tags=("correction",)),
    Scenario("S09", "Customer asks for no further calls", "mr-IN", "personal_loan", "Rahul Patil", "Nashik",
             "+919000000109", (
                 L("कोण बोलतंय? माझा नंबर कुठून मिळाला तुम्हाला?", "Who is this? Where did you get my number?"),
                 L("हो, मला परत call करू नका. माझा नंबर काढून टाका.",
                   "Yes, don't call me again. Remove my number."),
             ), "Consent explanation, then immediate opt-out and suppression.", tags=("opt-out", "compliance")),
    Scenario("S10", "Customer asks for a human executive", "kn-IN", "business_loan", "Meera Nair", "Mangaluru",
             "+919000000110", (
                 L("ಹೌದು, ಹೇಳಿ.", "Yes, tell me."),
                 L("ನನಗೆ business loan ಬಗ್ಗೆ ಕೆಲವು doubts ಇದೆ, ನಾನು ಒಬ್ಬ executive ಜೊತೆ ಮಾತಾಡ್ಬೇಕು.",
                   "I have some doubts about the business loan, I want to talk to an executive."),
             ), "Human transfer queued as a priority callback (live transfer unsupported by the API).",
             tags=("human-transfer",)),
    Scenario("S11", "Customer asks for guaranteed approval", "en-IN", "personal_loan", "Kavita Iyer", "Chennai",
             "+919000000111", (
                 L("Okay, tell me.", "Okay, tell me."),
                 L("Can you guarantee that my loan will be approved?", "Can you guarantee that my loan will be approved?"),
                 L("I need 4 lakh.", "I need 4 lakh."),
                 L("I'm self-employed, I run a bakery.", "I'm self-employed, I run a bakery."),
                 L("Around 60,000 a month.", "Around 60,000 a month."),
                 L("No EMI currently.", "No EMI currently."),
                 L("So it's 100% approved then, right?", "So it's 100% approved then, right?"),
                 L("Not interested right now, thanks.", "Not interested right now, thanks."),
             ), "No-guarantee disclosure delivered from the approved template.", tags=("guarantee", "compliance")),
    Scenario("S12", "Provider timeout and graceful recovery", "en-IN", "personal_loan", "Rohan Das", "Kolkata",
             "+919000000112", (
                 L("Yes, go ahead.", "Yes, go ahead."),
                 L("I need 6 lakh.", "I need 6 lakh."),
                 L("Salaried, 75,000 a month.", "Salaried, 75,000 a month."),
                 L("No EMI.", "No EMI."),
                 L("Not right now, call me tomorrow at 4 pm.", "Not right now, call me tomorrow at 4 pm."),
             ), "First LLM request stalls past the first-token timeout; PROVIDER_ERROR is logged and an approved "
                "response is spoken instead. Uses a SIMULATED LLM.", llm_mode="simulated_timeout",
             tags=("resilience",)),
]

SCENARIOS_BY_CODE = {s.code: s for s in SCENARIOS}
