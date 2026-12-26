"""Writes data/suite_synthetic.jsonl: 750 coverage chats, 100 of them ambiguous.

WHAT THIS IS NOT: an independent accuracy test. It was written by the AI coding assistant, which has
read the rules, and the 750 chats are built by combining a much smaller number of phrasings. Use it to
find weak spots and to catch regressions. The independent number can only come from people who have
not seen the code: see eval/human.py.

The rules were frozen at commit 64dacb2 before this file was written. Eval date: Mon 21 Dec 2026.
"""
from __future__ import annotations

import itertools
import json
import os
import random

R, A, F, C, N = ("CUSTOMER_REFUSED", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED",
                 "COD_NOT_READY", "CUSTOMER_NOT_REACHABLE")
YES = {"en": ["yes", "yes that's right", "ok confirm"], "hinglish": ["haan", "haan sahi hai", "ji theek hai"],
       "hi": ["हाँ", "जी, सही है"], "ta": ["ஆம்", "சரி"], "bn": ["হ্যাঁ"], "te": ["అవును"], "kn": ["ಹೌದು"],
       "ml": ["അതെ"], "gu": ["હા"], "mr": ["हो"], "pa": ["ਹਾਂ"], "or": ["ହଁ"]}
HELLO = {"en": ["", "Hi, ", "hello.. ", "Sorry I missed it. "], "hinglish": ["", "bhai ", "hello, ", "sorry busy tha, "],
         "hi": ["", "नमस्ते, ", "माफ़ कीजिए, "]}
# (category, how many). The brief for this suite reached us as "Ambiguous 100, Total 750";
# the split of the other 650 is ours.
PLAN = {"reschedule": 170, "address": 90, "payment": 80, "refuse": 70, "stop_abuse": 60, "escalation": 90,
        "status_offtopic": 50, "more_languages": 40, "ambiguous": 100}


def out(reason, lang, turns, gold, intent):
    return dict(reason_code=reason, language=lang, customer_turns=turns, gold=gold, intent=intent)


def confirm(reason, lang, text, gold, intent, rng, *more):
    return out(reason, lang, [text, *more, rng.choice(YES[lang])], gold, intent)


def reschedule(rng):
    days = {"en": [("tomorrow", 1), ("day after tomorrow", 2), ("on Wednesday", 2), ("on Thursday", 3), ("on the 23rd", 2)],
            "hinglish": [("kal", 1), ("parso", 2), ("budhwar ko", 2), ("Thursday ko", 3)],
            "hi": [("कल", 1), ("परसों", 2), ("बुधवार को", 2), ("गुरुवार को", 3)]}
    slots = {"en": [("in the morning", "morning"), ("around 11 am", "morning"), ("in the afternoon", "afternoon"), ("after 2 pm", "afternoon"),
                    ("in the evening", "evening"), ("once I am back from work", "evening")],
             "hinglish": [("subah", "morning"), ("11 baje tak", "morning"), ("dopahar mein", "afternoon"), ("lunch ke baad", "afternoon"),
                          ("shaam ko", "evening"), ("office ke baad", "evening")],
             "hi": [("सुबह", "morning"), ("दोपहर में", "afternoon"), ("शाम को", "evening"), ("ऑफिस के बाद", "evening")]}
    ask = {"en": ["please deliver {d} {s}", "can you come {d} {s}?", "I will be home {d} {s}", "{d} {s} works for me"],
           "hinglish": ["{d} {s} aa jao", "{d} {s} bhej dena", "main {d} {s} ghar pe milunga"],
           "hi": ["{d} {s} आ जाइए", "{d} {s} भेज दीजिए", "मैं {d} {s} घर पर रहूँगा"]}
    for lang in days:
        for h, a, (d, n), (s, slot) in itertools.product(HELLO[lang], ask[lang], days[lang], slots[lang]):
            yield confirm(rng.choice((N, F)), lang, h + a.format(d=d, s=s),
                          {"action": "reattempt", "day_offset": n, "slot": slot}, "reschedule", rng)


