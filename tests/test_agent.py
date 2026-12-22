"""Agent flows, against the flaky fake TMS."""
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app.agent import Agent
from app.fake_tms import FakeTMS
from app.pii import mask
from app.store import Store
from app.tms_client import DelliveryTMS

MONDAY = date(2026, 12, 21)


def ndr(awb="A1", reason="CUSTOMER_NOT_REACHABLE", lang="en", phone="9876543210"):
    return {"awb": awb, "ndr_id": "N" + awb, "brand": "boAt", "reason_code": reason, "cod_amount": 499,
            "payment_mode": "COD", "customer": {"name": "Ravi Kumar", "phone": phone, "preferred_language": lang},
            "address": {"line1": "x", "pincode": "110001"}, "items": [{"name": "Trimmer"}]}


@pytest.fixture
def env(tmp_path):
    def make(events, today=MONDAY, **fake_kw):
        fake = FakeTMS(events, today=today, **fake_kw)
        tms = lambda k: DelliveryTMS("https://t", k, transport=httpx.MockTransport(fake),
                                     sleep=lambda s: None, rate_per_min=10**6)
        return Agent(Store(str(tmp_path / "db.sqlite")), tms, today=lambda: today), fake
    return make


def talk(agent, cid, *turns):
    return [m["text"] for t in turns for m in agent.receive(cid, t)["messages"]]


def test_reschedule_confirm_write(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "tomorrow evening please", "yes")
    assert "Tue 22 Dec" in out[0] and "Done" in out[1]
    assert fake.shipments["A1"]["next_attempt"] == {"date": "2026-12-22", "slot": "evening"}


def test_no_sunday(env):
    agent, fake = env([ndr()], today=date(2026, 12, 26))  # Saturday
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "kal subah aa jao")
    assert "Sunday" in out[0] and not fake.writes


def test_beyond_three_days_refused(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    assert "3 days" in talk(agent, cid, "deliver next week")[0]


def test_asks_for_missing_slot(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "I'll be home tomorrow", "evening", "yes")
    assert "morning, afternoon or evening" in out[0]
    assert fake.shipments["A1"]["next_attempt"]["slot"] == "evening"


def test_lost_write_response_no_double_booking(env):
    agent, fake = env([ndr()], lose_write_rate=1.0)
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "tomorrow morning", "yes")
    assert len(fake.writes) == 1
    assert agent.store.get_conv(cid)["state"] == "resolved"
    # the customer says yes again: still one write
    talk(agent, cid, "yes")
    assert len(fake.writes) == 1


def test_bad_pincode_then_fixed(env):
    agent, fake = env([ndr(reason="ADDRESS_ISSUE")])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "Flat 4, Rose Villa, near SBI ATM, pincode 11001", "sorry 110016", "yes")
    assert "11001" in out[0] and "110016" in out[1]
    assert fake.shipments["A1"]["address"]["pincode"] == "110016"


def test_unserviceable_pincode_rejected(env):
    agent, fake = env([ndr(reason="ADDRESS_ISSUE")])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "Flat 4, Rose Villa, near SBI ATM, pincode 999999")
    assert "999999" in out[0] and not fake.writes


def test_stop_opts_out_everywhere(env):
    agent, fake = env([ndr(), ndr(awb="A2")])
    cid = agent.start("A1", "k")["conversation_id"]
    assert len(talk(agent, cid, "STOP")) == 1
    assert talk(agent, cid, "hello?") == []
    assert "A1" in fake.opt_outs and fake.shipments["A1"]["opted_out"]
    # same phone, new shipment: never messaged
    assert agent.start("A2", "k")["messages"] == []


def test_abuse_closes_without_write(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "you idiots, go to hell")
    assert agent.ops_contact in out[0] and not fake.writes
    assert agent.store.get_conv(cid)["state"] == "closed"


def test_never_promises_discount(env):
    agent, fake = env([ndr(reason="COD_NOT_READY", lang="hi")])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "10% discount do toh le lunga")
    assert "नहीं कर सकता" in out[0] or "nahi kar sakta" in out[0] or "can't" in out[0]
    assert not fake.writes


def test_english_only_by_default(env):
    agent, fake = env([ndr(lang="ta")])
    agent.reply_language = "en"
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "நாளை மாலை வாருங்கள்")
    assert out[0].startswith("Just to confirm") and "evening" in out[0]


def test_replies_in_tamil(env):
    agent, fake = env([ndr(lang=None)])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "நாளை மாலை வாருங்கள்")
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in out[0])


