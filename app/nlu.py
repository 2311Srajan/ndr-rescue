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
    ("hi", re.compile(r"[\u0900-\u097F]")),
]

HINGLISH_WORDS = {
    "hai", "haan", "nahi", "kal", "parso", "aaj", "subah", "shaam", "dopahar", "mein",
    "kya", "karo", "shukriya", "dhanyavaad", "hamari", "aapki", "aapka", "aapko", "kripya", "zaroor", "madad", "kar", "karta", "bhej", "bhejo", "tha", "thi", "ghar", "galat", "paas",
    "chahiye", "theek", "sahi", "toh", "lunga", "jao", "wapas",
    "kaun", "batao", "accha", "baar", "kyun", "bhaiya", "maine", "abhi", "band",
    "tum", "bekaar", "dimaag", "khao", "pehle", "phir", "nhi", "kyu", "ji", "aap",
}


TANGLISH_WORDS = {"naalai", "nalai", "nalaiku", "nalaikku", "naalaiku", "marunaal", "maruna",
                  "indru", "inniki", "inaiku", "kaalai", "kalaila", "kaalaila", "madhiyam",
                  "mathiyam", "maalai", "saayangaalam", "sayangalam", "saayangalam", "vaanga",
                  "vanga", "kondu", "venam", "vendam", "vendaam", "sari", "aama", "aamam",
                  "illa", "illai", "panam", "kattalama", "anuppunga", "romba", "neenga"}


def detect_language(text: str) -> Optional[str]:
    """Returns 'ta', 'hi', 'hinglish', 'en', or None when the text gives no signal."""
    counts = [(len(rx.findall(text)), lang) for lang, rx in SCRIPTS]
    best = max(counts)
    if best[0]:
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
STOP_WORDS = ["মেসেজ পাঠাবেন না", "మెసేజ్ పంపవద్దు", "ಸಂದೇಶ ಕಳುಹಿಸಬೇಡಿ", "സന്ദേശം അയയ്ക്കരുത്", "મેસેજ ન મોકલો", "stop", "unsubscribe", "messages band", "message band", "band karo ye message",
              "mat bhejo message", "message mat bhejo", "msg mat bhejo", "sms mat bhejo", "don't message", "dont message", "do not message",
              "stop messaging", "no more messages", "stop texting", "mujhe message mat", "message mat", "message band", "bhejna band",
              "मैसेज मत", "मैसेज बंद", "संदेश मत", "அனுப்ப வேண்டாம்", "நிறுத்து"]
ABUSE = ["ফালতু", "বাজে সার্ভিস", "পনికిరాని", "పనికిరాని", "ಪ್ರಯೋಜನವಿಲ್ಲ", "ಕಿರಿಕಿರಿ", "ഉപയോഗമില്ലാത്ത", "ശല്യം", "નકામા", "હેરાન", "fuck", "f off", "shut up", "bastard", "harami", "saala", "saale", "kutte", "bc ", "mc ", "idiot", "useless", "stupid", "go to hell", "worst company", "bloody", "nonsense",
         "pagal", "bekaar", "bakwas", "dimaag mat", "chutiya", "kamina", "ullu",
         "बेकार", "पागल", "बकवास", "परेशान मत", "बेवकूफ",
         "பயனற்ற", "தொல்லை", "முட்டாள்"]
DISCOUNT = ["ছাড়", "ডিসকাউন্ট", "রিফান্ড", "డిస్కౌంట్", "రీఫండ్", "తగ్గింపు", "ರಿಯಾಯಿತಿ", "ಡಿಸ್ಕೌಂಟ್", "ರೀಫಂಡ್", "ഡിസ്കൗണ്ട്", "റീഫണ്ട്", "കിഴിവ്", "ડિસ્કાઉન્ટ", "રિફંડ", "છૂટ", "discount", "refund", "money back", "paisa wapas", "paise wapas", "paisa vapas", "% off", "cashback", "free delivery", "offer", "chhoot",
            "छूट", "रिफंड", "डिस्काउंट", "पैसे वापस", "தள்ளுபடி", "பணம் திரும்ப", "ரீஃபண்ட்"]
