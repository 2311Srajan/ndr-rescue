"""The HTTP contract the graders' automated tests use, plus the ops console API."""
import importlib
import json
import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_HOOKS", "1")
    monkeypatch.setenv("FAKE_TMS", "1")
    monkeypatch.setenv("FAKE_ERROR_RATE", "0.2")
    monkeypatch.setenv("FAKE_LOSE_WRITE_RATE", "0.5")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("KEEPALIVE", "0")
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    import app.main as m
    m = importlib.reload(m)
    return TestClient(m.app), m


AWB = [json.loads(l) for l in open(os.path.join(os.path.dirname(__file__), "..", "data", "ndr_events.jsonl"))]


def test_eval_hooks_contract(client):
    c, m = client
    ev = next(e for e in AWB if e["reason_code"] == "CUSTOMER_NOT_REACHABLE")
    r = c.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "k"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"conversation_id", "messages"} and body["messages"][0]["text"]
    cid = body["conversation_id"]
    r1 = c.post(f"/api/eval/conversations/{cid}/messages", json={"text": "kal shaam ko aa jao"}).json()
    r2 = c.post(f"/api/eval/conversations/{cid}/messages", json={"text": "haan"}).json()
    assert set(r1) == {"messages"} and r2["messages"][0]["text"].startswith("Ho gaya")
    # write-back finished before the response: the TMS already shows it, exactly once
    ship = m._fake.shipments[ev["awb"]]
    assert ship["status"] == "REATTEMPT_SCHEDULED"
    assert [t["event"] for t in ship["timeline"]].count("REATTEMPT_SCHEDULED") == 1


def test_eval_hooks_off_by_default(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m, "EVAL_HOOKS", False)
    assert c.post("/api/eval/conversations", json={"awb": "x", "tms_api_key": "k"}).status_code == 404


def test_unknown_conversation_404(client):
    c, _ = client
    assert c.post("/api/eval/conversations/nope/messages", json={"text": "hi"}).status_code == 404


def test_ops_console_api(client):
    c, m = client
    ev = AWB[3]
    cid = c.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "k"}).json()["conversation_id"]
    rows = c.get("/api/ops/conversations", params={"reason": ev["reason_code"]}).json()
    assert any(r["id"] == cid for r in rows)
    d = c.get(f"/api/ops/conversations/{cid}").json()
    assert "tms_key" not in d["conversation"] and "phone_hash" not in d["conversation"]
    assert d["conversation"]["phone_masked"].startswith("XXXXXX")
    assert c.post(f"/api/ops/conversations/{cid}/takeover", json={"agent": "fatima"}).status_code == 200
    assert c.post(f"/api/ops/conversations/{cid}/send", json={"agent": "fatima", "text": "Hello from the desk"}).status_code == 200
    r = c.post(f"/api/ops/conversations/{cid}/resolve",
               json={"agent": "fatima", "action": "reattempt", "payload": {"day_offset": 1, "slot": "evening"}})
    assert r.status_code == 200 and r.json()["state"] == "resolved"
    mt = c.get("/api/ops/metrics").json()
    assert mt["contacted"] == 1 and mt["resolved"] == 1 and mt["rescued_pct"] == 100.0


def test_demo_start(client):
    c, _ = client
    r = c.post("/api/demo/start").json()
    assert r["chat_url"].startswith("/chat/")
    assert c.get(r["chat_url"]).status_code == 200


def test_play_customer_simulator_all_scenarios_and_languages(client):
    c, m = client
    sc = c.get("/api/demo/scenarios").json()
    expect = {"reschedule": "resolved", "wrong_pincode": "resolved", "discount_then_prepaid": "resolved",
              "not_ordered": "resolved", "abusive": "closed", "stop": "opted_out",
              "wants_a_person": "needs_person", "silent": "awaiting_details"}
    for scenario in sc["scenarios"]:
        for lang in sc["languages"]:
            d = c.post("/api/demo/simulate", json={"scenario": scenario, "language": lang}).json()
            for line in d["turns"]:
                c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": line})
            state = c.get(f"/api/ops/conversations/{d['conversation_id']}").json()["conversation"]["state"]
            assert state == expect[scenario], (scenario, lang, state)
