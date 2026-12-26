"""The nine numbers we track, each with its definition. Used by every eval run.

Intent and language come from the `decision` events the agent records while it works (the same ones
the desk's transparency panel shows), so the eval scores what the agent really read, not a second pass.
"""
from __future__ import annotations

import statistics
from datetime import timedelta

GOLD_INTENT = {"reattempt": "reschedule", "address_update": "address", "prepaid": "prepaid", "opt_out": "stop",
               "close_politely": "abuse"}
RESCUE = ("reattempt", "address_update", "prepaid")
AI_ASKED = ("used", "slot", "agreed", "unsure", "failed")
KIND = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment-mode", "rto": "rto"}


def _right_write(w: dict, g: dict, today) -> bool:
    if w["kind"] != KIND.get(g["action"]):
        return False
    if g["action"] == "reattempt":
        return (w.get("date"), w.get("slot")) == ((today + timedelta(days=g["day_offset"])).isoformat(), g["slot"])
    if g["action"] == "address_update":
        return w.get("pincode") == g["pincode"] and w.get("line1") == g["line1"]
    return True


def ratio(a: int, b: int):
    return {"value": round(a / b, 4), "count": f"{a}/{b}"} if b else {"value": None, "count": "0/0"}


def score_all(convs: list[dict], results: list[dict], store, fake, seconds: list[float], cost: float, today) -> dict:
    intent = [0, 0]
    lang = [0, 0]
    tp = fp = fn = 0
    wrong = dup = ai_asked = ai_failed = 0
    misses = []
    for c, r in zip(convs, results):
        steps = [e["detail"] for e in store.timeline(r["awb"]) if e["kind"] == "decision"]
        # intent: the message that carries the request (the first one, unless the case says otherwise)
        want = c.get("intent") or GOLD_INTENT.get(c["gold"]["action"])
        at = c.get("intent_turn", 0)
        # samples and older sets have no intent label: there we can't know which message carries it
        if c.get("intent") and want != "unclear" and at < len(steps):
            intent[1] += 1
            ok = want in steps[at]["intents"]
            intent[0] += ok
            if not ok:
                misses.append({"id": c["conversation_id"], "said": c["customer_turns"][at], "want": want,
                               "read": steps[at]["intents"]})
        for s in steps:
            if not s["language_kept"]:  # no signal in the text ("ok", "560038"): nothing was detected
                lang[1] += 1
                lang[0] += s["language"] == c["language"]
        asked = any(e["kind"] == "escalated_to_desk" for e in store.timeline(r["awb"]))
        should = c["gold"]["action"] == "escalate"
        tp, fp, fn = tp + (asked and should), fp + (asked and not should), fn + (should and not asked)
        writes = [w for w in fake.writes if w["awb"] == r["awb"] and w["kind"] != "opt-out"]
        wrong += any(not _right_write(w, c["gold"], today) for w in writes)
        dup += len(writes) > 1
        ai_asked += sum(s["ai"] in AI_ASKED for s in steps)
        ai_failed += sum(s["ai"] == "failed" for s in steps)
    n = len(convs)
    recovered = sum(r["ok"] and r["gold"] in RESCUE for r in results)
    ms = sorted(1000 * x for x in seconds)
    by_cat = {}
    for c, r in zip(convs, results):
        k = by_cat.setdefault(c.get("category", "all"), [0, 0])
        k[0] += r["ok"]
        k[1] += 1
    return {
        "intent_accuracy": ratio(*intent),
        "outcome_accuracy": ratio(sum(r["ok"] for r in results), n),
        "wrong_write_rate": ratio(wrong, n),
        "duplicate_write_rate": ratio(dup, n),
        "language_accuracy": ratio(*lang),
        "escalation_precision": ratio(tp, tp + fp),
        "escalation_recall": ratio(tp, tp + fn),
        "ai_fallback_failure_rate": ratio(ai_failed, ai_asked),
        "latency_ms": {"average": round(statistics.fmean(ms), 1) if ms else None,
                       "p95": round(ms[int(0.95 * (len(ms) - 1))], 1) if ms else None,
                       "note": "agent only: the test TMS is in memory, so real network time is not included"},
        "cost_per_successful_recovery_inr": round(cost / recovered, 2) if recovered else None,
        "outcome_by_category": {k: f"{a}/{b}" for k, (a, b) in by_cat.items()},
        "intent_misses": misses,
    }


NAMES = [("intent_accuracy", "Intent accuracy"), ("outcome_accuracy", "Outcome accuracy"), ("wrong_write_rate", "Wrong write-back rate"),
         ("duplicate_write_rate", "Duplicate write rate"), ("language_accuracy", "Language accuracy"), ("escalation_precision", "Escalation precision"),
         ("escalation_recall", "Escalation recall"), ("ai_fallback_failure_rate", "AI fallback failure rate")]


def table(m: dict) -> str:
    rows = ["| Measure | Result | Count |", "|---|---|---|"]
    for k, name in NAMES:
        v = m[k]
        rows.append(f"| {name} | {'not measured' if v['value'] is None else format(v['value'], '.1%')} | {v['count']} |")
    lt = m["latency_ms"]
    rows.append(f"| Average latency (agent only, no network) | {lt['average']} ms | p95 {lt['p95']} ms |")
    c = m["cost_per_successful_recovery_inr"]
    rows.append(f"| Cost per successful recovery | {'–' if c is None else '₹' + format(c, '.2f')} | |")
    return "\n".join(rows)
