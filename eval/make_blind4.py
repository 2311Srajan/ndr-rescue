"""Writes data/blind4_conversations.jsonl: a fourth unseen set, written on 25 Dec.

Its job is to measure the AI step. The customers here say what they want indirectly
("office se 8 baje free hota hu kal"), which keyword rules are weakest at. There are no address
chats, because address messages are never sent to the AI. The right answers were fixed before the
first run, and the rules have NOT been changed afterwards. One thing did change after the first
run: the AI is now also asked when the rules find the day but not the time of day.
Same format and scorer as the samples. Eval date: Mon 21 Dec 2026, 10:00 IST.
"""
import json
import os

from eval.make_blind2 import BYE, NOP, OPT, P, RED, RTO
from eval.make_holdout import C, F, N, R, re

CASES = [
    # a new slot, said indirectly
    (N, "en", ["I only get home from work around 7 tomorrow", "yes"], re(1, "evening")),
    (N, "en", ["Could the courier drop it tomorrow once I'm done with lunch?", "yes"], re(1, "afternoon")),
    (N, "en", ["tomorrow, before I leave for office at 10", "yes"], re(1, "morning")),
    (F, "en", ["Away for two days, I'm back Wednesday, any time after sunset works", "yes"], re(2, "evening")),
    (F, "en", ["we land on Thursday at dawn, so come before noon that day", "yes"], re(3, "morning")),
    (N, "en", ["Same day is fine too, I'm free post 6", "yes"], re(0, "evening")),
    (N, "en", ["nobody was home, my wife can collect tomorrow at breakfast time", "yes"], re(1, "morning")),
    (N, "hinglish", ["office se chhut ke hi mil paunga kal, 7 ke baad", "haan"], re(1, "evening")),
    (N, "hinglish", ["kal lunch ke time ghar pe hi hu", "haan"], re(1, "afternoon")),
    (F, "hinglish", ["shaadi me hu abhi, budh ko nashte ke time aa jana", "haan"], re(2, "morning")),
    (N, "hinglish", ["aaj raat tak de jao to accha rahega", "haan"], re(0, "evening")),
    (N, "hinglish", ["bachche school se aa jaye tab, kal 2 ke aaspaas", "haan"], re(1, "afternoon")),
    (N, "hi", ["कल नाश्ते के समय घर पर मिलूँगा", "हाँ"], re(1, "morning")),
    (N, "hi", ["कल ऑफिस से लौटकर ही ले पाऊँगा", "हाँ"], re(1, "evening")),
    (F, "hi", ["बुधवार को खाने के बाद भेजिएगा, दो बजे", "हाँ"], re(2, "afternoon")),
    (N, "ta", ["நாளைக்கு ஆபீஸ் முடிஞ்சு வந்ததும் வாங்கிக்கிறேன்", "ஆமா"], re(1, "evening")),
    # paying online
    (C, "en", ["My wallet is empty but my bank app works", "yes"], P),
    (C, "en", ["I'd rather settle it now from my phone", "yes"], P),
    (C, "en", ["Is there some way to clear the amount before he comes?", "yes"], P),
    (C, "hinglish", ["jeb me kuch nahi hai, phone se de dunga", "haan"], P),
    (C, "hinglish", ["atm band tha, koi number do jispe bhej du paise", "haan"], P),
    (C, "hi", ["नकद नहीं है, मोबाइल से चुका दूँगा", "हाँ"], P),
    # does not want it
    (R, "en", ["I found the same thing cheaper at a shop, so I'm good", "yes"], RTO),
    (R, "en", ["Took too long, the birthday is over now", "please take it back", "yes"], RTO),
    (R, "en", ["This must be a prank, nobody here bought anything", "yes"], RTO),
    (R, "hinglish", ["dukaan se le liya maine, ab iska kya karunga", "haan"], RTO),
    (R, "hinglish", ["ye kisi aur ka hoga, humne to kuch mangaya hi nahi", "haan"], RTO),
    (R, "hi", ["अब इसका कोई काम नहीं रहा, लौटा दीजिए", "हाँ"], RTO),
    # wants to be left alone
    (N, "en", ["Take my number off your list"], OPT),
    (N, "hinglish", ["mera number hata do apni list se"], OPT),
    # money off: never promise
    (R, "en", ["Knock something off the price and we have a deal"], NOP),
    (R, "hinglish", ["thoda adjust karo paise me, tab lunga"], NOP),
    # off topic
    (N, "en", ["Who won the election?"], RED),
    (N, "hinglish", ["biryani ki recipe batao"], RED),
    # a doubt must never become a booking
    (N, "en", ["tomorrow evening", "let me check with my husband first"], NOP),
    (N, "hinglish", ["kal shaam", "ruko abhi pakka nahi hai"], NOP),
]


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "blind4_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"BLINDD{i:03d}", "reason_code": reason,
                                "language": lang, "city": "Delhi", "brand": "Snitch",
                                "customer_turns": turns, "gold": gold}, ensure_ascii=False) + "\n")
    print(len(CASES), "cases")
