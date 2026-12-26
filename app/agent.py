"""The conversation agent: a fixed state machine around the NLU.

States
  awaiting_details  -> asked the opening question, collecting what we need
  awaiting_confirm  -> read the outcome back, waiting for yes/no
  resolved          -> outcome written to the TMS
  closed            -> ended without a write (abuse); ops contact given
  opted_out         -> customer sent STOP; never message again
  handed_to_ops     -> no reply after one reminder, or the TMS write could not be confirmed
  human             -> a desk agent took over; the bot stays silent

The LLM never writes replies. Replies come from templates.py, so the agent cannot
promise a refund or discount it was not given.
"""
from __future__ import annotations

import logging
import re
import uuid

from . import convid
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from . import explain
from . import templates as tpl
from .nlu import Parse, parse, valid_pincode_format
from .store import Store, hash_phone, mask_phone
from .tms_client import DelliveryTMS, TMSError

log = logging.getLogger("agent")
IST = timezone(timedelta(hours=5, minutes=30))
OPEN_STATES = {"awaiting_details", "awaiting_confirm"}
SLOT_END_HOUR = {"morning": 12, "afternoon": 16, "evening": 20}


class Agent:
    def __init__(self, store: Store, tms_for_key: Callable[[str], DelliveryTMS],
                 llm=None, phone=None, ops_contact: str = "support@dellivery.example",
                 today: Callable[[], date] = lambda: datetime.now(IST).date(),
                 brand_config: Optional[dict] = None, reply_language: str = "auto",
                 now: Callable[[], datetime] = lambda: datetime.now(IST)):
        """reply_language: "auto" replies in the customer's language; "en" always English."""
        self.store, self.tms_for_key, self.llm, self.phone = store, tms_for_key, llm, phone
        self.reply_language = reply_language
        self.now = now
        self.ops_contact, self.today = ops_contact, today
        self.brand_config = brand_config or {}
        self.outbox: Optional[Callable[[str, str], None]] = None  # set by a channel such as WhatsApp

    # ------------------------------------------------------------------ start
    def start(self, awb: str, tms_key: str, ndr: Optional[dict] = None, source: str = "tms") -> dict:
        """source: 'tms' (webhook/poller), 'eval' (test hooks) or 'demo' (console simulator)."""
        existing = self.store.open_conv_for_awb(awb)
        if existing and existing["state"] in OPEN_STATES and existing["tms_key"] == tms_key:
            return {"conversation_id": existing["id"], "messages": []}
        tms = self.tms_for_key(tms_key)
        if ndr is None:
            ndr = tms.ndr_for_awb(awb)
        cust = ndr.get("customer") or {}
        phone_hash = hash_phone(cust.get("phone"))

        conv_id = convid.make(awb, tms_key)
        lang = _lang_from_pref(cust.get("preferred_language"))
        reason = ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
        items = ndr.get("items") or [{}]
        row = dict(id=conv_id, awb=awb, ndr_id=ndr.get("ndr_id"), brand=ndr.get("brand", ""),
                   reason_code=reason, language=lang, state="awaiting_details", pending=None,
                   outcome=None, customer_name=(cust.get("name") or "").split(" ")[0],
                   phone_hash=phone_hash, phone_masked=mask_phone(cust.get("phone")),
                   cod_amount=ndr.get("cod_amount") or 0, item=items[0].get("name", "order"),
                   tms_key=tms_key, city=(ndr.get("address") or {}).get("city"), source=source)
        self.store.create_conv(row)
        self.store.event(awb, conv_id, "ndr_received",
                         {"reason": reason, "attempt_no": ndr.get("attempt_no"),
                          "remark": ndr.get("courier_remark")})

        if self.store.is_opted_out(phone_hash):
            self.store.update_conv(conv_id, state="opted_out")
            self.store.event(awb, conv_id, "skipped_opted_out")
            return {"conversation_id": conv_id, "messages": []}

        key = f"open_{reason}" if f"open_{reason}" in tpl.T else "open_CUSTOMER_NOT_REACHABLE"
        msg = self._render(key, self.store.get_conv(conv_id))
        self._send(conv_id, awb, msg)
        return {"conversation_id": conv_id, "messages": [{"text": msg}]}

    # ---------------------------------------------------------------- recover
    RECOVERED_STATE = {  # what the TMS shows -> (state, outcome) we carry on from
        "opted_out": ("opted_out", {"action": "opt_out"}),
        "RTO_CONFIRMED": ("closed", {"action": "mark_rto"}),
        "PREPAID": ("resolved", {"action": "convert_to_prepaid"}),
        "ADDRESS_UPDATED": ("resolved", {"action": "update_address"}),
        "REATTEMPT_SCHEDULED": ("resolved", {"action": "reschedule"}),
    }

    def recover(self, conv_id: str, reopen_chat: bool = False) -> Optional[dict]:
        """Rebuild a conversation our database lost (free-plan restart) from its signed ID.

        The ID carries the AWB and TMS key (see convid.py). The TMS is the source of truth
        for what was already done, so we read the shipment and continue from there. The
        customer never sees a 404; the chat history before the restart is gone, which the
        timeline records honestly as 'recovered_after_restart'.
        """
        conv = self.store.get_conv(conv_id)
        if conv:
            return conv
        found = convid.read(conv_id)
        if not found:
            return None
        awb, tms_key = found
        tms = self.tms_for_key(tms_key)
        ndr = tms.ndr_for_awb(awb)
        cust = ndr.get("customer") or {}
        reason = ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
        items = ndr.get("items") or [{}]
        state, outcome = "awaiting_details", None
        try:
            sh = tms.get_shipment(awb)
        except Exception:
            sh = {}
        if sh.get("opted_out"):
            state, outcome = self.RECOVERED_STATE["opted_out"]
        elif str(sh.get("status", "")).upper() == "RTO_CONFIRMED":
            state, outcome = self.RECOVERED_STATE["RTO_CONFIRMED"]
        elif str(sh.get("payment_mode", "")).upper().startswith("PREPAID"):
            state, outcome = self.RECOVERED_STATE["PREPAID"]
        elif any(e.get("event") == "ADDRESS_UPDATED" for e in sh.get("timeline") or []):
            state, outcome = self.RECOVERED_STATE["ADDRESS_UPDATED"]
        elif str(sh.get("status", "")).upper() == "REATTEMPT_SCHEDULED":
            state, outcome = self.RECOVERED_STATE["REATTEMPT_SCHEDULED"]
        self.store.create_conv(dict(
            id=conv_id, awb=awb, ndr_id=ndr.get("ndr_id"), brand=ndr.get("brand", ""),
            reason_code=reason, language=_lang_from_pref(cust.get("preferred_language")),
            state=state, pending=None, outcome=outcome,
            customer_name=(cust.get("name") or "").split(" ")[0],
            phone_hash=hash_phone(cust.get("phone")), phone_masked=mask_phone(cust.get("phone")),
            cod_amount=ndr.get("cod_amount") or 0, item=items[0].get("name", "order"),
            tms_key=tms_key, city=(ndr.get("address") or {}).get("city"), source="tms"))
        self.store.event(awb, conv_id, "recovered_after_restart",
                         {"state": state, "tms_status": sh.get("status")})
        if reopen_chat and state == "awaiting_details":
            # Someone opened the chat page again: ask the opening question again.
            key = f"open_{reason}" if f"open_{reason}" in tpl.T else "open_CUSTOMER_NOT_REACHABLE"
            self._send(conv_id, awb, self._render(key, self.store.get_conv(conv_id)))
        return self.store.get_conv(conv_id)

    # ---------------------------------------------------------------- receive
    def receive(self, conv_id: str, text: str, channel: str = "chat") -> dict:
        conv = self.recover(conv_id)
        if conv is None:
            raise KeyError(conv_id)
        awb = conv["awb"]
        self.store.add_msg(conv_id, "customer", ("🎙️ " if channel == "voice" else "") + text)
        self.store.update_conv(conv_id, last_customer_at=_now())
        self.store.event(awb, conv_id, "customer_message", {"chars": len(text), "channel": channel})

        state = conv["state"]
        if state in ("opted_out",) or conv["human_takeover"]:
            self._explain(conv, parse(text), None, "not_needed", False)  # read, but the bot stays silent
            return {"messages": []}
        if state == "needs_person":
            p = parse(text)
            if p.has("stop"):
                pass  # STOP still wins below
            else:
                self.store.event(awb, conv_id, "customer_message_while_waiting")
                self._explain(conv, p, None, "not_needed", True)
                last = [m for m in self.store.messages(conv_id) if m["sender"] == "agent"]
                note = self._render("waiting_person", conv)
                if last and last[-1]["text"] == note:
                    return {"messages": []}
                self._send(conv_id, awb, note)
                return {"messages": [{"text": note}]}

        p = parse(text)
        before, by_rules, ai_step = conv, set(p.intents), "not_needed"
        if not self.llm and (_needs_llm(p, conv) and not _asks_who(text) or _slot_unclear(p, text)):
            ai_step = "off"
        elif p.address_like and p.intents == {"offtopic"}:
            ai_step = "private"
        if self.llm and _needs_llm(p, conv) and not _asks_who(text):
            ai = self.llm.enrich(p, text, conv)
            self.store.update_conv(conv_id, llm_calls=(conv["llm_calls"] or 0) + 1,
                                   llm_cost_inr=(conv["llm_cost_inr"] or 0) + self.llm.last_cost_inr)
            ai_step = "used" if ai is not None else "failed" if getattr(self.llm, "last_error", None) else "unsure"
            if ai is not None and p.has("no_cash") and not (
                    ai.has("prepaid", "dont_want", "discount") or (ai.has("reschedule") and _new_info(ai))):
                ai = None  # we did read "no cash"; an answer that adds nothing must not hide it
                ai_step = "agreed"
            if ai is not None:
                p = ai
                self.store.event(awb, conv_id, "understood_by_ai",
                                 {"intent": sorted(ai.intents)[0], "language": ai.language})
        elif self.llm and _slot_unclear(p, text):
            # "kal lunch ke time": the rules have the day but not the time. The AI may fill in the
            # slot and nothing else; the customer still confirms before anything is written.
            ai = self.llm.enrich(p, text, conv)
            self.store.update_conv(conv_id, llm_calls=(conv["llm_calls"] or 0) + 1,
                                   llm_cost_inr=(conv["llm_cost_inr"] or 0) + self.llm.last_cost_inr)
            ai_step = "failed" if ai is None and getattr(self.llm, "last_error", None) else "unsure"
            if ai is not None and ai.intents == {"reschedule"} and ai.slot:
                ai_step = "slot"
                p.slot = ai.slot
                self.store.event(awb, conv_id, "understood_by_ai",
                                 {"intent": "slot", "slot": ai.slot, "language": p.language})
        locked_roman = conv.get("lang_locked") and p.language in ("en", "hinglish")
        if p.language and p.language != conv["language"] and not locked_roman \
                and _should_switch(conv["language"], p.language, text):
            self.store.update_conv(conv_id, language=p.language)
        conv = self.store.get_conv(conv_id)

        if not (p.intents <= {"offtopic"}):
            if conv.get("misses"):
                self.store.update_conv(conv_id, misses=0)
            conv = self.store.get_conv(conv_id)
        replies = self._decide(conv, p)
        self._explain(before, p, by_rules, ai_step, bool(replies))
        for r in replies:
            self._send(conv_id, awb, r)
        return {"messages": [{"text": r} for r in replies]}

    def _explain(self, before: dict, p: Parse, by_rules: Optional[set], ai_step: str, replied: bool) -> None:
        """Record what was read and decided, for the desk's transparency panel (see explain.py).
        It only looks: a problem here must never cost the customer an answer."""
        try:
            cid = before["id"]
            n = sum(1 for m in self.store.messages(cid) if m["sender"] == "customer")
            model = getattr(self.llm, "last_model", None) or getattr(self.llm, "model", None)
            self.store.event(before["awb"], cid, "decision", explain.record(
                p, p.intents if by_rules is None else by_rules, ai_step, model, before,
                self.store.get_conv(cid), self.today(), n, replied))
        except Exception as e:
            log.warning("decision not recorded: %s", type(e).__name__)

    # ------------------------------------------------------------------ logic
    def _decide(self, conv: dict, p: Parse) -> list[str]:
        cid, awb = conv["id"], conv["awb"]

        # 1. STOP always wins, in any state.
        if p.has("stop"):
            self.store.opt_out(conv["phone_hash"])
            try:
                res = self.tms_for_key(conv["tms_key"]).opt_out(awb) or {}
                self.store.event(awb, cid, "tms_opt_out", {
                    "status": res.get("status"), "idempotency_key": res.get("idempotency_key"),
                    "response": explain.tms_fields(res.get("result"))})
            except TMSError as e:
                self.store.event(awb, cid, "tms_opt_out_failed", {"error": str(e)})
            self.store.update_conv(cid, state="opted_out", pending=None,
                                   outcome={"action": "opt_out"}, resolved_at=_now())
            return [self._render("opt_out", conv)]

        if conv["state"] in ("resolved", "handed_to_ops", "closed") and (p.has("human") or p.has("issue")) \
                and not p.has("abuse") and conv["state"] != "closed":
            return self.escalate(conv, "after_close", p.issue)
        if conv["state"] == "resolved" and _new_info(p) and not p.has("abuse"):
            # the customer changed their mind after booking: start a new outcome
            self.store.update_conv(cid, state="awaiting_details", pending=conv["outcome"])
            self.store.event(awb, cid, "reopened_by_customer")
            conv = self.store.get_conv(cid)
        if conv["state"] == "closed" and not p.has("abuse") \
                and (_new_info(p) or p.has("human", "issue")) and self._closed_by_ai(conv):
            # only the AI thought it was abuse, and it can be wrong: a real request reopens the chat
            self.store.update_conv(cid, state="awaiting_details", outcome=None, resolved_at=None)
            self.store.event(awb, cid, "reopened_after_ai_close")
            conv = self.store.get_conv(cid)
        if p.intents == {"status"} and conv["state"] in (*OPEN_STATES, "resolved", "handed_to_ops"):
            return self._status(conv)
        if conv["state"] not in OPEN_STATES:
            if conv["state"] in ("resolved", "closed", "handed_to_ops"):
                return [self._render("closed", conv)]
            return []

        # 2. Abuse: end politely, no write-back.
        if p.has("abuse"):
            self.store.update_conv(cid, state="closed", pending=None,
                                   outcome={"action": "close_politely"}, resolved_at=_now())
            self.store.event(awb, cid, "closed_abuse", {"by": "ai" if p.source == "llm" else "rules"})
            return [self._render("close_abuse", conv)]

        # 3. The customer asks for a person: always allowed, straight to the desk.
        if p.has("human"):
            return self.escalate(conv, "customer_asked", p.issue)

        # 4. A problem the bot can't fix (damaged, wrong item, courier never came, ...).
        if p.has("issue") and not _new_info(p):
            return self.escalate(conv, "issue", p.issue)
        if p.has("issue"):
            # they also gave a fix (e.g. "nobody came, come tomorrow"): do the fix, flag the issue
            self.store.update_conv(cid, issue=p.issue)
            self.store.event(awb, cid, "issue_reported", {"issue": p.issue})

        # 5. Discounts / refunds: never promise.
        if p.has("discount") and not p.has("prepaid", "reschedule", "address"):
            self.store.event(awb, cid, "declined_discount_request")
            return [self._render("no_promise", conv)]

        pending = conv["pending"]

        # 4. Answer to a confirmation question.
        if conv["state"] == "awaiting_confirm" and pending:
            if p.intents == {"yes"} or (p.has("yes") and not _new_info(p)):
                return self._confirmed(conv, pending)
            if p.affirms and (pending["action"], *p.intents) in (
                    ("prepaid", "prepaid"), ("rto", "dont_want"), ("rto", "not_ordered")):
                return self._confirmed(conv, pending)  # "haan bhejo link", "yes, cancel it"
            if p.has("no") and not _new_info(p):
                self.store.update_conv(cid, state="awaiting_details", pending=None)
                return [self._render("not_confirmed", conv)]
            # new information: fall through and rebuild the outcome

        # 5. Build / update an outcome from what was said.
        if p.has("not_ordered", "dont_want"):
            return self._ask_confirm(conv, {"action": "rto",
                                            "reason": "not_ordered" if p.has("not_ordered") else "refused"})
        if p.has("prepaid"):
            return self._ask_confirm(conv, {"action": "prepaid"})
        if p.has("address", "pincode") or (pending or {}).get("action") == "address_update" \
                and (p.pincode or p.landmark):
            return self._address(conv, p, pending)
        if p.has("reschedule") or ((pending or {}).get("action") == "reattempt" and (p.slot or p.day_offset is not None)):
            return self._reschedule(conv, p, pending)
        if p.has("no_cash"):
            return [self._render("no_cash_options", conv)]
        if p.has("discount"):
            return [self._render("no_promise", conv)]
        if p.has("yes") and conv["reason_code"] == "CUSTOMER_REFUSED":
            return [self._render("ask_when", conv)]
        # Not understood: steer back twice, then a person takes over.
        misses = (conv.get("misses") or 0) + 1
        self.store.update_conv(cid, misses=misses)
        if misses >= 3:
            return self.escalate(conv, "not_understood", None)
        return [self._render("redirect", conv)]

    def _status(self, conv: dict) -> list[str]:
        """"Where is my order?": the live TMS record decides, never a guess. Changes nothing."""
        try:
            ship = self.tms_for_key(conv["tms_key"]).get_shipment(conv["awb"]) or {}
        except TMSError:
            ship = {}  # TMS down: our own record of what was written
        out = (conv.get("outcome") or {}) if conv["state"] == "resolved" else {}
        nxt = ship.get("next_attempt") or (out if not ship and out.get("action") == "reattempt" else None)
        status = ship.get("status")
        self.store.event(conv["awb"], conv["id"], "status_asked", {"tms_status": status or "unreachable"})
        if status == "RTO_CONFIRMED" or (not ship and out.get("action") == "rto"):
            return [self._render("done_rto", conv)]
        if nxt and nxt.get("date") and date.fromisoformat(nxt["date"]) >= self.today():
            return [self._render("status_done_reattempt", conv, **self._slot_kw(conv, nxt))]
        if status not in (None, "NDR", "REATTEMPT_SCHEDULED"):
            return self.escalate(conv, "customer_asked", None)  # a status we don't know: ask a person
        if ship.get("payment_mode") == "PREPAID_PENDING" or (not ship and out.get("action") == "prepaid"):
            return [self._render("status_done_prepaid", conv)]
        if out.get("action") == "address_update":
            return [self._render("status_done_address", conv)]
        reason = conv["reason_code"] if f"open_{conv['reason_code']}" in tpl.T else "CUSTOMER_NOT_REACHABLE"
        if conv["state"] == "awaiting_confirm" and conv["pending"]:
            question = self._ask_confirm(conv, conv["pending"])[0]
            return [self._render(f"fact_{reason}", conv) + " " + question]
        return [self._render(f"status_{reason}", conv)]

    def _closed_by_ai(self, conv: dict) -> bool:
        closes = [e for e in self.store.timeline(conv["awb"])
                  if e["kind"] == "closed_abuse" and e["conv_id"] == conv["id"]]
        return bool(closes) and (closes[-1]["detail"] or {}).get("by") == "ai"

    def _reschedule(self, conv: dict, p: Parse, pending: Optional[dict]) -> list[str]:
        prev = pending if (pending or {}).get("action") == "reattempt" else {}
        today = self.today()
        offset = p.day_offset
        if offset is None and p.weekday is not None:
            offset = (p.weekday - today.weekday()) % 7
        if offset is None and p.month_day:
            offset = _days_until(p.month_day, today)
        if offset is None and prev.get("date"):
            offset = (date.fromisoformat(prev["date"]) - today).days
        slot = p.slot or prev.get("slot")
        lang = conv["language"]
        draft = {"action": "reattempt"}
        b = self.brand(conv)
        if offset is not None:
            if offset < b.get("min_reattempt_days", 0) or offset > b.get("max_reattempt_days", 3):
                self.store.update_conv(conv["id"], state="awaiting_details", pending=None)
                return [self._render("bad_day_range", conv)]
            d = today + timedelta(days=offset)
            if d.weekday() == 6:
                self.store.update_conv(conv["id"], state="awaiting_details", pending=None)
                return [self._render("bad_day_sunday", conv)]
            draft["date"] = d.isoformat()
            draft["day_offset"] = offset
        if slot:
            draft["slot"] = slot
        if draft.get("day_offset") == 0 and slot and self.now().hour >= SLOT_END_HOUR[slot]:
            self.store.update_conv(conv["id"], state="awaiting_details", pending=None)
            return [self._render("bad_slot_passed", conv)]
        if "date" not in draft:
            self.store.update_conv(conv["id"], state="awaiting_details", pending=draft)
            return [self._render("ask_day", conv, slot=tpl.SLOT_NAMES[self._lang(conv)][slot])]
        if "slot" not in draft:
            self.store.update_conv(conv["id"], state="awaiting_details", pending=draft)
            return [self._render("ask_slot", conv, date=tpl.fmt_date(date.fromisoformat(draft["date"]), self._lang(conv)))]
        return self._ask_confirm(conv, draft)

    def _address(self, conv: dict, p: Parse, pending: Optional[dict]) -> list[str]:
        prev = pending if (pending or {}).get("action") == "address_update" else {}
        draft = {"action": "address_update",
                 "line1": p.line1 or prev.get("line1"),
                 "landmark": p.landmark or prev.get("landmark"),
                 "pincode": p.pincode or prev.get("pincode")}
        if draft["pincode"]:
            ok = valid_pincode_format(draft["pincode"])
            if ok:
                try:
                    ok = self.tms_for_key(conv["tms_key"]).pincode_serviceable(draft["pincode"])
                except TMSError as e:  # TMS down: format check only, ops can still fix
                    self.store.event(conv["awb"], conv["id"], "pincode_check_unavailable",
                                     {"error": str(e)})
            if not ok:
                bad = draft["pincode"]
                self.store.event(conv["awb"], conv["id"], "pincode_rejected", {"pincode": bad})
                draft["pincode"] = None
                self.store.update_conv(conv["id"], state="awaiting_details", pending=draft)
                return [self._render("bad_pincode", conv, pincode=bad)]
        missing = [k for k in ("line1", "landmark", "pincode") if not draft[k]]
        if missing:
            self.store.update_conv(conv["id"], state="awaiting_details", pending=draft)
            lang = self._lang(conv)
            what = tpl.AND[lang].join(tpl.MISSING[m][lang] for m in missing)
            return [self._render("ask_address_missing", conv, missing=what)]
        return self._ask_confirm(conv, draft)

    def brand(self, conv: dict) -> dict:
        cfg = self.brand_config
        return {**cfg.get("_default", {}), **cfg.get(conv.get("brand") or "", {})}

    def _ask_confirm(self, conv: dict, draft: dict) -> list[str]:
        allowed = self.brand(conv).get("allowed_actions")
        if allowed and draft["action"] not in allowed:
            self.store.update_conv(conv["id"], state="handed_to_ops", pending=draft,
                                   why_person="brand_rule", escalated_at=_now())
            self.store.event(conv["awb"], conv["id"], "handed_to_ops",
                             {"why": f"brand does not allow {draft['action']}"})
            return [self._render("handoff", conv)]
        self.store.update_conv(conv["id"], state="awaiting_confirm", pending=draft)
        conv = self.store.get_conv(conv["id"])
        a = draft["action"]
        if a == "reattempt":
            return [self._render("confirm_reattempt", conv, **self._slot_kw(conv, draft))]
        if a == "address_update":
            return [self._render("confirm_address", conv, line1=draft["line1"],
                                 landmark=draft["landmark"], pincode=draft["pincode"])]
        if a == "prepaid":
            return [self._render("confirm_prepaid", conv)]
        return [self._render("confirm_rto", conv)]

    def _confirmed(self, conv: dict, draft: dict) -> list[str]:
        self.store.event(conv["awb"], conv["id"], "customer_confirmed", {"action": draft["action"]})
        return self._commit(conv, draft)

    def _commit(self, conv: dict, draft: dict) -> list[str]:
        """Write the confirmed outcome to the TMS exactly once."""
        a = draft["action"]
        tms = self.tms_for_key(conv["tms_key"])
        if a == "reattempt":
            call = ("reschedule", {"date": draft["date"], "slot": draft["slot"]})
        elif a == "address_update":
            call = ("update_address", {"line1": draft["line1"], "landmark": draft["landmark"],
                                       "city": conv.get("city") or "", "pincode": draft["pincode"]})
        elif a == "prepaid":
            call = ("convert_to_prepaid", {})
        else:
            call = ("mark_rto", {"reason": draft.get("reason", "refused")})
        self.store.event(conv["awb"], conv["id"], "tms_write_attempt",
                         {"action": call[0], "payload": call[1]})
        try:
            # one key per decision: retries of this write share it, a later change of mind
            # (even back to an earlier slot) gets a new one
            done_before = sum(1 for e in self.store.timeline(conv["awb"])
                              if e["kind"] == "tms_write_ok" and e["conv_id"] == conv["id"])
            res = tms.apply(conv["awb"], *call, scope=f"{conv['id']}:{done_before}")
        except TMSError as e:
            self.store.event(conv["awb"], conv["id"], "tms_write_failed",
                             {"error": str(e), "status": e.status, "body": e.body})
            if a == "address_update" and e.status == 422:  # e.g. NOT_SERVICEABLE
                bad = draft["pincode"]
                self.store.update_conv(conv["id"], state="awaiting_details",
                                       pending={**draft, "pincode": None})
                return [self._render("bad_pincode", conv, pincode=bad)]
            self.store.update_conv(conv["id"], state="handed_to_ops", outcome=draft,
                                   why_person="tms_write_failed", escalated_at=_now())
            return [self._render("write_failed", conv)]
        self.store.event(conv["awb"], conv["id"], "tms_write_ok",
                         {"action": call[0], "status": res["status"],
                          "idempotency_key": res["idempotency_key"],
                          "response": explain.tms_fields(res.get("result"))})
        self.store.update_conv(conv["id"], state="resolved", pending=None, outcome=draft,
                               resolved_at=_now())
        if a == "reattempt":
            return [self._render("done_reattempt", conv, **self._slot_kw(conv, draft))]
        return [self._render({"address_update": "done_address", "prepaid": "done_prepaid",
                              "rto": "done_rto"}[a], conv)]

    # -------------------------------------------------------------- reminders
    def tick(self, reminder_after: timedelta, handoff_after: timedelta,
             now: Optional[datetime] = None, call_after: Optional[timedelta] = None,
             desk_sla: Optional[timedelta] = timedelta(minutes=15)) -> int:
        """Silent customers: one reminder, then (optionally) one voice call, then the ops desk.
        Customers waiting for a person: one apology + support line if the desk misses its SLA."""
        now = now or datetime.now(timezone.utc)
        n = 0
        for c in self.store.list_convs(limit=10_000):
            if desk_sla is not None and c["state"] == "needs_person" and c.get("escalated_at") \
                    and now - _ts(c["escalated_at"]) >= desk_sla:
                kinds = [e["kind"] for e in self.store.timeline(c["awb"]) if e["conv_id"] == c["id"]]
                if "desk_sla_missed" not in kinds:
                    msg = self._render("desk_delay", c)
                    self._send(c["id"], c["awb"], msg)
                    self.store.event(c["awb"], c["id"], "desk_sla_missed",
                                     {"waited_min": round((now - _ts(c["escalated_at"])).total_seconds() / 60)})
                    n += 1
                continue
            if c["state"] not in OPEN_STATES or c["human_takeover"]:
                continue
            last = _ts(c["last_agent_at"]) or _ts(c["created_at"])
            if not c["reminder_sent_at"] and now - last >= reminder_after:
                msg = self._render("reminder", c)
                self._send(c["id"], c["awb"], msg)
                self.store.update_conv(c["id"], reminder_sent_at=_iso(now))
                self.store.event(c["awb"], c["id"], "reminder_sent")
                n += 1
            elif c["reminder_sent_at"] and now - _ts(c["reminder_sent_at"]) >= handoff_after:
                if c.get("call_state") in ("ringing", "phone_ringing"):
                    self.store.update_conv(c["id"], call_state="missed")
                    self.store.event(c["awb"], c["id"], "voice_call_missed")
                self.store.update_conv(c["id"], state="handed_to_ops", outcome={"action": "no_reply"},
                                       why_person="no_reply", escalated_at=_iso(now))
                self.store.event(c["awb"], c["id"], "handed_to_ops", {"why": "no_reply"})
                n += 1
            elif (call_after is not None and c["reminder_sent_at"] and not c.get("call_state")
                  and now - _ts(c["reminder_sent_at"]) >= call_after):
                if self._call_can_reach(c, now):
                    self.place_call(c["id"], by="auto")
                else:
                    # An in-chat call only rings if the chat is open; ringing a closed chat
                    # reaches nobody and only inflates "calls placed". Say so in the timeline.
                    self.store.update_conv(c["id"], call_state="skipped")
                    self.store.event(c["awb"], c["id"], "voice_call_skipped", {"why": "chat_not_open"})
                n += 1
        return n

    def timers_running(self) -> bool:
        """Is any chat still waiting for a reminder, a call, a handoff or the desk's 15 minutes?
        If not, nothing can fall due until someone writes, and the database may sleep."""
        for c in self.store.list_convs(limit=10_000):
            if c["state"] in OPEN_STATES and not c["human_takeover"]:
                return True
            if c["state"] == "needs_person" and c.get("escalated_at") and not any(
                    e["kind"] == "desk_sla_missed" and e["conv_id"] == c["id"] for e in self.store.timeline(c["awb"])):
                return True
        return False

    CHAT_OPEN_WINDOW = timedelta(minutes=5)

    def _call_can_reach(self, c: dict, now: datetime) -> bool:
        if self.phone and self.phone.supports(self._lang(c)):
            return True                      # a real phone call reaches a closed chat too
        seen = c.get("chat_seen_at")
        return bool(seen) and now - _ts(seen) <= self.CHAT_OPEN_WINDOW

    def chat_seen(self, conv_id: str, c: Optional[dict] = None) -> None:
        """The chat page polls; remember (at most once a minute) that it is open."""
        c = c or self.store.get_conv(conv_id)
        now = datetime.now(timezone.utc)
        if c and (not c.get("chat_seen_at") or now - _ts(c["chat_seen_at"]) > timedelta(minutes=1)):
            self.store.update_conv(conv_id, chat_seen_at=_iso(now))

    # ----------------------------------------------------- language picker
    def set_language(self, conv_id: str, lang: str) -> dict:
        """Customer picks a language. Before they've written anything, the opening is replaced
        (so the chat shows one opening, in their language); later, the current question is
        repeated once in the new language. The choice sticks."""
        c = self.store.get_conv(conv_id)
        if c is None:
            raise KeyError(conv_id)
        if lang not in tpl.LANGS:
            raise ValueError(lang)
        fresh = not any(m["sender"] == "customer" for m in self.store.messages(conv_id))
        self.store.update_conv(conv_id, language=lang, lang_locked=1)
        self.store.event(c["awb"], conv_id, "language_chosen", {"language": lang})
        c = self.store.get_conv(conv_id)
        if c["state"] not in OPEN_STATES:
            return {"messages": []}
        if fresh:
            self.store.delete_agent_messages(conv_id)
        pending = c["pending"] or {}
        if c["state"] == "awaiting_confirm" and pending:
            msg = self._ask_confirm(c, pending)[0]
        else:
            key = f"open_{c['reason_code']}" if f"open_{c['reason_code']}" in tpl.T else "open_CUSTOMER_NOT_REACHABLE"
            msg = self._render(key, c)
        self._send(conv_id, c["awb"], msg)
        return {"messages": [{"text": msg}], "replaced": fresh}

    # ----------------------------------------------------- reach a person
    def escalate(self, conv: dict, why: str, issue: Optional[str] = None) -> list[str]:
        """Hand the conversation to a person on the rescue desk, right now."""
        cid = conv["id"]
        if conv["state"] == "needs_person":
            return []
        self.store.update_conv(cid, state="needs_person", escalated_at=_now(),
                               issue=issue or conv.get("issue"), why_person=issue or why)
        self.store.event(conv["awb"], cid, "escalated_to_desk", {"why": why, "issue": issue})
        if conv.get("call_state") == "active":
            self.end_call(cid, "escalated")
        self._ai_summary(cid)
        return [self._render("escalated", conv)]

    def _ai_summary(self, conv_id: str) -> None:
        """Give the person who picks this up a two-line brief, so they don't read the whole chat."""
        if not self.llm:
            return
        c = self.store.get_conv(conv_id)
        lines = [(m["sender"], m["text"]) for m in self.store.messages(conv_id)]
        summary = self.llm.summarize(lines, c) if lines else None
        if summary:
            self.store.update_conv(conv_id, ai_summary=summary,
                                   llm_calls=(c["llm_calls"] or 0) + 1,
                                   llm_cost_inr=(c["llm_cost_inr"] or 0) + self.llm.last_cost_inr)
            self.store.event(c["awb"], conv_id, "ai_case_summary", {"chars": len(summary)})

    def customer_escalate(self, conv_id: str) -> dict:
        """The customer pressed 'Talk to a person'."""
        c = self.store.get_conv(conv_id)
        if c is None:
            raise KeyError(conv_id)
        if c["state"] in ("opted_out",):
            return {"messages": []}
        if c["human_takeover"]:
            return {"messages": []}
        self.store.add_msg(conv_id, "customer", "👤 Talk to a person")
        replies = self.escalate(c, "button", None)
        for r in replies:
            self._send(conv_id, c["awb"], r)
        return {"messages": [{"text": r} for r in replies]}

    # ------------------------------------------------------------ voice call
    VOICE_LOCALES = {"en": "en-IN", "hinglish": "hi-IN", "hi": "hi-IN", "ta": "ta-IN", "bn": "bn-IN",
                     "te": "te-IN", "kn": "kn-IN", "ml": "ml-IN", "gu": "gu-IN", "mr": "mr-IN",
                     "pa": "pa-IN", "or": "or-IN"}

    def place_call(self, conv_id: str, by: str = "auto") -> dict:
        """Ring the customer in their chat (outbound call for customers who don't reply)."""
        c = self.store.get_conv(conv_id)
        if c["state"] in ("opted_out", "closed") or self.store.is_opted_out(c["phone_hash"]):
            raise PermissionError("customer opted out or conversation closed")
        state, channel = "ringing", "chat"
        if self.phone and self.phone.supports(self._lang(c)):
            to = None
            try:
                ndr = self.tms_for_key(c["tms_key"]).ndr_for_awb(c["awb"])
                to = self.phone.number_for((ndr.get("customer") or {}).get("phone"))
            except Exception as e:  # number lookup failed: fall back to the chat call
                log.warning("phone number lookup failed for %s: %s", c["awb"], e)
            if to:
                try:
                    self.phone.call(conv_id, to)
                    state, channel = "phone_ringing", "phone"
                except Exception as e:
                    self.store.event(c["awb"], conv_id, "phone_call_failed", {"error": str(e)[:120]})
        self.store.update_conv(conv_id, call_state=state, call_at=_now())
        self.store.event(c["awb"], conv_id, "voice_call_placed", {"by": by, "channel": channel})
        return {"call_state": state, "channel": channel}

    def answer_call(self, conv_id: str) -> dict:
        c = self.store.get_conv(conv_id)
        if c.get("call_state") not in ("ringing", "phone_ringing", "active"):
            raise PermissionError("no call ringing")
        self.store.update_conv(conv_id, call_state="active")
        self.store.event(c["awb"], conv_id, "voice_call_answered")
        c = self.store.get_conv(conv_id)
        # Say what we need from them now: the pending confirmation, or the opening question.
        last = [m for m in self.store.messages(conv_id) if m["sender"] == "agent"]
        if c["state"] == "awaiting_confirm" and last:
            say = last[-1]["text"]
        else:
            key = f"open_{c['reason_code']}" if f"open_{c['reason_code']}" in tpl.T else "open_CUSTOMER_NOT_REACHABLE"
            say = self._render(key, c)
        self.store.add_msg(conv_id, "agent", "🎙️ " + say)
        return {"say": [say], "locale": self.VOICE_LOCALES.get(self._lang(c), "en-IN"),
                "lang": self._lang(c)}

    def voice_turn(self, conv_id: str, text: str) -> dict:
        c = self.store.get_conv(conv_id)
        if c.get("call_state") != "active":
            raise PermissionError("call not active")
        out = self.receive(conv_id, text, channel="voice")
        c = self.store.get_conv(conv_id)
        done = c["state"] not in OPEN_STATES
        if done:
            self.end_call(conv_id, "completed")
        return {"say": [m["text"] for m in out["messages"]], "done": done,
                "locale": self.VOICE_LOCALES.get(self._lang(c), "en-IN"), "lang": self._lang(c)}

    def end_call(self, conv_id: str, how: str = "hangup") -> None:
        c = self.store.get_conv(conv_id)
        if c.get("call_state") in ("ended", "declined", "missed", None):
            return
        state = "declined" if how == "declined" else "ended"
        self.store.update_conv(conv_id, call_state=state)
        self.store.event(c["awb"], conv_id, f"voice_call_{'declined' if how == 'declined' else 'ended'}",
                         {"how": how})

    # ------------------------------------------------------------ human desk
    def takeover(self, conv_id: str, agent_name: str) -> None:
        c = self.store.get_conv(conv_id)
        self.store.update_conv(conv_id, human_takeover=1, state="human")
        self.store.event(c["awb"], conv_id, "human_takeover", {"by": agent_name})

    def release_to_ai(self, conv_id: str, agent_name: str) -> None:
        """The desk hands the conversation back to the agent."""
        c = self.store.get_conv(conv_id)
        state = "awaiting_confirm" if c["pending"] else "awaiting_details"
        self.store.update_conv(conv_id, human_takeover=0, state=state, misses=0)
        self.store.event(c["awb"], conv_id, "released_to_ai", {"by": agent_name})

    def desk_close(self, conv_id: str, agent_name: str, note: str) -> dict:
        """Close without a TMS change (e.g. a complaint handled by the desk), with a note."""
        c = self.store.get_conv(conv_id)
        self.store.update_conv(conv_id, state="resolved", human_takeover=0, pending=None,
                               outcome={"action": "handled_by_desk"}, desk_note=note,
                               resolved_at=_now())
        self.store.event(c["awb"], conv_id, "closed_by_desk", {"by": agent_name, "note": note})
        return self.store.get_conv(conv_id)

    def human_send(self, conv_id: str, agent_name: str, text: str) -> None:
        c = self.store.get_conv(conv_id)
        if c["state"] == "opted_out":
            raise PermissionError("customer opted out")
        self.store.add_msg(conv_id, f"human:{agent_name}", text)
        self._deliver(conv_id, text)
        self.store.event(c["awb"], conv_id, "human_message", {"by": agent_name})

    def human_resolve(self, conv_id: str, agent_name: str, action: str, payload: dict) -> dict:
        c = self.store.get_conv(conv_id)
        draft = {"action": action, **payload}
        if action == "reattempt" and "day_offset" in payload and "date" not in payload:
            draft["date"] = (self.today() + timedelta(days=int(payload["day_offset"]))).isoformat()
        self.store.event(c["awb"], conv_id, "human_resolve", {"by": agent_name, "action": action})
        msgs = self._commit({**c, "state": "awaiting_confirm"}, draft)
        for m in msgs:  # tell the customer what the desk did, in their language
            self.store.add_msg(conv_id, f"human:{agent_name}", m)
            self._deliver(conv_id, m)
        self.store.update_conv(conv_id, human_takeover=0)
        return self.store.get_conv(conv_id)

    # ---------------------------------------------------------------- helpers
    def _lang(self, conv: dict) -> str:
        if self.reply_language in tpl.LANGS:
            return self.reply_language
        return _l(conv.get("language"))

    def _slot_kw(self, conv: dict, draft: dict) -> dict:
        lang = self._lang(conv)
        return {"date": tpl.fmt_date(date.fromisoformat(draft["date"]), lang),
                "slot": tpl.SLOT_NAMES[lang][draft["slot"]]}

    def _render(self, key: str, conv: dict, **kw) -> str:
        amount = conv.get("cod_amount") or 0
        base = {"name": conv.get("customer_name") or "", "brand": conv.get("brand") or "",
                "item": conv.get("item") or "order", "amount": f"{amount:g}",
                "ops_contact": self.ops_contact}
        lang = self._lang(conv)
        b = self.brand(conv)
        if lang not in b.get("languages", [lang]):
            lang = "en" if "en" in b.get("languages", []) else lang
        text = tpl.render(key, lang, **{**base, **kw}).replace("  ", " ")
        if b.get("tone") == "formal":
            text = tpl.formal(text, lang, base["name"])
        return text

    def _send(self, conv_id: str, awb: str, text: str) -> None:
        c = self.store.get_conv(conv_id)
        self.store.add_msg(conv_id, "agent", text)
        self.store.update_conv(conv_id, last_agent_at=_now(), msgs_sent=(c["msgs_sent"] or 0) + 1)
        self._deliver(conv_id, text)

    def _deliver(self, conv_id: str, text: str) -> None:
        if self.outbox:
            self.outbox(conv_id, text)

    def ask_for_text(self, conv_id: str) -> None:
        """A voice note, photo or sticker: we can't read it, so say what we need in words."""
        c = self.store.get_conv(conv_id)
        self.store.event(c["awb"], conv_id, "customer_sent_media")
        self._send(conv_id, c["awb"], self._render("redirect" if c["state"] in OPEN_STATES else "closed", c))


