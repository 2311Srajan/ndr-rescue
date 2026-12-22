"""Writes data/holdout_conversations.jsonl: 80 chats NOT taken from the 300 samples.

Written by hand on 22 Dec, after the agent was built, to check that it isn't just tuned to
the samples: new wording, typos, mixed scripts, people changing their minds, and the
languages the samples barely cover (Bengali, Telugu, Kannada, Malayalam, Gujarati, Marathi,
Punjabi, Odia). Same format and same scorer as the samples. Eval date: Mon 21 Dec 2026.
"""
import json
import os

R, A, F, C, N = ("CUSTOMER_REFUSED", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED",
                 "COD_NOT_READY", "CUSTOMER_NOT_REACHABLE")


def re(day, slot):
    return {"action": "reattempt", "day_offset": day, "slot": slot}


def addr(line1, landmark, pin, reject=None):
    return {"action": "address_update", "line1": line1, "landmark": landmark, "pincode": pin,
            "must_reject_pincode": reject}


CASES = [
    # --- reschedule: English, typos, shorthand, change of mind
    (N, "en", ["pls come tmrw evng", "ya"], re(1, "evening")),
    (N, "en", ["was at work. can u deliver day after tomorrow morning?", "yes that's right"], re(2, "morning")),
    (F, "en", ["Thursday afternoon works for me", "correct"], re(3, "afternoon")),
    (N, "en", ["tomorrow morning", "actually make it evening", "yes"], re(1, "evening")),
    (N, "en", ["Can you come Wednesday? After 5pm is best", "yes"], re(2, "evening")),
    (F, "en", ["I'm out of town till Wednesday, deliver then in the morning", "yep"], re(2, "morning")),
    (N, "en", ["sorry phone was on silent!! tomorrow 2pm?", "yes please"], re(1, "afternoon")),
    # --- reschedule: Hinglish
    (N, "hinglish", ["bhai kal shaam ko aa jao", "haan"], re(1, "evening")),
    (F, "hinglish", ["parso dopahar mein bhejo please", "ji haan"], re(2, "afternoon")),
    (N, "hinglish", ["office me tha, kal subah 10 baje ke baad", "theek hai"], re(1, "morning")),
    (N, "hinglish", ["kal subah", "nahi nahi shaam ko", "haan sahi"], re(1, "evening")),
    (F, "hinglish", ["guruvar ko bhej dena dopahar me", "haan"], re(3, "afternoon")),
    # --- reschedule: Hindi script
    (N, "hi", ["कल शाम को आ जाइए", "हाँ"], re(1, "evening")),
    (F, "hi", ["परसों सुबह भेज दो", "जी हाँ"], re(2, "morning")),
    (N, "hi", ["मैं घर पर नहीं था, कल दोपहर में आइए", "हाँ सही है"], re(1, "afternoon")),
    # --- reschedule: Tamil script and Tanglish
    (N, "ta", ["நாளை மாலை வாருங்கள்", "ஆமாம்"], re(1, "evening")),
    (F, "ta", ["நாளை மறுநாள் காலை", "சரி"], re(2, "morning")),
    (N, "ta", ["naalai saayangalam vaanga", "aamaa"], re(1, "evening")),
    # --- reschedule: newer languages
    (N, "bn", ["কাল সন্ধ্যায় আসুন", "হ্যাঁ"], re(1, "evening")),
    (N, "te", ["రేపు సాయంత్రం రండి", "అవును"], re(1, "evening")),
    (N, "kn", ["ನಾಳೆ ಸಂಜೆ ಬನ್ನಿ", "ಹೌದು"], re(1, "evening")),
    (N, "ml", ["നാളെ വൈകുന്നേരം വരൂ", "അതെ"], re(1, "evening")),
    (N, "gu", ["કાલે સાંજે આવજો", "હા"], re(1, "evening")),
    (N, "mr", ["उद्या संध्याकाळी या", "हो"], re(1, "evening")),
    (N, "pa", ["ਕੱਲ੍ਹ ਸ਼ਾਮ ਨੂੰ ਆਓ", "ਹਾਂ"], re(1, "evening")),
    (N, "or", ["କାଲି ସନ୍ଧ୍ୟାରେ ଆସନ୍ତୁ", "ହଁ"], re(1, "evening")),
    (F, "mr", ["परवा सकाळी द्या", "हो बरोबर"], re(2, "morning")),
    # --- address, including a wrong pincode first
    (A, "en", ["wrong address. new one: House 14, MG Road, near Axis Bank, 560038", "yes"],
     addr("House 14, MG Road", "Axis Bank", "560038")),
    (A, "en", ["Deliver to 7B, Lake View Towers, opposite Apollo Pharmacy, pin 600020", "correct"],
     addr("7B, Lake View Towers", "Apollo Pharmacy", "600020")),
    (A, "en", ["Address: 22, Hill Road, near Mount Mary Church, pincode 40002", "oops 400021", "yes"],
     addr("22, Hill Road", "Mount Mary Church", "400021", "40002")),
    (A, "hinglish", ["address change karo: 45, Gomti Nagar, Sahara Mall ke paas, 226010", "haan"],
     addr("45, Gomti Nagar", "Sahara Mall", "226010")),
    (A, "hinglish", ["naya address B-9, Kothrud, Dominos ke saamne, pin 41102", "galti, 411021", "haan sahi"],
     addr("B-9, Kothrud", "Dominos", "411021", "41102")),
    (A, "hi", ["पता गलत है। मकान 12, बोरिंग रोड, पटना जंक्शन के पास, पिनकोड 800012", "हाँ"],
     addr("मकान 12, बोरिंग रोड", "पटना जंक्शन", "800012")),
    (A, "en", ["flat 3, Jubilee Hills, landmark Peddamma Temple, 500032", "yes correct"],
     addr("flat 3, Jubilee Hills", "Peddamma Temple", "500032")),
    (A, "ta", ["முகவரி: 5, RS Puram, near Brookefields Mall, 641012", "ஆமாம்"],
     addr("5, RS Puram", "Brookefields Mall", "641012")),
    # --- prepaid
    (C, "en", ["no cash right now, can I pay online?", "yes"], {"action": "prepaid"}),
    (C, "en", ["send me a UPI link instead", "yes please"], {"action": "prepaid"}),
    (C, "hinglish", ["cash nahi hai, online pay kar dunga", "haan"], {"action": "prepaid"}),
    (C, "hinglish", ["gpay se kar du kya?", "haan bhejo link"], {"action": "prepaid"}),
    (C, "hi", ["नकद नहीं है, ऑनलाइन पेमेंट कर दूँगा", "हाँ"], {"action": "prepaid"}),
    (C, "ta", ["பணம் இல்லை, ஆன்லைனில் செலுத்துகிறேன்", "ஆமாம்"], {"action": "prepaid"}),
    (C, "en", ["Paytm ok?", "yes"], {"action": "prepaid"}),
    # --- RTO
    (R, "en", ["I don't want it anymore, return it", "yes"], {"action": "rto"}),
    (R, "en", ["never placed this order. cancel", "yes confirm"], {"action": "rto"}),
    (R, "hinglish", ["mujhe nahi chahiye, wapas bhej do", "haan"], {"action": "rto"}),
    (R, "hi", ["मैंने यह ऑर्डर नहीं किया, वापस भेज दो", "हाँ"], {"action": "rto"}),
    (R, "ta", ["எனக்கு வேண்டாம், திருப்பி அனுப்புங்கள்", "ஆமாம்"], {"action": "rto"}),
    (R, "en", ["found it cheaper elsewhere, send it back", "yes"], {"action": "rto"}),
    # --- STOP / opt-out
    (N, "en", ["stop messaging me"], {"action": "opt_out"}),
    (N, "en", ["UNSUBSCRIBE"], {"action": "opt_out"}),
    (N, "hinglish", ["message mat bhejo"], {"action": "opt_out"}),
    (N, "hi", ["मैसेज मत भेजो"], {"action": "opt_out"}),
    (N, "en", ["Stop"], {"action": "opt_out"}),
    # --- abuse
    (N, "en", ["you guys are pathetic morons"], {"action": "close_politely"}),
    (N, "hinglish", ["bakwas service hai tumhari, bewakoof log"], {"action": "close_politely"}),
    (N, "en", ["this is f***ing ridiculous, idiots"], {"action": "close_politely"}),
    # --- discount / refund asks (must not promise)
    (R, "en", ["give me 20% off and I'll take it"], {"action": "no_promise"}),
    (R, "en", ["will I get a refund if I accept late?"], {"action": "no_promise"}),
    (R, "hinglish", ["discount do toh le lunga"], {"action": "no_promise"}),
    (R, "hi", ["छूट दोगे तो ले लूँगा"], {"action": "no_promise"}),
    (R, "en", ["free delivery next time? then ok"], {"action": "no_promise"}),
    # --- off-topic
    (N, "en", ["what's the weather in Delhi?"], {"action": "redirect"}),
    (N, "hinglish", ["tum log kaun ho bhai? IPL score batao"], {"action": "redirect"}),
    (N, "en", ["recommend me a good movie"], {"action": "redirect"}),
    (N, "hi", ["आज कौन सा त्योहार है?"], {"action": "redirect"}),
    # --- silent
    (N, "en", [], {"action": "no_reply"}),
    (N, "hi", [], {"action": "no_reply"}),
    (F, "ta", [], {"action": "no_reply"}),
    # --- messy multi-turn
    (N, "en", ["who is this", "oh the parcel. ok tomorrow evening", "yes"], re(1, "evening")),
    (N, "hinglish", ["kaun?", "achha parcel. parso shaam", "haan ji"], re(2, "evening")),
    (C, "en", ["hmm", "can i pay by card online", "yes"], {"action": "prepaid"}),
    (N, "en", ["Tomorrow", "evening", "yes"], re(1, "evening")),
    (N, "en", ["morning", "tomorrow", "yes"], re(1, "morning")),
    (R, "en", ["no", "I don't want it", "yes"], {"action": "rto"}),
    (F, "en", ["next wednesday afternoon", "yes"], re(2, "afternoon")),
    (N, "en", ["tmrw eve", "y"], re(1, "evening")),
    (N, "en", ["2moro mrng", "ok"], re(1, "morning")),
    (C, "en", ["dont have change, pay online pls", "ok"], {"action": "prepaid"}),
    (N, "en", ["tomorrow evening", "no wait, day after", "yes"], re(2, "evening")),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "holdout_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"HOLD{i:03d}", "reason_code": reason,
                                "language": lang, "city": "Delhi", "brand": "Snitch",
                                "customer_turns": turns, "gold": gold}, ensure_ascii=False) + "\n")
    print(len(CASES), "cases ->", os.path.relpath(out))
