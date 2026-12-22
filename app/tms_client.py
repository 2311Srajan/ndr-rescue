"""Client for the Dellivery mock TMS.

What it guarantees:
- Rate limit: never more than `rate_per_min` requests per minute (token bucket).
- Retries: 429, 5xx and network errors are retried with exponential backoff + jitter,
  honouring Retry-After when the server sends it.
- Pagination: `iter_pages` walks every page and yields items.
- Idempotent writes: every write carries a deterministic Idempotency-Key built from
  (awb, action, payload). If a write's response is lost, we first READ the shipment and
  check whether the write already landed before trying again, so a reschedule is never
  applied twice.

Endpoint paths are kept in one place (PATHS) so they can be matched to the sandbox docs.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional

import httpx

log = logging.getLogger("tms")

# Endpoint map, as documented at the sandbox root (GET /).
PATHS = {
    "ndr": "/v1/ndr",                                   # ?status=open|closed&page=&per_page=&awb=
    "shipment": "/v1/shipments/{awb}",
    "reattempt": "/v1/shipments/{awb}/reattempt",       # {"date","slot","note"}
    "address": "/v1/shipments/{awb}/address",           # {"line1","landmark","city","pincode"}
    "payment_mode": "/v1/shipments/{awb}/payment-mode", # {"mode":"prepaid"}
    "rto": "/v1/shipments/{awb}/rto",                   # {"reason"}
    "opt_out": "/v1/shipments/{awb}/opt-out",           # {}
    "pincode": "/v1/pincodes/{pincode}",
    "tenants": "/v1/sandbox/tenants",
}

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class TMSError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


class TokenBucket:
    """Allows `rate_per_min` requests per minute, with a small burst."""

    def __init__(self, rate_per_min: int = 30, burst: int = 5,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.rate = rate_per_min / 60.0
        self.capacity = float(burst)
        self.tokens = float(burst)
        self.clock, self.sleep = clock, sleep
        self.last = clock()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = self.clock()
                self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                wait = (1 - self.tokens) / self.rate
            self.sleep(wait)


def idempotency_key(awb: str, action: str, payload: dict, scope: str = "") -> str:
    """Same key for every retry of ONE decision, a new key for every new decision.

    `scope` identifies the decision (conversation + how many outcomes it has confirmed
    before). Without it, a customer who goes morning -> evening -> morning would reuse
    the first write's key, and the TMS would answer from its cache without changing
    anything back.
    """
    raw = json.dumps({"awb": awb, "action": action, "payload": payload, "scope": scope}, sort_keys=True)
    return "ndr-" + hashlib.sha256(raw.encode()).hexdigest()[:32]


@dataclass
class TMSClient:
    base_url: str
    api_key: str
    rate_per_min: int = 30
    max_retries: int = 5
    base_backoff: float = 0.5
    max_backoff: float = 20.0
    timeout: float = 10.0
    transport: Optional[httpx.BaseTransport] = None
    sleep: Callable[[float], None] = time.sleep
    bucket: TokenBucket = field(init=False)

    def __post_init__(self) -> None:
        self.bucket = TokenBucket(self.rate_per_min, sleep=self.sleep)
        self.http = httpx.Client(
            base_url=self.base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {self.api_key}", "X-API-Key": self.api_key},
            timeout=self.timeout,
            transport=self.transport,
        )

    # ---------- low level ----------
    def _backoff(self, attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                return min(float(retry_after), self.max_backoff)
            except ValueError:
                pass
        delay = min(self.max_backoff, self.base_backoff * (2 ** attempt))
        return delay * (0.5 + random.random() / 2)  # jitter

    def request(self, method: str, path: str, retry: bool = True, **kw) -> Any:
        """Writes pass retry=False: a blind retry of a POST could apply it twice."""
        last_exc: Optional[Exception] = None
        tries = self.max_retries + 1 if retry else 1
        for attempt in range(tries):
            self.bucket.acquire()
            try:
                resp = self.http.request(method, path, **kw)
            except httpx.TransportError as e:  # timeout, reset, DNS...
                last_exc = e
                log.warning("tms %s %s network error (attempt %d): %s", method, path, attempt, e)
                if attempt == tries - 1:
                    break
                self.sleep(self._backoff(attempt, None))
                continue
            if resp.status_code in RETRYABLE_STATUS and attempt < tries - 1:
                log.warning("tms %s %s -> %d (attempt %d)", method, path, resp.status_code, attempt)
                self.sleep(self._backoff(attempt, resp.headers.get("Retry-After")))
                continue
            if resp.status_code >= 400:
                raise TMSError(f"{method} {path} -> {resp.status_code}", resp.status_code, _body(resp))
            return _body(resp)
        raise TMSError(f"{method} {path} failed after retries: {last_exc}")

    # ---------- reads ----------
    def iter_pages(self, path: str, params: Optional[dict] = None,
                   items_key: str = "items") -> Iterator[dict]:
        """Follows cursor / next / page-number pagination, whichever the API returns."""
        params = dict(params or {})
        page = params.get("page", 1)
        while True:
            data = self.request("GET", path, params=params)
            if isinstance(data, dict):
                items = data.get(items_key) or data.get("data") or []
            else:
                items = data or []
            yield from items
            if not isinstance(data, dict):
                return
            cursor = data.get("next_cursor") or (data.get("pagination") or {}).get("next_cursor")
            nxt = data.get("next")
            if "next_page" in data:
                if not data["next_page"]:
                    return
                page = data["next_page"]
                params["page"] = page
            elif cursor:
                params["cursor"] = cursor
            elif nxt and isinstance(nxt, str) and nxt.startswith("/"):
                path, params = nxt, {}
            elif data.get("has_more") or (data.get("total_pages") and page < data["total_pages"]):
                page += 1
                params["page"] = page
            else:
                return

    def list_ndr_events(self, status: str = "open", per_page: int = 50) -> Iterator[dict]:
        return self.iter_pages(PATHS["ndr"], {"status": status, "page": 1, "per_page": per_page})

    def get_shipment(self, awb: str) -> dict:
        return self.request("GET", PATHS["shipment"].format(awb=awb))

    # ---------- idempotent writes ----------
    def write_action(self, awb: str, action: str, payload: dict,
                     already_applied: Callable[[dict], bool], path: Optional[str] = None,
                     scope: str = "") -> dict:
        """Apply one outcome to the TMS exactly once.

        `already_applied(shipment)` returns True if the shipment already reflects this
        action (e.g. it already has this re-attempt date). We check it before writing and
        again after any failure, because the TMS can lose the response of a write that
        actually succeeded.
        """
        key = idempotency_key(awb, action, payload, scope)
        if already_applied(self.get_shipment(awb)):
            return {"status": "already_applied", "idempotency_key": key}
        body = dict(payload)
        for attempt in range(4):
            try:
                result = self.request("POST", path, retry=False, json=body,
                                      headers={"Idempotency-Key": key})
                return {"status": "applied", "idempotency_key": key, "result": result}
            except TMSError as e:
                if e.status == 409:  # server says duplicate key -> it landed earlier
                    return {"status": "already_applied", "idempotency_key": key}
                if e.status is not None and e.status < 500 and e.status != 429:
                    raise
                if already_applied(self.get_shipment(awb)):
                    log.info("write for %s landed despite lost response", awb)
                    return {"status": "applied_response_lost", "idempotency_key": key}
                self.sleep(self._backoff(attempt, None))
        raise TMSError(f"write {action} for {awb} not confirmed")


# ---------- domain helpers ----------
# action name -> (path key, check on the shipment that the write has landed)
def _applied_check(action: str, payload: dict) -> Callable[[dict], bool]:
    """Does the shipment, as the TMS reports it, already show this outcome?"""
    def check(sh: dict) -> bool:
        if action == "reschedule":
            na = sh.get("next_attempt") or {}
            return na.get("date") == payload["date"] and na.get("slot") == payload["slot"]
        if action == "update_address":
            ad = sh.get("address") or {}
            return ad.get("pincode") == payload["pincode"] and \
                (ad.get("line1") or "").strip().lower() == payload["line1"].strip().lower()
        if action == "convert_to_prepaid":
            return str(sh.get("payment_mode", "")).upper().startswith("PREPAID")
        if action == "mark_rto":
            return str(sh.get("status", "")).upper() == "RTO_CONFIRMED"
        if action == "opt_out":
            return bool(sh.get("opted_out"))
        return False
    return check


ACTION_PATH = {"reschedule": "reattempt", "update_address": "address",
               "convert_to_prepaid": "payment_mode", "mark_rto": "rto", "opt_out": "opt_out"}


class DelliveryTMS(TMSClient):
    """The calls the agent needs, on top of the generic client."""

    def ndr_for_awb(self, awb: str) -> dict:
        for ev in self.iter_pages(PATHS["ndr"], {"awb": awb}):
            if ev.get("awb") == awb:
                return ev
        raise TMSError(f"no NDR for {awb}", 404)

    def pincode_serviceable(self, pincode: str) -> bool:
        try:
            data = self.request("GET", PATHS["pincode"].format(pincode=pincode))
        except TMSError as e:
            if e.status in (400, 404, 422):
                return False
            raise
        if isinstance(data, dict):
            return bool(data.get("valid", True)) and bool(data.get("serviceable", True))
        return True

    def apply(self, awb: str, action: str, payload: dict, scope: str = "") -> dict:
        if action == "convert_to_prepaid":
            payload = {"mode": "prepaid"}
        path = PATHS[ACTION_PATH[action]].format(awb=awb)
        return self.write_action(awb, action, payload, _applied_check(action, payload), path=path,
                                 scope=scope)

    def opt_out(self, awb: str) -> dict:
        return self.apply(awb, "opt_out", {})


def _body(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return resp.text