def test_one_reminder_then_ops(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    t0 = datetime.now(timezone.utc)
    r, h = timedelta(minutes=30), timedelta(hours=2)
    agent.tick(r, h, now=t0 + timedelta(minutes=31))
    agent.tick(r, h, now=t0 + timedelta(minutes=40))
    agent.tick(r, h, now=t0 + timedelta(hours=3))
    kinds = [e["kind"] for e in agent.store.timeline("A1")]
    assert kinds.count("reminder_sent") == 1
    assert agent.store.get_conv(cid)["state"] == "handed_to_ops"


def test_human_takeover_silences_bot(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    agent.takeover(cid, "fatima")
    assert talk(agent, cid, "tomorrow evening") == []
    agent.human_resolve(cid, "fatima", "reattempt", {"day_offset": 1, "slot": "evening"})
    assert fake.shipments["A1"]["next_attempt"]["date"] == "2026-12-22"


def test_restart_does_not_duplicate_conversation(env):
    agent, fake = env([ndr()])
    a = agent.start("A1", "k")["conversation_id"]
    b = agent.start("A1", "k")["conversation_id"]
    assert a == b


def test_pii_masked():
    s = mask("Call me on 9876543210, Flat 302, pincode 560038, I am Ravi", names=("Ravi",))
    assert "9876543210" not in s and "560038" not in s and "302" not in s and "Ravi" not in s


def test_brand_formal_tone_and_languages(env):
    agent, fake = env([ndr(), {**ndr(awb="A2", lang="hi"), "brand": "EnglishOnlyBrand"}])
    agent.brand_config = {"_default": {"tone": "friendly", "languages": ["en", "hinglish", "hi", "ta"]},
                          "boAt": {"tone": "formal"}, "EnglishOnlyBrand": {"languages": ["en"]}}
    assert agent.start("A1", "k")["messages"][0]["text"].startswith("Dear Ravi,")
    assert agent.start("A2", "k")["messages"][0]["text"].startswith("Hi Ravi,")


def test_voice_call_after_reminder_then_booking_by_voice(env):
    agent, fake = env([ndr(lang="ta")])
    cid = agent.start("A1", "k")["conversation_id"]
    t0 = datetime.now(timezone.utc)
    r, h, c = timedelta(minutes=30), timedelta(hours=2), timedelta(minutes=15)
    agent.tick(r, h, now=t0 + timedelta(minutes=31), call_after=c)          # reminder
    agent.tick(r, h, now=t0 + timedelta(minutes=40), call_after=c)          # too early to call
    assert agent.store.get_conv(cid)["call_state"] is None
    agent.tick(r, h, now=t0 + timedelta(minutes=50), call_after=c)          # call placed
    assert agent.store.get_conv(cid)["call_state"] == "ringing"
    a = agent.answer_call(cid)
    assert a["locale"] == "ta-IN" and any("\u0B80" <= ch <= "\u0BFF" for ch in a["say"][0])
    t1 = agent.voice_turn(cid, "நாளை மாலை வாருங்கள்")
    t2 = agent.voice_turn(cid, "சரி")
    assert t2["done"] and fake.shipments["A1"]["next_attempt"] == {"date": "2026-12-22", "slot": "evening"}
    assert agent.store.get_conv(cid)["call_state"] == "ended"
    kinds = [e["kind"] for e in agent.store.timeline("A1")]
    assert kinds.count("reminder_sent") == 1 and "voice_call_placed" in kinds and "voice_call_answered" in kinds


def test_missed_call_goes_to_desk(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    t0 = datetime.now(timezone.utc)
    r, h, c = timedelta(minutes=30), timedelta(hours=2), timedelta(minutes=15)
    for m in (31, 50, 200):
        agent.tick(r, h, now=t0 + timedelta(minutes=m), call_after=c)
    conv = agent.store.get_conv(cid)
    assert conv["call_state"] == "missed" and conv["state"] == "handed_to_ops"


def test_declined_call_and_no_calls_after_stop(env):
    agent, fake = env([ndr(), ndr(awb="A2", phone="9000000001")])
    cid = agent.start("A1", "k")["conversation_id"]
    agent.place_call(cid, by="desk:fatima")
    agent.end_call(cid, "declined")
    assert agent.store.get_conv(cid)["call_state"] == "declined"
    cid2 = agent.start("A2", "k")["conversation_id"]
    agent.receive(cid2, "STOP")
    with pytest.raises(PermissionError):
        agent.place_call(cid2)


@pytest.mark.parametrize("msg,issue", [
    ("I want to talk to a person", None),
    ("kisi insaan se baat karao", None),
    ("மனிதரிடம் பேச வேண்டும்", None),
    ("কারও সাথে কথা বলতে চাই", None),
    ("nobody came, I was home all day", "fake_attempt"),
    ("मेरा सामान टूटा हुआ है", "damaged"),
    ("the delivery boy was very rude", "courier_behaviour"),
    ("paise kat gaye do baar", "payment_issue"),
])
def test_customer_reaches_a_person(env, msg, issue):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, msg)
    c = agent.store.get_conv(cid)
    assert c["state"] == "needs_person" and c["issue"] == issue and not fake.writes
    assert out and "desk" in out[0].lower() or "डेस्क" in out[0] or "உதவி மைய" in out[0] or "ডেস্ক" in out[0]
    # while waiting, the bot doesn't try to fix things itself and doesn't spam
    assert len(talk(agent, cid, "hello?")) == 1 and talk(agent, cid, "hello??") == []
    # the desk takes over and replies
    agent.takeover(cid, "fatima")
    agent.human_send(cid, "fatima", "Hi, I'm Fatima from Dellivery. Let me check this for you.")
    assert agent.store.get_conv(cid)["state"] == "human"


def test_talk_to_person_button(env):
    agent, fake = env([ndr(lang="ta")])
    cid = agent.start("A1", "k")["conversation_id"]
    out = agent.customer_escalate(cid)["messages"]
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in out[0]["text"])
    assert agent.store.get_conv(cid)["state"] == "needs_person"
    kinds = [e["kind"] for e in agent.store.timeline("A1")]
    assert "escalated_to_desk" in kinds


def test_fix_plus_complaint_does_the_fix_and_flags_it(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "nobody came yesterday! deliver tomorrow evening", "yes")
    c = agent.store.get_conv(cid)
    assert c["state"] == "resolved" and c["issue"] == "fake_attempt"
    assert fake.shipments["A1"]["next_attempt"]["slot"] == "evening"


def test_three_misunderstood_messages_reach_a_person(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "who won the match", "what's the weather")
    assert agent.store.get_conv(cid)["state"] == "awaiting_details"
    talk(agent, cid, "tell me a joke")
    assert agent.store.get_conv(cid)["state"] == "needs_person"


def test_understood_message_resets_the_counter(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "who won the match", "what's the weather", "tomorrow", "joke please", "cricket score?")
    assert agent.store.get_conv(cid)["state"] != "needs_person"


def test_complaint_after_booking_reaches_a_person(env):
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "tomorrow morning", "yes", "I want to talk to customer care")
    assert agent.store.get_conv(cid)["state"] == "needs_person"


