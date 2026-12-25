"""Writes data/blind5_conversations.jsonl: a fifth unseen set, written on 25 Dec.

Run live, blind4 showed four weak spots (clock times taken for addresses, the AI overruling a
day the rules had right, the AI not knowing we had just asked about payment, "no cash" hiding a
second half). This set was written BEFORE those were fixed, to check the fixes on new wording
and not on the chats that revealed them. No weekday names and only today/tomorrow, so it can be
played on the live site on any day before a Saturday.
"""
import json
import os

from eval.make_blind2 import BYE, NOP, OPT, P, RED, RTO
from eval.make_holdout import C, N, R, re

CASES = [
    (N, "en", ["Tomorrow works, but only once I finish work, post 6", "yes"], re(1, "evening")),
    (N, "en", ["kids are asleep till 9, so tomorrow just after that", "yes"], re(1, "morning")),
    (N, "en", ["I'll be back from the gym tomorrow by 7, evening I mean", "yes"], re(1, "evening")),
    (N, "en", ["my mom is home tomorrow around lunch, give it to her", "yes"], re(1, "afternoon")),
    (N, "hinglish", ["kal meeting hai, 5 ke baad hi free hounga", "haan"], re(1, "evening")),
    (N, "hinglish", ["mummy ghar pe hongi kal, 1 ke aaspaas de dena", "haan"], re(1, "afternoon")),
    (N, "hinglish", ["kal college se laut ke, 6 tak pahunch jaunga", "haan"], re(1, "evening")),
    (N, "hinglish", ["kal office nikalne se pehle de jao", "haan"], re(1, "morning")),
    (N, "hi", ["कल बच्चों के स्कूल जाने के बाद घर पर हूँ, सुबह ही", "हाँ"], re(1, "morning")),
    (N, "hi", ["कल दफ्तर से आने के बाद मिल सकता हूँ", "हाँ"], re(1, "evening")),
    (N, "ta", ["நாளைக்கு சாப்பாட்டு நேரத்துல வீட்ல இருப்பேன்", "ஆமா"], re(1, "afternoon")),
    (C, "en", ["Can I just do it on my phone right away?", "yes"], P),
    (C, "en", ["No notes on me, but I can transfer it", "yes"], P),
    (C, "en", ["is a bank transfer okay", "yes"], P),
    (C, "hinglish", ["cash khatam ho gaya, mobile se kar deta hu", "haan"], P),
    (C, "hinglish", ["paise account me hai, waha se le lo", "haan"], P),
    (C, "hi", ["कैश नहीं है, फ़ोन से भेज दूँ?", "हाँ"], P),
    (C, "ta", ["கையில பணம் இல்ல, போன்ல அனுப்பட்டுமா", "ஆமா"], P),
    (R, "en", ["my brother already got me one, so no use for it", "yes"], RTO),
    (R, "hinglish", ["mann badal gaya, ab rakhna nahi hai", "haan"], RTO),
    (N, "en", ["please never text this number again"], OPT),
    (R, "hinglish", ["kuch kam karo to soch sakta hu"], NOP),
    (N, "en", ["is it going to rain today?"], RED),
    (N, "hinglish", ["kal subah", "ek min, bhai se puch leta hu pehle"], NOP),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "blind5_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"BLINDE{i:03d}", "reason_code": reason, "language": lang,
                                "city": "Delhi", "brand": "Snitch", "customer_turns": turns, "gold": gold},
                               ensure_ascii=False) + "\n")
    print(len(CASES), "conversations ->", os.path.normpath(out))