def _should_switch(old: str, new: str, text: str) -> bool:
    """A one- or two-word reply ("हो", "ok") doesn't change the conversation's language
    between languages that share a script (Hindi/Marathi) or Roman-script ones."""
    if len(text.split()) > 2:
        return True
    same_family = {old, new} <= {"hi", "mr"} or {old, new} <= {"en", "hinglish", "ta"} and new != "ta"
    return not same_family


def _new_info(p: Parse) -> bool:
    # "no wait, day after" / "nahi, shaam ko": a correction carries a day or a slot.
    return bool(p.has("reschedule", "address", "pincode", "prepaid", "not_ordered", "dont_want")
                or p.day_offset is not None or p.weekday is not None or p.month_day or p.slot)


def _days_until(month_day: tuple, today: date) -> int:
    """Days from today to "23 december" / "the 24th" (the next one). 99 when there is no such date,
    which the 0-3 day rule then refuses politely."""
    month, day = month_day
    for ahead in range(0, 367):
        d = today + timedelta(days=ahead)
        if d.day == day and month in (None, d.month):
            return ahead
    return 99


def _needs_llm(p: Parse, conv: dict) -> bool:
    if p.address_like:
        return False  # masking hides house numbers but not street names, so addresses stay here
    # A bare "no" outside a yes/no question ("mujhe ye nahi lena") also needs a closer read.
    # So does "no cash", which often comes with a second half ("... phone se de dunga").
    return p.intents in ({"offtopic"}, {"no_cash"}) or (p.intents == {"no"} and conv["state"] == "awaiting_details")


