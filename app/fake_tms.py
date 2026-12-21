"""An in-process stand-in for the Dellivery TMS sandbox, flaky on purpose.

Used by the tests, the eval harness and local demos. It reproduces what the brief warns
about: random 500s, a 30/min rate limit, 50-per-page pagination, and writes that succeed
but lose their response. It dedupes on Idempotency-Key the way Karan described.
"""
from __future__ import annotations

import json
import random
import re
import time
from typing import Optional

import httpx

SERVICEABLE_PREFIXES = ("11", "12", "20", "22", "40", "41", "50", "56", "60", "64", "80")


class FakeTMS:
    def __init__(self, events: list[dict], error_rate: float = 0.0,
                 lose_write_rate: float = 0.0, rate_per_min: Optional[int] = None,
                 seed: int = 7):
        self.events = {e["awb"]: dict(e) for e in events}
        self.shipments = {e["awb"]: {"awb": e["awb"], "status": "NDR", "payment_mode": e.get("payment_mode"),
                                     "reattempt": None, "address": dict(e.get("address", {})),
                                     "history": []} for e in events}
        self.error_rate, self.lose_write_rate = error_rate, lose_write_rate
        self.rate_per_min = rate_per_min
        self.rng = random.Random(seed)
        self.seen_keys: dict[str, dict] = {}
        self.writes: list[dict] = []
        self.opt_outs: set[str] = set()
        self.calls: list[float] = []

    # httpx transport entry point
    def __call__(self, req: httpx.Request) -> httpx.Response:
        now = time.monotonic()
        if self.rate_per_min:
            self.calls = [t for t in self.calls if now - t < 60]
            if len(self.calls) >= self.rate_per_min:
                return httpx.Response(429, headers={"Retry-After": "2"}, json={"error": "rate"})
            self.calls.append(now)
        if self.error_rate and self.rng.random() < self.error_rate:
            return httpx.Response(500, json={"error": "internal"})
        path = req.url.path

        if req.method == "GET" and path == "/v1/ndr-events":
            awb = req.url.params.get("awb")
            evs = [self.events[awb]] if awb in self.events else ([] if awb else list(self.events.values()))
            page = int(req.url.params.get("page", 1))
            chunk = evs[(page - 1) * 50: page * 50]
            total_pages = max(1, -(-len(evs) // 50))
            return httpx.Response(200, json={"items": chunk, "page": page, "total_pages": total_pages})

        m = re.fullmatch(r"/v1/shipments/([^/]+)", path)
        if req.method == "GET" and m:
            s = self.shipments.get(m.group(1))
            return httpx.Response(200, json=s) if s else httpx.Response(404, json={"error": "nf"})

        m = re.fullmatch(r"/v1/pincodes/(\d+)", path)
        if req.method == "GET" and m:
            pin = m.group(1)
            ok = len(pin) == 6 and pin.startswith(SERVICEABLE_PREFIXES)
            return httpx.Response(200, json={"pincode": pin, "serviceable": ok})

        m = re.fullmatch(r"/v1/shipments/([^/]+)/actions", path)
        if req.method == "POST" and m:
            return self._write(m.group(1), json.loads(req.content), req.headers.get("Idempotency-Key"))

        if req.method == "POST" and path == "/v1/opt-outs":
            self.opt_outs.add(json.loads(req.content)["awb"])
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"error": "no route"})

    def _write(self, awb: str, body: dict, key: Optional[str]) -> httpx.Response:
        if key and key in self.seen_keys:
            return httpx.Response(200, json=self.seen_keys[key])
        s = self.shipments.get(awb)
        if not s:
            return httpx.Response(404, json={"error": "nf"})
        a = body["action"]
        if a == "reschedule":
            s["reattempt"] = {"date": body["date"], "slot": body["slot"]}
            s["status"] = "REATTEMPT_SCHEDULED"
        elif a == "update_address":
            if not body["pincode"].startswith(SERVICEABLE_PREFIXES):
                return httpx.Response(422, json={"error": "pincode not serviceable"})
            s["address"] = {"line1": body["line1"], "landmark": body["landmark"], "pincode": body["pincode"]}
            s["status"] = "ADDRESS_UPDATED"
        elif a == "convert_to_prepaid":
            s["payment_mode"] = "PREPAID"
            s["status"] = "PAYMENT_LINK_SENT"
        elif a == "mark_rto":
            s["status"] = "RTO_CONFIRMED"
        s["history"].append(a)
        self.writes.append({"awb": awb, **body})
        result = {"ok": True, "awb": awb, "status": s["status"]}
        if key:
            self.seen_keys[key] = result
        if self.lose_write_rate and self.rng.random() < self.lose_write_rate:
            return httpx.Response(504, json={"error": "gateway timeout"})  # write landed anyway
        return httpx.Response(200, json=result)
