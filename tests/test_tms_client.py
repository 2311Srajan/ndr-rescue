"""Tests run against a fake TMS that is flaky in the same ways the real sandbox is."""
import json

import httpx
import pytest

from app.tms_client import DelliveryTMS, TMSError, TokenBucket


class FakeTMS:
    def __init__(self, fail_first=0, lose_write_response=False, pages=3, per_page=2):
        self.fail_first = fail_first
        self.lose_write_response = lose_write_response
        self.calls = 0
        self.writes = []
        self.reattempt = None
        self.pages, self.per_page = pages, per_page

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.fail_first > 0:
            self.fail_first -= 1
            return httpx.Response(500, json={"error": "random"})
        if req.url.path == "/v1/ndr":
            page = int(req.url.params.get("page", 1))
            items = [{"awb": f"AWB{page}{i}"} for i in range(self.per_page)]
            return httpx.Response(200, json={"data": items, "page": page,
                                             "next_page": page + 1 if page < self.pages else None})
        if req.method == "GET" and req.url.path.startswith("/v1/shipments/"):
            return httpx.Response(200, json={"awb": "A1", "next_attempt": self.reattempt})
        if req.method == "POST":
            self.writes.append(json.loads(req.content))
            self.reattempt = {"date": self.writes[-1]["date"], "slot": self.writes[-1]["slot"]}
            if self.lose_write_response:
                self.lose_write_response = False
                return httpx.Response(502, json={"error": "gateway"})
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)


def client(fake):
    return DelliveryTMS("https://tms.test", "k", transport=httpx.MockTransport(fake),
                     sleep=lambda s: None, rate_per_min=10_000)


def test_retries_random_500s():
    fake = FakeTMS(fail_first=3)
    assert client(fake).get_shipment("A1")["awb"] == "A1"
    assert fake.calls == 4


def test_gives_up_after_max_retries():
    fake = FakeTMS(fail_first=100)
    with pytest.raises(TMSError):
        client(fake).get_shipment("A1")


def test_pagination_reads_every_page():
    fake = FakeTMS(pages=3, per_page=2)
    awbs = [e["awb"] for e in client(fake).list_ndr_events()]
    assert len(awbs) == 6


def test_lost_write_response_does_not_double_reschedule():
    fake = FakeTMS(lose_write_response=True)
    c = client(fake)
    r = c.apply("A1", "reschedule", {"date": "2026-12-24", "slot": "evening"})
    assert r["status"] == "applied_response_lost"
    assert len(fake.writes) == 1


def test_repeat_write_is_skipped():
    fake = FakeTMS()
    c = client(fake)
    c.apply("A1", "reschedule", {"date": "2026-12-24", "slot": "evening"})
    r = c.apply("A1", "reschedule", {"date": "2026-12-24", "slot": "evening"})
    assert r["status"] == "already_applied"
    assert len(fake.writes) == 1


def test_token_bucket_limits_rate():
    t = [0.0]
    slept = []
    def sleep(s):
        slept.append(s); t[0] += s
    b = TokenBucket(rate_per_min=30, burst=1, clock=lambda: t[0], sleep=sleep)
    for _ in range(4):
        b.acquire()
    assert t[0] == pytest.approx(6.0)  # 3 waits of 2 s at 30/min
