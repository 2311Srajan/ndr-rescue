"""Real WhatsApp chats through Meta's Cloud API. The same agent answers; only the channel differs.

How it runs:
1. Someone writes to our WhatsApp number. Meta posts it to /api/whatsapp (signed with our app secret).
2. The first message from a phone opens a pilot NDR for that phone (key "demo", the built-in test TMS)
   and the agent sends its opening question. "demo" starts another one.
3. Every later message goes to Agent.receive: same rules, same confirm-before-write, same write-back.
   Replies, reminders and what a desk agent types go back to the same WhatsApp chat.

Safety:
- Off until all four WHATSAPP_* settings are there.
- We only ever write to a phone that wrote to us first. Numbers in the NDR feed are never messaged here:
  the sandbox NDRs carry real-looking numbers, and a first message to a real customer needs a template
  approved by Meta. That step is not built.
- The number is stored encrypted (APP_SECRET) next to a hash to find the chat again, never in the clear.
- Every webhook needs a valid X-Hub-Signature-256. A message Meta delivers twice is handled once.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import threading
from collections import OrderedDict, defaultdict
from typing import Callable, Optional

import httpx

from . import convid
from .store import hash_phone

log = logging.getLogger("whatsapp")
NEW_CHAT = {"demo", "new demo", "naya demo", "restart"}
BUTTON_MAX = 20  # WhatsApp's limit for a reply button's title


class WhatsApp:
    def __init__(self, token: str, phone_id: str, app_secret: str, verify_token: str,
                 version: str = "v26.0", http: Optional[httpx.Client] = None):
        self.token, self.phone_id, self.app_secret, self.verify_token = token, phone_id, app_secret, verify_token
        self.url = f"https://graph.facebook.com/{version}/{phone_id}/messages"
        self.http = http or httpx.Client(timeout=10)
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._lock = threading.Lock()
        self._per_phone: dict[str, threading.Lock] = defaultdict(threading.Lock)

    # ------------------------------------------------------------------ in
    def valid_signature(self, body: bytes, header: str) -> bool:
        want = "sha256=" + hmac.new(self.app_secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want.encode(), (header or "").encode())

    def handshake(self, mode: str, token: str) -> bool:
        return mode == "subscribe" and hmac.compare_digest(token.encode(), self.verify_token.encode())

    def incoming(self, payload: dict) -> list[dict]:
        """The new customer messages in one webhook: [{from, text}]. Status updates, other numbers and
        repeats are dropped. text is None for a photo, voice note or sticker."""
        out = []
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                v = change.get("value") or {}
                if str((v.get("metadata") or {}).get("phone_number_id")) != self.phone_id:
                    continue
                for m in v.get("messages") or []:
                    if m.get("from") and m.get("id") and self._first_time(m["id"]):
                        out.append({"from": m["from"], "text": _text(m)})
        return out

    def _first_time(self, mid: str) -> bool:
        with self._lock:
            if mid in self._seen:
                return False
            self._seen[mid] = None
            if len(self._seen) > 5000:
                self._seen.popitem(last=False)
            return True

    def one_at_a_time(self, phone: str) -> threading.Lock:
        """Two quick messages from one phone are answered in order."""
        with self._lock:
            return self._per_phone[hash_phone(phone)]

    # ----------------------------------------------------------------- out
    def send(self, to: str, text: str, buttons: tuple[str, ...] = ()) -> None:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to}
        buttons = tuple(b for b in buttons if len(b) <= BUTTON_MAX)[:3]
        if buttons:
            body.update(type="interactive", interactive={
                "type": "button", "body": {"text": text[:1024]},
                "action": {"buttons": [{"type": "reply", "reply": {"id": f"b{i}", "title": b}}
                                       for i, b in enumerate(buttons)]}})
        else:
            body.update(type="text", text={"body": text[:4096], "preview_url": False})
        r = self.http.post(self.url, headers={"Authorization": f"Bearer {self.token}"}, json=body)
        r.raise_for_status()


def _text(m: dict) -> Optional[str]:
    kind = m.get("type")
    if kind == "text":
        t = (m.get("text") or {}).get("body")
    elif kind == "interactive":
        t = ((m.get("interactive") or {}).get("button_reply") or {}).get("title")
    elif kind == "button":
        t = (m.get("button") or {}).get("text")
    else:
        t = None
    return (t or "").strip() or None


class Channel:
    """Joins WhatsApp to the agent."""

    def __init__(self, wa: WhatsApp, agent, start_demo: Callable[[], str], buttons: Callable[[dict], list[str]]):
        self.wa, self.agent, self.store = wa, agent, agent.store
        self.start_demo, self.buttons = start_demo, buttons
        agent.outbox = self.deliver

    def handle(self, phone: str, text: Optional[str]) -> None:
        with self.wa.one_at_a_time(phone):
            conv = self.store.conv_for_wa(hash_phone(phone))
            if conv is None or (text or "").lower() in NEW_CHAT:
                self.open_demo(phone)
            elif text is None:
                if conv["state"] not in ("opted_out", "closed") and not conv["human_takeover"]:
                    self.agent.ask_for_text(conv["id"])
            else:
                self.agent.receive(conv["id"], text)

    def open_demo(self, phone: str) -> None:
        cid = self.start_demo()
        sealed = convid.seal(phone)
        self.store.update_conv(cid, channel="whatsapp", wa_hash=hash_phone(phone), wa_to=sealed)
        c = self.store.get_conv(cid)
        self.store.event(c["awb"], cid, "whatsapp_opened")
        for m in self.store.messages(cid):  # the opening was written before the chat had a phone
            self.deliver(cid, m["text"])

    def deliver(self, conv_id: str, text: str) -> None:
        """Called for every message we write. Does nothing for web chats. Never raises: a WhatsApp
        problem must not undo a booking that is already in the TMS; it is shown to the desk instead."""
        c = self.store.get_conv(conv_id)
        if not c or c.get("channel") != "whatsapp":
            return
        to = convid.unseal(c.get("wa_to"))
        why = "number not readable (APP_SECRET changed?)"
        if to:
            try:
                self.wa.send(to, text, tuple(self.buttons(c)))
                return
            except httpx.HTTPStatusError as e:  # never log the body: it repeats the number
                why = f"HTTP {e.response.status_code}, code {_code(e.response)}"
            except httpx.HTTPError as e:
                why = type(e).__name__
        log.warning("whatsapp message not sent: %s", why)
        self.store.event(c["awb"], conv_id, "whatsapp_failed", {"error": why})


def _code(r: httpx.Response):
    try:
        return r.json()["error"]["code"]
    except Exception:
        return "?"


def make_whatsapp() -> Optional[WhatsApp]:
    get = lambda k: "".join(os.environ.get(k, "").split())  # noqa: E731  (pasted values bring line breaks)
    vals = [get(k) for k in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN")]
    if not all(vals):
        if any(vals):
            log.warning("WhatsApp stays off: it needs all four WHATSAPP_* settings")
        return None
    if not convid.can_seal():
        log.warning("WhatsApp stays off: set APP_SECRET, so phone numbers can be stored encrypted")
        return None
    return WhatsApp(*vals, version=os.environ.get("WHATSAPP_API_VERSION", "v26.0"))
