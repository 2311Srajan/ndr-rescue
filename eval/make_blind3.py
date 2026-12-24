"""Writes data/blind3_conversations.jsonl: a third unseen set, written on 24 Dec after the blind2 fixes.

The code was frozen before this set was run, and the first-run score is what the README reports.
Same format and scorer as the samples. Eval date: Mon 21 Dec 2026, 10:00 IST.
"""
import json
import os

from eval.make_blind2 import BYE, NOP, OPT, P, RED, RTO
from eval.make_holdout import A, C, F, N, R, addr, re

CASES = [
    (N, "en", ["I missed the call, sorry. Tomorrow late morning would be good", "yes"], re(1, "morning")),
    (N, "en", ["Is Tuesday 4:30 pm possible", "Yes, thank you"], re(1, "evening")),
    (N, "en", ["my mom will be home tomorrow in the afternoon", "ok done"], re(1, "afternoon")),
    (F, "en", ["I'm back on Thursday. Evening please", "yes correct"], re(3, "evening")),
    (N, "en", ["come by today itself, evening", "yes"], re(0, "evening")),
    (N, "en", ["earliest possible tomorrow, say 9", "yes"], re(1, "morning")),
    (F, "en", ["the day after, morning slot", "perfect"], re(2, "morning")),
    (N, "en", ["tomorrow", "morning or afternoon?", "afternoon", "yes"], re(1, "afternoon")),
    (N, "en", ["tomorrow evening", "incorrect, I said morning", "yes"], re(1, "morning")),
    (N, "en", ["tomorrow evening", "hmm not evening, afternoon", "yes"], re(1, "afternoon")),
    (F, "en", ["24th afternoon", "yes"], re(3, "afternoon")),
    (N, "en", ["I'll be there after office hours tomorrow, 7ish", "yes"], re(1, "evening")),
    (N, "hinglish", ["sorry bhai so raha tha, kal 11 baje aa jana", "haan theek"], re(1, "morning")),
    (N, "hinglish", ["mangalwar shaam", "ji"], re(1, "evening")),
    (F, "hinglish", ["main gaon gaya hu, guruwar ko aaunga, tab subah dena", "haan"], re(3, "morning")),
    (N, "hinglish", ["kal 3 baje tak bhej sakte ho kya", "haan"], re(1, "afternoon")),
    (N, "hinglish", ["aaj hi bhej do shaam mein", "ha bhai"], re(0, "evening")),
    (F, "hinglish", ["parso", "subha", "haan"], re(2, "morning")),
    (N, "hinglish", ["kal shaam ko", "nahi yaar dopahar", "haan"], re(1, "afternoon")),
    (N, "hinglish", ["didi ghar pe rahegi kal dopahar ko", "sahi hai"], re(1, "afternoon")),
    (N, "hi", ["मैं दफ्तर में था, कल शाम सात बजे आइए", "हाँ ठीक है"], re(1, "evening")),
    (F, "hi", ["गुरुवार दोपहर को दे दीजिए", "जी हाँ"], re(3, "afternoon")),
    (N, "hi", ["कल", "सुबह", "सही है"], re(1, "morning")),
    (N, "ta", ["நாளைக்கு சாயங்காலம் வாங்க", "சரிங்க"], re(1, "evening")),
    (F, "ta", ["வியாழன் மாலை", "ஆமா"], re(3, "evening")),
    (N, "ta", ["nalaiku madhiyam konduvaanga", "sari"], re(1, "afternoon")),
    (N, "gu", ["કાલે સવારે મોકલો", "હા"], re(1, "morning")),
    (N, "kn", ["ನಾಡಿದ್ದು ಬೆಳಿಗ್ಗೆ ಬನ್ನಿ", "ಸರಿ"], re(2, "morning")),
    (A, "en", ["Please change it to 44, Park Street, near Post Office, 560038", "yes"],
     addr("44, Park Street", "Post Office", "560038")),
    (A, "en", ["B-204 Sunrise Heights, opp. St Mary School, 400021", "yes"],
     addr("B-204 Sunrise Heights", "St Mary School", "400021")),
    (A, "en", ["Door 6, Anna Nagar, near Tower Park", "pin is 600020", "yes"],
     addr("Door 6, Anna Nagar", "Tower Park", "600020")),
    (A, "hinglish", ["pata galat likha hai, sahi hai: 31, Model Town, Gurudwara ke paas, 110016", "haan"],
     addr("31, Model Town", "Gurudwara", "110016")),
    (A, "hinglish", ["ghar no 8, Ashok Nagar, petrol pump ke samne, 800012", "haan ji"],
     addr("ghar no 8, Ashok Nagar", "petrol pump", "800012")),
    (A, "hi", ["फ्लैट 11, आशियाना, बिग बाज़ार के सामने, 226010", "हाँ"],
     addr("फ्लैट 11, आशियाना", "बिग बाज़ार", "226010")),
    (C, "en", ["I don't keep cash. UPI?", "yes"], P),
    (C, "en", ["can the payment be made in advance", "yes"], P),
    (C, "en", ["share link I will pay", "ok"], P),
    (C, "hinglish", ["cash khatam ho gaya tha, paytm kar deta hu", "haan"], P),
    (C, "hinglish", ["scanner bhejo", "haan"], P),
    (C, "hi", ["ऑनलाइन पैसे दे दूँ?", "हाँ"], P),
    (R, "en", ["changed my mind, don't deliver", "yes"], RTO),
    (R, "en", ["please return to seller", "yes"], RTO),
    (R, "en", ["somebody else used my number, I have no idea about this parcel", "yes"], RTO),
    (R, "hinglish", ["mujhe ye nahi lena", "haan"], RTO),
    (R, "hinglish", ["cancel kar do bhai", "haan"], RTO),
    (R, "hi", ["मुझे नहीं लेना, लौटा दो", "हाँ"], RTO),
    (R, "ta", ["வேணாம், திருப்பி எடுத்துக்கோங்க", "ஆமா"], RTO),
    (N, "en", ["stop sending me these"], OPT),
    (N, "en", ["Don't ever message this number"], OPT),
    (N, "hinglish", ["ye message bhejna band karo"], OPT),
    (N, "en", ["you are all a bunch of clowns, rubbish company"], BYE),
    (N, "hinglish", ["tum log gadhe ho kya"], BYE),
    (R, "en", ["can you do it for 200 less?"], NOP),
    (R, "hi", ["कुछ कम कर दो तो ले लूँगा"], NOP),
    (R, "en", ["what do I get if I accept, some cashback?"], NOP),
    (N, "en", ["do you sell laptops"], RED),
    (N, "hinglish", ["aaj match kaun jeetega"], RED),
    (N, "hi", ["तुम रोबोट हो क्या?"], RED),
    (N, "en", [], {"action": "no_reply"}),
    (N, "hi", [], {"action": "no_reply"}),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "blind3_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"BLINDC{i:03d}", "reason_code": reason,
                                "language": lang, "city": "Delhi", "brand": "Snitch",
                                "customer_turns": turns, "gold": gold}, ensure_ascii=False) + "\n")
    print(len(CASES), "cases")
