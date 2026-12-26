"""WhatsApp is only another way in and out: same agent, same confirm-before-write. Signed, once, encrypted."""
import hashlib
import hmac
import importlib
import itertools
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.test_api import next_day

ME = "919000000123"
_ids = itertools.count()


@pytest.fixture
def wa(tmp_path, monkeypatch):
    for k, v in dict(EVAL_HOOKS="1", FAKE_ERROR_RATE="0", FAKE_LOSE_WRITE_RATE="0", DB_PATH=str(tmp_path / "w.db"),
                     KEEPALIVE="0", APP_SECRET="s3", WHATSAPP_TOKEN="\ntok", WHATSAPP_PHONE_ID="111",
                     WHATSAPP_APP_SECRET="shh", WHATSAPP_VERIFY_TOKEN="vt").items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    import app.main as m
    m = importlib.reload(m)
    m.sent, m.answer = [], [200, {}]

    def meta(req):
        m.sent.append((req.headers["Authorization"], str(req.url), json.loads(req.content)))
        return httpx.Response(m.answer[0], json=m.answer[1])
    m.whatsapp.wa.http = httpx.Client(transport=httpx.MockTransport(meta))
    yield TestClient(m.app), m
    for k in ("WHATSAPP_TOKEN", "APP_SECRET"):
        monkeypatch.delenv(k)
    importlib.reload(m)


def post(c, message, frm=ME, phone_id="111", mid=None, secret="shh"):
    body = json.dumps({"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": phone_id}, "messages": [
        {"from": frm, "id": mid or f"wamid.{next(_ids)}", **message}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return c.post("/api/whatsapp", content=body, headers={"X-Hub-Signature-256": sig}).status_code


def text(t):
    return {"type": "text", "text": {"body": t}}


def words(m):
    return [b["text"]["body"] if b["type"] == "text" else b["interactive"]["body"]["text"] for _, _, b in m.sent]


def test_a_whole_rescue_on_whatsapp(wa):
    c, m = wa
    assert post(c, text("hi")) == 200 and len(m.sent) == 1  # the first message opens a pilot NDR
    auth, url, body = m.sent[0]
    assert auth == "Bearer tok" and url.endswith("/111/messages") and body["to"] == ME
    conv = m.store.all_convs()[0]
    m.store.update_conv(conv["id"], reason_code="CUSTOMER_NOT_REACHABLE")
    post(c, text(f"{'kal' if next_day(m) == 1 else 'parso'} shaam ko aa jao"))
    b = m.sent[-1][2]["interactive"]["action"]["buttons"]
    assert [x["reply"]["title"] for x in b][:2] == ["Haan", "Nahi"]
    assert m._fake.shipments[conv["awb"]]["status"] == "NDR"  # nothing before the yes
    post(c, {"type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"id": "b0", "title": "Haan"}}})
    assert m._fake.shipments[conv["awb"]]["status"] == "REATTEMPT_SCHEDULED" and words(m)[-1].startswith("Ho gaya")
    assert len(m.store.all_convs()) == 1


def test_wrong_signature_or_token_is_refused(wa):
    c, m = wa
    assert post(c, text("hi"), secret="other") == 403 and not m.sent
    q = {"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": "vt"}
    assert c.get("/api/whatsapp", params=q).text == "42"
    assert c.get("/api/whatsapp", params={**q, "hub.verify_token": "no"}).status_code == 403


def test_repeats_other_numbers_and_status_updates_do_nothing(wa):
    c, m = wa
    post(c, text("hi"), mid="same")
    post(c, text("hi"), mid="same")
    post(c, text("hi"), phone_id="999")
    assert len(m.sent) == 1


def test_the_number_is_never_stored_or_shown(wa):
    c, m = wa
    post(c, text("hi"))
    row = m.store.all_convs()[0]
    assert ME not in json.dumps(row) and ME[2:] not in json.dumps(row)
    d = c.get(f"/api/ops/conversations/{row['id']}").json()["conversation"]
    assert d["channel"] == "whatsapp" and "wa_to" not in d and "wa_hash" not in d


def test_stop_is_final_and_demo_starts_again(wa):
    c, m = wa
    post(c, text("hi"))
    post(c, text("STOP"))
    n = len(m.sent)
    post(c, text("hello?"))
    post(c, {"type": "image"})
    assert len(m.sent) == n
    post(c, text("demo"))
    assert len(m.sent) == n + 1 and len(m.store.all_convs()) == 2


def test_desk_replies_reach_whatsapp_and_voice_notes_get_words(wa):
    c, m = wa
    post(c, text("hi"))
    n = len(m.sent)
    post(c, {"type": "audio"})
    assert len(m.sent) == n + 1
    cid = m.store.all_convs()[0]["id"]
    c.post(f"/api/ops/conversations/{cid}/takeover", json={"agent": "fatima"})
    c.post(f"/api/ops/conversations/{cid}/send", json={"agent": "fatima", "text": "Hello from the desk"})
    assert words(m)[-1] == "Hello from the desk"


def test_a_whatsapp_failure_is_shown_and_loses_nothing(wa, caplog):
    c, m = wa
    post(c, text("hi"))
    m.answer[:] = [401, {"error": {"code": 190, "message": f"token for {ME} expired"}}]
    assert post(c, text("STOP")) == 200
    conv = m.store.all_convs()[0]
    assert conv["state"] == "opted_out"
    e = [e for e in m.store.timeline(conv["awb"]) if e["kind"] == "whatsapp_failed"]
    assert e[0]["detail"]["error"] == "HTTP 401, code 190" and ME not in caplog.text


def test_web_chats_are_untouched_and_health_tells_the_truth(wa):
    c, m = wa
    d = c.post("/api/demo/start").json()
    c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": "hello"})
    assert not m.sent
    h = c.get("/healthz").json()
    assert h["whatsapp"] is True and h["phone_calls"] == "in-chat only" and h["keeps_chats_after_restart"] is m.store.pg


def test_off_without_all_settings(monkeypatch):
    from app.whatsapp import make_whatsapp
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setenv("WHATSAPP_TOKEN", "x")
    assert make_whatsapp() is None


def test_an_idle_app_leaves_the_database_asleep(wa):
    """Free Postgres is billed by hours awake: with no timer running, the reminder loop must not query it."""
    c, m = wa
    cid = c.post("/api/demo/start").json()["conversation_id"]
    assert m._run_timers() is None  # an open chat has a reminder coming
    c.post(f"/api/chat/{cid}/messages", json={"text": "STOP"})
    assert m._run_timers() == m.store.changes
    c.get(f"/api/chat/{cid}")
    c.post("/api/demo/start")
    assert m._run_timers() is None  # a new chat wakes it again