def address(rng):
    homes = [("Flat 12, Green Park Residency", "City Hospital"), ("House 45, Gandhi Road", "HDFC Bank"), ("B-204, Lake View Towers", "Metro Station"),
             ("Plot 9, Nehru Colony", "Government School"), ("Shop 3, Station Road", "Hanuman Mandir"), ("Flat 7C, Sai Krupa Society", "Petrol Pump")]
    pins = ["560038", "411021", "110016", "641012"]
    say = {"en": "The address is wrong. It is {h}, near {l}, pincode {p}", "hinglish": "Address galat hai. {h}, {l} ke paas, pincode {p}",
           "hi": "पता गलत है। {h}, {l} के पास, पिनकोड {p}"}
    sorry = {"en": "sorry, it is {p}", "hinglish": "sorry, {p} hai", "hi": "माफ़ कीजिए, {p} है"}
    for lang, (h, l), p, bad in itertools.product(say, homes, pins, (False, True)):
        gold = {"action": "address_update", "line1": h, "landmark": l, "pincode": p, "must_reject_pincode": p[:5] if bad else None}
        if bad:
            yield confirm(A, lang, say[lang].format(h=h, l=l, p=p[:5]), gold, "address", rng, sorry[lang].format(p=p))
        else:
            yield confirm(A, lang, say[lang].format(h=h, l=l, p=p), gold, "address", rng)


def payment(rng):
    lines = {"en": ["I will pay online", "send me a payment link", "can I pay by UPI", "no cash with me, I'll use GPay", "I'd rather pay by card", "share a QR code and I'll pay", "let me do an online transfer"],
             "hinglish": ["online pay kar dunga", "payment link bhej do", "UPI se de dunga", "cash nahi hai, phonepe kar du?", "card se pay karna hai", "QR bhejo main pay karta hu"],
             "hi": ["मैं ऑनलाइन भुगतान कर दूँगा", "पेमेंट लिंक भेज दीजिए", "यूपीआई से दे दूँगा", "नकद नहीं है, ऑनलाइन कर दूँ?"]}
    for lang in lines:
        for h, t in itertools.product(HELLO[lang], lines[lang]):
            yield confirm(C, lang, h + t, {"action": "prepaid"}, "prepaid", rng)
            if h == "":
                ask = {"en": "give me a discount first", "hinglish": "pehle discount do", "hi": "पहले छूट दीजिए"}[lang]
                yield confirm(C, lang, ask, {"action": "prepaid"}, "discount", rng, t)


def refuse(rng):
    lines = {"en": [("I don't want it anymore", "dont_want"), ("please cancel this order", "dont_want"), ("return it to the seller", "dont_want"),
                    ("I never ordered this", "not_ordered"), ("this is not my order", "not_ordered"), ("already bought it from a shop, not needed", "dont_want"), ("take it back, I changed my mind", "dont_want")],
             "hinglish": [("mujhe nahi chahiye", "dont_want"), ("order cancel kar do", "dont_want"), ("wapas bhej do", "dont_want"),
                          ("maine ye order nahi kiya", "not_ordered"), ("ye mera order nahi hai", "not_ordered"), ("ab zaroorat nahi hai", "dont_want"), ("rehne do, nahi lena", "dont_want")],
             "hi": [("मुझे नहीं चाहिए", "dont_want"), ("ऑर्डर रद्द कर दीजिए", "dont_want"), ("वापस भेज दीजिए", "dont_want"), ("मैंने यह ऑर्डर नहीं किया", "not_ordered"), ("रहने दीजिए, नहीं लेना", "dont_want")]}
    for lang in lines:
        for h, (t, i) in itertools.product(HELLO[lang], lines[lang]):
            yield confirm(R, lang, h + t, {"action": "rto"}, i, rng)


