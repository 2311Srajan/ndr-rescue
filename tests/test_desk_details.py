"""Small things a judge or a desk agent would notice."""
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import templates as tpl
from app.pii import mask_desk
from app.store import Store


@pytest.fixture(autouse=True)
def _own_desk(monkeypatch, tmp_path):
    """No password, and a database of its own: other tests drop the shared Postgres tables."""
    db = Store(str(tmp_path / "desk.db"), url="")
    monkeypatch.setattr(main, "OPS_TOKEN", "")
    monkeypatch.setattr(main, "store", db)
    monkeypatch.setattr(main.agent, "store", db)


LANGS = set(tpl.T["open_CUSTOMER_NOT_REACHABLE"])


def test_ask_when_has_no_greeting_or_not_reachable_line_in_any_language():
    assert len(LANGS) == 12
    for lang in LANGS:
        t = tpl.T["ask_when"][lang]
        assert "{" not in t and "Dellivery" not in t and "3" in t.replace("৩", "3") and len(t) > 25, (lang, t)
    assert tpl.T["ask_when"]["en"].startswith("When should we come again?")


def test_toll_free_support_line_stays_readable_but_mobiles_do_not():
    assert mask_desk("call 1800-000-000") == "call 1800-000-000"
    assert "9876543210" not in mask_desk("call 9876543210")


def _run(scenario, reason=None):
    c = TestClient(main.app)
    d = c.post("/api/demo/simulate", json={"scenario": scenario, "language": "en"}).json()
    for t in (reason or d["turns"]):
        out = c.post(f"/api/chat/{d['conversation_id']}/messages", json={"text": t}).json()
    s = {x["key"]: x for x in c.get(f"/api/ops/shipments/{d['awb']}").json()["stages"]}
    return s, out


def test_a_refused_customer_who_wants_it_is_asked_when_not_told_we_could_not_reach_them():
    _, out = _run("not_ordered", ["yes"])
    text = out["messages"][0]["text"]
    assert text.startswith("When should we come again?") and "couldn't reach" not in text


def test_next_step_is_said_for_every_ending():
    s, _ = _run("wrong_pincode")
    assert s["next"]["done"] and s["next"]["detail"] == "courier goes to the new address"
    assert s["tms"]["detail"] == "address updated"
    s, _ = _run("discount_then_prepaid")
    assert s["tms"]["detail"] == "prepaid, payment pending"
    s, _ = _run("stop")
    assert s["next"]["detail"] == "no more messages"
    s, _ = _run("abusive")
    assert s["next"]["detail"] == "chat closed, support line shared"
