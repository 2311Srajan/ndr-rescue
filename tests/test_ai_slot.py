"""The AI may add a missing slot to a half-understood reschedule, and nothing more."""
import pytest

from app.agent import _slot_unclear
from app.nlu import Parse, parse


class FakeAI:
    last_cost_inr = 0.02

    def __init__(self, **kw):
        self.kw, self.calls = kw, 0

    def enrich(self, p, text, conv):
        self.calls += 1
        return Parse(source="llm", **self.kw)

    def summarize(self, lines, conv):
        return None


@pytest.fixture
def play():
    import json
    import os
    import tempfile
    from datetime import datetime, timedelta, timezone

    import httpx

    from app.agent import Agent
    from app.fake_tms import FakeTMS
    from app.store import Store
    from app.tms_client import DelliveryTMS
    from eval.run_eval import TODAY

    def go(ai, *turns):
        fake = FakeTMS([{"ndr_id": "N1", "awb": "SLOT1", "brand": "Snitch",
                         "reason_code": "CUSTOMER_NOT_REACHABLE", "attempt_no": 1, "payment_mode": "COD",
                         "cod_amount": 499, "courier_remark": "",
                         "customer": {"name": "T", "phone": "9000000001", "preferred_language": "en"},
                         "address": {"line1": "x", "city": "Delhi", "pincode": "110016"},
                         "items": [{"name": "Item", "qty": 1}]}], today=TODAY)
        store = Store(tempfile.mktemp(suffix=".db"))
        root = os.path.join(os.path.dirname(__file__), "..", "config", "brands.json")
        agent = Agent(store, lambda k: DelliveryTMS("https://tms.fake", "k", transport=httpx.MockTransport(fake),
                                                   sleep=lambda s: None, rate_per_min=100_000),
                      today=lambda: TODAY, brand_config=json.load(open(root)), llm=ai,
                      now=lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 10,
                                           tzinfo=timezone(timedelta(hours=5, minutes=30))))
        cid = agent.start("SLOT1", "k")["conversation_id"]
        for t in turns:
            agent.receive(cid, t)
        return fake
    return go


MSG = "kal bachchon ke aane ke baad ghar pe hi hu"


def test_ai_fills_the_slot_and_nothing_is_written_before_yes(play):
    ai = FakeAI(intents={"reschedule"}, day_offset=3, slot="afternoon")
    assert not play(ai, MSG).writes
    fake = play(ai, MSG, "haan")
    # the day stays the one the rules read (tomorrow), not the AI's day
    assert fake.shipments["SLOT1"]["next_attempt"] == {"date": "2026-12-22", "slot": "afternoon"}


@pytest.mark.parametrize("kw", [{"intents": {"dont_want"}}, {"intents": {"stop"}},
                                {"intents": {"reschedule"}, "slot": None}])
def test_any_other_ai_answer_is_ignored(play, kw):
    fake = play(FakeAI(**kw), MSG, "haan")
    assert not fake.writes and not fake.opt_outs


def test_short_or_complete_messages_do_not_cost_an_ai_call():
    for t in ("kal", "kal aana", "please come tomorrow in the evening after office"):
        assert not _slot_unclear(parse(t), t)
