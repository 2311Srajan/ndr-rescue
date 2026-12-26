"""The transparency panel repeats what was recorded when the agent decided. It must be right, must
not leak an address, and must never get in the way of answering the customer."""
import json

from app import explain
from tests.test_ai_slot import FakeAI
from tests.test_api import AWB, client, next_day  # noqa: F401  (client is a fixture)


def talk(c, m, reason, *turns, ai=None):
    m.agent.llm = ai
    ev = next(e for e in AWB if e["reason_code"] == reason)
    cid = c.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "k"}).json()["conversation_id"]
    for t in turns:
        c.post(f"/api/chat/{cid}/messages", json={"text": t})
    return cid, c.get(f"/api/ops/conversations/{cid}/decision").json()


def kal(m):
    return "kal" if next_day(m) == 1 else "parso"


def test_booking_shows_every_field(client):  # noqa: F811
    c, m = client
    msg = f"{kal(m)} shaam ko aa jao"
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", msg, "haan")
    assert (v["reason"], v["message"], v["language"]) == ("CUSTOMER_NOT_REACHABLE", msg, "hinglish")
    assert v["intents"] == ["reschedule"] and v["slot"] == "evening" and v["date"]
    assert (v["confidence"], v["doubts"], v["engine"], v["ai"]) == ("high", [], "rules", "not_needed")
    assert v["recommended"] == "reattempt" and v["confirmation"]["status"] == "confirmed"
    assert v["tms"]["status"] in ("applied", "applied_response_lost", "already_applied")
    assert v["outcome"] == {"state": "resolved", "action": "reattempt"}
    assert v["escalation"] is None and v["human"]["needed"] is False
    assert [s["text"] for s in v["steps"]] == [msg, "haan"]


def test_waiting_for_the_yes(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", f"{kal(m)} shaam ko aa jao")
    assert v["confirmation"]["status"] == "waiting" and v["tms"]["status"] == "no_write"


def test_missing_time_is_an_uncertainty(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", f"{kal(m)} aa jao")
    assert v["confidence"] == "medium" and v["doubts"] == ["no_slot"]


class ReadsIt(FakeAI):
    def describe(self):
        return "Gemini · test-model"


def test_ai_reading_is_labelled_and_never_high(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "jab suraj dhal jaye us waqt",
                ai=ReadsIt(intents={"reschedule"}, day_offset=next_day(m), slot="evening"))
    assert (v["engine"], v["ai"], v["confidence"]) == ("gemini", "used", "medium")
    assert "read_by_ai" in v["doubts"] and v["steps"][0]["rules_intents"] == ["offtopic"]


class DeadAI(FakeAI):
    last_error, model = "HTTP 503", "test-model"

    def enrich(self, p, text, conv):
        return None

    def describe(self):
        return "Gemini · test-model"


def test_ai_failure_is_shown(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "jab suraj dhal jaye us waqt", ai=DeadAI())
    assert (v["engine"], v["ai"], v["confidence"]) == ("rules", "failed", "low") and "ai_failed" in v["doubts"]
    assert v["ai_now"] == {"status": "failing", "model": "Gemini · test-model", "error": "HTTP 503"}


def test_ai_off_is_shown(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "jab suraj dhal jaye us waqt")
    assert v["ai"] == "off" and v["ai_now"]["status"] == "off"


def test_escalation_and_human_step(client):  # noqa: F811
    c, m = client
    cid, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "kisi insaan se baat karao")
    assert v["escalation"]["why"] == "customer_asked" and v["recommended"] == "hand_to_person"
    assert v["human"] == {"needed": True, "status": "waiting", "by": None}
    c.post(f"/api/ops/conversations/{cid}/takeover", json={"agent": "fatima"})
    c.post(f"/api/ops/conversations/{cid}/resolve", json={
        "agent": "fatima", "action": "reattempt", "payload": {"day_offset": next_day(m), "slot": "evening"}})
    v = c.get(f"/api/ops/conversations/{cid}/decision").json()
    assert v["human"] == {"needed": True, "status": "done", "by": "fatima"}
    assert v["confirmation"]["status"] == "by_desk" and v["outcome"]["action"] == "reattempt"


def test_address_stays_hidden_until_revealed(client):  # noqa: F811
    c, m = client
    cid, v = talk(c, m, "ADDRESS_ISSUE", "Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 411021", "haan")
    blob = json.dumps(v)
    assert "411021" not in blob and "302" not in v["message"] and "9" * 10 not in blob
    awb = c.get(f"/api/ops/conversations/{cid}").json()["conversation"]["awb"]
    c.post(f"/api/ops/shipments/{awb}/reveal", json={"agent": "desk", "reason": "courier called"})
    assert "411021" in c.get(f"/api/ops/conversations/{cid}/decision").json()["message"]


def test_stop_needs_no_confirmation(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "STOP", "hello?")
    assert v["confirmation"]["status"] == "not_needed" and v["tms"]["action"] == "opt_out"
    assert v["steps"][-1]["replied"] is False and v["intents"] == ["stop"]


def test_no_reply_yet(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE")
    assert v["message"] is None and v["recorded"] and v["steps"] == [] and v["recommended"] == "ask_again"


def test_old_chats_say_not_recorded():
    conv = {"id": "x", "reason_code": "R", "language": "en", "state": "resolved", "outcome": {"action": "prepaid"}}
    v = explain.view(conv, [{"sender": "customer", "text": "hi"}], [], {"status": "off"})
    assert v["recorded"] is False and v["confidence"] is None


def test_only_known_tms_fields_are_kept():
    assert explain.tms_fields({"status": "NDR", "customer": {"phone": "9"}, "address": {"line1": "x"}}) == {"status": "NDR"}


def test_a_broken_panel_never_costs_the_customer_a_reply(client, monkeypatch):  # noqa: F811
    c, m = client
    monkeypatch.setattr(explain, "record", lambda *a, **k: 1 / 0)
    cid, _ = talk(c, m, "CUSTOMER_NOT_REACHABLE", f"{kal(m)} shaam ko aa jao", "haan")
    assert c.get(f"/api/chat/{cid}").json()["state"] == "resolved"


def test_decisions_do_not_flood_the_activity_feed(client):  # noqa: F811
    c, m = client
    talk(c, m, "CUSTOMER_NOT_REACHABLE", "hello", "haan")
    assert all(e["kind"] != "decision" for e in c.get("/api/ops/activity").json())


def test_rejected_pincode_is_an_uncertainty(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "ADDRESS_ISSUE", "address is wrong!! Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pin 56003")
    assert v["confidence"] == "medium" and v["doubts"][0] in ("pincode_rejected", "address_incomplete")


def test_panel_points_at_the_message_that_escalated(client):  # noqa: F811
    c, m = client
    _, v = talk(c, m, "CUSTOMER_NOT_REACHABLE", "koi aaya hi nahi, main ghar pe hi tha", "kisi insaan se baat karao")
    assert v["message"].startswith("koi aaya") and v["escalation"]["why"] == "fake_attempt"
    assert v["steps"][1]["language"] == "hinglish"
