"""'Where is my order?' is answered from the live TMS record, in every state and language."""
import httpx
import pytest

from app import templates as tpl
from app.fake_tms import FakeTMS
from app.nlu import parse
from app.tms_client import DelliveryTMS

LANGS = list(tpl.TRACK_ASK)


@pytest.mark.parametrize("text", list(tpl.TRACK_ASK.values()) + [
    "track my parcel", "delivery status kya hai", "kab aayega", "when will it come?", "where is my order",
    "parcel kaha hai mera", "order kab milega"])
def test_status_questions_are_recognised(text):
    assert parse(text).intents == {"status"}, text


@pytest.mark.parametrize("text,intent", [
    ("kal shaam ko kab aayega", "reschedule"), ("I never received it, where is my order", "issue"),
    ("cancel it, where is my order anyway", "dont_want"), ("order nahi mila", "issue")])
def test_a_request_or_problem_beats_the_status_question(text, intent):
    assert intent in parse(text).intents and "status" not in parse(text).intents


def test_quick_replies_mean_what_they_say_in_every_language():
    assert len(LANGS) == 12
    for lang in LANGS:
        yes, no = tpl.QUICK_YES_NO[lang]
        assert parse(yes).intents == {"yes"}, (lang, yes)
        assert parse(no).intents == {"no"}, (lang, no)


class Desk:
    def __init__(self, reason="CUSTOMER_NOT_REACHABLE", lang="en", tmp=None):
        from datetime import date
        from app.agent import Agent
        from app.store import Store
        ev = {"ndr_id": "N1", "awb": "T1", "brand": "Snitch", "reason_code": reason, "attempt_no": 1,
              "payment_mode": "COD", "cod_amount": 499, "customer": {"name": "Asha", "phone": "9000000001",
              "preferred_language": lang}, "address": {"pincode": "110016", "city": "Delhi", "line1": "x"},
              "items": [{"name": "Kurta", "qty": 1}]}
        day = date(2026, 12, 21)
        self.fake = FakeTMS([ev], today=day)
        self.down = False

        def handler(req):
            return httpx.Response(503) if self.down else self.fake(req)
        self.agent = Agent(Store(str(tmp / "s.db"), url=""), lambda k: DelliveryTMS(
            "https://t", "k", transport=httpx.MockTransport(handler), sleep=lambda s: None, rate_per_min=100_000),
            today=lambda: day)
        self.cid = self.agent.start("T1", "k")["conversation_id"]

    def say(self, *turns):
        for t in turns:
            out = self.agent.receive(self.cid, t)
        return out["messages"][0]["text"]


ASK = "where is my order"


def test_nothing_booked_yet_says_what_happened_and_what_we_need(tmp_path):
    for reason, fact, ask in (("CUSTOMER_NOT_REACHABLE", "couldn't reach you", "When should we come again?"),
                              ("ADDRESS_ISSUE", "couldn't find your address", "Please send your full address")):
        (tmp_path / reason).mkdir()
        d = Desk(reason, tmp=tmp_path / reason)
        t = d.say(ASK)
        assert fact in t and ask in t and "Hi Asha" not in t
        assert not d.fake.writes and d.agent.store.get_conv(d.cid)["state"] == "awaiting_details"


def test_booked_order_gives_the_booked_slot_without_reopening(tmp_path):
    d = Desk(tmp=tmp_path)
    t = d.say("tomorrow evening", "yes", ASK)
    assert "booked for Tue 22 Dec, evening" in t and not t.startswith("Done")
    assert d.agent.store.get_conv(d.cid)["state"] == "resolved" and len(d.fake.writes) == 1


def test_status_in_the_middle_of_a_confirmation_keeps_the_question(tmp_path):
    d = Desk(tmp=tmp_path)
    t = d.say("tomorrow evening", ASK)
    assert "Just to confirm" in t
    d.say("yes")
    assert d.fake.shipments["T1"]["status"] == "REATTEMPT_SCHEDULED"


def test_prepaid_and_return(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    assert "payment link" in Desk("COD_NOT_READY", tmp=tmp_path / "a").say("pay online", "yes", ASK)
    assert "return" in Desk("CUSTOMER_REFUSED", tmp=tmp_path / "b").say("I don't want it", "yes", ASK)


def test_tms_down_answers_from_our_own_record(tmp_path):
    d = Desk(tmp=tmp_path)
    d.say("tomorrow evening", "yes")
    d.down = True
    assert "booked for Tue 22 Dec, evening" in d.say(ASK)


def test_an_unknown_tms_status_goes_to_a_person_not_a_guess(tmp_path):
    d = Desk(tmp=tmp_path)
    d.fake.shipments["T1"]["status"] = "LOST_IN_TRANSIT"
    d.say(ASK)
    assert d.agent.store.get_conv(d.cid)["state"] == "needs_person"


def test_every_language_answers_in_that_language(tmp_path):
    from app.nlu import detect_language
    for lang in LANGS:
        (tmp_path / lang).mkdir()
        d = Desk(lang="hi", tmp=tmp_path / lang)
        d.agent.set_language(d.cid, lang)
        t = d.say(tpl.TRACK_ASK[lang])
        assert detect_language(t) in (lang, None) or {lang, detect_language(t)} <= {"en", "hinglish"} \
            or {lang, detect_language(t)} <= {"hi", "mr"}, (lang, t)
        assert "Dellivery" not in t
