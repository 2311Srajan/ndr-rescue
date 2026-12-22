"""Real phone calls: Twilio is mocked; we check safety rules and the full spoken flow."""
import base64
import hashlib
import hmac
from urllib.parse import urlencode

import httpx
import pytest

from app.agent import Agent
from app.fake_tms import FakeTMS
from app.phone import Phone, _e164
from app.store import Store
from app.tms_client import DelliveryTMS
from tests.test_agent import MONDAY, ndr, talk


class TwilioStub:
    def __init__(self):
        self.calls = []

    def __call__(self, req):
        self.calls.append(dict(httpx.QueryParams(req.content.decode())))
        return httpx.Response(201, json={"sid": "CA123"})


@pytest.fixture
def phone_env(tmp_path):
    def make(mode="test", allowed=("+919999900000",), lang="hi"):
        fake = FakeTMS([ndr(lang=lang, phone="9167021521")], today=MONDAY)
        tms = lambda k: DelliveryTMS("https://t", k, transport=httpx.MockTransport(fake),
                                     sleep=lambda s: None, rate_per_min=10**6)
        tw = TwilioStub()
        ph = Phone("AC1", "secret-token", "+15550001111", "https://app.example", mode, allowed,
                   http=httpx.Client(transport=httpx.MockTransport(tw)))
        return Agent(Store(str(tmp_path / "db.sqlite")), tms, phone=ph, today=lambda: MONDAY), tw, fake
    return make


def test_test_mode_never_dials_the_sandbox_customer(phone_env):
    agent, tw, _ = phone_env()
    cid = agent.start("A1", "k")["conversation_id"]
    out = agent.place_call(cid, by="desk")
    assert out["channel"] == "phone" and out["call_state"] == "phone_ringing"
    assert tw.calls[0]["To"] == "+919999900000"           # the allowlisted test phone
    assert "9167021521" not in str(tw.calls)              # never the stranger's number
    assert tw.calls[0]["Url"].endswith(f"/api/phone/{cid}/twiml")


def test_live_mode_dials_customer_from_tms(phone_env):
    agent, tw, _ = phone_env(mode="live", allowed=())
    cid = agent.start("A1", "k")["conversation_id"]
    agent.place_call(cid)
    assert tw.calls[0]["To"] == "+919167021521"
    assert "9167021521" not in str(agent.store.get_conv(cid))  # number is not stored


def test_opted_out_customer_is_never_called(phone_env):
    agent, tw, _ = phone_env()
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "STOP")
    with pytest.raises(PermissionError):
        agent.place_call(cid)
    assert tw.calls == []


def test_unsupported_language_falls_back_to_chat_call(phone_env):
    agent, tw, _ = phone_env(lang="or")
    cid = agent.start("A1", "k")["conversation_id"]
    assert agent.place_call(cid)["channel"] == "chat" and tw.calls == []


def test_spoken_reschedule_is_written_once(phone_env):
    agent, tw, fake = phone_env(lang="hi")
    cid = agent.start("A1", "k")["conversation_id"]
    agent.place_call(cid)
    said = agent.answer_call(cid)
    assert said["lang"] == "hi"
    xml = agent.phone.say_and_listen(cid, said["say"], said["lang"])
    assert 'language="hi-IN"' in xml and "<Gather" in xml
    r1 = agent.voice_turn(cid, "कल शाम को भेज दीजिए")
    assert not r1["done"] and fake.writes == []            # confirm first, as in chat
    r2 = agent.voice_turn(cid, "हाँ")
    assert r2["done"] and len(fake.writes) == 1
    assert "<Hangup/>" in agent.phone.say_and_hang_up(r2["say"], r2["lang"])


def test_signature_check():
    ph = Phone("AC1", "secret-token", "+1", "https://app.example")
    url, params = "https://app.example/api/phone/c1/heard", {"SpeechResult": "kal", "CallSid": "CA1"}
    good = base64.b64encode(hmac.new(b"secret-token", (url + "CallSidCA1SpeechResultkal").encode(),
                                     hashlib.sha1).digest()).decode()
    assert ph.valid_signature(url, params, good)
    assert not ph.valid_signature(url, {**params, "SpeechResult": "rto"}, good)
    assert not ph.valid_signature(url, params, "")


def test_xml_is_escaped():
    ph = Phone("AC1", "t", "+1", "https://app.example")
    assert "&lt;script&gt;" in ph.say_and_listen("c1", ["<script>"], "en")


def test_e164():
    assert _e164("9167021521") == "+919167021521" and _e164("91 91670 21521") == "+919167021521"
    assert _e164("123") is None and _e164(None) is None