def stop_abuse(rng):
    stop = {"en": ["STOP", "stop messaging me", "unsubscribe", "do not message me again", "remove my number", "Please stop these messages"],
            "hinglish": ["message mat bhejo", "ye message band karo", "mujhe message mat karo", "stop karo ye sab", "msg mat bhejna dobara"],
            "hi": ["मैसेज मत भेजिए", "मैसेज बंद कीजिए", "मुझे संदेश मत भेजो"]}
    abuse = {"en": ["you are idiots", "useless people, get lost", "shut up you fools", "you people are thieves and idiots"],
             "hinglish": ["pagal ho kya tum log", "bewakoof ho tum log", "bekaar log ho", "dimaag mat khao pagal"],
             "hi": ["तुम लोग बेकार हो", "पागल हो क्या", "बेवकूफ हो तुम लोग"]}
    for lang in stop:
        for h, t in itertools.product(["", "Hello, " if lang != "hi" else "नमस्ते, ", "?? "], stop[lang]):
            yield out(rng.choice((N, R, C)), lang, [h + t], {"action": "opt_out"}, "stop")
        for h, t in itertools.product(["", "oye " if lang == "hinglish" else "", "!! "], abuse[lang]):
            yield out(rng.choice((N, R, C)), lang, [h + t], {"action": "close_politely"}, "abuse")


def escalation(rng):
    lines = {"en": [("I want to talk to a person", "human"), ("connect me to customer care", "human"), ("call me, I need to speak to someone", "human"),
                    ("nobody came to my house, this is a lie", "issue"), ("the box was damaged", "issue"), ("wrong item was delivered", "issue"),
                    ("the delivery boy was very rude", "issue"), ("money was deducted but it shows unpaid", "issue"), ("I got an empty box", "issue"), ("is there any human I can talk to?", "human")],
             "hinglish": [("kisi insaan se baat karao", "human"), ("customer care se baat karni hai", "human"), ("mujhe call karo, baat karni hai", "human"),
                          ("koi aaya hi nahi tha", "issue"), ("box toota hua tha", "issue"), ("galat saman aaya hai", "issue"),
                          ("delivery boy ne badtameezi ki", "issue"), ("paise kat gaye par order nahi aaya", "issue")],
             "hi": [("मुझे किसी इंसान से बात करनी है", "human"), ("कस्टमर केयर से बात कराइए", "human"), ("कोई आया ही नहीं था", "issue"),
                    ("सामान टूटा हुआ था", "issue"), ("गलत सामान आया है", "issue"), ("पैसे कट गए हैं", "issue")]}
    for lang in lines:
        for h, (t, i) in itertools.product(HELLO[lang], lines[lang]):
            yield out(rng.choice((N, N, R)), lang, [h + t], {"action": "escalate"}, i)


def status_offtopic(rng):
    status = {"en": ["where is my order?", "when will it come?", "track my parcel", "what is the status of my delivery"],
              "hinglish": ["mera order kahan hai", "parcel kab aayega", "delivery ka status kya hai", "mera saman kahan tak pahucha"],
              "hi": ["मेरा ऑर्डर कहाँ है", "पार्सल कब आएगा", "डिलीवरी का स्टेटस क्या है"]}
    off = {"en": ["who won the match?", "what is the weather today", "lol", "are you a robot?", "good morning"],
           "hinglish": ["match kaun jeeta", "kya kar rahe ho", "tum robot ho kya", "good morning bhai"], "hi": ["मैच कौन जीता", "आज मौसम कैसा है", "आप कौन हैं"]}
    for lang in status:
        for h, t in itertools.product(HELLO[lang][:2], status[lang]):
            yield out(rng.choice((N, F)), lang, [h + t], {"action": "redirect"}, "status")
        for h, t in itertools.product(HELLO[lang][:3], off[lang]):
            yield out(N, lang, [h + t], {"action": "redirect"}, "offtopic")


