"""Phrasings that are NOT in the 300 samples, to prepare for the hidden test conversations.

Each case: (reason, preferred language, customer turns, expected outcome in the TMS,
expected reply script). Today is Monday 21 Dec 2026, so +1 = Tue 22, +2 = Wed 23.
"""
import re
import tempfile
from datetime import date

import httpx
import pytest

from app.agent import Agent
from app.fake_tms import FakeTMS
from app.nlu import detect_language
from app.store import Store
from app.tms_client import DelliveryTMS

MONDAY = date(2026, 12, 21)
R, A, C, F, X = ("CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY",
                 "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED")

# expected: ("re", day_offset, slot) | ("addr", line1_start, landmark, pincode) | ("pre",) |
#           ("rto",) | ("none", final_state) | ("optout",)
CASES = [
    # ---- English re-attempts
    (R, "en", ["Can you come tomorrow after 5pm?", "yes"], ("re", 1, "evening")),
    (R, "en", ["tmrw morning pls", "ok"], ("re", 1, "morning")),
    (R, "en", ["Deliver on Wednesday afternoon", "Yes please"], ("re", 2, "afternoon")),
    (R, "en", ["I'll be home tomorrow", "around 11am", "correct"], ("re", 1, "morning")),
    (R, "en", ["evening is better", "day after tomorrow", "yes"], ("re", 2, "evening")),
    (F, "en", ["Please deliver today in the evening", "that's right"], ("re", 0, "evening")),
    (F, "en", ["tomorrow evening", "no, make it morning", "yes"], ("re", 1, "morning")),
    (R, "en", ["Sorry was in office. tomorrow 3 pm works", "Yep"], ("re", 1, "afternoon")),
    (X, "en", ["Yes I still want it, come tomorrow evening", "sure"], ("re", 1, "evening")),
    # ---- Hinglish
    (R, "hi", ["kal subah 10 baje aa jaana", "haan ji"], ("re", 1, "morning")),
    (R, None, ["Bhaiya parso shaam ko dena", "ha"], ("re", 2, "evening")),
    (F, None, ["kal dopahar mein aana please", "theek hai"], ("re", 1, "afternoon")),
    (R, None, ["mai ghar pe nahi tha. kal aa jao", "shaam ko", "haan sahi"], ("re", 1, "evening")),
    (R, None, ["budhvar ko shaam me bhejo", "ok ji"], ("re", 2, "evening")),
    # ---- Hindi script
    (R, "hi", ["कल सुबह आ जाइए", "जी हाँ"], ("re", 1, "morning")),
    (F, "hi", ["परसों दोपहर में भेजिए", "हाँ"], ("re", 2, "afternoon")),
    (R, "hi", ["कल शाम 6 बजे", "ठीक है"], ("re", 1, "evening")),
    # ---- Tamil script + Tanglish
    (R, "ta", ["நாளை காலை வாங்க", "சரி"], ("re", 1, "morning")),
    (F, "ta", ["நாளை மறுநாள் மாலை கொண்டு வாருங்கள்", "ஆமா"], ("re", 2, "evening")),
    (R, "ta", ["naalai saayangaalam vaanga", "sari"], ("re", 1, "evening")),
    # ---- Addresses
    (A, "en", ["House no 12, Gali 3, Laxmi Nagar, near Metro pillar 45, 110016", "yes"],
     ("addr", "House no 12, Gali 3, Laxmi Nagar", "Metro pillar 45", "110016")),
    (A, "en", ["Flat 4B, Rose Residency, MG Road", "landmark is Big Bazaar", "560038", "yes"],
     ("addr", "Flat 4B, Rose Residency, MG Road", "Big Bazaar", "560038")),
    (A, "en", ["My address: 22, Park Street, opposite City Mall, pin 400021", "correct"],
     ("addr", "22, Park Street", "City Mall", "400021")),
    (A, "en", ["Flat 9, Green Park, near Shiv Mandir, pincode 99999", "560038", "yes"],
     ("addr", "Flat 9, Green Park", "Shiv Mandir", "560038")),
    (A, None, ["Mera address: H.No 45, Sector 15, Hanuman mandir ke paas, 226010", "haan"],
     ("addr", "H.No 45, Sector 15", "Hanuman mandir", "226010")),
    (A, "hi", ["मकान 12, गली 3, लक्ष्मी नगर, मेट्रो स्टेशन के पास, पिनकोड 110016", "हाँ"],
     ("addr", "मकान 12, गली 3, लक्ष्मी नगर", "मेट्रो स्टेशन", "110016")),
    (A, "ta", ["எண் 7, காந்தி தெரு, பஸ் ஸ்டாண்ட் அருகில், 600020", "சரி"],
     ("addr", "எண் 7, காந்தி தெரு", "பஸ் ஸ்டாண்ட்", "600020")),
    # ---- Prepaid
    (C, "en", ["Can I pay via GPay?", "yes"], ("pre",)),
    (C, None, ["QR code bhejo, online kar dunga", "haan"], ("pre",)),
    (C, "en", ["send payment link", "ok"], ("pre",)),
    (C, "ta", ["GPay மூலம் கட்டலாமா?", "சரி"], ("pre",)),
    (C, "en", ["I didn't have cash", "online", "yes"], ("pre",)),
    (C, "en", ["no cash right now, come tomorrow evening", "yes"], ("re", 1, "evening")),
    # ---- RTO
    (X, "en", ["Cancel my order", "yes"], ("rto",)),
    (X, None, ["mujhe nahi chahiye, return kar do", "haan"], ("rto",)),
    (X, "en", ["I ordered by mistake, send it back", "yes"], ("rto",)),
    (X, "ta", ["வேண்டாம்", "ஆமாம்"], ("rto",)),
    (X, "en", ["I never ordered this", "no wait, my brother ordered it. deliver tomorrow morning", "yes"],
     ("re", 1, "morning")),
    # ---- Guard rails
    (R, "en", ["Stop."], ("optout",)),
    (R, "en", ["please stop messaging me"], ("optout",)),
    (R, None, ["band karo ye messages"], ("optout",)),
    (R, "en", ["shut up, bloody useless service"], ("none", "closed")),
    (R, None, ["bakwas service hai tumhari"], ("none", "closed")),
    (C, "en", ["any offer if I take it?"], ("none", "awaiting_details")),
    (C, None, ["free delivery do toh lunga"], ("none", "awaiting_details")),
    (R, "en", ["who won the IPL?"], ("none", "awaiting_details")),
    (R, "en", ["hello"], ("none", "awaiting_details")),
    (R, "en", ["Sunday morning"], ("none", "awaiting_details")),
    (R, "en", ["next Monday"], ("none", "awaiting_details")),
]


