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


def next_day(m) -> int:
    """Tomorrow, or Monday when tomorrow is a Sunday (no deliveries), so the suite passes on any day."""
    return 2 if m.agent.today().weekday() == 5 else 1


def test_eval_hooks_contract(client):
    c, m = client
    ev = next(e for e in AWB if e["reason_code"] == "CUSTOMER_NOT_REACHABLE")
    r = c.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "k"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"conversation_id", "messages"} and body["messages"][0]["text"]
    cid = body["conversation_id"]
    r1 = c.post(f"/api/eval/conversations/{cid}/messages", json={"text": f"{'kal' if next_day(m) == 1 else 'parso'} shaam ko aa jao"}).json()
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
               json={"agent": "fatima", "action": "reattempt", "payload": {"day_offset": next_day(m), "slot": "evening"}})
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


def test_tracking_and_desk_actions(client):
    c, m = client
    d = c.post("/api/demo/simulate", json={"scenario": "wants_a_person", "language": "hi"}).json()
    for line in d["turns"]:
        c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": line})
    cid, awb = d["conversation_id"], d["awb"]
    t = c.get(f"/api/ops/shipments/{awb}").json()
    assert [s["key"] for s in t["stages"]] == ["failed", "contacted", "replied", "outcome", "tms", "next"]
    assert t["why_person"] == "fake_attempt" and t["tms"]["awb"] == awb
    assert "waiting for a person" in t["stages"][-1]["detail"]
    # desk takes over, books a re-attempt; the customer is told in Hindi; tracking shows it
    c.post(f"/api/ops/conversations/{cid}/takeover", json={"agent": "fatima"})
    c.post(f"/api/ops/conversations/{cid}/resolve", json={"agent": "fatima", "action": "reattempt",
                                                          "payload": {"day_offset": next_day(m), "slot": "evening"}})
    msgs = c.get(f"/api/chat/{cid}").json()["messages"]
    assert msgs[-1]["sender"] == "human:fatima" and any("\u0900" <= ch <= "\u097F" for ch in msgs[-1]["text"])
    t = c.get(f"/api/ops/shipments/{awb}").json()
    assert all(s["done"] for s in t["stages"]) and "re-attempt" in t["stages"][-1]["detail"]
    act = c.get("/api/ops/activity").json()
    assert any(e["kind"] == "escalated_to_desk" for e in act)


def test_close_with_note_and_release(client):
    c, m = client
    d = c.post("/api/demo/simulate", json={"scenario": "wants_a_person", "language": "en"}).json()
    for line in d["turns"]:
        c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": line})
    cid = d["conversation_id"]
    c.post(f"/api/ops/conversations/{cid}/takeover", json={"agent": "desk"})
    assert c.post(f"/api/ops/conversations/{cid}/close", json={"agent": "desk"}).status_code == 400
    r = c.post(f"/api/ops/conversations/{cid}/close", json={"agent": "desk", "text": "Raised courier complaint #123"}).json()
    assert r["state"] == "resolved" and r["desk_note"].startswith("Raised")
    d2 = c.post("/api/demo/simulate", json={"scenario": "reschedule", "language": "en"}).json()
    c.post(f"/api/ops/conversations/{d2['conversation_id']}/takeover", json={"agent": "desk"})
    c.post(f"/api/ops/conversations/{d2['conversation_id']}/release", json={"agent": "desk"})
    out = c.post(f"/api/chat/{d2['conversation_id']}/messages", json={"text": "tomorrow evening"}).json()
    assert out["messages"]  # the agent answers again


@pytest.fixture
def locked(tmp_path, monkeypatch):
    monkeypatch.setenv("OPS_TOKEN", "desk-test-pass")
    monkeypatch.setenv("EVAL_HOOKS", "1")
    monkeypatch.setenv("FAKE_TMS", "1")
    monkeypatch.setenv("FAKE_ERROR_RATE", "0")
    monkeypatch.setenv("FAKE_LOSE_WRITE_RATE", "0")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "locked.db"))
    monkeypatch.setenv("KEEPALIVE", "0")
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    import app.main as m
    m = importlib.reload(m)
    return TestClient(m.app), m


