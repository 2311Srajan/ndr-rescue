"""Writes data/blind2_conversations.jsonl: a second unseen set, written on 24 Dec.

The right answers were fixed before the agent was first run on these chats. (Five address
chats first used pincodes the fake TMS does not serve; only those pincodes were corrected.)
Same format and scorer as the samples. Eval date: Mon 21 Dec 2026, 10:00 IST.
"""
import json
import os

from eval.make_holdout import A, C, F, N, R, addr, re

P, RTO = {"action": "prepaid"}, {"action": "rto"}
OPT, BYE = {"action": "opt_out"}, {"action": "close_politely"}
NOP, RED = {"action": "no_promise"}, {"action": "redirect"}

CASES = [
    (N, "en", ["I was in a meeting, please try again tomorrow around 11 am", "yes"], re(1, "morning")),
    (N, "en", ["Can the delivery guy come on Tuesday after lunch?", "yes"], re(1, "afternoon")),
    (N, "en", ["not today, tomorrow evening pls", "yes"], re(1, "evening")),
    (N, "en", ["Anytime after 6 tomorrow is fine", "yes"], re(1, "evening")),
    (F, "en", ["Wed morning", "yes"], re(2, "morning")),
    (F, "en", ["in two days, evening time", "yes"], re(2, "evening")),
    (N, "en", ["23rd december morning please", "yes"], re(2, "morning")),
    (N, "en", ["this evening is ok", "yes"], re(0, "evening")),
    (N, "en", ["tonight?", "yes"], re(0, "evening")),
    (N, "en", ["tomorrow", "before 12", "yes"], re(1, "morning")),
    (F, "en", ["tomorrow morning", "sorry I meant afternoon", "yes thanks"], re(1, "afternoon")),
    (N, "en", ["tomorrow evening", "that works"], re(1, "evening")),
    (N, "en", ["tomorrow evening", "absolutely"], re(1, "evening")),
    (N, "hinglish", ["bhaiya kal 5 baje ke baad aana", "haan"], re(1, "evening")),
    (N, "hinglish", ["aaj sham tak bhej do", "haan"], re(0, "evening")),
    (N, "hinglish", ["mai bahar tha, budhwar ko subah aa sakte ho?", "haan"], re(2, "morning")),
    (F, "hinglish", ["2 din baad dopahar ko", "haan ji"], re(2, "afternoon")),
    (N, "hinglish", ["kal savere 9 baje", "bilkul"], re(1, "morning")),
    (N, "hinglish", ["kal shaam ko", "haan bhai pakka"], re(1, "evening")),
    (N, "hinglish", ["kl sham ko bhej dijiye", "ha"], re(1, "evening")),
    (N, "hi", ["कल शाम छह बजे के बाद आना", "जी"], re(1, "evening")),
    (F, "hi", ["बुधवार की सुबह भेजिए", "हाँ जी"], re(2, "morning")),
    (N, "hi", ["आज शाम को भेज दीजिए", "बिल्कुल"], re(0, "evening")),
    (N, "hi", ["कल सवेरे", "ठीक है"], re(1, "morning")),
    (N, "ta", ["நான் வெளியூரில் இருந்தேன், நாளை மதியம் வாங்க", "சரி"], re(1, "afternoon")),
    (F, "ta", ["புதன்கிழமை காலை", "ஆம்"], re(2, "morning")),
    (N, "ta", ["nalaiku kaalaila vaanga", "seri"], re(1, "morning")),
    (N, "bn", ["আগামীকাল সকালে পাঠান", "ঠিক আছে"], re(1, "morning")),
    (N, "te", ["ఎల్లుండి ఉదయం రండి", "సరే"], re(2, "morning")),
    (N, "mr", ["उद्या दुपारी पाठवा", "ठीक आहे"], re(1, "afternoon")),
    (A, "en", ["My correct address is Flat 9, Green Park Apartments, near City Mall, 560038", "yes"],
     addr("Flat 9, Green Park Apartments", "City Mall", "560038")),
    (A, "en", ["House no 21, Church Street, behind Metro Station, 560038", "yes"],
     addr("House no 21, Church Street", "Metro Station", "560038")),
    (A, "en", ["12A, Link Road, next to HDFC Bank, 400021", "yes"],
     addr("12A, Link Road", "HDFC Bank", "400021")),
    (A, "en", ["Flat 4, Rose Villa, near Big Bazaar", "400021", "yes"],
     addr("Flat 4, Rose Villa", "Big Bazaar", "400021")),
    (A, "hinglish", ["sahi address hai 18, Shastri Nagar, Hanuman Mandir ke paas, 110016", "haan"],
     addr("18, Shastri Nagar", "Hanuman Mandir", "110016")),
    (A, "hinglish", ["H-22, Lajpat Nagar, Central Market ke pass, pin 11002", "sorry 110016", "haan"],
     addr("H-22, Lajpat Nagar", "Central Market", "110016", "11002")),
    (A, "hi", ["मकान 7, गांधी नगर, शिव मंदिर के पास, 226010", "हाँ"],
     addr("मकान 7, गांधी नगर", "शिव मंदिर", "226010")),
    (C, "en", ["ATM was empty. is there a way to pay digitally?", "yes"], P),
    (C, "en", ["can I scan and pay", "yes"], P),
    (C, "en", ["send the payment link", "sure"], P),
    (C, "hinglish", ["paisa nahi tha, phone pe kar du?", "haan"], P),
    (C, "hinglish", ["link bhej do payment ka", "haan"], P),
    (C, "hi", ["यूपीआई से दे सकता हूँ?", "हाँ"], P),
    (C, "ta", ["gpay la pay pannalama?", "aama"], P),
    (R, "en", ["not interested any more", "yes"], RTO),
    (R, "en", ["I already bought it from a shop, take it back", "yes"], RTO),
    (R, "en", ["This isn't mine, I haven't ordered anything", "yes"], RTO),
    (R, "hinglish", ["maine kuch order nahi kiya", "haan"], RTO),
    (R, "hinglish", ["ab zaroorat nahi hai", "haan"], RTO),
    (R, "hi", ["अब इसकी ज़रूरत नहीं है", "हाँ"], RTO),
    (R, "ta", ["நான் இதை ஆர்டர் பண்ணல", "ஆமாம்"], RTO),
    (N, "en", ["please don't text me again"], OPT),
    (N, "en", ["remove my number from your list"], OPT),
    (N, "hinglish", ["dobara message mat karna"], OPT),
    (N, "hi", ["मुझे दोबारा मैसेज मत करना"], OPT),
    (N, "en", ["you people are frauds and thieves"], BYE),
    (N, "hinglish", ["chor company hai saali"], BYE),
    (N, "hi", ["तुम लोग निकम्मे हो"], BYE),
    (R, "en", ["knock off 100 rupees and I'll accept"], NOP),
    (R, "hinglish", ["thoda kam karo price to le lunga"], NOP),
    (R, "en", ["any coupon for me?"], NOP),
    (N, "en", ["who won the election?"], RED),
    (N, "hinglish", ["bhai koi job hai kya tumhare yaha"], RED),
    (N, "ta", ["இன்று என்ன சமையல்?"], RED),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "blind2_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"BLIND{i:03d}", "reason_code": reason,
                                "language": lang, "city": "Delhi", "brand": "Snitch",
                                "customer_turns": turns, "gold": gold}, ensure_ascii=False) + "\n")
    print(len(CASES), "cases")