def test_language_picker_repeats_question(env):
    agent, fake = env([ndr(lang=None)])
    cid = agent.start("A1", "k")["conversation_id"]
    r = agent.set_language(cid, "ta")
    out = r["messages"][0]["text"]
    assert r["replaced"] and any("\u0B80" <= ch <= "\u0BFF" for ch in out)
    # only ONE opening left in the chat, in Tamil
    agent_msgs = [m["text"] for m in agent.store.messages(cid) if m["sender"] == "agent"]
    assert agent_msgs == [out]
    # the choice sticks: English words don't flip a Tamil chat
    reply = talk(agent, cid, "tomorrow evening please")[0]
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in reply)
    talk(agent, cid, "tomorrow evening")
    out = agent.set_language(cid, "bn")["messages"][0]["text"]  # pending confirmation repeated in Bengali
    assert any("\u0980" <= ch <= "\u09FF" for ch in out) and agent.store.get_conv(cid)["state"] == "awaiting_confirm"


def test_change_back_to_an_earlier_slot_is_really_written(env):
    """morning -> evening -> morning: the TMS must end on morning (it used to stay on evening)."""
    agent, fake = env([ndr()])
    cid = agent.start("A1", "k")["conversation_id"]
    out = talk(agent, cid, "tomorrow morning", "yes", "actually make it evening", "yes",
               "sorry, morning is better after all", "yes")
    assert fake.shipments["A1"]["next_attempt"] == {"date": "2026-12-22", "slot": "morning"}, out
    assert "morning" in out[-1]
    assert [e["event"] for e in fake.shipments["A1"]["timeline"]].count("REATTEMPT_SCHEDULED") == 3


def test_change_back_under_lost_responses_still_no_duplicates(env):
    agent, fake = env([ndr()], lose_write_rate=1.0)
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "tomorrow morning", "yes", "make it evening", "yes", "morning please", "yes", "yes")
    assert fake.shipments["A1"]["next_attempt"]["slot"] == "morning"
    assert len([w for w in fake.writes if w["kind"] == "reattempt"]) == 3


def test_waiting_customer_gets_one_update_if_desk_is_slow(env):
    agent, fake = env([ndr(lang="hi")])
    cid = agent.start("A1", "k")["conversation_id"]
    talk(agent, cid, "किसी इंसान से बात कराइए")
    t0 = datetime.now(timezone.utc)
    r, h = timedelta(minutes=30), timedelta(hours=2)
    agent.tick(r, h, now=t0 + timedelta(minutes=5))
    agent.tick(r, h, now=t0 + timedelta(minutes=16))
    agent.tick(r, h, now=t0 + timedelta(minutes=40))
    kinds = [e["kind"] for e in agent.store.timeline("A1")]
    assert kinds.count("desk_sla_missed") == 1
    last = [m["text"] for m in agent.store.messages(cid) if m["sender"] == "agent"][-1]
    assert "इंतज़ार" in last and agent.ops_contact in last
    assert agent.store.get_conv(cid)["state"] == "needs_person"


def test_no_garbled_mixed_script_keywords():
    import unicodedata
    from app import nlu
    lists = [nlu.ABUSE, nlu.DISCOUNT, nlu.PREPAID, nlu.DONT_WANT, nlu.YES, nlu.NO, nlu.HUMAN,
             *nlu.ISSUES.values()]
    for words in lists:
        for w in words:
            scripts = {unicodedata.name(ch).split()[0] for ch in w if ch.isalpha()} - {"LATIN"}
            assert len(scripts) <= 1, w