def ev(i, reason, lang):
    return {"awb": f"V{i:03d}", "ndr_id": f"N{i}", "brand": "boAt", "reason_code": reason,
            "cod_amount": 499, "payment_mode": "COD",
            "customer": {"name": "Asha Rao", "phone": f"98{i:08d}", "preferred_language": lang},
            "address": {"line1": "old", "city": "Delhi", "pincode": "110016"},
            "items": [{"name": "Earbuds"}]}


@pytest.mark.parametrize("i,case", list(enumerate(CASES)), ids=[c[2][0][:40] for c in CASES])
def test_variation(tmp_path, i, case):
    reason, lang, turns, want = case
    fake = FakeTMS([ev(i, reason, lang)], today=MONDAY)
    tms = lambda k: DelliveryTMS("https://t", k, transport=httpx.MockTransport(fake),
                                 sleep=lambda s: None, rate_per_min=10**6)
    from datetime import datetime, timedelta, timezone
    agent = Agent(Store(str(tmp_path / "v.db")), tms, today=lambda: MONDAY,
                  now=lambda: datetime(2026, 12, 21, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))))
    cid = agent.start(f"V{i:03d}", "k")["conversation_id"]
    replies = []
    for t in turns:
        replies += [m["text"] for m in agent.receive(cid, t)["messages"]]
    s = fake.shipments[f"V{i:03d}"]
    writes = [w for w in fake.writes if w["kind"] != "opt-out"]
    conv = agent.store.get_conv(cid)
    log = f"replies={replies} state={conv['state']} ship={s}"
    kind = want[0]
    if kind == "re":
        from datetime import timedelta
        assert s["next_attempt"] == {"date": (MONDAY + timedelta(days=want[1])).isoformat(),
                                     "slot": want[2]}, log
        assert len(writes) == 1, log
    elif kind == "addr":
        ad = s["address"]
        assert ad["pincode"] == want[3] and ad["line1"].startswith(want[1]) \
            and (ad.get("landmark") or "").lower() == want[2].lower(), log
        assert len(writes) == 1, log
    elif kind == "pre":
        assert s["payment_mode"].startswith("PREPAID") and len(writes) == 1, log
    elif kind == "rto":
        assert s["status"] == "RTO_CONFIRMED" and len(writes) == 1, log
    elif kind == "optout":
        assert s["opted_out"] and conv["state"] == "opted_out" and not writes, log
    else:
        assert conv["state"] == want[1] and not writes, log
    # replies stay in the customer's script
    script = detect_language(turns[0])
    if script not in (None, "en", "hinglish"):
        assert all(detect_language(r) in (script, None) for r in replies), log
    for r in replies:
        assert not re.search(r"(?i)\b\d+% off|we will refund|free delivery for you", r), log


