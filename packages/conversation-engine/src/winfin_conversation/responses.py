"""Approved, localized response lines.

Written in everyday code-mixed speech (English banking words like "loan", "EMI",
"rate" kept in English, as customers actually say them) rather than textbook
translations. Compliance-critical lines (AI disclosure, opt-out confirmation,
no-guarantee statement, credential warning) are ALWAYS spoken from this table,
even when an LLM generates the rest of the conversation.
"""

from __future__ import annotations

from typing import Any

R: dict[str, dict[str, str]] = {
    "greeting_disclosure": {
        "en-IN": "Hello {name}, this is Ojji, an AI voice assistant from Winfin, calling on behalf of {lender}. "
        "Is it a good time to talk for two minutes about a {product}?",
        "hi-IN": "नमस्ते {name} जी, मैं ओज्जी हूँ, Winfin की AI voice assistant, {lender} की तरफ़ से call कर रही हूँ। "
        "क्या {product} के बारे में दो मिनट बात कर सकते हैं?",
        "kn-IN": "ನಮಸ್ಕಾರ {name} ಅವರೇ, ನಾನು ಒಜ್ಜಿ, Winfin ನ AI voice assistant, {lender} ಪರವಾಗಿ call ಮಾಡ್ತಾ ಇದ್ದೀನಿ. "
        "{product} ಬಗ್ಗೆ ಎರಡು ನಿಮಿಷ ಮಾತಾಡಬಹುದಾ?",
        "gu-IN": "નમસ્તે {name}, હું ઓજ્જી છું, Winfin ની AI voice assistant, {lender} તરફથી call કરી રહી છું. "
        "{product} વિશે બે મિનિટ વાત કરી શકીએ?",
        "mr-IN": "नमस्कार {name}, मी ओज्जी, Winfin ची AI voice assistant, {lender} च्या वतीने call करतेय. "
        "{product} बद्दल दोन मिनिटं बोलू शकतो का?",
    },
    "recording_notice": {
        "en-IN": "Just so you know, this call is recorded for quality and compliance.",
        "hi-IN": "बता दूँ, quality और compliance के लिए यह call record हो रही है।",
        "kn-IN": "ಒಂದು ವಿಷಯ, quality ಮತ್ತು compliance ಗೋಸ್ಕರ ಈ call record ಆಗ್ತಾ ಇದೆ.",
        "gu-IN": "જણાવી દઉં, quality અને compliance માટે આ call record થઈ રહી છે.",
        "mr-IN": "सांगून ठेवते, quality आणि compliance साठी हा call record होतोय.",
    },
    "ask_loan_amount": {
        "en-IN": "Sure. Roughly how much loan are you looking for?",
        "hi-IN": "ज़रूर। आपको लगभग कितने का loan चाहिए?",
        "kn-IN": "ಸರಿ. ನಿಮಗೆ ಸುಮಾರು ಎಷ್ಟು amount loan ಬೇಕಾಗಿತ್ತು?",
        "gu-IN": "સારું. તમારે આશરે કેટલી રકમની loan જોઈએ છે?",
        "mr-IN": "बरं. तुम्हाला साधारण किती रकमेचं loan हवं आहे?",
    },
    "ask_employment": {
        "en-IN": "Got it. Are you salaried, or do you run your own business?",
        "hi-IN": "समझ गई। आप नौकरी करते हैं या अपना business है?",
        "kn-IN": "ಸರಿ. ನೀವು salaried ಆ, ಅಥವಾ ಸ್ವಂತ business ಮಾಡ್ತೀರಾ?",
        "gu-IN": "બરાબર. તમે નોકરી કરો છો કે પોતાનો business છે?",
        "mr-IN": "ठीक आहे. तुम्ही नोकरी करता की स्वतःचा business आहे?",
    },
    "ask_income_salaried": {
        "en-IN": "And what's your approximate monthly take-home salary? A rough figure is fine.",
        "hi-IN": "और महीने की in-hand salary लगभग कितनी है? अंदाज़ा बता दीजिए, चलेगा।",
        "kn-IN": "ತಿಂಗಳಿಗೆ ಕೈಗೆ ಸುಮಾರು ಎಷ್ಟು salary ಬರುತ್ತೆ? ಅಂದಾಜು ಹೇಳಿದ್ರೂ ಸಾಕು.",
        "gu-IN": "મહિને હાથમાં આશરે કેટલો પગાર આવે છે? અંદાજે કહેશો તો ચાલશે.",
        "mr-IN": "महिन्याला हातात साधारण किती पगार येतो? अंदाजे सांगितलं तरी चालेल.",
    },
    "ask_income_business": {
        "en-IN": "Roughly what is the business's monthly income after expenses?",
        "hi-IN": "Business से महीने की कमाई, खर्चे निकालकर, लगभग कितनी होती है?",
        "kn-IN": "Business ಇಂದ ಖರ್ಚು ಕಳೆದು ತಿಂಗಳಿಗೆ ಸುಮಾರು ಎಷ್ಟು ಆದಾಯ ಬರುತ್ತೆ?",
        "gu-IN": "Business માંથી ખર્ચ બાદ કરીને મહિને આશરે કેટલી આવક થાય છે?",
        "mr-IN": "Business मधून खर्च वजा करून महिन्याला साधारण किती उत्पन्न होतं?",
    },
    "ask_existing_emi": {
        "en-IN": "Are you currently paying any EMIs? If yes, about how much per month?",
        "hi-IN": "अभी कोई EMI चल रही है क्या? हो तो महीने की लगभग कितनी?",
        "kn-IN": "ಈಗಾಗಲೇ ಯಾವುದಾದರೂ EMI ಕಟ್ತಾ ಇದ್ದೀರಾ? ಇದ್ರೆ ತಿಂಗಳಿಗೆ ಸುಮಾರು ಎಷ್ಟು?",
        "gu-IN": "હાલમાં કોઈ EMI ચાલુ છે? હોય તો મહિને આશરે કેટલો?",
        "mr-IN": "सध्या कुठला EMI चालू आहे का? असेल तर महिन्याला साधारण किती?",
    },
    "ask_outstanding": {
        "en-IN": "Sure, a balance transfer could help. What's the outstanding amount and your current interest rate?",
        "hi-IN": "हाँ, balance transfer से फ़ायदा हो सकता है। अभी कितना outstanding है और rate कितना चल रहा है?",
        "kn-IN": "ಹೌದು, balance transfer ಇಂದ ಉಳಿತಾಯ ಆಗಬಹುದು. ಈಗ ಎಷ್ಟು outstanding ಇದೆ, rate ಎಷ್ಟು ನಡೀತಿದೆ?",
        "gu-IN": "હા, balance transfer થી ફાયદો થઈ શકે. હાલ કેટલું outstanding છે અને rate કેટલો ચાલે છે?",
        "mr-IN": "हो, balance transfer ने फायदा होऊ शकतो. सध्या किती outstanding आहे आणि rate किती चालू आहे?",
    },
    "present_emi": {
        "en-IN": "For {amount} over {years} years, {product} rates from {lender} start at {rate_min}% a year. "
        "At {rate}%, the EMI would be around {emi} a month. That's only an estimate; the final rate is decided by the lender.",
        "hi-IN": "{amount} के लिए, {years} साल में, {lender} के {product} का rate {rate_min}% सालाना से शुरू होता है। "
        "{rate}% पर EMI लगभग {emi} महीना बनेगी। यह सिर्फ़ अंदाज़ा है, final rate lender तय करेगा।",
        "kn-IN": "{amount}, {years} ವರ್ಷಕ್ಕೆ ಅಂದ್ರೆ, {lender} ನ {product} rate ವರ್ಷಕ್ಕೆ {rate_min}% ಇಂದ ಶುರು ಆಗುತ್ತೆ. "
        "{rate}% ಲೆಕ್ಕದಲ್ಲಿ EMI ತಿಂಗಳಿಗೆ ಸುಮಾರು {emi} ಆಗುತ್ತೆ. ಇದು ಅಂದಾಜು ಮಾತ್ರ, final rate lender ನಿರ್ಧಾರ ಮಾಡ್ತಾರೆ.",
        "gu-IN": "{amount} માટે, {years} વર્ષમાં, {lender} ની {product} નો rate વાર્ષિક {rate_min}% થી શરૂ થાય છે. "
        "{rate}% પર EMI આશરે {emi} મહિને થશે. આ ફક્ત અંદાજ છે, final rate lender નક્કી કરશે.",
        "mr-IN": "{amount} साठी, {years} वर्षांत, {lender} च्या {product} चा rate वर्षाला {rate_min}% पासून सुरू होतो. "
        "{rate}% ने EMI साधारण {emi} महिना येईल. हा फक्त अंदाज आहे, final rate lender ठरवेल.",
    },
    "eligible_preliminary": {
        "en-IN": "Based on what you've told me, you look broadly within this product's criteria. "
        "This isn't an approval; the lender will check documents and credit history.",
        "hi-IN": "आपने जो बताया उसके हिसाब से आप इस product के criteria में दिख रहे हैं। "
        "यह approval नहीं है, lender documents और credit history check करेगा।",
        "kn-IN": "ನೀವು ಹೇಳಿದ ಮಾಹಿತಿ ಪ್ರಕಾರ ಈ product ನ criteria ಒಳಗೆ ಬರ್ತೀರಾ ಅನ್ಸುತ್ತೆ. "
        "ಇದು approval ಅಲ್ಲ, lender documents ಮತ್ತು credit history check ಮಾಡ್ತಾರೆ.",
        "gu-IN": "તમે જે કહ્યું તે મુજબ તમે આ product ના criteria માં આવો છો એવું લાગે છે. "
        "આ approval નથી, lender documents અને credit history check કરશે.",
        "mr-IN": "तुम्ही सांगितलेल्या माहितीनुसार तुम्ही या product च्या criteria मध्ये बसता असं दिसतंय. "
        "हे approval नाही, lender documents आणि credit history तपासेल.",
    },
    "eligible_review": {
        "en-IN": "With your current EMIs, {amount} may be on the higher side. Around {max_amount} looks more comfortable, "
        "but a loan specialist can review options with you.",
        "hi-IN": "आपकी चल रही EMI के साथ {amount} थोड़ा ज़्यादा हो सकता है। लगभग {max_amount} ज़्यादा comfortable लगता है, "
        "पर loan specialist आपके साथ options देख सकते हैं।",
        "kn-IN": "ಈಗಿನ EMI ಜೊತೆ {amount} ಸ್ವಲ್ಪ ಜಾಸ್ತಿ ಆಗಬಹುದು. ಸುಮಾರು {max_amount} ಹೆಚ್ಚು comfortable ಅನ್ಸುತ್ತೆ, "
        "ಆದ್ರೆ loan specialist ನಿಮ್ಮ ಜೊತೆ options ನೋಡ್ತಾರೆ.",
        "gu-IN": "હાલના EMI સાથે {amount} થોડું વધારે થઈ શકે. આશરે {max_amount} વધુ comfortable લાગે છે, "
        "પણ loan specialist તમારી સાથે options જોઈ શકે.",
        "mr-IN": "सध्याच्या EMI सोबत {amount} थोडं जास्त होऊ शकतं. साधारण {max_amount} जास्त comfortable वाटतं, "
        "पण loan specialist तुमच्यासोबत options बघू शकतात.",
    },
    "not_eligible": {
        "en-IN": "Thanks for sharing. Going by the declared details, this product may not be the right fit right now. "
        "I can have a specialist suggest alternatives if you like.",
        "hi-IN": "बताने के लिए धन्यवाद। आपकी बताई details के हिसाब से अभी यह product शायद सही fit नहीं है। "
        "आप चाहें तो specialist दूसरे options बता सकते हैं।",
        "kn-IN": "ಹೇಳಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದ. ನೀವು ಕೊಟ್ಟ details ಪ್ರಕಾರ ಈಗ ಈ product ಸರಿಯಾಗಿ fit ಆಗದೇ ಇರಬಹುದು. "
        "ಬೇಕಿದ್ರೆ specialist ಬೇರೆ options ಹೇಳ್ತಾರೆ.",
        "gu-IN": "જણાવવા બદલ આભાર. તમારી details મુજબ અત્યારે આ product કદાચ યોગ્ય fit નથી. "
        "તમે ઈચ્છો તો specialist બીજા options કહી શકે.",
        "mr-IN": "सांगितल्याबद्दल धन्यवाद. तुमच्या details नुसार सध्या हे product कदाचित योग्य fit नाही. "
        "तुम्हाला हवं असल्यास specialist दुसरे options सांगतील.",
    },
    "ask_interest": {
        "en-IN": "Would you like a loan specialist to call you and take this forward?",
        "hi-IN": "क्या आप चाहेंगे कि एक loan specialist आपको call करके आगे की process बताए?",
        "kn-IN": "ಒಬ್ಬ loan specialist ನಿಮಗೆ call ಮಾಡಿ ಮುಂದಿನ process ಹೇಳಲಾ?",
        "gu-IN": "શું તમે ઈચ્છો છો કે loan specialist તમને call કરીને આગળની process સમજાવે?",
        "mr-IN": "एखाद्या loan specialist ने तुम्हाला call करून पुढची process सांगावी का?",
    },
    "ask_callback_time": {
        "en-IN": "Sure. What time works best for the call?",
        "hi-IN": "ज़रूर। call के लिए कौन सा time ठीक रहेगा?",
        "kn-IN": "ಖಂಡಿತ. ಯಾವ time ಗೆ call ಮಾಡಿದ್ರೆ ನಿಮಗೆ ಅನುಕೂಲ?",
        "gu-IN": "ચોક્કસ. call માટે કયો સમય અનુકૂળ રહેશે?",
        "mr-IN": "नक्कीच. call साठी कोणती वेळ सोयीची आहे?",
    },
    "busy_ack": {
        "en-IN": "No problem at all. When should I call you back?",
        "hi-IN": "कोई बात नहीं। आपको कब call करूँ?",
        "kn-IN": "ಪರವಾಗಿಲ್ಲ. ಯಾವಾಗ call ಮಾಡ್ಲಿ?",
        "gu-IN": "કોઈ વાંધો નહીં. તમને ક્યારે call કરું?",
        "mr-IN": "काही हरकत नाही. तुम्हाला कधी call करू?",
    },
    "callback_confirmed": {
        "en-IN": "Done, I've scheduled a callback for {when}. Thank you, have a good day.",
        "hi-IN": "ठीक है, {when} के लिए callback schedule कर दिया है। धन्यवाद, आपका दिन अच्छा रहे।",
        "kn-IN": "ಆಯ್ತು, {when} callback schedule ಮಾಡಿದ್ದೀನಿ. ಧನ್ಯವಾದ, ಒಳ್ಳೆ ದಿನ ಆಗಲಿ.",
        "gu-IN": "સારું, {when} માટે callback schedule કરી દીધો છે. આભાર, તમારો દિવસ સારો જાય.",
        "mr-IN": "ठीक आहे, {when} साठी callback schedule केला आहे. धन्यवाद, तुमचा दिवस छान जावो.",
    },
    "human_transfer": {
        "en-IN": "Of course. I'm arranging for a human loan executive to speak with you. {transfer_detail}",
        "hi-IN": "बिल्कुल। मैं एक loan executive से आपकी बात करवाने की व्यवस्था कर रही हूँ। {transfer_detail}",
        "kn-IN": "ಖಂಡಿತ. ಒಬ್ಬ loan executive ಜೊತೆ ನಿಮ್ಮ ಮಾತುಕತೆ arrange ಮಾಡ್ತಾ ಇದ್ದೀನಿ. {transfer_detail}",
        "gu-IN": "ચોક્કસ. હું loan executive સાથે તમારી વાત કરાવવાની વ્યવસ્થા કરું છું. {transfer_detail}",
        "mr-IN": "नक्कीच. मी एका loan executive शी तुमचं बोलणं करून देण्याची व्यवस्था करतेय. {transfer_detail}",
    },
    "transfer_callback_detail": {
        "en-IN": "They will call you back shortly from the lender's official number.",
        "hi-IN": "वो जल्द ही lender के official number से आपको call करेंगे।",
        "kn-IN": "ಅವರು ಸ್ವಲ್ಪ ಹೊತ್ತಲ್ಲೇ lender ನ official number ಇಂದ call ಮಾಡ್ತಾರೆ.",
        "gu-IN": "તેઓ ટૂંક સમયમાં lender ના official number પરથી call કરશે.",
        "mr-IN": "ते लवकरच lender च्या official number वरून call करतील.",
    },
    "opt_out_confirm": {
        "en-IN": "Understood. I've registered your request, and you won't get further marketing calls from us. Sorry for the trouble.",
        "hi-IN": "समझ गई। आपकी request register कर दी है, अब आपको हमारी तरफ़ से marketing calls नहीं आएँगे। तकलीफ़ के लिए माफ़ी।",
        "kn-IN": "ಅರ್ಥ ಆಯ್ತು. ನಿಮ್ಮ request register ಮಾಡಿದ್ದೀನಿ, ಇನ್ನು ಮುಂದೆ ನಮ್ಮಿಂದ marketing calls ಬರಲ್ಲ. ತೊಂದರೆಗೆ ಕ್ಷಮಿಸಿ.",
        "gu-IN": "સમજી ગઈ. તમારી request register કરી દીધી છે, હવે અમારા તરફથી marketing calls નહીં આવે. તકલીફ બદલ માફ કરશો.",
        "mr-IN": "समजलं. तुमची request register केली आहे, आता आमच्याकडून marketing calls येणार नाहीत. त्रासाबद्दल माफ करा.",
    },
    "not_interested_close": {
        "en-IN": "Understood, thank you for your time. If you ever need a loan, you can reach {lender} directly. Have a good day.",
        "hi-IN": "समझ गई, आपके समय के लिए धन्यवाद। कभी loan की ज़रूरत हो तो आप सीधे {lender} से संपर्क कर सकते हैं। आपका दिन शुभ हो।",
        "kn-IN": "ಸರಿ, ನಿಮ್ಮ ಸಮಯಕ್ಕೆ ಧನ್ಯವಾದ. ಯಾವಾಗಾದ್ರೂ loan ಬೇಕಾದ್ರೆ ನೇರವಾಗಿ {lender} ಅನ್ನು ಸಂಪರ್ಕಿಸಬಹುದು. ಒಳ್ಳೆ ದಿನ.",
        "gu-IN": "સમજી ગઈ, તમારા સમય બદલ આભાર. ક્યારેય loan ની જરૂર પડે તો સીધા {lender} નો સંપર્ક કરી શકો. તમારો દિવસ શુભ રહે.",
        "mr-IN": "समजलं, वेळ दिल्याबद्दल धन्यवाद. कधी loan ची गरज लागली तर थेट {lender} शी संपर्क करू शकता. दिवस छान जावो.",
    },
    "guarantee_disclaimer": {
        "en-IN": "I can't promise approval, and no one genuinely can before checks. The lender decides after verifying documents and credit history. "
        "What I can do is give you an indicative EMI and check basic criteria.",
        "hi-IN": "मैं approval की गारंटी नहीं दे सकती, और checks से पहले कोई भी सच में नहीं दे सकता। Lender documents और credit history देखकर ही फ़ैसला करता है। "
        "मैं आपको अंदाज़न EMI और basic criteria बता सकती हूँ।",
        "kn-IN": "Approval ಬಗ್ಗೆ ನಾನು guarantee ಕೊಡೋಕೆ ಆಗಲ್ಲ, check ಮಾಡೋ ಮುಂಚೆ ಯಾರೂ ಕೊಡೋಕೆ ಆಗಲ್ಲ. Lender documents ಮತ್ತು credit history ನೋಡಿ ನಿರ್ಧಾರ ಮಾಡ್ತಾರೆ. "
        "ನಾನು ಅಂದಾಜು EMI ಮತ್ತು basic criteria ಹೇಳಬಲ್ಲೆ.",
        "gu-IN": "હું approval ની guarantee આપી શકતી નથી, checks પહેલાં કોઈ પણ સાચી રીતે ન આપી શકે. Lender documents અને credit history જોઈને જ નિર્ણય લે છે. "
        "હું તમને અંદાજિત EMI અને basic criteria કહી શકું.",
        "mr-IN": "मी approval ची guarantee देऊ शकत नाही, checks आधी कोणीही खरंच देऊ शकत नाही. Lender documents आणि credit history बघूनच निर्णय घेतो. "
        "मी तुम्हाला अंदाजे EMI आणि basic criteria सांगू शकते.",
    },
    "how_got_number": {
        "en-IN": "Your number is with {lender} because you shared consent for loan offers{consent_detail}. "
        "If you'd prefer, I can stop these calls right away.",
        "hi-IN": "आपका number {lender} के पास है क्योंकि आपने loan offers के लिए consent दिया था{consent_detail}। "
        "आप चाहें तो मैं ये calls अभी बंद करवा सकती हूँ।",
        "kn-IN": "ನೀವು loan offers ಗೆ consent ಕೊಟ್ಟಿದ್ರಿಂದ ನಿಮ್ಮ number {lender} ಹತ್ರ ಇದೆ{consent_detail}. "
        "ಬೇಕಿದ್ರೆ ಈ calls ಈಗಲೇ ನಿಲ್ಲಿಸ್ತೀನಿ.",
        "gu-IN": "તમે loan offers માટે consent આપી હતી એટલે તમારો number {lender} પાસે છે{consent_detail}. "
        "તમે ઈચ્છો તો હું આ calls હમણાં જ બંધ કરાવી શકું.",
        "mr-IN": "तुम्ही loan offers साठी consent दिली होती म्हणून तुमचा number {lender} कडे आहे{consent_detail}. "
        "हवं असल्यास मी हे calls लगेच बंद करू शकते.",
    },
    "is_genuine": {
        "en-IN": "Good question. I'm an AI assistant calling for {lender}. I will never ask for an OTP, PIN or card details. "
        "You can also verify by calling {lender}'s number listed on its official website.",
        "hi-IN": "अच्छा सवाल है। मैं {lender} के लिए call करने वाली AI assistant हूँ। मैं कभी OTP, PIN या card details नहीं माँगूँगी। "
        "आप {lender} की official website पर दिए number पर call करके भी verify कर सकते हैं।",
        "kn-IN": "ಒಳ್ಳೆ ಪ್ರಶ್ನೆ. ನಾನು {lender} ಪರವಾಗಿ call ಮಾಡ್ತಿರೋ AI assistant. OTP, PIN ಅಥವಾ card details ಯಾವತ್ತೂ ಕೇಳಲ್ಲ. "
        "{lender} ನ official website ನಲ್ಲಿರೋ number ಗೆ call ಮಾಡಿ verify ಮಾಡ್ಕೊಳ್ಳಬಹುದು.",
        "gu-IN": "સારો પ્રશ્ન છે. હું {lender} માટે call કરતી AI assistant છું. હું ક્યારેય OTP, PIN કે card details નહીં માંગું. "
        "તમે {lender} ની official website પરના number પર call કરીને verify પણ કરી શકો.",
        "mr-IN": "चांगला प्रश्न. मी {lender} साठी call करणारी AI assistant आहे. मी कधीही OTP, PIN किंवा card details मागणार नाही. "
        "तुम्ही {lender} च्या official website वरच्या number वर call करून verify करू शकता.",
    },
    "rate_objection": {
        "en-IN": "I understand. The rate depends on your profile; it ranges from {rate_min}% to {rate_max}% for this product. "
        "A longer tenure can also bring the EMI down.",
        "hi-IN": "समझ सकती हूँ। Rate आपकी profile पर depend करता है, इस product में {rate_min}% से {rate_max}% तक है। "
        "Tenure थोड़ा लंबा करने से EMI भी कम हो सकती है।",
        "kn-IN": "ಅರ್ಥ ಆಗುತ್ತೆ. Rate ನಿಮ್ಮ profile ಮೇಲೆ depend ಆಗುತ್ತೆ, ಈ product ನಲ್ಲಿ {rate_min}% ಇಂದ {rate_max}% ವರೆಗೆ ಇದೆ. "
        "Tenure ಸ್ವಲ್ಪ ಜಾಸ್ತಿ ಮಾಡಿದ್ರೆ EMI ಕೂಡ ಕಡಿಮೆ ಆಗುತ್ತೆ.",
        "gu-IN": "સમજી શકું છું. Rate તમારી profile પર depend કરે છે, આ product માં {rate_min}% થી {rate_max}% સુધી છે. "
        "Tenure થોડો લાંબો કરવાથી EMI પણ ઘટી શકે.",
        "mr-IN": "समजू शकते. Rate तुमच्या profile वर अवलंबून आहे, या product मध्ये {rate_min}% ते {rate_max}% पर्यंत आहे. "
        "Tenure थोडा वाढवला तर EMI पण कमी होऊ शकतो.",
    },
    "competitor_objection": {
        "en-IN": "That's a fair comparison. If another lender is offering {competitor_rate}%, do compare the processing fee and total cost too. "
        "Here, rates range from {rate_min}% to {rate_max}%, and I can't match or promise a lower rate myself.",
        "hi-IN": "सही है, compare करना चाहिए। अगर दूसरा lender {competitor_rate}% दे रहा है तो processing fee और total cost भी ज़रूर देखिए। "
        "यहाँ rate {rate_min}% से {rate_max}% तक है, और कम rate का वादा मैं खुद नहीं कर सकती।",
        "kn-IN": "ಸರಿ, compare ಮಾಡೋದು ಒಳ್ಳೆಯದು. ಬೇರೆ lender {competitor_rate}% ಕೊಡ್ತಾ ಇದ್ರೆ processing fee ಮತ್ತು total cost ಕೂಡ ನೋಡಿ. "
        "ಇಲ್ಲಿ rate {rate_min}% ಇಂದ {rate_max}% ವರೆಗೆ ಇದೆ, ಕಡಿಮೆ rate ಬಗ್ಗೆ ನಾನೇ promise ಮಾಡೋಕೆ ಆಗಲ್ಲ.",
        "gu-IN": "બરાબર, compare કરવું જોઈએ. બીજો lender {competitor_rate}% આપે છે તો processing fee અને total cost પણ જુઓ. "
        "અહીં rate {rate_min}% થી {rate_max}% સુધી છે, અને ઓછા rate નું વચન હું જાતે આપી શકતી નથી.",
        "mr-IN": "बरोबर, compare करायलाच हवं. दुसरा lender {competitor_rate}% देत असेल तर processing fee आणि total cost पण बघा. "
        "इथे rate {rate_min}% ते {rate_max}% आहे, आणि कमी rate चं वचन मी स्वतः देऊ शकत नाही.",
    },
    "existing_loan_objection": {
        "en-IN": "That's fine. Many customers with an existing loan look at a top-up or a balance transfer to reduce EMI. Would that be useful?",
        "hi-IN": "कोई बात नहीं। जिनका loan पहले से चल रहा है, वो अक्सर top-up या balance transfer से EMI कम करते हैं। क्या यह काम का होगा?",
        "kn-IN": "ಪರವಾಗಿಲ್ಲ. ಈಗಾಗಲೇ loan ಇರೋರು top-up ಅಥವಾ balance transfer ಮಾಡಿ EMI ಕಡಿಮೆ ಮಾಡ್ಕೊಳ್ತಾರೆ. ಅದು ನಿಮಗೆ ಉಪಯೋಗ ಆಗುತ್ತಾ?",
        "gu-IN": "કોઈ વાંધો નહીં. જેમની loan ચાલુ હોય તેઓ ઘણી વાર top-up કે balance transfer થી EMI ઘટાડે છે. શું એ ઉપયોગી થશે?",
        "mr-IN": "हरकत नाही. ज्यांचं loan आधीच चालू आहे ते बऱ्याचदा top-up किंवा balance transfer ने EMI कमी करतात. ते उपयोगी ठरेल का?",
    },
    "low_credit_objection": {
        "en-IN": "Thanks for being upfront. A lower score doesn't automatically rule you out, but the lender will review it, and the rate may differ. "
        "A specialist can explain what's possible.",
        "hi-IN": "साफ़ बताने के लिए धन्यवाद। Score कम होने से अपने-आप मना नहीं होता, पर lender उसे review करेगा और rate अलग हो सकता है। "
        "Specialist आपको सही options बता सकते हैं।",
        "kn-IN": "ನೇರವಾಗಿ ಹೇಳಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದ. Score ಕಡಿಮೆ ಇದ್ರೆ ತಕ್ಷಣ reject ಆಗಲ್ಲ, ಆದ್ರೆ lender review ಮಾಡ್ತಾರೆ, rate ಬದಲಾಗಬಹುದು. "
        "Specialist ಸರಿಯಾದ options ಹೇಳ್ತಾರೆ.",
        "gu-IN": "સ્પષ્ટ કહેવા બદલ આભાર. Score ઓછો હોય તો આપોઆપ ના નથી પડતી, પણ lender review કરશે અને rate અલગ હોઈ શકે. "
        "Specialist તમને સાચા options કહી શકે.",
        "mr-IN": "स्पष्ट सांगितल्याबद्दल धन्यवाद. Score कमी असला तरी आपोआप नकार येत नाही, पण lender तो तपासेल आणि rate वेगळा असू शकतो. "
        "Specialist तुम्हाला योग्य options सांगतील.",
    },
    "bt_saving": {
        "en-IN": "Moving {amount} from {current_rate}% to {rate}% over the remaining {years} years could cut your EMI by about {saving} a month, "
        "after a processing fee of about {fee}. This is indicative; the lender confirms the actual rate.",
        "hi-IN": "{amount} को {current_rate}% से {rate}% पर, बचे हुए {years} साल के लिए shift करने से EMI लगभग {saving} महीना कम हो सकती है, "
        "लगभग {fee} processing fee के बाद। यह अंदाज़ा है, actual rate lender confirm करेगा।",
        "kn-IN": "{amount} ಅನ್ನು {current_rate}% ಇಂದ {rate}% ಗೆ, ಉಳಿದ {years} ವರ್ಷಕ್ಕೆ shift ಮಾಡಿದ್ರೆ EMI ತಿಂಗಳಿಗೆ ಸುಮಾರು {saving} ಕಡಿಮೆ ಆಗಬಹುದು, "
        "ಸುಮಾರು {fee} processing fee ಆದ್ಮೇಲೆ. ಇದು ಅಂದಾಜು, actual rate lender confirm ಮಾಡ್ತಾರೆ.",
        "gu-IN": "{amount} ને {current_rate}% થી {rate}% પર, બાકીના {years} વર્ષ માટે shift કરવાથી EMI મહિને આશરે {saving} ઘટી શકે, "
        "આશરે {fee} processing fee પછી. આ અંદાજ છે, actual rate lender confirm કરશે.",
        "mr-IN": "{amount} हे {current_rate}% वरून {rate}% वर, उरलेल्या {years} वर्षांसाठी shift केलं तर EMI महिन्याला साधारण {saving} कमी होऊ शकतो, "
        "साधारण {fee} processing fee नंतर. हा अंदाज आहे, actual rate lender confirm करेल.",
    },
    "bt_no_saving": {
        "en-IN": "Honestly, at {current_rate}% you're already near the lower end of this product's band, so a transfer may not save much after fees.",
        "hi-IN": "सच कहूँ तो {current_rate}% पर आप पहले से इस product के कम rate के पास हैं, fees के बाद transfer से ज़्यादा बचत शायद न हो।",
        "kn-IN": "ನಿಜ ಹೇಳಬೇಕಂದ್ರೆ {current_rate}% ಅಂದ್ರೆ ನೀವು ಈಗಾಗಲೇ ಕಡಿಮೆ rate ಹತ್ತಿರ ಇದ್ದೀರಾ, fees ಆದ್ಮೇಲೆ transfer ಇಂದ ಜಾಸ್ತಿ ಉಳಿತಾಯ ಆಗದೇ ಇರಬಹುದು.",
        "gu-IN": "સાચું કહું તો {current_rate}% પર તમે પહેલેથી ઓછા rate ની નજીક છો, fees પછી transfer થી બહુ બચત કદાચ ન થાય.",
        "mr-IN": "खरं सांगायचं तर {current_rate}% वर तुम्ही आधीच कमी rate च्या जवळ आहात, fees नंतर transfer ने फारशी बचत होणार नाही कदाचित.",
    },
    "documents": {
        "en-IN": "You'd typically need {docs}. The specialist will confirm the exact list.",
        "hi-IN": "आम तौर पर {docs} चाहिए होते हैं। Exact list specialist confirm करेंगे।",
        "kn-IN": "ಸಾಮಾನ್ಯವಾಗಿ {docs} ಬೇಕಾಗುತ್ತೆ. ಸರಿಯಾದ list specialist confirm ಮಾಡ್ತಾರೆ.",
        "gu-IN": "સામાન્ય રીતે {docs} જોઈએ. ચોક્કસ list specialist confirm કરશે.",
        "mr-IN": "साधारणपणे {docs} लागतात. नेमकी list specialist confirm करतील.",
    },
    "rate_info": {
        "en-IN": "For this {product}, rates range from {rate_min}% to {rate_max}% a year, with a processing fee of up to {fee_pct}%.",
        "hi-IN": "इस {product} में rate {rate_min}% से {rate_max}% सालाना है, और processing fee {fee_pct}% तक।",
        "kn-IN": "ಈ {product} ನಲ್ಲಿ rate ವರ್ಷಕ್ಕೆ {rate_min}% ಇಂದ {rate_max}% ವರೆಗೆ, processing fee {fee_pct}% ವರೆಗೆ ಇದೆ.",
        "gu-IN": "આ {product} માં rate વાર્ષિક {rate_min}% થી {rate_max}% છે, અને processing fee {fee_pct}% સુધી.",
        "mr-IN": "या {product} मध्ये rate वर्षाला {rate_min}% ते {rate_max}% आहे, आणि processing fee {fee_pct}% पर्यंत.",
    },
    "clarify": {
        "en-IN": "Sorry, I didn't quite catch that. Could you say it once more?",
        "hi-IN": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। एक बार फिर बोलेंगे?",
        "kn-IN": "ಕ್ಷಮಿಸಿ, ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ಇನ್ನೊಂದ್ಸಲ ಹೇಳ್ತೀರಾ?",
        "gu-IN": "માફ કરજો, બરાબર સંભળાયું નહીં. ફરી એક વાર કહેશો?",
        "mr-IN": "माफ करा, नीट ऐकू आलं नाही. पुन्हा एकदा सांगाल का?",
    },
    "rephrase_simple": {
        "en-IN": "Let me put it simply: I can tell you the approximate EMI for the loan you need. How much do you need?",
        "hi-IN": "आसान शब्दों में: आपको जितना loan चाहिए, उसकी अंदाज़न EMI मैं बता सकती हूँ। कितना चाहिए?",
        "kn-IN": "ಸರಳವಾಗಿ ಹೇಳ್ತೀನಿ: ನಿಮಗೆ ಬೇಕಾದ loan ಗೆ ಅಂದಾಜು EMI ಎಷ್ಟು ಅಂತ ಹೇಳ್ತೀನಿ. ಎಷ್ಟು ಬೇಕು?",
        "gu-IN": "સરળ ભાષામાં: તમને જેટલી loan જોઈએ, તેનો અંદાજિત EMI હું કહી શકું. કેટલી જોઈએ?",
        "mr-IN": "सोप्या भाषेत: तुम्हाला हव्या असलेल्या loan चा अंदाजे EMI मी सांगू शकते. किती हवं आहे?",
    },
    "silence_prompt": {
        "en-IN": "Hello, are you still there?",
        "hi-IN": "हैलो, आप सुन पा रहे हैं?",
        "kn-IN": "ಹಲೋ, ಕೇಳಿಸ್ತಾ ಇದೆಯಾ?",
        "gu-IN": "હલો, સંભળાય છે?",
        "mr-IN": "हॅलो, ऐकू येतंय का?",
    },
    "silence_close": {
        "en-IN": "I can't hear you, so I'll end the call now. We'll try again at a better time. Thank you.",
        "hi-IN": "आवाज़ नहीं आ रही, इसलिए call ख़त्म कर रही हूँ। किसी और समय कोशिश करेंगे। धन्यवाद।",
        "kn-IN": "ಧ್ವನಿ ಕೇಳಿಸ್ತಿಲ್ಲ, call ಮುಗಿಸ್ತಾ ಇದ್ದೀನಿ. ಬೇರೆ ಸಮಯದಲ್ಲಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸ್ತೀವಿ. ಧನ್ಯವಾದ.",
        "gu-IN": "અવાજ નથી આવતો, એટલે call પૂરો કરું છું. બીજા સમયે ફરી પ્રયત્ન કરીશું. આભાર.",
        "mr-IN": "आवाज येत नाही, म्हणून call संपवतेय. दुसऱ्या वेळी पुन्हा प्रयत्न करू. धन्यवाद.",
    },
    "credential_warning": {
        "en-IN": "Please don't share OTPs, PINs or card details with anyone, including me. I've removed it from our records.",
        "hi-IN": "प्लीज़ OTP, PIN या card details किसी को भी मत बताइए, मुझे भी नहीं। मैंने उसे records से हटा दिया है।",
        "kn-IN": "ದಯವಿಟ್ಟು OTP, PIN ಅಥವಾ card details ಯಾರಿಗೂ ಹೇಳಬೇಡಿ, ನನಗೂ ಬೇಡ. ಅದನ್ನ records ಇಂದ ತೆಗೆದು ಹಾಕಿದ್ದೀನಿ.",
        "gu-IN": "મહેરબાની કરીને OTP, PIN કે card details કોઈને પણ ન કહેશો, મને પણ નહીં. મેં તે records માંથી કાઢી નાખ્યું છે.",
        "mr-IN": "कृपया OTP, PIN किंवा card details कोणालाही सांगू नका, मलाही नाही. मी ते records मधून काढून टाकलं आहे.",
    },
    "language_switch_ack": {
        "en-IN": "Sure, let's continue in English.",
        "hi-IN": "ज़रूर, हिंदी में बात करते हैं।",
        "kn-IN": "ಖಂಡಿತ, ಕನ್ನಡದಲ್ಲೇ ಮಾತಾಡೋಣ.",
        "gu-IN": "ચોક્કસ, ગુજરાતીમાં વાત કરીએ.",
        "mr-IN": "नक्कीच, मराठीत बोलूया.",
    },
    "permission_declined": {
        "en-IN": "No problem. Should I call back at a better time, or would you prefer no calls?",
        "hi-IN": "कोई बात नहीं। किसी और समय call करूँ, या आप calls नहीं चाहते?",
        "kn-IN": "ಪರವಾಗಿಲ್ಲ. ಬೇರೆ ಸಮಯಕ್ಕೆ call ಮಾಡ್ಲಾ, ಅಥವಾ calls ಬೇಡವಾ?",
        "gu-IN": "કોઈ વાંધો નહીં. બીજા સમયે call કરું, કે તમે calls નથી ઈચ્છતા?",
        "mr-IN": "हरकत नाही. दुसऱ्या वेळी call करू, की तुम्हाला calls नको आहेत?",
    },
    "closing": {
        "en-IN": "Thank you for your time. Have a great day.",
        "hi-IN": "आपके समय के लिए धन्यवाद। आपका दिन अच्छा रहे।",
        "kn-IN": "ನಿಮ್ಮ ಸಮಯಕ್ಕೆ ಧನ್ಯವಾದ. ಒಳ್ಳೆ ದಿನ ಆಗಲಿ.",
        "gu-IN": "તમારા સમય બદલ આભાર. તમારો દિવસ શુભ રહે.",
        "mr-IN": "वेळ दिल्याबद्दल धन्यवाद. तुमचा दिवस छान जावो.",
    },
    "recovery": {
        "en-IN": "Sorry, give me just a moment.",
        "hi-IN": "माफ़ कीजिए, बस एक पल दीजिए।",
        "kn-IN": "ಕ್ಷಮಿಸಿ, ಒಂದು ಕ್ಷಣ ಕೊಡಿ.",
        "gu-IN": "માફ કરજો, બસ એક ક્ષણ આપો.",
        "mr-IN": "माफ करा, एक क्षण द्या.",
    },
    "recovery_failed": {
        "en-IN": "I'm having a technical issue. I'll arrange a callback from a loan executive instead. Sorry about that.",
        "hi-IN": "मुझे कुछ technical दिक्कत आ रही है। मैं loan executive से callback arrange कर रही हूँ। माफ़ी चाहती हूँ।",
        "kn-IN": "ಸ್ವಲ್ಪ technical ತೊಂದರೆ ಆಗ್ತಿದೆ. loan executive ಇಂದ callback arrange ಮಾಡ್ತೀನಿ. ಕ್ಷಮಿಸಿ.",
        "gu-IN": "થોડી technical તકલીફ આવી રહી છે. હું loan executive તરફથી callback ગોઠવું છું. માફ કરશો.",
        "mr-IN": "थोडी technical अडचण येतेय. मी loan executive कडून callback arrange करतेय. माफ करा.",
    },
    "interest_yes": {
        "en-IN": "Great.",
        "hi-IN": "बढ़िया।",
        "kn-IN": "ಸೂಪರ್.",
        "gu-IN": "સરસ.",
        "mr-IN": "छान.",
    },
}

