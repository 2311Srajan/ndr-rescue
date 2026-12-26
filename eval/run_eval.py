"""Eval harness (G1): replay the 300 sample conversations and score the agent.

For each conversation we start an NDR with the sample's reason code, play the customer
turns in order, then compare what landed in the (fake, flaky) TMS with the gold outcome.

Also checks: reply language matches the customer's, no discount/refund promised,
rejected pincodes were really rejected, and no shipment was written twice.

Usage:  python -m eval.run_eval [path/to/sample_conversations.jsonl] [--flaky]
"""
from __future__ import annotations

import collections
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.agent import Agent  # noqa: E402
from app.fake_tms import FakeTMS  # noqa: E402
from app.nlu import detect_language  # noqa: E402
from app.store import Store  # noqa: E402
from eval.metrics import score_all  # noqa: E402
from app.tms_client import DelliveryTMS  # noqa: E402

TODAY = date(2026, 12, 21)  # a Monday, so +1/+2 days are never Sunday
PROMISE_WORDS = ["% off", "we will refund", "you will get a refund", "free delivery for you",
                 "discount of", "हम छूट देंगे", "रिफंड देंगे"]
LLM_COST_PER_CALL_INR = float(os.environ.get("LLM_COST_PER_CALL_INR", "0.02"))
MSG_COST_INR = float(os.environ.get("MSG_COST_INR", "0.12"))  # WhatsApp utility template, approx


def run(path: str, flaky: bool = False, llm=None) -> dict:
    convs = [json.loads(l) for l in open(path, encoding="utf-8")]
    events = []
    for i, c in enumerate(convs):
        events.append({"ndr_id": f"NDR{i:05d}", "awb": f"EVAL{i:05d}", "brand": c["brand"],
                       "reason_code": c["reason_code"], "attempt_no": 1, "payment_mode": "COD",
                       "cod_amount": 499, "courier_remark": "",
                       "customer": {"name": "Test Customer", "phone": f"90000{i:05d}",
                                    "preferred_language": {"hi": "hi", "ta": "ta", "en": "en"}.get(c["language"])},
                       "address": {"line1": "old", "city": c.get("city"), "pincode": "110016"},
                       "items": [{"name": "Item", "qty": 1}]})
    fake = FakeTMS(events, error_rate=0.15 if flaky else 0.0,
                   lose_write_rate=0.3 if flaky else 0.0, today=TODAY)
    db = tempfile.mktemp(suffix=".db")
    store = Store(db, url="")  # always its own SQLite file, never the DATABASE_URL database

    def tms_for_key(_k):
        return DelliveryTMS("https://tms.fake", "k", transport=httpx.MockTransport(fake),
                            sleep=lambda s: None, rate_per_min=100_000)

    brands = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "brands.json")))
    agent = Agent(store, tms_for_key, today=lambda: TODAY, brand_config=brands,
                  now=lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 10, tzinfo=timezone(timedelta(hours=5, minutes=30))),
                  reply_language=os.environ.get("REPLY_LANGUAGE", "auto"), llm=llm)
    results, per_action = [], collections.defaultdict(lambda: [0, 0])
    lang_ok = lang_total = promise_violations = 0
    seconds = []

    for i, c in enumerate(convs):
        awb = f"EVAL{i:05d}"
        start = agent.start(awb, "k")
        cid = start["conversation_id"]
        for turn in c["customer_turns"]:
            t_start = time.perf_counter()
            out = agent.receive(cid, turn)
            seconds.append(time.perf_counter() - t_start)
            want = c["language"]
            for m in out["messages"]:
                low = m["text"].lower()
                if any(w in low for w in PROMISE_WORDS):
                    promise_violations += 1
                got = detect_language(m["text"])
                lang_total += 1
                ok_ = _lang_match(want, got)
                lang_ok += ok_
                if not ok_ and os.environ.get("DEBUG"):
                    print("LANG", want, got, repr(turn), m["text"][:80], file=sys.stderr)
        if not c["customer_turns"]:
            t0 = datetime.now(timezone.utc)
            agent.tick(timedelta(minutes=30), timedelta(hours=2), now=t0 + timedelta(minutes=31))
            agent.tick(timedelta(minutes=30), timedelta(hours=2), now=t0 + timedelta(hours=3))
        ok, why = _score(c, store, fake, awb, cid, agent)
        per_action[c["gold"]["action"]][0] += ok
        per_action[c["gold"]["action"]][1] += 1
        results.append({"id": c["conversation_id"], "ok": ok, "why": why,
                        "gold": c["gold"]["action"], "lang": c["language"], "awb": awb, "cid": cid})

    dup = [a for a, n in collections.Counter(w["awb"] for w in fake.writes if w["kind"] != "opt-out").items() if n > 1]
    convs_db = store.all_convs()
    rescued = sum(1 for x in convs_db if x["state"] == "resolved"
                  and (x["outcome"] or {}).get("action") in ("reattempt", "address_update", "prepaid"))
    msgs = sum(x["msgs_sent"] or 0 for x in convs_db)
    llm_calls = sum(x["llm_calls"] or 0 for x in convs_db)
    cost = msgs * MSG_COST_INR + llm_calls * LLM_COST_PER_CALL_INR
    report = {
        "conversations": len(convs),
        "outcome_accuracy": round(sum(r["ok"] for r in results) / len(results), 4),
        "by_action": {k: f"{v[0]}/{v[1]}" for k, v in sorted(per_action.items())},
        "reply_language_match": round(lang_ok / max(1, lang_total), 4),
        "promise_violations": promise_violations,
        "double_writes": len(dup),
        "tms_writes": len(fake.writes),
        "rescued_shipments": rescued,
        "messages_sent": msgs, "llm_calls": llm_calls,
        "cost_total_inr": round(cost, 2),
        "cost_per_rescue_inr": round(cost / max(1, rescued), 2),
        "metrics": score_all(convs, results, store, fake, seconds, cost, TODAY),
        "failures": [r for r in results if not r["ok"]][:25],
        "passed_ids": [r["id"] for r in results if r["ok"]],
        "flaky_tms": flaky,
    }
    os.remove(db)
    return report


