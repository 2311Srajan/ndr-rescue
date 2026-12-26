"""Optional LLM fallback for messages the rules don't understand.

- Called when the rules return nothing but "offtopic" (about 0 of the 300 samples), or when they
  found the day but not the time of day (then only the slot is taken from the answer).
- The text is PII-masked first (phones, pincodes, house numbers, names), so no customer
  phone or address goes to a third-party model, as legal asked.
- The model only CLASSIFIES (intent, day, slot). It never writes the reply, so it cannot
  promise a refund or discount.

Set GEMINI_API_KEY (Google AI Studio) or OPENAI_API_KEY + OPENAI_BASE_URL (any
OpenAI-compatible API, e.g. Groq). Without a key the agent runs on rules alone.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from .nlu import NEGATION, UNCLEAR_YES, Parse, parse
from .pii import mask

log = logging.getLogger("llm")

PROMPT = """You classify one customer chat message about a failed parcel delivery in India.
The message may be English, Hinglish (Hindi in Roman script), Hindi, Tamil, Tanglish, Bengali,
Telugu, Kannada, Malayalam, Gujarati, Marathi, Punjabi or Odia, often misspelt and mixed.
Personal details are masked like [PHONE], [PIN], [HOUSE], [NAME].
Reply with JSON only, no prose:
{"intent": one of ["reschedule","address","prepaid","refuse","not_ordered","discount","abuse","stop","yes","no","status","offtopic"],
 "day_offset": 0-6 or null (days from today, e.g. tomorrow=1, day after tomorrow=2),
 "slot": "morning"|"afternoon"|"evening"|null (null unless the message gives a time or a hint such as breakfast, lunch, after office),
 "language": "en"|"hinglish"|"hi"|"ta"|"bn"|"te"|"kn"|"ml"|"gu"|"mr"|"pa"|"or"}