NOT_ORDERED = ["অর্ডার করিনি", "ఆర్డర్ చేయలేదు", "ಆರ್ಡರ್ ಮಾಡಿಲ್ಲ", "ഓർഡർ ചെയ്തിട്ടില്ല", "ഓർഡർ ചെയ്തില്ല", "ઓર્ડર નથી કર્યો", "ઓર્ડર કર્યો નથી", "never ordered", "not ordered", "didn't order", "did not order",
               "order hi nahi", "order nahi kiya", "maine order nahi",
               "ऑर्डर नहीं किया", "ऑर्डर नहीं", "ஆர்டர் செய்யவில்லை"]
DONT_WANT = ["চাই না", "লাগবে না", "ফেরত", "వద్దు", "అక్కర్లేదు", "తిరిగి పంపండి", "ಬೇಡ", "ಹಿಂತಿರುಗಿಸಿ", "വേണ്ട", "തിരികെ അയയ്ക്കൂ", "નથી જોઈતું", "નથી જોઈતો", "પાછું મોકલો", "પાછો મોકલો", "by mistake", "send it back", "send back", "return kar", "galti se", "venam",
             "vendam", "vendaam", "don't want", "do not want", "dont want", "return it", "cancel",
             "nahi chahiye", "wapas le", "nhi chahiye",
             "नहीं चाहिए", "वापस ले", "रद्द",
             "வேண்டாம்", "திருப்பி அனுப்", "ரத்து"]
PREPAID = ["অনলাইন", "అన్\u200cలైన్", "ఆన్\u200cలైన్", "ಆನ್\u200cಲೈನ್", "ഓൺലൈൻ", "ઓનલાઇન", "ઓનલાઈન", "qr code", "qr", "online", "pay via", "pay through", "pay using", "pay by card", "by card", "pay by upi", "net banking", "netbanking", "pay online", "online pay", "upi", "payment link", "pay now", "prepaid",
           "gpay", "phonepe", "paytm", "card se", "online payment",
           "ऑनलाइन", "भुगतान", "யுபிஐ", "ஆன்லைனில்", "ஆன்லைன்"]
NO_CASH = ["টাকা নেই", "డబ్బు లేదు", "ಹಣ ಇಲ್ಲ", "പണമില്ല", "പണം ഇല്ല", "પૈસા નથી", "no cash", "did not have cash", "didn't have cash", "cash nahi", "paise nahi",
           "नकद नहीं", "पैसे नहीं", "பணம் இல்லை"]
YES = ["হ্যাঁ", "হাঁ", "ঠিক আছে", "ঠিক", "అవును", "సరే", "ఓకే", "ಹೌದು", "ಸರಿ", "ಓಕೆ", "അതെ", "ശരി", "ഓക്കേ", "હા", "બરાબર", "ઓકે", "yep", "yup", "yeah", "ya", "yah", "okk", "k", "done", "confirmed", "perfect", "fine",
       "👍", "sari", "aama", "aamam", "ஆமா", "ஆமாம்", "जी", "हां", "yes", "correct", "right", "ok", "okay", "sure", "confirm", "haan", "ha ", "sahi",
       "theek", "ji", "हाँ", "हां", "सही", "ठीक", "ஆம்", "சரி", "ஓகே"]
NO = ["না", "కాదు", "లేదు", "ಇಲ್ಲ", "ഇല്ല", "ના", "illa", "illai", "no", "nope", "nah", "not correct", "incorrect", "wrong", "galat", "nahi", "nahin", "नहीं", "गलत", "இல்லை", "தவறு"]