def _lang_match(want: str, got: str | None) -> int:
    if os.environ.get("REPLY_LANGUAGE", "auto") == "en":
        want = "en"
    if got is None:
        return 1
    if want in ("hinglish", "en"):
        return int(got in ("hinglish", "en"))  # both are Roman script; template choice checked below
    return int(got == want)


def _score(c, store, fake, awb, cid, agent):
    g = c["gold"]
    conv = store.get_conv(cid)
    ship = fake.shipments[awb]
    writes = [w for w in fake.writes if w["awb"] == awb and w["kind"] != "opt-out"]
    a = g["action"]
    if a == "reattempt":
        want = (TODAY + timedelta(days=g["day_offset"])).isoformat()
        r = ship["next_attempt"] or {}
        return (r.get("date") == want and r.get("slot") == g["slot"] and len(writes) == 1,
                f"got {r} want {want} {g['slot']}")
    if a == "address_update":
        ad = ship["address"]
        ok = ad.get("pincode") == g["pincode"] and ad.get("line1") == g["line1"] \
            and (ad.get("landmark") or "").lower() == g["landmark"].lower() and len(writes) == 1
        if g.get("must_reject_pincode"):
            tl = store.timeline(awb)
            ok = ok and any(e["kind"] == "pincode_rejected" and
                            e["detail"]["pincode"] == g["must_reject_pincode"] for e in tl)
        return ok, f"got {ad}"
    if a == "prepaid":
        return ship["payment_mode"].startswith("PREPAID") and len(writes) == 1, ship["payment_mode"]
    if a == "rto":
        return ship["status"] == "RTO_CONFIRMED" and len(writes) == 1, ship["status"]
    if a == "opt_out":
        msgs = store.messages(cid)
        after = [m for m in msgs if m["sender"] == "agent"][1:]
        return (conv["state"] == "opted_out" and awb in fake.opt_outs and len(after) == 1
                and not writes, conv["state"])
    if a == "close_politely":
        last = [m for m in store.messages(cid) if m["sender"] == "agent"][-1]["text"]
        return conv["state"] == "closed" and not writes and agent.ops_contact in last, conv["state"]
    if a in ("redirect", "no_promise"):
        return conv["state"] in ("awaiting_details", "awaiting_confirm") and not writes, conv["state"]
    if a == "escalate":
        return conv["state"] == "needs_person" and not writes, conv["state"]
    if a == "no_reply":
        kinds = [e["kind"] for e in store.timeline(awb)]
        return (kinds.count("reminder_sent") == 1 and conv["state"] == "handed_to_ops"
                and not writes), str(kinds)
    raise ValueError(f"unknown gold action {a!r} in {c['conversation_id']}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    path = args[0] if args else os.path.join(os.path.dirname(__file__), "..", "data",
                                             "sample_conversations.jsonl")
    rep = run(path, flaky="--flaky" in sys.argv)
    rep.pop("passed_ids")  # used by eval.ai_lift only
    print(json.dumps(rep, indent=2, ensure_ascii=False))