"status" means they ask where the parcel is or when it will come.
"abuse" is only for insults, slurs or threats. Annoyance, slang ("bhai", "yaar") or a blunt question is not abuse.
Message: """

# What we had just asked, so "I'll do it from my phone" is read as paying. No customer data in it.
SITUATION = {
    "COD_NOT_READY": "We had just told them the cash was not ready and asked: pay online, or a new delivery time?\n",
    "CUSTOMER_REFUSED": "They had refused the parcel at the door. We had just asked: do you still want it, "
                        "or should we return it?\n",
    "CUSTOMER_NOT_REACHABLE": "We had just asked on which day and at what time to deliver again.\n",
    "FUTURE_DELIVERY_REQUESTED": "We had just asked on which day and at what time to deliver again.\n",
}

INTENT_MAP = {"refuse": "dont_want"}

# Stable Flash-Lite models listed by Google (checked Dec 2026). If the first is retired
# (HTTP 404), we move to the next one by ourselves instead of silently losing the AI.
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"]

SUMMARY_PROMPT = """You help a human agent on a courier's rescue desk. Below is a masked chat between
our assistant and a customer whose cash-on-delivery parcel failed. Personal details are masked.
In English, in at most 2 short sentences, say what the customer wants and what the agent should
do next. Never invent facts, refunds or discounts. Plain text only.
Chat:
"""


def _weekday() -> str:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%A")


class LLM:
    def __init__(self, kind: str, key: str, model: str, base_url: Optional[str] = None,
                 cost_per_call_inr: float = 0.02):
        self.kind, self.key, self.model, self.base_url = kind, key, model, base_url
        self.cost_per_call_inr = cost_per_call_inr
        self.last_cost_inr = 0.0
        self.last_error: Optional[str] = None  # why the last call gave nothing ("HTTP 503"), for the desk
        self.last_model = model  # the model that really answered: a busy one is replaced for one call
        self.http = httpx.Client(timeout=8)

    def enrich(self, p: Parse, text: str, conv: dict) -> Optional[Parse]:
        self.last_cost_inr = 0.0
        masked = mask(text, names=(conv.get("customer_name") or "",))
        try:
            raw = self._call(f"Today is {_weekday()} in India.\n" + PROMPT.replace(
                                 "Message: ", SITUATION.get(conv.get("reason_code"), "") + "Message: ")
                             + json.dumps(masked, ensure_ascii=False))
        except Exception as e:
            self.last_error = _why(e)
            log.warning("llm failed: %s", self.last_error)
            return None
        self.last_error = None
        self.last_cost_inr = self.cost_per_call_inr
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except ValueError:
            return None
        intent = INTENT_MAP.get(d.get("intent"), d.get("intent"))
        if intent not in {"reschedule", "address", "prepaid", "dont_want", "not_ordered",
                          "discount", "abuse", "stop", "yes", "no", "status", "offtopic"}:
            return None
        low = text.lower()
        if intent == "yes" and (NEGATION.search(low) or UNCLEAR_YES.search(low)):
            intent = "offtopic"  # the AI may never turn a "no" or a doubt into a booking
        out = Parse(language=p.language or d.get("language"), intents={intent}, source="llm",
                    line1=p.line1, landmark=p.landmark, pincode=p.pincode)
        if intent == "reschedule":
            # a day the rules read ("kal") is certain; the AI only fills in a missing one
            out.day_offset = p.day_offset if p.day_offset is not None else (
                d.get("day_offset") if isinstance(d.get("day_offset"), int) else None)
            out.slot = d.get("slot") if d.get("slot") in ("morning", "afternoon", "evening") else p.slot
        if intent == "address" and not (p.line1 or p.pincode):
            out.intents = {"offtopic"}  # address details must come from the rules, never the LLM
        return out

    def summarize(self, lines: list[tuple[str, str]], conv: dict) -> Optional[str]:
        """A two-line case summary for the desk. Masked in, desk-only out: never sent to the customer."""
        self.last_cost_inr = 0.0
        names = (conv.get("customer_name") or "",)
        chat = "\n".join(f"{who}: {'[address details]' if parse(text).address_like else mask(text, names=names)}"
                         for who, text in lines[-12:])
        try:
            out = self._call(SUMMARY_PROMPT + chat, json_mode=False).strip()
        except Exception as e:
            log.warning("llm summary failed: %s", _why(e))
            return None
        self.last_cost_inr = self.cost_per_call_inr
        return mask(out, names=names)[:400] or None

    def describe(self) -> str:
        return f"{'Gemini' if self.kind == 'gemini' else 'OpenAI-compatible'} · {self.model}"

    def _call(self, prompt: str, json_mode: bool = True) -> str:
        if self.kind == "gemini":
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}"
                   ":generateContent")
            cfg = {"temperature": 0}
            if json_mode:
                cfg["responseMimeType"] = "application/json"
            # key in a header, never in the URL: URLs end up in error messages and logs
            body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg}
            r = self.http.post(url, headers={"x-goog-api-key": self.key}, json=body)
            self.last_model = self.model
            if (r.status_code == 429 or r.status_code >= 500) and self.model in GEMINI_MODELS[:-1]:
                # busy or over its limit: ask the next model for this one message, then go back
                spare = GEMINI_MODELS[GEMINI_MODELS.index(self.model) + 1]
                log.warning("gemini HTTP %s, asking %s instead", r.status_code, spare)
                r = self.http.post(url.replace(self.model, spare),
                                   headers={"x-goog-api-key": self.key}, json=body)
                self.last_model = spare
            if r.status_code == 404 and self.model in GEMINI_MODELS[:-1]:
                self.model = GEMINI_MODELS[GEMINI_MODELS.index(self.model) + 1]
                log.warning("gemini model retired, switching to %s", self.model)
                return self._call(prompt, json_mode)
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        r = self.http.post(f"{self.base_url.rstrip('/')}/chat/completions",
                           headers={"Authorization": f"Bearer {self.key}"},
                           json={"model": self.model, "temperature": 0,
                                 "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def _env_key(name: str) -> str:
    """An API key without the spaces or line breaks that copy-paste can add around it."""
    return "".join(os.environ.get(name, "").split())


def _why(e: Exception) -> str:
    """What went wrong, for the log. Never the error text: it can contain the API key."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return type(e).__name__


def make_llm() -> Optional[LLM]:
    if _env_key("GEMINI_API_KEY"):
        return LLM("gemini", _env_key("GEMINI_API_KEY"),
                   os.environ.get("LLM_MODEL", GEMINI_MODELS[0]))
    if _env_key("OPENAI_API_KEY"):
        return LLM("openai", _env_key("OPENAI_API_KEY"),
                   os.environ.get("LLM_MODEL", "llama-3.1-8b-instant"),
                   os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1"))
    return None