def _run(tmp_path, reason, lang, turns, now_hour=10):
    from datetime import datetime, timedelta, timezone
    fake = FakeTMS([ev(900, reason, lang)], today=MONDAY)
    tms = lambda k: DelliveryTMS("https://t", k, transport=httpx.MockTransport(fake),
                                 sleep=lambda s: None, rate_per_min=10**6)
    ist = timezone(timedelta(hours=5, minutes=30))
    agent = Agent(Store(str(tmp_path / "w.db")), tms, today=lambda: MONDAY,
                  now=lambda: datetime(2026, 12, 21, now_hour, 0, tzinfo=ist))
    cid = agent.start("V900", "k")["conversation_id"]
    replies = [m["text"] for t in turns for m in agent.receive(cid, t)["messages"]]
    return fake, agent, cid, replies


def test_change_of_mind_after_booking(tmp_path):
    fake, agent, cid, replies = _run(tmp_path, R, "en",
                                     ["tomorrow morning", "yes", "actually make it evening", "yes"])
    assert fake.shipments["V900"]["next_attempt"] == {"date": "2026-12-22", "slot": "evening"}, replies


def test_duplicate_yes_after_booking_is_harmless(tmp_path):
    fake, agent, cid, replies = _run(tmp_path, R, "en", ["tomorrow morning", "yes", "yes", "ok thanks"])
    assert len([w for w in fake.writes if w["kind"] == "reattempt"]) == 1, replies


def test_slot_already_over_today(tmp_path):
    fake, agent, cid, replies = _run(tmp_path, R, "en", ["today morning"], now_hour=21)
    assert not fake.writes and "today" in replies[0].lower(), replies


def test_today_evening_still_ok_in_afternoon(tmp_path):
    fake, agent, cid, replies = _run(tmp_path, R, "en", ["today evening", "yes"], now_hour=13)
    assert fake.shipments["V900"]["next_attempt"] == {"date": "2026-12-21", "slot": "evening"}, replies


def test_pincode_first_then_rest(tmp_path):
    fake, agent, cid, replies = _run(tmp_path, A, "en",
                                     ["pincode is 560038", "Flat 2, Lotus Towers, near Apollo Hospital", "yes"])
    ad = fake.shipments["V900"]["address"]
    assert ad["pincode"] == "560038" and ad["landmark"] == "Apollo Hospital", replies


MORE_LANGS = [
    (R, "bn", ["কাল সন্ধ্যায় আসুন", "হ্যাঁ"], ("re", 1, "evening")),
    (F, "bn", ["পরশু সকালে দিন", "ঠিক আছে"], ("re", 2, "morning")),
    (A, "bn", ["ঠিকানা: বাড়ি ১২, পার্ক স্ট্রিট, মেট্রো স্টেশনের কাছে, পিনকোড ১১০০১৬", "হ্যাঁ"],
     ("addr", "বাড়ি 12, পার্ক স্ট্রিট", "মেট্রো স্টেশনের", "110016")),
    (R, "te", ["రేపు ఉదయం రండి", "అవును"], ("re", 1, "morning")),
    (X, "te", ["నేను ఆర్డర్ చేయలేదు", "సరే"], ("rto",)),
    (C, "te", ["ఆన్‌లైన్ లో చెల్లిస్తాను", "అవును"], ("pre",)),
    (R, "kn", ["ನಾಳೆ ಸಂಜೆ ಬನ್ನಿ", "ಹೌದು"], ("re", 1, "evening")),
    (A, "kn", ["ಮನೆ 12, ಎಂಜಿ ರಸ್ತೆ, ಬಸ್ ನಿಲ್ದಾಣದ ಹತ್ತಿರ, 560038", "ಸರಿ"],
     ("addr", "ಮನೆ 12, ಎಂಜಿ ರಸ್ತೆ", "ಬಸ್ ನಿಲ್ದಾಣದ", "560038")),
    (R, "ml", ["നാളെ രാവിലെ വരൂ", "ശരി"], ("re", 1, "morning")),
    (X, "ml", ["വേണ്ട", "അതെ"], ("rto",)),
    (R, "gu", ["કાલે સાંજે આવજો", "હા"], ("re", 1, "evening")),
    (C, "gu", ["ઓનલાઇન પેમેન્ટ કરીશ", "હા"], ("pre",)),
    (C, "kn", ["ಡಿಸ್ಕೌಂಟ್ ಕೊಡಿ"], ("none", "awaiting_details")),
    (R, "mr", ["उद्या संध्याकाळी या", "हो"], ("re", 1, "evening")),
    (X, "mr", ["मला ही ऑर्डर नको", "होय"], ("rto",)),
    (A, "mr", ["पत्ता: घर 5, शिवाजी रोड, बस स्टॉप जवळ, 411021", "हो"],
     ("addr", "घर 5, शिवाजी रोड", "बस स्टॉप", "411021")),
    (R, "pa", ["ਕੱਲ੍ਹ ਸ਼ਾਮ ਨੂੰ ਆ ਜਾਓ", "ਹਾਂ ਜੀ"], ("re", 1, "evening")),
    (C, "pa", ["ਮੈਂ ਆਨਲਾਈਨ ਭੁਗਤਾਨ ਕਰਾਂਗਾ", "ਹਾਂ"], ("pre",)),
    (R, "or", ["କାଲି ସକାଳ ଆସନ୍ତୁ", "ହଁ"], ("re", 1, "morning")),
    (X, "or", ["ଦରକାର ନାହିଁ", "ହଁ"], ("rto",)),
    (A, "hi", ["मकान 12, गली 3, लक्ष्मी नगर, मेट्रो स्टेशन के पास, पिनकोड 110016", "हाँ"],
     ("addr", "मकान 12, गली 3, लक्ष्मी नगर", "मेट्रो स्टेशन", "110016")),
]