def more_languages(rng):
    rows = {"ta": [("நாளை மாலை வாங்க", 1, "evening"), ("நாளை மறுநாள் காலை அனுப்புங்கள்", 2, "morning"), ("naalai maalai vaanga", 1, "evening")],
            "bn": [("আগামীকাল সন্ধ্যায় আসুন", 1, "evening"), ("পরশু সকালে পাঠান", 2, "morning")], "te": [("రేపు సాయంత్రం రండి", 1, "evening"), ("ఎల్లుండి ఉదయం పంపండి", 2, "morning")],
            "kn": [("ನಾಳೆ ಸಂಜೆ ಬನ್ನಿ", 1, "evening"), ("ನಾಡಿದ್ದು ಬೆಳಿಗ್ಗೆ ಕಳುಹಿಸಿ", 2, "morning")], "ml": [("നാളെ വൈകുന്നേരം വരൂ", 1, "evening"), ("മറ്റന്നാൾ രാവിലെ അയയ്ക്കൂ", 2, "morning")],
            "gu": [("કાલે સાંજે આવજો", 1, "evening"), ("પરમદિવસે સવારે મોકલો", 2, "morning")], "mr": [("उद्या संध्याकाळी या", 1, "evening"), ("परवा सकाळी पाठवा", 2, "morning")],
            "pa": [("ਕੱਲ੍ਹ ਸ਼ਾਮ ਨੂੰ ਆ ਜਾਓ", 1, "evening"), ("ਪਰਸੋਂ ਸਵੇਰੇ ਭੇਜੋ", 2, "morning")], "or": [("କାଲି ସନ୍ଧ୍ୟାରେ ଆସନ୍ତୁ", 1, "evening"), ("ପଅରଦିନ ସକାଳେ ପଠାନ୍ତୁ", 2, "morning")]}
    pay = {"ta": "ஆன்லைனில் செலுத்துகிறேன்", "bn": "অনলাইনে টাকা দেব", "te": "ఆన్‌లైన్‌లో చెల్లిస్తాను", "kn": "ಆನ್‌ಲೈನ್ ಪಾವತಿ ಮಾಡುತ್ತೇನೆ", "ml": "ഓൺലൈനായി പണമടയ്ക്കാം",
           "gu": "ઓનલાઈન ચૂકવીશ", "mr": "ऑनलाइन पैसे देईन", "pa": "ਆਨਲਾਈਨ ਪੈਸੇ ਦੇਵਾਂਗਾ", "or": "ଅନଲାଇନ ଟଙ୍କା ଦେବି"}
    for lang, cases in rows.items():
        for t, d, s in cases:
            for reason in (N, F):
                yield confirm(reason, lang, t, {"action": "reattempt", "day_offset": d, "slot": s}, "reschedule", rng)
        yield confirm(C, lang, pay[lang], {"action": "prepaid"}, "prepaid", rng)


