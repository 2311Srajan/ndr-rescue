"""Real outbound phone calls for customers who don't reply (Twilio Programmable Voice).

Why: a customer who doesn't reply probably doesn't have the chat open, so ringing the chat
doesn't reach them. A phone call does.

How a call runs:
1. Agent.place_call -> Twilio "create call" with a webhook URL on our server.
2. Customer answers -> Twilio asks /api/phone/{id}/twiml -> we <Say> the open question in
   their language and <Gather input="speech"> their answer.
3. Twilio posts the transcript to /api/phone/{id}/heard -> the SAME agent handles it as a
   chat message (same rules, same confirm-before-write, same TMS write-back) -> we <Say>
   the reply and listen again, or hang up when it's done.
4. /api/phone/{id}/status tells us if it was missed, busy or failed.

Safety:
- PHONE_MODE=off (default): no phone calls; the in-chat call is used instead.
- PHONE_MODE=test: we only ever dial numbers in PHONE_ALLOWED_TO. The sandbox NDRs carry
  real-looking Indian mobile numbers, and we must never ring a stranger from a demo.
- PHONE_MODE=live: dial the customer's number from the TMS, read at call time, never stored.
- Every webhook must carry a valid X-Twilio-Signature (HMAC-SHA1 with our auth token).
- Opted-out customers are never called (checked in Agent.place_call).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
from typing import Optional
from xml.sax.saxutils import escape

import httpx

log = logging.getLogger("phone")

# Speech recognition and text-to-speech locales we trust for each chat language.
# Odia is left out: no voice we have tested reads it, so those customers get the chat call.
PHONE_LOCALES = {"en": "en-IN", "hinglish": "en-IN", "hi": "hi-IN", "ta": "ta-IN",
                 "te": "te-IN", "kn": "kn-IN", "ml": "ml-IN", "bn": "bn-IN",
                 "gu": "gu-IN", "mr": "mr-IN", "pa": "pa-IN"}


class Phone:
    def __init__(self, sid: str, token: str, from_number: str, public_url: str,
                 mode: str = "test", allowed: tuple[str, ...] = (), http: Optional[httpx.Client] = None):
        self.sid, self.token, self.from_number = sid, token, from_number
        self.public_url = public_url.rstrip("/")
        self.mode, self.allowed = mode, allowed
        self.http = http or httpx.Client(timeout=10)

    # -------------------------------------------------------------- dialling
    def supports(self, lang: str) -> bool:
        return lang in PHONE_LOCALES

    def number_for(self, customer_phone: Optional[str]) -> Optional[str]:
        """Which number we may actually dial for this customer, or None."""
        if self.mode == "live":
            return _e164(customer_phone)
        if self.mode == "test" and self.allowed:
            return self.allowed[0]
        return None

    def call(self, conv_id: str, to: str) -> str:
        base = f"{self.public_url}/api/phone/{conv_id}"
        r = self.http.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Calls.json",
            auth=(self.sid, self.token),
            data={"To": to, "From": self.from_number, "Url": f"{base}/twiml", "Method": "POST",
                  "StatusCallback": f"{base}/status", "StatusCallbackMethod": "POST",
                  "StatusCallbackEvent": "completed", "Timeout": "25", "MachineDetection": "Enable"})
        r.raise_for_status()
        return r.json().get("sid", "")

    # -------------------------------------------------------------- webhooks
    def valid_signature(self, url: str, params: dict, signature: str) -> bool:
        payload = url + "".join(k + str(params[k]) for k in sorted(params))
        digest = hmac.new(self.token.encode(), payload.encode(), hashlib.sha1).digest()
        return hmac.compare_digest(base64.b64encode(digest).decode(), signature or "")

    def say_and_listen(self, conv_id: str, lines: list[str], lang: str, reprompt: bool = False) -> str:
        loc = PHONE_LOCALES.get(lang, "en-IN")
        says = "".join(f'<Say language="{loc}">{escape(t)}</Say>' for t in lines)
        action = f"{self.public_url}/api/phone/{conv_id}/heard"
        tail = "" if reprompt else f'<Redirect method="POST">{action}?silent=1</Redirect>'
        return (f'<?xml version="1.0" encoding="UTF-8"?><Response>'
                f'<Gather input="speech" language="{loc}" speechTimeout="auto" timeout="6" '
                f'action="{action}" method="POST">{says}</Gather>{tail}</Response>')

    @staticmethod
    def say_and_hang_up(lines: list[str], lang: str) -> str:
        loc = PHONE_LOCALES.get(lang, "en-IN")
        says = "".join(f'<Say language="{loc}">{escape(t)}</Say>' for t in lines)
        return f'<?xml version="1.0" encoding="UTF-8"?><Response>{says}<Hangup/></Response>'


def _e164(phone: Optional[str]) -> Optional[str]:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return None


def make_phone() -> Optional[Phone]:
    mode = os.environ.get("PHONE_MODE", "off").lower()
    need = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "PUBLIC_URL")
    if mode == "off" or not all(os.environ.get(k) for k in need):
        return None
    allowed = tuple(n.strip() for n in os.environ.get("PHONE_ALLOWED_TO", "").split(",") if n.strip())
    if mode == "test" and not allowed:
        log.warning("PHONE_MODE=test but PHONE_ALLOWED_TO is empty: phone calls stay off")
        return None
    return Phone(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"],
                 os.environ["TWILIO_FROM"], os.environ["PUBLIC_URL"], mode, allowed)
