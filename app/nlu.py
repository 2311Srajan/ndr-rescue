"""Understanding one customer message.

Rules run first: they are free, fast and predictable for the common phrasings in
English, Hinglish, Hindi and Tamil. When they find nothing useful, the agent can ask the
LLM (see llm.py) with PII masked. The output of both is the same `Parse` structure.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")
SCRIPTS = [  # (language, unicode block) for the scripts we reply in
    ("ta", re.compile(r"[\u0B80-\u0BFF]")), ("bn", re.compile(r"[\u0980-\u09FF]")),
    ("te", re.compile(r"[\u0C00-\u0C7F]")), ("kn", re.compile(r"[\u0C80-\u0CFF]")),
    ("ml", re.compile(r"[\u0D00-\u0D7F]")), ("gu", re.compile(r"[\u0A80-\u0AFF]")),
    ("pa", re.compile(r"[\u0A00-\u0A7F]")), ("or", re.compile(r"[\u0B00-\u0B7F]")),
    ("hi", re.compile(r"[\u0900-\u097F]")),
]
# Marathi shares Devanagari with Hindi: tell them apart by common Marathi words.
MARATHI_MARKERS = {"आहे", "आहेत", "नाही", "नको", "उद्या", "परवा", "सकाळी", "दुपारी", "संध्याकाळी",
                   "माझा", "माझी", "माझे", "तुमच्या", "तुमचा", "तुमची", "करा", "पाठवा", "या", "हवे",
                   "होय", "बरोबर", "पत्ता", "झाले", "कोणी", "आले", "सांगा", "कळवा", "मला", "तुम्हाला", "आम्ही"}
HINDI_MARKERS = {"है", "हैं", "नहीं", "कल", "परसों", "सुबह", "शाम", "मेरा", "मेरी", "आप", "कीजिए", "भेजिए",
                 "चाहिए", "हाँ", "हां", "था", "थी", "पता", "मुझे", "हम", "आपके", "आपका"}

HINGLISH_WORDS = {
    "hai", "haan", "nahi", "kal", "parso", "aaj", "subah", "shaam", "dopahar", "mein",
    "kya", "karo", "shukriya", "dhanyavaad", "hamari", "aapki", "aapka", "aapko", "kripya", "zaroor", "madad", "kar", "karta", "bhej", "bhejo", "tha", "thi", "ghar", "galat", "paas",
    "chahiye", "theek", "sahi", "toh", "lunga", "jao", "wapas",
    "kaun", "batao", "accha", "baar", "kyun", "bhaiya", "maine", "abhi", "band",
    "tum", "bekaar", "dimaag", "khao", "pehle", "phir", "nhi", "kyu", "ji", "aap",
    "kisi", "insaan", "baat", "karao", "karna", "mera", "meri", "mere", "mujhe", "koi", "aaya", "aayega",
    "lekin", "kab", "kahan", "raha", "rahi", "gaya", "liye", "yaar", "bhai", "kuch", "wala", "dena", "lena",
    "ko", "ke", "ka", "baad", "dobara", "budhwar", "guruvar", "somvar", "mangalwar", "shukrawar", "shaniwar", "ravivar",
    "hua", "hoga", "bolo", "matlab", "chalega", "milega", "wajah",
}


TANGLISH_WORDS = {"pannalama", "pannunga", "pannuren", "konduvaanga", "konduvanga", "seri",
                  "naalai", "nalai", "nalaiku", "nalaikku", "naalaiku", "marunaal", "maruna",
                  "indru", "inniki", "inaiku", "kaalai", "kalaila", "kaalaila", "madhiyam",
                  "mathiyam", "maalai", "saayangaalam", "sayangalam", "saayangalam", "vaanga",
                  "vanga", "kondu", "venam", "vendam", "vendaam", "sari", "aama", "aamam",
                  "illa", "illai", "panam", "kattalama", "anuppunga", "romba", "neenga"}


def detect_language(text: str) -> Optional[str]:
    """Returns 'ta', 'hi', 'hinglish', 'en', or None when the text gives no signal."""
    counts = [(len(rx.findall(text)), lang) for lang, rx in SCRIPTS]
    best = max(counts)
    if best[0]:
        if best[1] == "hi":
            words = set(re.findall(r"[\u0900-\u097F]+", text))
            if len(words & MARATHI_MARKERS) > len(words & HINDI_MARKERS):
                return "mr"
        return best[1]
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if not words:
        return None
    if words == ["stop"]:
        return None
    if sum(w in TANGLISH_WORDS for w in words) >= 1 and not any(w in HINGLISH_WORDS for w in words):
        return "ta"
    hits = sum(w in HINGLISH_WORDS for w in words)
    if hits >= 2 or (hits >= 1 and len(words) <= 3):
        return "hinglish"
    return "en"


# ---------- keyword tables (lower-cased substrings) ----------
STOP_WORDS = ['remove my number', 'delete my number', 'take me off', 'message na bhej', 'msg mat', 'संदेश न भेज',
        "মেসেজ পাঠাবেন না", "మెసేజ్ పంపవద్దు", "ಸಂದೇಶ ಕಳುಹಿಸಬೇಡಿ", "സന്ദേശം അയയ്ക്കരുത്", "મેસેજ ન મોકલો", "stop", "unsubscribe", "messages band", "message band", "band karo ye message",
              "mat bhejo message", "message mat bhejo", "msg mat bhejo", "sms mat bhejo", "don't message", "dont message", "do not message",
              "stop messaging", "no more messages", "stop texting", "mujhe message mat", "message mat", "message band", "bhejna band",
              "मैसेज मत", "मैसेज बंद", "संदेश मत", "அனுப்ப வேண்டாம்", "நிறுத்து"]
ABUSE = ['bewakoof', 'bewkoof', 'bevkoof', 'bewaqoof', 'बेवकूफ', 'clowns', 'rubbish company', 'garbage company', 'gadhe', 'गधे',
        'frauds', 'thieves', 'fraud company', 'fraud log', 'cheaters', 'scammers', 'chor', 'saali', 'nikamma', 'nikamme', 'निकम्म', 'चोर',
        "ফালতু", "বাজে সার্ভিস", "పనికిరాని", "ಪ್ರಯೋಜನವಿಲ್ಲ", "ಕಿರಿಕಿರಿ", "ഉപയോഗമില്ലാത്ത", "ശല്യം", "નકામા", "હેરાન", "fuck", "f off", "shut up", "bastard", "harami", "saala", "saale", "kutte", "bc ", "mc ", "idiot", "moron", "pathetic", "dumb", "chutiya", "gadha", "ullu", "useless", "stupid", "go to hell", "worst company", "bloody", "nonsense",
         "pagal", "bekaar", "bakwas", "dimaag mat", "chutiya", "kamina", "ullu",
         "बेकार", "पागल", "बकवास", "परेशान मत", "बेवकूफ",
         "பயனற்ற", "தொல்லை", "முட்டாள்"]
DISCOUNT = ["सूट", "ਛੋਟ", "ਰਿਫੰਡ", "ରିହାତି", "ରିଫଣ୍ଡ", "ছাড়", "ডিসকাউন্ট", "রিফান্ড", "డిస్కౌంట్", "రీఫండ్", "తగ్గింపు", "ರಿಯಾಯಿತಿ", "ಡಿಸ್ಕೌಂಟ್", "ರೀಫಂಡ್", "ഡിസ്കൗണ്ട്", "റീഫണ്ട്", "കിഴിവ്", "ડિસ્કાઉન્ટ", "રિફંડ", "છૂટ", "discount", "refund", "money back", "paisa wapas", "paise wapas", "paisa vapas", "% off", "cashback", "free delivery", "offer", "chhoot",
            "छूट", "रिफंड", "डिस्काउंट", "पैसे वापस", "தள்ளுபடி", "பணம் திரும்ப", "ரீஃபண்ட்"]
NOT_ORDERED = ['not my order', 'no idea about this parcel', 'no idea about this order', "don't know about this parcel", "don't know about this order",
        "haven't ordered", 'havent ordered', 'have not ordered', "isn't mine", 'not mine', 'order nahi ki', 'order nhi ki', 'order kiya hi nahi', 'mera order nahi', 'ஆர்டர் பண்ணல', 'ஆர்டர் பண்ணவில்லை', 'ஆர்டர் செய்யல',
        "ऑर्डर केली नाही", "ऑर्डर केले नाही", "ਆਰਡਰ ਨਹੀਂ ਕੀਤਾ", "ଅର୍ଡର କରିନାହିଁ", "ଅର୍ଡର କରିନି", "অর্ডার করিনি", "ఆర్డర్ చేయలేదు", "ಆರ್ಡರ್ ಮಾಡಿಲ್ಲ", "ഓർഡർ ചെയ്തിട്ടില്ല", "ഓർഡർ ചെയ്തില്ല", "ઓર્ડર નથી કર્યો", "ઓર્ડર કર્યો નથી", "never ordered", "not ordered", "didn't order", "did not order",
               "order hi nahi", "order nahi kiya", "maine order nahi",
               "ऑर्डर नहीं किया", "ऑर्डर नहीं", "ஆர்டர் செய்யவில்லை"]
DONT_WANT = ['already bought', 'already got it from', 'no longer required', 'रहने दीजिए', 'return to seller', 'return to sender', 'nahi lena', 'nhi lena', 'नहीं लेना', 'लौटा दो', 'लौटा दीजिए', 'வேணாம்', 'திருப்பி எடு',
        'not interested', 'take it back', 'take back', 'no longer need', 'no longer want', "don't need", 'dont need', 'do not need', 'zaroorat nahi', 'zarurat nahi', 'jarurat nahi', 'jaroorat nahi', 'ज़रूरत नहीं', 'जरूरत नहीं',
        "नको", "परत पाठवा", "ਨਹੀਂ ਚਾਹੀਦਾ", "ਵਾਪਸ ਭੇਜ", "ଦରକାର ନାହିଁ", "ଫେରାଇ ନିଅ", "ଫେରାଇଦିଅ", "চাই না", "লাগবে না", "ফেরত", "వద్దు", "అక్కర్లేదు", "తిరిగి పంపండి", "ಬೇಡ", "ಹಿಂತಿರುಗಿಸಿ", "വേണ്ട", "തിരികെ അയയ്ക്കൂ", "નથી જોઈતું", "નથી જોઈતો", "પાછું મોકલો", "પાછો મોકલો", "by mistake", "send it back", "send back", "return kar", "galti se", "venam",
             "vendam", "vendaam", "don't want", "do not want", "dont want", "return it", "cancel",
             "nahi chahiye", "wapas le", "nhi chahiye",
             "नहीं चाहिए", "वापस ले", "रद्द",
             "வேண்டாம்", "திருப்பி அனுப்", "ரத்து"]
PREPAID = ["പണമടയ്ക്ക", 'bank transfer', 'bank app', 'pay from my phone', 'phone se de', 'phone se kar', 'phone se bhej',
        'mobile se de', 'mobile se kar', 'mobile se bhej', 'mobile se pay', 'phone se pay',
        'मोबाइल से भेज', 'मोबाइल से दे', 'मोबाइल से कर', 'मोबाइल से चुका', 'फोन से भेज', 'फ़ोन से भेज', 'फोन से कर', 'फ़ोन से कर',
        'scanner', 'pay in advance', 'paid in advance', 'payment be made in advance', 'advance payment',
        'pay digitally', 'digital payment', 'digitally', 'scan and pay', 'scan karke', 'google pay', 'link bhej', 'payment ka link', 'phone pe kar', 'phone pe se', 'यूपीआई', 'लिंक भेज', 'ಯುಪಿಐ',
        "ਆਨਲਾਈਨ", "ଅନଲାଇନ", "অনলাইন", "అన్\u200cలైన్", "ఆన్\u200cలైన్", "ಆನ್\u200cಲೈನ್", "ഓൺലൈൻ", "ઓનલાઇન", "ઓનલાઈન", "qr code", "qr", "online", "pay via", "pay through", "pay using", "pay by card", "by card", "pay by upi", "net banking", "netbanking", "pay online", "online pay", "upi", "payment link", "pay now", "prepaid",
           "gpay", "phonepe", "paytm", "card se", "online payment",
           "ऑनलाइन", "भुगतान", "யுபிஐ", "ஆன்லைனில்", "ஆன்லைன்"]
NO_CASH = ["cash khatam", "paise khatam", "कैश नहीं", "টাকা নেই", "డబ్బు లేదు", "ಹಣ ಇಲ್ಲ", "പണമില്ല", "പണം ഇല്ല", "પૈસા નથી", "no cash", "did not have cash", "didn't have cash", "cash nahi", "paise nahi",
           "नकद नहीं", "पैसे नहीं", "பணம் இல்லை"]
YES = ['that works', 'works for me', 'absolutely', 'bilkul', 'bilkool', 'pakka', 'definitely', 'of course', 'sounds good', 'great', 'exactly', 'go ahead', 'thik', 'बिल्कुल', 'पक्का', 'ಸರಿ',
        "y", "yup", "yeah", "aamaa", "aama", "aamam", "seri", "sari", "हो", "होय", "बरोबर", "ठीक आहे", "ਹਾਂ", "ਠੀਕ ਹੈ", "ਸਹੀ", "ହଁ", "ଠିକ୍", "ଠିକ ଅଛି", "হ্যাঁ", "হাঁ", "ঠিক আছে", "ঠিক", "అవును", "సరే", "ఓకే", "ಹೌದು", "ಸರಿ", "ಓಕೆ", "അതെ", "ശരി", "ഓക്കേ", "હા", "બરાબર", "ઓકે", "yep", "yup", "yeah", "ya", "yah", "okk", "k", "done", "confirmed", "perfect", "fine",
       "👍", "sari", "aama", "aamam", "ஆமா", "ஆமாம்", "जी", "हां", "yes", "correct", "right", "ok", "okay", "sure", "confirm", "haan", "ha ", "sahi",
       "theek", "ji", "हाँ", "हां", "सही", "ठीक", "ஆம்", "சரி", "ஓகே"]
NO = ["नाही", "ਨਹੀਂ", "ନା", "ନାହିଁ", "না", "కాదు", "లేదు", "ಇಲ್ಲ", "ഇല്ല", "ના", "illa", "illai", "no", "nope", "nah", "not correct", "incorrect", "wrong", "galat", "nahi", "nahin", "नहीं", "गलत", "இல்லை", "தவறு"]

# Longest phrases first so "day after tomorrow" wins over "tomorrow".
DAY_PHRASES = [
    ("kl", 1), ("ನಾಡಿದ್ದು", 2), ("tonight", 0), ("tonite", 0), ("this evening", 0), ("this morning", 0), ("this afternoon", 0),
    ("day after tomorrow", 2), ("day after", 2), ("நாளை மறுநாள்", 2), ("parson", 2),
    ("parso", 2), ("परसों", 2), ("tomorrow", 1), ("kal", 1), ("कल", 1), ("நாளை", 1),
    ("today", 0), ("aaj", 0), ("आज", 0), ("இன்று", 0),
    ("उद्या", 1), ("परवा", 2), ("ਪਰਸੋਂ", 2), ("ਕੱਲ੍ਹ", 1), ("ਕੱਲ", 1), ("ਅੱਜ", 0),
    ("ପଅରଦିନ", 2), ("କାଲି", 1), ("ଆଜି", 0),
    ("পরশু", 2), ("আগামীকাল", 1), ("কাল", 1), ("আজ", 0),
    ("ఎల్లుండి", 2), ("రేపు", 1), ("ఈరోజు", 0), ("ఈ రోజు", 0),
    ("ನಾಳಿದ್ದು", 2), ("ನಾಳೆ", 1), ("ಇಂದು", 0), ("ಈವತ್ತು", 0),
    ("മറ്റന്നാൾ", 2), ("നാളെ", 1), ("ഇന്ന്", 0),
    ("પરમદિવસે", 2), ("પરમ દિવસે", 2), ("કાલે", 1), ("આવતીકાલે", 1), ("આજે", 0),
    ("tmrw", 1), ("tmr", 1), ("tomo", 1), ("tomorow", 1), ("tommorow", 1), ("2moro", 1),
    ("naalai marunaal", 2), ("nalai marunaal", 2), ("marunaal", 2), ("naalaiku", 1), ("nalaiku", 1),
    ("nalaikku", 1), ("naalai", 1), ("nalai", 1), ("indru", 0), ("inniki", 0), ("inaiku", 0),
]
SLOT_PHRASES = [
    ("subha", "morning"), ("office ke baad", "evening"), ("ऑफिस के बाद", "evening"), ("ऑफ़िस के बाद", "evening"), ("சாயங்கால", "evening"), ("சாயந்தர", "evening"), ("after office", "evening"),
    ("after lunch", "afternoon"), ("before lunch", "morning"), ("before noon", "morning"),
    ("tonight", "evening"), ("tonite", "evening"),
    ("savere", "morning"), ("sawere", "morning"), ("सवेरे", "morning"),
    ("morning", "morning"), ("subah", "morning"), ("सुबह", "morning"), ("காலை", "morning"),
    ("afternoon", "afternoon"), ("noon", "afternoon"), ("dopahar", "afternoon"),
    ("दोपहर", "afternoon"), ("மதியம்", "afternoon"),
    ("evening", "evening"), ("shaam", "evening"), ("sham", "evening"), ("शाम", "evening"),
    ("மாலை", "evening"), ("night", "evening"), ("raat", "evening"),
    ("सकाळी", "morning"), ("दुपारी", "afternoon"), ("संध्याकाळी", "evening"), ("संध्याकाळ", "evening"),
    ("ਸਵੇਰ", "morning"), ("ਦੁਪਹਿਰ", "afternoon"), ("ਸ਼ਾਮ", "evening"),
    ("ସକାଳ", "morning"), ("ମଧ୍ୟାହ୍ନ", "afternoon"), ("ଦିପହର", "afternoon"), ("ସନ୍ଧ୍ୟା", "evening"),
    ("সকাল", "morning"), ("দুপুর", "afternoon"), ("সন্ধ্যা", "evening"), ("বিকেল", "evening"),
    ("ఉదయం", "morning"), ("మధ్యాహ్నం", "afternoon"), ("సాయంత్రం", "evening"),
    ("ಬೆಳಿಗ್ಗೆ", "morning"), ("ಬೆಳಗ್ಗೆ", "morning"), ("ಮಧ್ಯಾಹ್ನ", "afternoon"), ("ಸಂಜೆ", "evening"),
    ("രാവിലെ", "morning"), ("ഉച്ച", "afternoon"), ("വൈകുന്നേരം", "evening"), ("വൈകിട്ട്", "evening"),
    ("સવાર", "morning"), ("બપોર", "afternoon"), ("સાંજ", "evening"),
    ("kaalai", "morning"), ("kalaila", "morning"), ("kaalaila", "morning"), ("madhiyam", "afternoon"),
    # meal times and working hours
    ("breakfast", "morning"), ("nashta", "morning"), ("nashte", "morning"), ("naashta", "morning"),
    ("नाश्त", "morning"), ("dawn", "morning"), ("lunch", "afternoon"), ("लंच", "afternoon"),
    ("dinner", "evening"), ("डिनर", "evening"), ("sunset", "evening"), ("after work", "evening"),
    ("back from work", "evening"), ("home from work", "evening"), ("finish work", "evening"),
    ("office se aa", "evening"), ("office se aane", "evening"), ("office se laut", "evening"),
    ("office se chhut", "evening"), ("ऑफिस से आ", "evening"), ("ऑफिस से लौट", "evening"),
    ("दफ्तर से आ", "evening"), ("दफ्तर से लौट", "evening"),
    ("evng", "evening"), ("eveng", "evening"), ("evning", "evening"), ("eve", "evening"),
    ("mrng", "morning"), ("morng", "morning"), ("mrning", "morning"), ("aftn", "afternoon"),
    ("noon", "afternoon"),
    ("mathiyam", "afternoon"), ("saayangaalam", "evening"), ("sayangalam", "evening"),
    ("saayangalam", "evening"), ("maalai", "evening"),
]
WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
            "saturday": 5, "sunday": 6, "somvar": 0, "mangalvar": 1, "budhvar": 2,
            "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6,
            "somwar": 0, "mangalwar": 1, "budhwar": 2, "guruwar": 3, "brihaspativar": 3,
            "shukrawar": 4, "shaniwar": 5, "raviwar": 6, "itwar": 6,
            "tue": 1, "tues": 1, "wed": 2, "weds": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4,
            "सोमवार": 0, "मंगलवार": 1, "बुधवार": 2, "गुरुवार": 3, "शुक्रवार": 4,
            "शनिवार": 5, "रविवार": 6, "திங்கள்": 0, "செவ்வாய்": 1, "புதன்": 2,
            "வியாழன்": 3, "வெள்ளி": 4, "சனி": 5, "ஞாயிறு": 6}

# Customer wants a person (any language).
HUMAN = ["कोणाशी तरी बोल", "माणसाशी बोल", "ਕਿਸੇ ਨਾਲ ਗੱਲ", "ਕਿਸੇ ਬੰਦੇ ਨਾਲ", "କାହା ସହ କଥା", "ମଣିଷ ସହ", "talk to a person", "talk to someone", "talk to a human", "real person", "human", "agent",
         "customer care", "customer support", "support team", "call me", "manager", "executive",
         "kisi se baat", "insaan se baat", "insan se baat", "customer care se baat", "call karo",
         "किसी से बात", "इंसान से बात", "कस्टमर केयर", "मुझे कॉल", "மனிதரிடம்", "யாரிடமாவது பேச",
         "வாடிக்கையாளர் சேவை", "என்னை அழையுங்கள்", "কারও সাথে কথা", "মানুষের সাথে", "কাস্টমার কেয়ার",
         "ఎవరితోనైనా మాట్లాడ", "మనిషితో", "కస్టమర్ కేర్", "ಯಾರಾದರೂ ಜೊತೆ ಮಾತನಾಡ", "ಮನುಷ್ಯರ ಜೊತೆ",
         "ಕಸ್ಟಮರ್ ಕೇರ್", "ആരോടെങ്കിലും സംസാരി", "മനുഷ്യനോട്", "കസ്റ്റമർ കെയർ", "કોઈની સાથે વાત",
         "માણસ સાથે", "કસ્ટમર કેર"]
# Problems outside the four fixes the bot can make: these go to the desk.
ISSUES = {
    "fake_attempt": ["कोणी आले नाही", "ਕੋਈ ਨਹੀਂ ਆਇਆ", "କେହି ଆସିନଥିଲେ", "କେହି ଆସିନି", "nobody came", "no one came", "never came", "didn't come", "did not come",
                     "i was home", "i was at home", "koi nahi aaya", "koi aaya hi nahi", "ghar pe hi tha",
                     "ghar par hi tha", "कोई नहीं आया", "कोई आया ही नहीं", "घर पर ही था", "யாரும் வரவில்லை",
                     "நான் வீட்டில் தான் இருந்தேன்", "কেউ আসেনি", "ఎవరూ రాలేదు", "ಯಾರೂ ಬರಲಿಲ್ಲ",
                     "ആരും വന്നില്ല", "કોઈ આવ્યું નહીં", "કોઈ આવ્યું નથી"],
    "damaged": ["damaged", "broken", "torn", "leaking", "toota", "tuta hua", "टूटा", "खराब", "உடைந்த",
                "சேதமடைந்த", "ভাঙা", "పగిలిన", "ಒಡೆದ", "പൊട്ടിയ", "તૂટેલ"],
    "wrong_item": ["wrong item", "wrong product", "wrong order", "galat item", "galat saman", "गलत सामान",
                   "गलत प्रोडक्ट", "தவறான பொருள்", "ভুল জিনিস", "తప్పు వస్తువు", "ತಪ್ಪು ವಸ್ತು",
                   "തെറ്റായ സാധനം", "ખોટી વસ્તુ"],
    "missing": ["empty box", "box was empty", "khali box", "khali dabba", "dabba khali", "box khali", "खाली डिब्बा", "डिब्बा खाली", "not received", "never received", "missing", "lost my", "nahi mila",
                "नहीं मिला", "கிடைக்கவில்லை", "পাইনি", "అందలేదు",
                "ಸಿಕ್ಕಿಲ್ಲ", "കിട്ടിയില്ല", "મળ્યું નથી"],
    "courier_behaviour": ["rude", "misbehave", "misbehaved", "abusive delivery", "badtameez", "badtameezi",
                          "बदतमीज", "बदतमीज़ी", "தகாத", "অভদ্র", "దురుసు", "ಅಸಭ್ಯ", "മോശമായി പെരുമാറി", "ઉદ્ધત"],
    "payment_issue": ["deducted", "debited", "charged twice", "double charged", "paise kat", "paisa kat",
                      "पैसे कट", "பணம் கழிக்கப்பட்டது", "টাকা কেটে", "డబ్బు కట్", "ಹಣ ಕಡಿತ", "പണം പോയി", "પૈસા કપાયા"],
    "complaint": ["complaint", "complain", "shikayat", "शिकायत", "புகார்", "অভিযোগ", "ఫిర్యాదు", "ದೂರು",
                  "പരാതി", "ફરિયાદ"],
}

DELIVERY_WORDS = ["या", "पाठवा", "द्या", "हवे", "ਆ ਜਾਓ", "ਆਓ", "ਭੇਜੋ", "ਚਾਹੀਦਾ", "ଆସନ୍ତୁ", "ପଠାନ୍ତୁ", "ଦରକାର", "আসুন", "পাঠান", "দিন", "চাই", "দেবেন", "రండి", "తీసుకురండి", "పంపండి", "కావాలి", "ಬನ್ನಿ", "ತನ್ನಿ", "ಕಳುಹಿಸಿ", "ಬೇಕು", "വരൂ", "കൊണ്ടുവരൂ", "അയയ്ക്കൂ", "വേണം", "આવજો", "આવો", "મોકલો", "જોઈએ", "vaanga", "vanga", "kondu", "anuppunga", "வாங்க", "கொண்டு", "home", "available", "free", "ghar pe", "ghar par", "aana", "aaiye", "mil jaunga",
                  "घर पर", "வீட்டில்", "deliver", "come", "send", "bhej", "aa jao", "aana", "chahiye", "want it",
                  "works", "theek", "आ जाइए", "भेज", "चाहिए", "வாருங்கள்", "அனுப்ப", "வேண்டும்"]
OFFTOPIC = ["ম্যাচ", "మ్యాచ్", "ಮ್ಯಾಚ್", "മാച്ച്", "મેચ", "match", "cricket", "score", "recommend", "weather", "movie", "joke", "phone batao",
            "accha phone", "good phone", "मैच", "जीता", "मौसम", "மேட்ச்", "ஜெயித்த", "வானிலை"]

ADDRESS_HINTS = ["ਪਤਾ", "ਪਿਨਕੋਡ", "ଠିକଣା", "ପିନକୋଡ", "ঠিকানা", "পিনকোড", "చిరునామా", "పిన్‌కోడ్", "ವಿಳಾಸ", "ಪಿನ್‌ಕೋಡ್", "വിലാസം", "പിൻകോഡ്", "સરનામું", "પિનકોડ","address", "pata", "पता", "முகவரி", "house no", "flat", "plot", "house",
                 "ghar ka number", "pincode", "pin ", "पिनकोड", "பின்கோடு", "sector", "lane",
                 "landmark", "door ", "ghar no"]
LANDMARK_PATTERNS = [
    re.compile(r"\b(?:next to|beside|in front of|adjacent to)\s+([^,]+?)(?:,|$)", re.I),
    re.compile(r"landmark(?:\s+is|\s+hai)?[:\s]+([^,]+?)(?:,|$)", re.I),
    re.compile(r"\bnear\s+([^,]+?)(?:,|$)", re.I),
    re.compile(r"([^,]+?)\s*(?:ke paas|ke pass|ke saamne|ke samne|ke samane|के पास|के सामने|அருகில்|-এর কাছে|এর কাছে| কাছে| जवळ| ਨੇੜੇ| ਕੋਲ| ପାଖରେ| దగ్గర| ಹತ್ತಿರ| സമീപം| അടുത്ത്| પાસે)", re.I),
    re.compile(r"\b(?:opposite|opp\.?)\s+([^,]+?)(?:,|$)", re.I),
    re.compile(r"\bbehind\s+([^,]+?)(?:,|$)", re.I),
]
# "post 6", "by 7", "7 ke baad", "2 ke aaspaas", "6 tak": a number that ends its clause is a time
TIME_ONLY = re.compile(r"(?<![a-z])(?:after|post|by|till|until|around|before)\s+\d{1,2}(?![\w/-])(?=\s*(?:[.!?,]|$))"
                       r"|(?<![\w-])\d{1,2}\s*tak(?![a-z])"
                       r"|(?<![\w-])\d{1,2}\s*(?:ke baad|ke aas ?paas|baje|tak|se pehle|के बाद|बजे|தாண்டி|மணி)"
                       r"(?=\s*(?:[.!?,]|$|ke|tak|aa|de|hi|के|तक))", re.I)
PIN_RE = re.compile(r"(?<!\d)(\d{5,7})(?!\d)")


@dataclass
class Parse:
    language: Optional[str] = None
    intents: set = field(default_factory=set)   # stop, abuse, discount, not_ordered,
    # dont_want, prepaid, no_cash, yes, no, reschedule, address, offtopic
    issue: Optional[str] = None
    day_offset: Optional[int] = None
    weekday: Optional[int] = None
    month_day: Optional[tuple] = None  # (month or None, day), e.g. "23rd december", "24 tarikh"
    slot: Optional[str] = None
    line1: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    address_like: bool = False  # looks like it holds an address: must not reach the LLM
    affirms: bool = False  # starts with a clear yes, e.g. "haan bhejo link"
    source: str = "rules"

    def has(self, *names: str) -> bool:
        return any(n in self.intents for n in names)


_INDIC = "\u0900-\u0DFF"  # Devanagari ... Malayalam (letters and vowel signs)


def _contains(text: str, words) -> bool:
    for w in words:
        w = w.lower()
        if re.fullmatch(r"[a-z% ]+", w.strip()) and len(w.strip()) <= 4:
            if re.search(r"(?<![a-z])" + re.escape(w.strip()) + r"(?![a-z])", text):
                return True
        elif not w.isascii() and re.match(f"[{_INDIC}]", w):
            # native-script keyword: must start a word (endings like -க்கு / -য় are fine),
            # so Marathi "नको" is not found inside Hindi "पिनकोड"
            if re.search(f"(?<![{_INDIC}])" + re.escape(w), text):
                return True
        elif w in text:
            return True
    return False


def _ascii_digits(text: str) -> str:
    """Native digits (০-৯, ०-९, ௦-௯, ...) to 0-9, so pincodes and times parse the same way."""
    out = []
    for ch in text:
        if ch.isdigit() and not ("0" <= ch <= "9"):
            try:
                out.append(str(unicodedata.digit(ch)))
                continue
            except ValueError:
                pass
        out.append(ch)
    return "".join(out)


# A yes-word next to one of these is not a yes ("that's not right", "ठीक नहीं है"). Writing to
# the TMS on a misread yes is the worst mistake we can make, so negation always wins.
NEGATION = re.compile(r"(?<![a-z])(?:not|no|nope|nah|never|don'?t|isn'?t|doesn'?t|can'?t|won'?t|incorrect"
                      r"|wrong|nahi|nahin|nhi|nai|mat|galat|illa|illai|unsure)(?![a-z])"
                      r"|नहीं|मत|ग़?लत|नाही|नको|ਨਹੀਂ|ନାହିଁ|ନୁହେଁ|না(?![\u0980-\u09ff])|নয়|ভুল|కాదు|లేదు|తప్పు|ಅಲ್ಲ|ಇಲ್ಲ|ತಪ್ಪು"
                      r"|അല്ല|ഇല്ല|തെറ്റ|નથી|નહીં|ખોટ|இல்லை|தவறு|வேண்டாம்")
NO_PROBLEM = re.compile(r"(?<![a-z])(?:no (?:problem|issues?|worries)|why not"
                        r"|(?:koi )?(?:dikkat|problem|baat) nah?i)(?![a-z])")
# "ok who are you?" / "yes but..." is not a clear yes either: ask again instead of writing.
UNCLEAR_YES = re.compile(r"(?<![a-z])(?:who|what|why|when|where|how|which|but|lekin|maybe|kaun|kyun|kyu|kab"
                         r"|kahan|shayad)(?![a-z])|लेकिन|शायद|कौन|क्यों|ஆனால்")
# Opt-out is a legal rule, so match the shape of the request, not a list of sentences:
# a "stop / don't / never / mat / band" word close to a "message / text / contact" word.
_MSG = r"(?:messag\w*|msgs?|texts?|texting|sms|whatsapp\w*|contact\w*|spam\w*)"
OPT_OUT = re.compile(rf"(?<![a-z])(?:stop|don'?t|do not|never|quit)\s+(?:\w+\s+){{0,2}}{_MSG}(?![a-z])"
                     rf"|(?<![a-z])stop sending(?![a-z])"
                     rf"|(?<![a-z]){_MSG}\s+(?:\w+\s+){{0,2}}(?:mat|band|na)(?![a-z])"
                     rf"|(?<![a-z])(?:mat|band)\s+(?:\w+\s+){{0,2}}{_MSG}(?![a-z])")
# "I didn't get your message, don't text the courier" style sentences about somebody else.
OPT_OUT_NOT = re.compile(r"(?<![a-z])(?:courier|delivery (?:boy|guy|man)|driver)(?![a-z])")
SEND_LINK = re.compile(r"(?<![a-z])(?:send|share|give|bhej\w*|de do|dedo)\s+(?:\w+\s+){0,3}(?:link|qr)(?![a-z])"
                       r"|(?<![a-z])(?:link|qr)\s+(?:\w+\s+){0,2}(?:send|share|bhej\w*|de do|dedo)(?![a-z])")
DONT_DELIVER = re.compile(r"(?<![a-z])(?:don'?t|do not)\s+(?:deliver|send it|bring)(?![a-z])")
# "not today, tomorrow evening": the refused day must not win over the asked one.
NOT_TODAY = re.compile(r"(?<![a-z])(?:not today|today is not possible|aaj nah?i|aaj nhi)(?![a-z])|आज नहीं|இன்று வேண்டாம்")
MONTHS = {m: i for i, ms in enumerate((("jan", "january"), ("feb", "february"), ("mar", "march"),
          ("apr", "april"), ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
          ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"), ("dec", "december")), 1)
          for m in ms}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_DM = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({_MON})(?![a-z])")
DATE_MD = re.compile(rf"(?<![a-z])({_MON})\s*(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)")
DATE_D = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th|\s*(?:tarikh|tareekh|तारीख))(?![a-z])")
_NUM = {"one": 1, "two": 2, "three": 3, "ek": 1, "do": 2, "teen": 3, "एक": 1, "दो": 2, "तीन": 3}
_N = r"(\d|" + "|".join(_NUM) + ")"
_ORDER = r"(?:order|parcel|package|packet|delivery|courier|shipment|saman|item)"
STATUS = re.compile(
    rf"(?<![a-z])(?:where(?:'?s| is| are)\s+(?:my |the |our )?{_ORDER}|track(?:ing)?(?![a-z])"
    rf"|{_ORDER}\s+(?:ka |ki )?(?:kahan?|kidhar|status)(?![a-z])|(?:kahan?|kidhar)\s+(?:hai\s+)?(?:mera |meri )?{_ORDER}"
    rf"|kab (?:tak )?(?:aa?yega|aaega|aa?yegi|milega|milegi|pahunchega)|status(?![a-z])"
    rf"|when (?:will|is) (?:it|my {_ORDER}|the {_ORDER}) (?:come|coming|arriv\w*|reach|be delivered|get here))"
    r"|कहाँ है|कहां है|कब आएगा|कब मिलेगा|स्टेटस|कुठे आहे|कधी येईल|எங்கே|எப்போது வரும்|எப்ப வரும்|কোথায়|কোথায়|কবে আসবে"
    r"|ఎక్కడ|ఎప్పుడు వస్తుంది|ಎಲ್ಲಿದೆ|ಯಾವಾಗ ಬರುತ್ತದೆ|എവിടെ|എപ്പോൾ വരും|ક્યાં છે|ક્યારે આવશે|ਕਿੱਥੇ|ਕਦੋਂ ਆਵੇਗਾ|କେଉଁଠି|କେବେ ଆସିବ")
IN_DAYS = re.compile(rf"(?:in|after)\s+{_N}\s+days?|{_N}\s+(?:days?\s+(?:later|from now)|din\s+(?:ke\s+)?baad|दिन\s+(?:के\s+)?बाद)")


def _month_day(t: str) -> Optional[tuple]:
    if m := DATE_DM.search(t):
        return MONTHS[m.group(2)], int(m.group(1))
    if m := DATE_MD.search(t):
        return MONTHS[m.group(1)], int(m.group(2))
    if m := DATE_D.search(t):
        return None, int(m.group(1))
    return None


ASKS_BACK = re.compile(r"\?\s*$|(?<![a-z])(?:wait|ruko|rukiye|hold on|one sec(?:ond)?|ek minute)(?![a-z])|रुको|रुकिए", re.I)
# "STOP" with a greeting or signs around it, or "stop karo". Not "bus stop ke paas".
STOP_ALONE = re.compile(r"\W*(?:(?:hi|hello|hey|please|pls|namaste|नमस्ते|bhai|sir|madam)\W+){0,2}"
                        r"stop(?:\W+(?:please|pls|it|this|now|karo|kar ?do|kijiye)(?:\W+(?:ye|yeh|this)?\W*(?:sab|sb|please)?)?)?\W*", re.I)
# "good morning" is a greeting, not a delivery slot
GREETING = re.compile(r"(?<![a-z])good\s*(?:morning|afternoon|evening|night)(?![a-z])")
# "don't cancel", "cancel mat karo": the customer wants the parcel
KEEP_IT = re.compile(r"(?:don'?t|do not|not|mat|nahi|na)\s+cancel(?![a-z])|cancel\s+(?:mat|nahi|na)(?![a-z])|रद्द\s+मत|कैंसल\s+मत")
# "wapas bhej do" with no day means: send it back. The customer is still asked before anything is written.
SEND_BACK = re.compile(r"(?<![a-z])wapas?\s+(?:bhej|le ja|kar ?do)|वापस\s+(?:भेज|ले जा|कर)")


def parse(text: str) -> Parse:
    raw = _ascii_digits(unicodedata.normalize("NFC", text.strip()).replace("\u2019", "'"))
    t = " " + raw.lower() + " "
    p = Parse(language=detect_language(raw))

    t = GREETING.sub(" ", t)
    if STOP_ALONE.fullmatch(raw) or _contains(t, [w for w in STOP_WORDS if w != "stop"]):
        p.intents.add("stop")
    elif OPT_OUT.search(t) and not OPT_OUT_NOT.search(t):
        p.intents.add("stop")
    if _contains(t, ABUSE):
        p.intents.add("abuse")
    if _contains(t, DISCOUNT):
        p.intents.add("discount")
    if _contains(t, NOT_ORDERED):
        p.intents.add("not_ordered")
    elif _contains(KEEP_IT.sub(" ", t), DONT_WANT):
        p.intents.add("dont_want")
    if _contains(t, PREPAID) or SEND_LINK.search(t):
        p.intents.add("prepaid")
    if _contains(t, NO_CASH):
        p.intents.add("no_cash")
    if _contains(t, HUMAN):
        p.intents.add("human")
    for cat, words in ISSUES.items():
        if _contains(t, words):
            p.intents.add("issue")
            p.issue = cat
            break

    when = NOT_TODAY.sub(" ", t)
    for phrase, off in DAY_PHRASES:
        if phrase.lower() in when if not phrase.isascii() else re.search(
                r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", when):
            p.day_offset = off
            break
    for name, wd in WEEKDAYS.items():
        if (name in t) if not name.isascii() else re.search(r"\b" + name + r"\b", t):
            p.weekday = wd
            break
    for phrase, slot in SLOT_PHRASES:
        if phrase.lower() in t if not phrase.isascii() else re.search(
                r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", t):
            p.slot = slot
            break
    if p.slot is None:
        p.slot = _slot_from_clock(t)
    if m := IN_DAYS.search(t):
        n = next(g for g in m.groups() if g)
        p.day_offset = _NUM.get(n) or int(n)
    looks_like_address = bool(PIN_RE.search(raw)) or _contains(t, ADDRESS_HINTS)
    # a comma and a number may be a house number, unless every number is a time ("kal, 7 ke baad")
    p.address_like = looks_like_address or ("," in raw and bool(re.search(r"\d", TIME_ONLY.sub(" ", raw))))
    if p.day_offset is None and p.weekday is None and not looks_like_address:
        p.month_day = _month_day(t)
    if p.day_offset is None and _contains(t, ["next week", "agle hafte", "अगले हफ्ते", "அடுத்த வாரம்"]):
        p.day_offset = 7
    if DONT_DELIVER.search(t) and p.day_offset is None and p.weekday is None and not p.slot \
            and not p.month_day and not p.intents:
        p.intents.add("dont_want")  # but "don't deliver today, come tomorrow" is a new slot
    if SEND_BACK.search(t) and p.day_offset is None and p.weekday is None and not p.slot and not p.intents:
        p.intents.add("dont_want")
    offtopic = _contains(t, OFFTOPIC)
    short_answer = len(re.findall(r"\w+", t)) <= 3
    if p.slot or p.weekday is not None or p.month_day or p.day_offset == 7 or (
            p.day_offset is not None and (_contains(t, DELIVERY_WORDS) or short_answer) and not offtopic):
        p.intents.add("reschedule")
    if offtopic and "reschedule" not in p.intents:
        p.intents.add("offtopic")

    _parse_address(raw, t, p)

    first = re.findall(r"\w+", t)[:1]
    p.affirms = bool(first) and _contains(f" {first[0]} ", YES) and not NEGATION.search(t) \
        and not UNCLEAR_YES.search(t) and not ASKS_BACK.search(raw)
    short = len(re.findall(r"\w+", t)) <= 4
    if not p.intents and p.pincode is None:
        words = re.findall(r"\w+", t)
        yes = NO_PROBLEM.search(t) or _contains(t, YES)
        opens_with_yes = bool(words) and _contains(f" {words[0]} ", YES) and len(words) <= 8
        # "is that right?", "sahi hai kya?", "ok wait": a question or a pause is never a yes
        clear = not ASKS_BACK.search(raw) and not UNCLEAR_YES.search(t) or NO_PROBLEM.search(t)
        if NEGATION.search(t) and not NO_PROBLEM.search(t):
            if short or _contains(t, YES):
                p.intents.add("no")
        elif yes and clear and (short or opens_with_yes or "correct" in t or "सही" in t or "சரி" in t):
            p.intents.add("yes")
        elif short and _contains(t, NO):
            p.intents.add("no")
    if STATUS.search(t) and p.intents <= {"offtopic"} and not p.address_like:
        p.intents = {"status"}  # only when nothing else was asked for
    if not p.intents:
        p.intents.add("offtopic")
    return p


CLOCK = re.compile(r"(\d{1,2})(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.|baje|बजे|மணி|টায়|টা|గంటలకు|గంటకు|ಗಂಟೆಗೆ|മണിക്ക്|વાગ્યે)", re.I)


# "after 6", "before 12", "around 11": no am/pm, so read it as a delivery hour.
ISH = re.compile(r"(?<!\d)(\d{1,2})\s?-?ish(?![a-z])")
BARE_CLOCK = re.compile(r"(?<![a-z])(after|post|before|by|around|till|until|say|at)\s+(\d{1,2})(?![\d/,])(?!\s*(?:days?|din|st|nd|rd|th))")


# "7 ke baad", "2 ke aaspaas", "6 tak": Hinglish and Hindi put the word after the hour
HOUR_FIRST = re.compile(r"(?<![\w/-])(\d{1,2})\s*(?:ke baad|ke aas ?paas|tak(?![a-z])|के बाद|के आसपास|तक)")


def _slot_from_clock(t: str) -> Optional[str]:
    t = HOUR_FIRST.sub(r"after \1 ", ISH.sub(r"around \1", t))
    m = CLOCK.search(t)
    if not m:
        b = BARE_CLOCK.search(t)
        if not b or not 1 <= int(b.group(2)) <= 21:
            return None
        h = int(b.group(2)) + (12 if int(b.group(2)) <= 7 else 0)
        h -= b.group(1) == "before"
        return "morning" if h < 12 else "afternoon" if h < 16 else "evening"
    h, suffix = int(m.group(1)), m.group(2).lower()
    if suffix.startswith("p") and h < 12:
        h += 12
    elif suffix.startswith("a") and h == 12:
        h = 0
    elif not suffix.startswith(("a", "p")) and 1 <= h <= 7:
        h += 12  # "5 baje" means 5 pm for a delivery
    if h < 12:
        return "morning"
    if h < 16:
        return "afternoon"
    return "evening"


def _parse_address(raw: str, t: str, p: Parse) -> None:
    pins = PIN_RE.findall(raw)
    if pins:
        p.pincode = pins[-1]
    if not _contains(t, ADDRESS_HINTS) and not (pins and "," in raw):
        return
    body = raw
    # drop the lead-in sentence ("The address is wrong. It is ...", "पता गलत है। ...")
    # (a dot after "opp", "St", "no" ... is an abbreviation, not the end of a sentence)
    end = re.search(r"(?i)(?<!\bopp)(?<!\bnr)(?<!\bst)(?<!\bno)(?<!\bdr)(?<!\bh)[.।]\s+", body)
    body = body[end.end():] if end else body
    body = re.sub(r"^(it is|full address[:\s]*|address[:\s]*|new address[:\s]*)", "",
                  body.strip(), flags=re.I).strip()
    body = re.sub(r"(?i)^full address:\s*", "", body)
    body = re.sub(r"(?i)^(my|mera|meri|mere|new|naya|correct|sahi)?\s*(address|addr|pata)\s*(is|hai|:)*\s*:?\s*", "", body).strip()
    body = re.sub(r"^(নতুন\s*)?(ঠিকানা|చిరునామా|ವಿಳಾಸ|വിലാസം|સરનામું|पता|पत्ता|ਪਤਾ|ଠିକଣା|முகவரி)\s*[:：-]\s*", "", body).strip()
    body = re.sub(r"(?i)\b(my\s+)?(pin\s*code|pincode|pin)\s*(is|:)?\s*\d{5,7}\s*(and|,)?\s*", "", body).strip(" ,")
    body = _drop_intro(body)
    for pat in LANDMARK_PATTERNS:
        m = pat.search(body)
        if m:
            p.landmark = m.group(1).strip(" .")
            break
    parts = [s.strip() for s in body.split(",")]
    keep = []
    for s in parts:
        low = s.lower()
        if PIN_RE.search(s) or "pincode" in low or low.startswith("pin") or "पिनकोड" in s \
                or "பின்கோடு" in s:
            break
        if p.landmark and p.landmark.lower() in low:
            break
        if low.startswith(("near ", "landmark", "opposite ")):
            break
        keep.append(s)
    joined = " ".join(keep)
    if keep and re.search(r"\d", joined) and sum(ch.isalpha() for ch in joined) >= 3:
        p.line1 = ", ".join(keep).strip(" .")
    if p.line1 or p.landmark:
        p.intents.add("address")
    elif p.pincode:
        p.intents.add("pincode")


# Words people put before the address itself: "new one: House 14...", "Deliver to 7B...",
# "address change karo: 45, ...". If everything before the first number / house word is
# made of these, it is an intro, not part of line 1.
INTRO_WORDS = {"new", "one", "deliver", "delivery", "to", "send", "it", "is", "please", "pls",
               "address", "addr", "change", "karo", "kar", "do", "naya", "nayi", "new:", "my",
               "mera", "correct", "sahi", "the", "at", "here", "bhejo", "yahan", "use", "this",
               "galat", "likha", "hai", "hua", "wrong", "but", "pata", "ye", "yeh"}
HOUSE_WORDS = ("flat", "house", "h.no", "plot", "door", "room", "shop", "मकान", "फ्लैट")


def _drop_intro(body: str) -> str:
    words = body.split()
    for i, w in enumerate(words):
        if re.search(r"\d", w) or w.lower().startswith(HOUSE_WORDS):
            intro = [x.strip(":,-").lower() for x in words[:i]]
            if intro and all(x in INTRO_WORDS or not x for x in intro):
                return " ".join(words[i:])
            return body
    return body


def valid_pincode_format(pin: Optional[str]) -> bool:
    return bool(pin) and bool(re.fullmatch(r"[1-9]\d{5}", pin))