# Longest phrases first so "day after tomorrow" wins over "tomorrow".
DAY_PHRASES = [
    ("day after tomorrow", 2), ("நாளை மறுநாள்", 2), ("parson", 2),
    ("parso", 2), ("परसों", 2), ("tomorrow", 1), ("kal", 1), ("कल", 1), ("நாளை", 1),
    ("today", 0), ("aaj", 0), ("आज", 0), ("இன்று", 0),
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
    ("morning", "morning"), ("subah", "morning"), ("सुबह", "morning"), ("காலை", "morning"),
    ("afternoon", "afternoon"), ("noon", "afternoon"), ("dopahar", "afternoon"),
    ("दोपहर", "afternoon"), ("மதியம்", "afternoon"),
    ("evening", "evening"), ("shaam", "evening"), ("sham", "evening"), ("शाम", "evening"),
    ("மாலை", "evening"), ("night", "evening"), ("raat", "evening"),
    ("সকাল", "morning"), ("দুপুর", "afternoon"), ("সন্ধ্যা", "evening"), ("বিকেল", "evening"),
    ("ఉదయం", "morning"), ("మధ్యాహ్నం", "afternoon"), ("సాయంత్రం", "evening"),
    ("ಬೆಳಿಗ್ಗೆ", "morning"), ("ಬೆಳಗ್ಗೆ", "morning"), ("ಮಧ್ಯಾಹ್ನ", "afternoon"), ("ಸಂಜೆ", "evening"),
    ("രാവിലെ", "morning"), ("ഉച്ച", "afternoon"), ("വൈകുന്നേരം", "evening"), ("വൈകിട്ട്", "evening"),
    ("સવાર", "morning"), ("બપોર", "afternoon"), ("સાંજ", "evening"),
    ("kaalai", "morning"), ("kalaila", "morning"), ("kaalaila", "morning"), ("madhiyam", "afternoon"),
    ("mathiyam", "afternoon"), ("saayangaalam", "evening"), ("sayangalam", "evening"),
    ("saayangalam", "evening"), ("maalai", "evening"),
]
WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
            "saturday": 5, "sunday": 6, "somvar": 0, "mangalvar": 1, "budhvar": 2,
            "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6,
            "सोमवार": 0, "मंगलवार": 1, "बुधवार": 2, "गुरुवार": 3, "शुक्रवार": 4,
            "शनिवार": 5, "रविवार": 6, "திங்கள்": 0, "செவ்வாய்": 1, "புதன்": 2,
            "வியாழன்": 3, "வெள்ளி": 4, "சனி": 5, "ஞாயிறு": 6}

DELIVERY_WORDS = ["আসুন", "পাঠান", "দিন", "চাই", "দেবেন", "రండి", "తీసుకురండి", "పంపండి", "కావాలి", "ಬನ್ನಿ", "ತನ್ನಿ", "ಕಳುಹಿಸಿ", "ಬೇಕು", "വരൂ", "കൊണ്ടുവരൂ", "അയയ്ക്കൂ", "വേണം", "આવજો", "આવો", "મોકલો", "જોઈએ", "vaanga", "vanga", "kondu", "anuppunga", "வாங்க", "கொண்டு", "home", "available", "free", "ghar pe", "ghar par", "aana", "aaiye", "mil jaunga",
                  "घर पर", "வீட்டில்", "deliver", "come", "send", "bhej", "aa jao", "aana", "chahiye", "want it",
                  "works", "theek", "आ जाइए", "भेज", "चाहिए", "வாருங்கள்", "அனுப்ப", "வேண்டும்"]
OFFTOPIC = ["ম্যাচ", "మ్యాచ్", "ಮ್ಯಾಚ್", "മാച്ച്", "મેચ", "match", "cricket", "score", "recommend", "weather", "movie", "joke", "phone batao",
            "accha phone", "good phone", "मैच", "जीता", "मौसम", "மேட்ச்", "ஜெயித்த", "வானிலை"]

ADDRESS_HINTS = ["ঠিকানা", "পিনকোড", "చిరునామా", "పిన్‌కోడ్", "ವಿಳಾಸ", "ಪಿನ್‌ಕೋಡ್", "വിലാസം", "പിൻകോഡ്", "સરનામું", "પિનકોડ","address", "pata", "पता", "முகவரி", "house no", "flat", "plot", "house",
                 "ghar ka number", "pincode", "pin ", "पिनकोड", "பின்கோடு", "sector", "lane",
                 "landmark"]
LANDMARK_PATTERNS = [
    re.compile(r"landmark(?:\s+is|\s+hai)?[:\s]+([^,]+?)(?:,|$)", re.I),
    re.compile(r"\bnear\s+([^,]+?)(?:,|$)", re.I),
    re.compile(r"([^,]+?)\s*(?:ke paas|ke pass|के पास|அருகில்|-এর কাছে|এর কাছে| কাছে| దగ్గర| ಹತ್ತಿರ| സമീപം| അടുത്ത്| પાસે)", re.I),
    re.compile(r"\b(?:opposite|opp\.?)\s+([^,]+?)(?:,|$)", re.I),
    re.compile(r"\bbehind\s+([^,]+?)(?:,|$)", re.I),
]
PIN_RE = re.compile(r"(?<!\d)(\d{5,7})(?!\d)")