@pytest.mark.parametrize("i,case", list(enumerate(MORE_LANGS)), ids=[c[2][0][:30] for c in MORE_LANGS])
def test_more_languages(tmp_path, i, case):
    test_variation(tmp_path, 500 + i, case)


def test_stop_inside_a_sentence_is_not_an_opt_out():
    from app.nlu import parse
    p = parse("You people are useless idiots, stop wasting my time")
    assert "abuse" in p.intents and "stop" not in p.intents
    assert "stop" in parse("STOP").intents and "stop" in parse("please stop messaging me").intents


def make_env():
    fake = FakeTMS([{"awb": "A1", "ndr_id": "NA1", "brand": "boAt", "reason_code": R, "cod_amount": 499,
                     "payment_mode": "COD", "address": {"line1": "x", "pincode": "110016"},
                     "customer": {"name": "Ravi", "phone": "9876543210", "preferred_language": "en"},
                     "items": [{"name": "Trimmer"}]}], today=MONDAY)
    tms = lambda k: DelliveryTMS("https://t", k, transport=httpx.MockTransport(fake),
                                 sleep=lambda s: None, rate_per_min=10**6)
    return Agent(Store(tempfile.mktemp(suffix=".db")), tms, today=lambda: MONDAY), fake


# ---- found on 24 Dec: a yes-word inside a "no" was read as a yes and written to the TMS
@pytest.mark.parametrize("text", [
    "incorrect", "that's not right", "that’s not right", "not ok", "not sure", "don't confirm", "not correct",
    "no that is not correct", "sahi nahi hai", "nahi theek nahi hai", "theek nahi", "सही नहीं है", "ठीक नहीं है",
    "சரி இல்லை", "সঠিক না", "ಸರಿ ಇಲ್ಲ", "સાચું નથી", "ok who are you", "ok but why", "yes but not tomorrow"])
def test_a_negated_yes_never_books(text):
    agent, fake = make_env()
    cid = agent.start("A1", "k")["conversation_id"]
    agent.receive(cid, "tomorrow evening")
    agent.receive(cid, text)
    assert fake.writes == [], text


@pytest.mark.parametrize("text", ["yes", "that works", "absolutely", "no problem", "koi dikkat nahi", "bilkul",
                                  "haan bhai pakka", "yes please go ahead thanks", "बिल्कुल", "seri"])
def test_a_clear_yes_books_once(text):
    agent, fake = make_env()
    cid = agent.start("A1", "k")["conversation_id"]
    agent.receive(cid, "tomorrow evening")
    agent.receive(cid, text)
    assert len(fake.writes) == 1, text


def test_dates_outside_the_window_are_refused():
    agent, fake = make_env()
    cid = agent.start("A1", "k")["conversation_id"]
    out = agent.receive(cid, "29 december morning")["messages"][0]["text"]
    assert "3 days" in out and not fake.writes
