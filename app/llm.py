"""Optional LLM fallback for messages the rules don't understand.

- Only called when the rules return nothing but "offtopic" (about 0 of the 300 samples).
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
from typing import Optional

import httpx

from .nlu import Parse
from .pii import mask

log = logging.getLogger("llm")

PROMPT = """You classify one customer chat message about a failed parcel delivery in India.
The message may be English, Hinglish (Hindi in Roman script), Hindi or Tamil.
Personal details are masked like [PHONE], [PIN], [HOUSE], [NAME].
Reply with JSON only, no prose:
{"intent": one of ["reschedule","address","prepaid","refuse","not_ordered","discount","abuse","stop","yes","no","offtopic"],
 "day_offset": 0-6 or null (days from today, e.g. tomorrow=1, day after tomorrow=2),
 "slot": "morning"|"afternoon"|"evening"|null,
 "language": "en"|"hinglish"|"hi"|"ta"}
Message: """

INTENT_MAP = {"refuse": "dont_want"}


class LLM:
    def __init__(self, kind: str, key: str, model: str, base_url: Optional[str] = None,
                 cost_per_call_inr: float = 0.02):
        self.kind, self.key, self.model, self.base_url = kind, key, model, base_url
        self.cost_per_call_inr = cost_per_call_inr
        self.last_cost_inr = 0.0
        self.http = httpx.Client(timeout=8)

    def enrich(self, p: Parse, text: str, conv: dict) -> Optional[Parse]:
        self.last_cost_inr = 0.0
        masked = mask(text, names=(conv.get("customer_name") or "",))
        try:
            raw = self._call(PROMPT + json.dumps(masked, ensure_ascii=False))
        except Exception as e:
            log.warning("llm failed: %s", e)
            return None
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
                          "discount", "abuse", "stop", "yes", "no", "offtopic"}:
            return None
        out = Parse(language=p.language or d.get("language"), intents={intent}, source="llm",
                    line1=p.line1, landmark=p.landmark, pincode=p.pincode)
        if intent == "reschedule":
            out.day_offset = d.get("day_offset") if isinstance(d.get("day_offset"), int) else p.day_offset
            out.slot = d.get("slot") if d.get("slot") in ("morning", "afternoon", "evening") else p.slot
        if intent == "address" and not (p.line1 or p.pincode):
            out.intents = {"offtopic"}  # address details must come from the rules, never the LLM
        return out

    def _call(self, prompt: str) -> str:
        if self.kind == "gemini":
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}"
                   f":generateContent?key={self.key}")
            r = self.http.post(url, json={"contents": [{"parts": [{"text": prompt}]}],
                                          "generationConfig": {"temperature": 0,
                                                               "responseMimeType": "application/json"}})
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        r = self.http.post(f"{self.base_url.rstrip('/')}/chat/completions",
                           headers={"Authorization": f"Bearer {self.key}"},
                           json={"model": self.model, "temperature": 0,
                                 "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def make_llm() -> Optional[LLM]:
    if os.environ.get("GEMINI_API_KEY"):
        return LLM("gemini", os.environ["GEMINI_API_KEY"],
                   os.environ.get("LLM_MODEL", "gemini-2.0-flash"))
    if os.environ.get("OPENAI_API_KEY"):
        return LLM("openai", os.environ["OPENAI_API_KEY"],
                   os.environ.get("LLM_MODEL", "llama-3.1-8b-instant"),
                   os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1"))
    return None