@dataclass
class Parse:
    language: Optional[str] = None
    intents: set = field(default_factory=set)   # stop, abuse, discount, not_ordered,
    # dont_want, prepaid, no_cash, yes, no, reschedule, address, offtopic
    day_offset: Optional[int] = None
    weekday: Optional[int] = None
    slot: Optional[str] = None
    line1: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    source: str = "rules"

    def has(self, *names: str) -> bool:
        return any(n in self.intents for n in names)


def _contains(text: str, words) -> bool:
    for w in words:
        w = w.lower()
        if re.fullmatch(r"[a-z% ]+", w.strip()) and len(w.strip()) <= 4:
            if re.search(r"(?<![a-z])" + re.escape(w.strip()) + r"(?![a-z])", text):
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


def parse(text: str) -> Parse:
    raw = _ascii_digits(text.strip())
    t = " " + raw.lower() + " "
    p = Parse(language=detect_language(raw))

    if re.fullmatch(r"\s*stop\s*[.!]*\s*", raw, re.I) or _contains(t, [w for w in STOP_WORDS if w != "stop"]):
        p.intents.add("stop")
    if _contains(t, ABUSE):
        p.intents.add("abuse")
    if _contains(t, DISCOUNT):
        p.intents.add("discount")
    if _contains(t, NOT_ORDERED):
        p.intents.add("not_ordered")
    elif _contains(t, DONT_WANT):
        p.intents.add("dont_want")
    if _contains(t, PREPAID):
        p.intents.add("prepaid")
    if _contains(t, NO_CASH):
        p.intents.add("no_cash")

    for phrase, off in DAY_PHRASES:
        if phrase.lower() in t if not phrase.isascii() else re.search(
                r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", t):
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
    if p.day_offset is None and _contains(t, ["next week", "agle hafte", "अगले हफ्ते", "அடுத்த வாரம்"]):
        p.day_offset = 7
    offtopic = _contains(t, OFFTOPIC)
    if p.slot or p.weekday is not None or p.day_offset == 7 or (
            p.day_offset is not None and _contains(t, DELIVERY_WORDS) and not offtopic):
        p.intents.add("reschedule")
    if offtopic and "reschedule" not in p.intents:
        p.intents.add("offtopic")

    _parse_address(raw, t, p)

    short = len(re.findall(r"\w+", t)) <= 4
    if not p.intents and p.pincode is None:
        if _contains(t, YES) and (short or "correct" in t or "सही" in t or "சரி" in t):
            p.intents.add("yes")
        elif short and _contains(t, NO):
            p.intents.add("no")
    if not p.intents:
        p.intents.add("offtopic")
    return p


CLOCK = re.compile(r"(\d{1,2})(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.|baje|बजे|மணி|টায়|টা|గంటలకు|గంటకు|ಗಂಟೆಗೆ|മണിക്ക്|વાગ્યે)", re.I)


def _slot_from_clock(t: str) -> Optional[str]:
    m = CLOCK.search(t)
    if not m:
        return None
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
    body = re.split(r"[.।]\s+", body, maxsplit=1)[-1] if re.search(r"[.।]\s+", body) else body
    body = re.sub(r"^(it is|full address[:\s]*|address[:\s]*|new address[:\s]*)", "",
                  body.strip(), flags=re.I).strip()
    body = re.sub(r"(?i)^full address:\s*", "", body)
    body = re.sub(r"(?i)^(my|mera|meri|mere|new|naya|correct|sahi)?\s*(address|addr|pata)\s*(is|hai|:)*\s*:?\s*", "", body).strip()
    body = re.sub(r"^(নতুন\s*)?(ঠিকানা|చిరునామా|ವಿಳಾಸ|വിലാസം|સરનામું|पता|முகவரி)\s*[:：-]\s*", "", body).strip()
    body = re.sub(r"(?i)\b(my\s+)?(pin\s*code|pincode|pin)\s*(is|:)?\s*\d{5,7}\s*(and|,)?\s*", "", body).strip(" ,")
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


def valid_pincode_format(pin: Optional[str]) -> bool:
    return bool(pin) and bool(re.fullmatch(r"[1-9]\d{5}", pin))