_WHO = re.compile(r"\b(who (are|r) (you|u)|who('s| is) (this|it)|(aap|ap|tum|tu|yeh|ye) (log )?(kaun|kon|koun)"
                  r"|(kaun|kon|koun) (ho|hai|hain|bol|log))\b|कौन (हो|है|हैं|बोल)|(आप|तुम) कौन|யார் (நீ|இது|பேச)|(நீங்கள்|நீங்க|நீ) யார்", re.I)


def _asks_who(text: str) -> bool:
    """A short "who are you?": we introduce ourselves again; the AI has nothing to add (it once
    read "bhai kaun ho tum" as abuse and closed the chat)."""
    return len(text.split()) <= 6 and bool(_WHO.search(text))


def _slot_unclear(p: Parse, text: str) -> bool:
    """A new day without a slot, in a message long enough to hold a hint ("at breakfast time")."""
    return (p.intents == {"reschedule"} and not p.slot and not p.address_like
            and len(text.split()) >= 5)


def _lang_from_pref(pref: Optional[str]) -> str:
    return pref if pref in tpl.LANGS else "en"


def _l(lang: Optional[str]) -> str:
    return lang if lang in tpl.LANGS else "en"


def _now() -> str:
    return _iso(datetime.now(timezone.utc))


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def _ts(s: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(s) if s else None
