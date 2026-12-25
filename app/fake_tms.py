"""An in-process copy of the Dellivery TMS sandbox, flaky on purpose.

Mirrors the real sandbox's routes, response shapes and error format (checked against
https://d2fx6o52qv8n2b.cloudfront.net on 21 Dec 2026). Used by the tests, the eval
harness and the "demo" key. It reproduces what the brief warns about: random 500s,
30 requests/min with 429 + Retry-After, next_page pagination, and writes that succeed
but lose their response. It dedupes writes on Idempotency-Key, like the real one.
"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx

IST = timezone(timedelta(hours=5, minutes=30))
# Pincodes the sample conversations use that the real sandbox serves.
EXTRA_SERVICEABLE = {"110016", "226010", "400021", "411021", "500032", "560038",
                     "600020", "641012", "800012"}


def _err(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})


class FakeTMS:
    def __init__(self, events: list[dict], error_rate: float = 0.0,
                 lose_write_rate: float = 0.0, rate_per_min: Optional[int] = None,
                 seed: int = 7, today: Optional[date] = None):
        self.events = {e["awb"]: {**e, "status": "open"} for e in events}
        self.shipments = {}
        for e in events:
            self.shipments[e["awb"]] = {
                "awb": e["awb"], "brand": e.get("brand"), "status": "NDR",
                "payment_mode": e.get("payment_mode", "COD"), "cod_amount": e.get("cod_amount"),
                "address": dict(e.get("address", {})), "next_attempt": None, "opted_out": False,
                "payment_link": None,
                "timeline": [{"at": e.get("attempted_at"), "event": "DELIVERY_FAILED",
                              "detail": e.get("reason_code")}]}
        self.serviceable = {e.get("address", {}).get("pincode") for e in events} | EXTRA_SERVICEABLE
        self.error_rate, self.lose_write_rate = error_rate, lose_write_rate
        self.rate_per_min = rate_per_min
        self.rng = random.Random(seed)
        self.seen_keys: dict[str, dict] = {}
        self.writes: list[dict] = []
        self.calls: list[float] = []
        self._today = today

    @property
    def opt_outs(self) -> set:
        return {a for a, s in self.shipments.items() if s["opted_out"]}

    def today(self) -> date:
        return self._today or datetime.now(IST).date()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        now = time.monotonic()
        if self.rate_per_min:
            self.calls = [t for t in self.calls if now - t < 60]
            if len(self.calls) >= self.rate_per_min:
                return httpx.Response(429, headers={"Retry-After": "2"},
                                      json={"error": {"code": "RATE_LIMITED", "message": "slow down"}})
            self.calls.append(now)
        if self.error_rate and self.rng.random() < self.error_rate:
            return _err(500, "INTERNAL", "random failure")
        if not (req.headers.get("Authorization") or "").startswith("Bearer "):
            return _err(401, "UNAUTHORIZED", "Missing or invalid API key")
        path = req.url.path

        if req.method == "GET" and path == "/v1/ndr":
            q = req.url.params
            evs = list(self.events.values())
            if q.get("awb"):
                evs = [e for e in evs if e["awb"] == q["awb"]]
            if q.get("status"):
                evs = [e for e in evs if e["status"] == q["status"]]
            page, per = int(q.get("page", 1)), int(q.get("per_page", 50))
            chunk = evs[(page - 1) * per: page * per]
            nxt = page + 1 if page * per < len(evs) else None
            return httpx.Response(200, json={"data": chunk, "page": page, "per_page": per,
                                             "total": len(evs), "next_page": nxt})

        m = re.fullmatch(r"/v1/shipments/([^/]+)", path)
        if req.method == "GET" and m:
            s = self.shipments.get(m.group(1))
            return httpx.Response(200, json=s) if s else _err(404, "NOT_FOUND", "No such shipment")

        m = re.fullmatch(r"/v1/pincodes/([^/]+)", path)
        if req.method == "GET" and m:
            pin = m.group(1)
            valid = bool(re.fullmatch(r"\d{6}", pin))
            return httpx.Response(200, json={"pincode": pin, "valid": valid,
                                             "serviceable": valid and pin in self.serviceable})

        m = re.fullmatch(r"/v1/shipments/([^/]+)/(reattempt|address|payment-mode|rto|opt-out)", path)
        if req.method == "POST" and m:
            return self._write(m.group(1), m.group(2), json.loads(req.content or b"{}"),
                               req.headers.get("Idempotency-Key"))
        return _err(404, "NOT_FOUND", "No such route")

    def _write(self, awb: str, kind: str, body: dict, key: Optional[str]) -> httpx.Response:
        s = self.shipments.get(awb)
        if not s:
            return _err(404, "NOT_FOUND", "No such shipment")
        if key and (awb, key) in self.seen_keys:
            return httpx.Response(200, json=self.seen_keys[(awb, key)])
        at = datetime.now(timezone.utc).isoformat()
        if kind == "reattempt":
            try:
                d = date.fromisoformat(body["date"])
            except (KeyError, ValueError):
                return _err(422, "BAD_DATE", "date must be YYYY-MM-DD")
            lo, hi = self.today(), self.today() + timedelta(days=3)
            if not (lo <= d <= hi) or d.weekday() == 6:
                return _err(422, "BAD_DATE", f"date must be between {lo} and {hi}, not Sunday")
            if body.get("slot") not in ("morning", "afternoon", "evening"):
                return _err(422, "BAD_SLOT", "slot must be morning, afternoon or evening")
        elif kind == "address" and body.get("pincode") not in self.serviceable:
            return _err(422, "NOT_SERVICEABLE", "We do not deliver to this pincode")
        self._apply(s, kind, body, at)
        self.writes.append({"awb": awb, "kind": kind, **body})
        result = {k: s[k] for k in ("awb", "status", "next_attempt", "address", "payment_mode",
                                    "payment_link", "opted_out")}
        if key:
            self.seen_keys[(awb, key)] = result
        if self.lose_write_rate and self.rng.random() < self.lose_write_rate:
            return _err(504, "GATEWAY_TIMEOUT", "upstream timed out")  # the write landed anyway
        return httpx.Response(200, json=result)

    @staticmethod
    def _apply(s: dict, kind: str, body: dict, at: str) -> None:
        if kind == "reattempt":
            s["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            s["status"] = "REATTEMPT_SCHEDULED"
            s["timeline"].append({"at": at, "event": "REATTEMPT_SCHEDULED",
                                  "detail": f"{body['date']} {body['slot']}"})
        elif kind == "address":
            s["address"] = {k: body.get(k) for k in ("line1", "landmark", "city", "pincode")}
            s["timeline"].append({"at": at, "event": "ADDRESS_UPDATED", "detail": body.get("pincode")})
        elif kind == "payment-mode":
            s["payment_mode"] = "PREPAID_PENDING"
            s["payment_link"] = f"https://pay.dellivery.example/{s['awb']}"
            s["timeline"].append({"at": at, "event": "PAYMENT_LINK_SENT", "detail": "prepaid"})
        elif kind == "rto":
            s["status"] = "RTO_CONFIRMED"
            s["timeline"].append({"at": at, "event": "RTO_CONFIRMED", "detail": body.get("reason")})
        elif kind == "opt-out":
            s["opted_out"] = True
            s["timeline"].append({"at": at, "event": "CUSTOMER_OPTED_OUT", "detail": None})

    def restore(self, awb: str, events: list[dict]) -> None:
        """Replay the confirmed writes of a saved conversation. This TMS lives in memory, so without
        this a restart would show finished demo chats beside an untouched shipment."""
        kinds = {"reschedule": "reattempt", "update_address": "address",
                 "convert_to_prepaid": "payment-mode", "mark_rto": "rto"}
        s, last = self.shipments.get(awb), None
        for e in events if s else []:
            d = e.get("detail") or {}
            if e["kind"] == "tms_write_attempt" and d.get("action") in kinds:
                last = d
            elif e["kind"] == "tms_write_ok" and last and d.get("action") == last["action"]:
                self._apply(s, kinds[last["action"]], last.get("payload") or {}, e["ts"])
                last = None
            elif e["kind"] == "tms_opt_out":
                self._apply(s, "opt-out", {}, e["ts"])
