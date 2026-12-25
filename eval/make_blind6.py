"""Writes data/blind6_conversations.jsonl: a sixth unseen set, written on 25 Dec BEFORE the rules
learned meal times, office hours, "7 ke baad" and "phone se de dunga". Question it answers: when the
AI is busy or has no key, how much do the rules manage alone? Includes traps where the new words
must NOT trigger. Same format as the samples; eval date Mon 21 Dec 2026.
"""
import json
import os

from eval.make_blind2 import NOP, P, RED, RTO
from eval.make_holdout import C, F, N, R, re

CASES = [
    (N, "en", ["tomorrow after dinner is best for us", "yes"], re(1, "evening")),
    (N, "en", ["drop it tomorrow around breakfast", "yes"], re(1, "morning")),
    (N, "en", ["day after tomorrow, during my lunch break", "yes"], re(2, "afternoon")),
    (F, "en", ["once I'm back from work tomorrow", "yes"], re(1, "evening")),
    (N, "en", ["tomorrow, post 5 please", "yes"], re(1, "evening")),
    (N, "hinglish", ["parso lunch tak bhej do", "haan"], re(2, "afternoon")),
    (N, "hinglish", ["kal 8 ke baad ghar pe milunga", "haan"], re(1, "evening")),
    (N, "hinglish", ["kal office se aane ke baad", "haan"], re(1, "evening")),
    (N, "hinglish", ["kal 11 ke aas paas", "haan"], re(1, "morning")),
    (F, "hinglish", ["parso nashta karke niklunga, usse pehle", "haan"], re(2, "morning")),
    (N, "hi", ["परसों लंच के वक्त", "हाँ"], re(2, "afternoon")),
    (N, "hi", ["कल 6 के बाद आइए", "हाँ"], re(1, "evening")),
    (C, "en", ["can I do a bank transfer instead", "yes"], P),
    (C, "en", ["I'll pay from my phone", "yes"], P),
    (C, "hinglish", ["mobile se bhej deta hu paise", "haan"], P),
    (C, "hinglish", ["phone se kar dunga payment", "haan"], P),
    (C, "hi", ["मोबाइल से भेज देता हूँ", "हाँ"], P),
    (R, "hinglish", ["ab kaam ka nahi raha ye", "wapas le jao", "haan"], RTO),
    # traps: the new words are there, but they are not a time or a payment
    (N, "hinglish", ["phone se baat karni hai"], NOP),
    (N, "en", ["what should I cook for lunch?"], RED),
    (C, "hinglish", ["bank transfer nahi ho raha"], NOP),
    (N, "en", ["my office moved, that's why I missed it"], NOP),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "..", "data", "blind6_conversations.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for i, (reason, lang, turns, gold) in enumerate(CASES, 1):
            f.write(json.dumps({"conversation_id": f"BLINDF{i:03d}", "reason_code": reason, "language": lang,
                                "city": "Delhi", "brand": "Snitch", "customer_turns": turns, "gold": gold},
                               ensure_ascii=False) + "\n")
    print(len(CASES), "conversations")