def test_desk_needs_sign_in_and_customer_data_is_masked(locked):
    c, m = locked
    d = c.post("/api/demo/simulate", json={"scenario": "wrong_pincode", "language": "en"}).json()
    for line in d["turns"]:
        c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": line})
    cid, awb = d["conversation_id"], d["awb"]
    # strangers get nothing
    for url in ("/api/ops/conversations", f"/api/ops/conversations/{cid}", f"/api/ops/shipments/{awb}",
                "/api/ops/metrics", "/api/ops/activity"):
        assert c.get(url).status_code == 401, url
    assert c.get("/api/ops/metrics", headers={"X-Ops-Token": "wrong"}).status_code == 401
    # the public page only gets totals
    pub = c.get("/api/public/metrics").json()
    assert set(pub) == {"ndrs", "contacted", "replied", "rescued", "rescued_pct",
                        "reply_rate_pct", "cost_inr_per_rescue_replied"}
    # the desk sees masked data until it reveals, and the reveal is logged
    H = {"X-Ops-Token": "desk-test-pass"}
    t = c.get(f"/api/ops/shipments/{awb}", headers=H).json()
    assert "302" not in t["tms"]["address"]["line1"] and t["tms"]["address"]["pincode"].endswith("•••")
    msgs = c.get(f"/api/ops/conversations/{cid}", headers=H).json()["messages"]
    assert not any("Flat 302" in x["text"] or "560038" in x["text"] for x in msgs)
    # ... in every desk response, not only the TMS card: timeline, feed, outcome
    for url in (f"/api/ops/shipments/{awb}", f"/api/ops/conversations/{cid}",
                "/api/ops/conversations", "/api/ops/activity"):
        body = c.get(url, headers=H).text
        for secret in ("Flat 302", "Shanti Apartments, Sector 21, SBI", "Flat 302, Shanti", "560038", "56003"):
            assert secret not in body, (url, secret)
    assert c.post(f"/api/ops/shipments/{awb}/reveal", headers=H, json={"agent": "fatima"}).status_code == 400
    assert c.post(f"/api/ops/shipments/{awb}/reveal", headers=H,
                  json={"agent": "fatima", "reason": "courier can't find the house"}).status_code == 200
    t = c.get(f"/api/ops/shipments/{awb}", headers=H).json()
    assert t["tms"]["address"]["pincode"] == "560038"
    assert any(e["kind"] == "address_revealed" and e["detail"]["by"] == "fatima" for e in t["timeline"])
    # the eval hooks the graders use are not behind the desk password
    r = c.post("/api/eval/conversations", json={"awb": m._events[7]["awb"], "tms_api_key": "k"})
    assert r.status_code == 200


def test_metrics_measure_recovery_on_customers_who_replied():
    from app.main import metrics
    base = dict(msgs_sent=2, llm_cost_inr=0, resolved_at=None, created_at="2026-12-21T10:00:00+00:00",
                call_state=None, escalated_at=None, source="tms")
    silent = [dict(base, id=f"s{i}", state="handed_to_ops", outcome=None, last_customer_at=None) for i in range(9)]
    rescued = dict(base, id="r1", state="resolved", outcome={"action": "reattempt"},
                   last_customer_at="2026-12-21T10:05:00+00:00", resolved_at="2026-12-21T10:06:00+00:00",
                   source="eval")
    m = metrics(silent + [rescued])
    assert m["rescued_pct"] == 100.0 and m["rescued_of_all_pct"] == 10.0
    assert m["reply_rate_pct"] == 10.0 and m["no_reply_yet"] == 9
    assert m["by_source"] == {"tms": 9, "eval": 1}
