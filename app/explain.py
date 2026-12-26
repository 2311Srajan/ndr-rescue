"""AI Decision Transparency: what the agent read, how sure it was, and why it acted.

Every customer message leaves one `decision` event in the shipment's timeline, written at the
moment the agent decided. This module turns those events into the desk's panel. It never works
anything out again afterwards: what was not recorded is shown as not recorded.

Confidence is a level with its reasons, not a percentage. The rules either match or they don't,
and the model's own "I'm 95% sure" is not calibrated, so a number would only look precise.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .nlu import Parse

# intent -> the recovery action it leads to (names as in Agent._commit)
ACTION = {"reschedule": "reattempt", "address": "address_update", "pincode": "address_update",
          "prepaid": "prepaid", "not_ordered": "rto", "dont_want": "rto", "stop": "opt_out",
          "abuse": "close_politely", "human": "hand_to_person", "issue": "hand_to_person"}
SMALL_TALK = {"yes", "no", "offtopic", "status"}
# What we may repeat from a TMS answer. An allow-list: a new field in the TMS can't leak a customer's data.
TMS_FIELDS = ("status", "next_attempt", "payment_mode", "opted_out")


def tms_fields(result) -> Optional[dict]:
    return {k: result[k] for k in TMS_FIELDS if k in result} if isinstance(result, dict) else None


def said_date(p: Parse, today: date) -> Optional[str]:
    """The day the customer named, as a date. None when they named none."""
    if p.day_offset is not None:
        return (today + timedelta(days=p.day_offset)).isoformat()
    if p.weekday is not None:
        return (today + timedelta(days=(p.weekday - today.weekday()) % 7)).isoformat()
    if p.month_day:
        month, day = p.month_day
        for ahead in range(367):
            d = today + timedelta(days=ahead)
            if d.day == day and month in (None, d.month):
                return d.isoformat()
    return None


def confidence(intents: set, engine: str, ai: str, has_date: bool, has_slot: bool,
               complete: bool = False) -> tuple[str, list[str]]:
    """(level, reasons for doubt). `complete`: day and time are both known from the whole chat."""
    doubts = []
    if intents <= {"offtopic"}:
        doubts.append("not_understood")
    if engine == "gemini":
        doubts.append("read_by_ai")
    if engine == "rules+gemini":
        doubts.append("slot_from_ai")
    doubts += {"failed": ["ai_failed"], "off": ["ai_off"], "private": ["kept_from_ai"],
               "unsure": ["ai_unsure"]}.get(ai, [])
    if len(intents - SMALL_TALK) > 1:
        doubts.append("several_intents")
    if "reschedule" in intents and not complete:
        doubts += [] if has_date else ["no_date"]
        doubts += [] if has_slot else ["no_slot"]
    level = "low" if "not_understood" in doubts else "medium" if doubts else "high"
    return level, doubts


def record(p: Parse, rules_intents: set, ai: str, model: Optional[str], before: dict, after: dict,
           today: date, msg_no: int, replied: bool) -> dict:
    """The detail of one `decision` event. No message text: the panel reads that from the chat."""
    engine = {"used": "gemini", "slot": "rules+gemini"}.get(ai, "rules")
    day = said_date(p, today)
    draft = after.get("pending") or {}
    level, doubts = confidence(p.intents, engine, ai, bool(day), bool(p.slot),
                               bool(draft.get("date") and draft.get("slot")) or after["state"] == "resolved")
    if draft.get("action") == "address_update" and not all(draft.get(k) for k in ("line1", "landmark", "pincode")):
        doubts.append("pincode_rejected" if p.pincode and not draft.get("pincode") else "address_incomplete")
        level = "medium" if level == "high" else level
    return {"msg": msg_no, "engine": engine, "ai": ai, "model": model if ai in ("used", "slot") else None,
            "intents": sorted(p.intents), "rules_intents": sorted(rules_intents),
            "issue": p.issue, "language": p.language or after.get("language"),
            "language_kept": not p.language, "date": day, "slot": p.slot,
            "pincode_given": bool(p.pincode), "confidence": level, "doubts": doubts,
            "from": before["state"], "to": after["state"], "replied": replied,
            "recommended": recommended(p.intents, after)}


def recommended(intents: set, conv: dict) -> str:
    """The recovery the agent is working towards after this message."""
    if conv["state"] in ("needs_person", "handed_to_ops"):
        return "hand_to_person"
    plan = conv.get("pending") or conv.get("outcome") or {}
    if plan.get("action"):
        return plan["action"]
    for i in ("stop", "abuse", "human", "issue", "not_ordered", "dont_want", "prepaid", "address",
              "pincode", "reschedule"):
        if i in intents:
            return ACTION[i]
    return "ask_again"


def view(conv: dict, messages: list[dict], timeline: list[dict], ai_now: dict) -> dict:
    """Everything the panel shows for one conversation, from recorded facts only."""
    ev = [e for e in timeline if e["conv_id"] == conv["id"]]
    said = [m for m in messages if m["sender"] == "customer"]
    steps = []
    for e in ev:
        if e["kind"] == "decision":
            d = dict(e["detail"])
            d["ts"], n = e["ts"], d["msg"]
            d["text"] = said[n - 1]["text"] if 0 < n <= len(said) else None
            steps.append(d)
    # the message that sent the case to a person, or else the one that carried the request
    # (not the "yes" after it, and not a chat with a customer who is already waiting for the desk)
    moved = [d for d in steps if d["from"] != d["to"]
             and (d["to"] == "needs_person" or set(d["intents"]) - SMALL_TALK)]
    key = moved[-1] if moved else next((d for d in reversed(steps) if set(d["intents"]) - SMALL_TALK), steps[-1] if steps else None)
    plan = conv.get("pending") or conv.get("outcome") or {}
    received = next((e["detail"] for e in ev if e["kind"] == "ndr_received"), None) or {}

    return {
        "reason": conv["reason_code"], "courier_remark": received.get("remark"),
        "message": key["text"] if key else (said[-1]["text"] if said else None),
        "message_no": key["msg"] if key else None,
        "language": conv["language"], "intents": key["intents"] if key else [],
        "issue": conv.get("issue"),
        "date": plan.get("date") or (key or {}).get("date"),
        "slot": plan.get("slot") or (key or {}).get("slot"),
        "confidence": key["confidence"] if key else None, "doubts": key["doubts"] if key else [],
        "recommended": steps[-1]["recommended"] if steps else recommended(set(), conv),
        "confirmation": _confirmation(conv, ev),
        "tms": _tms(ev),
        "outcome": {"state": conv["state"], "action": (conv.get("outcome") or {}).get("action")},
        "engine": key["engine"] if key else None, "ai": key["ai"] if key else None,
        "model": key["model"] if key else None, "ai_now": ai_now,
        "escalation": _escalation(conv, ev), "human": _human(conv, ev),
        "steps": steps,
        "recorded": bool(steps) or not said,  # chats from before this panel existed have no steps
    }


def _confirmation(conv: dict, ev: list[dict]) -> dict:
    if conv["state"] == "awaiting_confirm":
        return {"status": "waiting", "action": (conv.get("pending") or {}).get("action")}
    for e in reversed(ev):
        if e["kind"] == "customer_confirmed":
            return {"status": "confirmed", "ts": e["ts"], **(e["detail"] or {})}
        if e["kind"] == "human_resolve":
            return {"status": "by_desk", "ts": e["ts"], **(e["detail"] or {})}
        if e["kind"] == "tms_opt_out":
            return {"status": "not_needed", "ts": e["ts"], "action": "opt_out"}
    return {"status": "none"}


def _tms(ev: list[dict]) -> dict:
    """The last write and what the TMS answered."""
    for i in range(len(ev) - 1, -1, -1):
        e = ev[i]
        d = e["detail"] or {}
        if e["kind"] in ("tms_write_ok", "tms_opt_out"):
            return {"status": d.get("status") or "applied", "ts": e["ts"], "action": d.get("action") or "opt_out",
                    "response": d.get("response"), "idempotency_key": d.get("idempotency_key")}
        if e["kind"] in ("tms_write_failed", "tms_opt_out_failed"):
            return {"status": "failed", "ts": e["ts"], "http_status": d.get("status"), "error": d.get("error")}
    return {"status": "no_write"}


def _escalation(conv: dict, ev: list[dict]) -> Optional[dict]:
    """The last time the case went to a person, even if it has been solved since."""
    for e in reversed(ev):
        d = e["detail"] or {}
        if e["kind"] == "escalated_to_desk":
            return {"why": d.get("issue") or d.get("why"), "ts": e["ts"]}
        if e["kind"] == "handed_to_ops":
            why = d.get("why") or ""
            return {"why": "brand_rule" if why.startswith("brand") else why, "ts": e["ts"]}
        if e["kind"] == "tms_write_failed" and conv.get("why_person") == "tms_write_failed":
            return {"why": "tms_write_failed", "ts": e["ts"]}
    return None


def _human(conv: dict, ev: list[dict]) -> dict:
    """Did a person have to approve or act? The customer's own yes is enough for the four
    routine fixes; everything the agent escalates needs the desk."""
    acted = [e for e in ev if e["kind"] in ("human_takeover", "human_resolve", "closed_by_desk")]
    by = (acted[-1]["detail"] or {}).get("by") if acted else None
    if conv["state"] in ("needs_person", "human", "handed_to_ops"):
        return {"needed": True, "status": "in_progress" if conv["state"] == "human" else "waiting", "by": by}
    if acted:
        return {"needed": True, "status": "done", "by": by}
    return {"needed": _escalation(conv, ev) is not None, "status": "done" if _escalation(conv, ev) else "not_needed",
            "by": None}