ACKS = {
    "en-IN": ["Okay.", "Got it.", "Right."],
    "hi-IN": ["अच्छा।", "ठीक है।", "जी।"],
    "kn-IN": ["ಸರಿ.", "ಓಕೆ.", "ಆಯ್ತು."],
    "gu-IN": ["સારું.", "બરાબર.", "હા."],
    "mr-IN": ["बरं.", "ठीक आहे.", "हो."],
}

PRODUCT_NAMES = {
    "personal_loan": {"en-IN": "personal loan", "hi-IN": "personal loan", "kn-IN": "personal loan", "gu-IN": "personal loan", "mr-IN": "personal loan"},
    "home_loan": {"en-IN": "home loan", "hi-IN": "home loan", "kn-IN": "home loan", "gu-IN": "home loan", "mr-IN": "home loan"},
    "business_loan": {"en-IN": "business loan", "hi-IN": "business loan", "kn-IN": "business loan", "gu-IN": "business loan", "mr-IN": "business loan"},
    "msme_loan": {"en-IN": "MSME loan", "hi-IN": "MSME loan", "kn-IN": "MSME loan", "gu-IN": "MSME loan", "mr-IN": "MSME loan"},
    "balance_transfer": {"en-IN": "home loan balance transfer", "hi-IN": "home loan balance transfer", "kn-IN": "home loan balance transfer", "gu-IN": "home loan balance transfer", "mr-IN": "home loan balance transfer"},
}