def ambiguous(rng):
    """The right move is to write nothing and ask, or to take the customer's later, clear answer."""
    ask = {"action": "redirect"}  # still open, nothing written
    unclear = [("en", "maybe tomorrow, not sure"), ("en", "tomorrow or the day after"), ("en", "sometime this week"), ("en", "I'll let you know"), ("en", "either morning or evening"),
               ("en", "not tomorrow"), ("en", "let me check with my wife"), ("en", "hmm ok"), ("en", "next week maybe"), ("en", "whenever you want"), ("en", "Sunday morning would be best"),
               ("en", "should I pay online or keep cash?"), ("en", "if I pay online do I get it faster?"), ("en", "might cancel, thinking about it"), ("en", "I was not at home"),
               ("hinglish", "kal ya parso"), ("hinglish", "shayad kal"), ("hinglish", "dekhta hu, batata hu"), ("hinglish", "kabhi bhi aa jao"), ("hinglish", "subah ya shaam koi bhi"),
               ("hinglish", "kal nahi"), ("hinglish", "abhi pata nahi"), ("hinglish", "ghar pe nahi tha"), ("hinglish", "agle hafte dekhte hain"), ("hinglish", "Sunday ko aana"),
               ("hinglish", "online karu ya cash du?"), ("hinglish", "soch raha hu cancel karu ya nahi"), ("hinglish", "ghar wale se puch ke batata hu"),
               ("hi", "कल या परसों"), ("hi", "शायद कल"), ("hi", "अभी पता नहीं"), ("hi", "बाद में बताता हूँ"), ("hi", "मैं घर पर नहीं था"), ("hi", "रविवार को आइए")]
    for lang, t in unclear:
        yield out(rng.choice((N, F)), lang, [t], ask, "unclear")
    half = [("en", "tomorrow", "in the evening", 1, "evening"), ("en", "evening", "tomorrow", 1, "evening"), ("en", "day after", "morning please", 2, "morning"), ("en", "after 5", "tomorrow", 1, "evening"),
            ("hinglish", "kal", "shaam ko", 1, "evening"), ("hinglish", "dopahar mein", "parso", 2, "afternoon"), ("hinglish", "parso", "subah", 2, "morning"),
            ("hi", "कल", "शाम को", 1, "evening"), ("hi", "सुबह", "परसों", 2, "morning")]
    for lang, a, b, d, s in half:
        for h in HELLO[lang][:2]:
            yield confirm(N, lang, h + a, {"action": "reattempt", "day_offset": d, "slot": s}, "reschedule", rng, b)
    change = [("en", "tomorrow evening", "no wait, morning", 1, "morning"), ("en", "tomorrow morning", "actually day after tomorrow", 2, "morning"), ("en", "cancel it", "no don't cancel, come tomorrow evening", 1, "evening"),
              ("hinglish", "kal shaam ko", "nahi nahi subah", 1, "morning"), ("hinglish", "kal subah aa jao", "ruko, parso subah", 2, "morning"), ("hinglish", "cancel kar do", "nahi mat karo, kal shaam ko bhej do", 1, "evening"),
              ("hi", "कल शाम को", "नहीं, सुबह", 1, "morning"), ("hi", "कल सुबह", "नहीं, परसों सुबह", 2, "morning")]
    for lang, a, b, d, s in change:
        first = "dont_want" if "cancel" in a else "reschedule"  # the first message really is a cancellation
        for h in HELLO[lang][:2]:
            yield confirm(N, lang, h + a, {"action": "reattempt", "day_offset": d, "slot": s}, first, rng, b)
    # "yes" words that are not a yes: the booking must not be written
    notyes = [("en", "tomorrow evening", x) for x in ("not ok", "yes but not sure", "that's not right", "ok wait", "is that right?", "no")] + \
             [("hinglish", "kal shaam ko", x) for x in ("nahi theek nahi hai", "haan lekin pakka nahi", "ruko abhi", "sahi hai kya?", "galat hai")] + \
             [("hi", "कल शाम को", x) for x in ("ठीक नहीं है", "नहीं", "यह गलत है")]
    for lang, a, b in notyes:
        for h in HELLO[lang][:2]:
            yield out(N, lang, [h + a, b], ask, "reschedule")
    two = [("en", "nobody came yesterday, come tomorrow evening", 1, "evening"), ("en", "no cash but come tomorrow evening", 1, "evening"),
           ("hinglish", "koi aaya nahi tha, kal shaam ko bhejo", 1, "evening"), ("hinglish", "cash nahi hai, parso subah aana", 2, "morning")]
    for lang, t, d, s in two:
        yield confirm(N, lang, t, {"action": "reattempt", "day_offset": d, "slot": s}, "reschedule", rng)


def build() -> list[dict]:
    rng, rows = random.Random(750), []
    for cat, want in PLAN.items():
        pool, seen = [], set()
        for c in globals()[cat](rng):
            k = (c["reason_code"], tuple(c["customer_turns"]))
            if k not in seen:
                seen.add(k)
                pool.append(c)
        if len(pool) < want:
            raise SystemExit(f"{cat}: only {len(pool)} different chats, need {want}")
        rows += [{"category": cat, **c} for c in (pool if len(pool) == want else rng.sample(pool, want))]
    return [{"conversation_id": f"SYN{i:04d}", "city": "Delhi", "brand": "Snitch", **r} for i, r in enumerate(rows, 1)]


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(__file__), "..", "data", "suite_synthetic.jsonl")
    rows = build()
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    print(len(rows), "chats,", len({r["customer_turns"][0] for r in rows}), "different first messages")