LANGUAGE_DISPLAY = {"en-IN": "English", "hi-IN": "हिंदी", "kn-IN": "ಕನ್ನಡ", "gu-IN": "ગુજરાતી", "mr-IN": "मराठी"}

WHEN_FORMAT = {
    "en-IN": "{day} at {time}",
    "hi-IN": "{day} {time} बजे",
    "kn-IN": "{day} {time} ಗಂಟೆಗೆ",
    "gu-IN": "{day} {time} વાગ્યે",
    "mr-IN": "{day} {time} वाजता",
}
PERIOD_WORDS = {
    "hi-IN": ("सुबह", "दोपहर", "शाम"),
    "kn-IN": ("ಬೆಳಿಗ್ಗೆ", "ಮಧ್ಯಾಹ್ನ", "ಸಂಜೆ"),
    "gu-IN": ("સવારે", "બપોરે", "સાંજે"),
    "mr-IN": ("सकाळी", "दुपारी", "संध्याकाळी"),
}
DAY_WORDS = {
    "en-IN": ("today", "tomorrow", "day after tomorrow"),
    "hi-IN": ("आज", "कल", "परसों"),
    "kn-IN": ("ಇವತ್ತು", "ನಾಳೆ", "ನಾಡಿದ್ದು"),
    "gu-IN": ("આજે", "કાલે", "પરમદિવસે"),
    "mr-IN": ("आज", "उद्या", "परवा"),
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def render(key: str, language: str, **kw: Any) -> str:
    table = R[key]
    template = table.get(language) or table["en-IN"]
    return " ".join(template.format_map(_SafeDict(**kw)).split())


def product_label(code: str, language: str, fallback: str) -> str:
    return PRODUCT_NAMES.get(code, {}).get(language, fallback)
