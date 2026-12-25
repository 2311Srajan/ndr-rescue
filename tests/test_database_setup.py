"""A pasted DATABASE_URL must work or fall back; and demo shipments must match the saved chats."""
from datetime import date

import app.store as store_module
from app.fake_tms import FakeTMS
from app.store import clean_url, open_store

URL = "postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=require"


def test_pasted_urls_are_cleaned():
    for raw in (URL, f"\n{URL}\n", f"  {URL} ", f"psql '{URL}'", f'"{URL}"', f"DATABASE_URL={URL}"):
        assert clean_url(raw) == URL
    assert clean_url("") == "" and clean_url("hello") == ""


def test_unreachable_database_falls_back_and_never_logs_the_password(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:s3cretpw@127.0.0.1:1/x")
    s = open_store(str(tmp_path / "f.db"))
    assert s.pg is False and s.all_convs() == []
    assert "s3cretpw" not in caplog.text and "SQLite" in caplog.text


def test_demo_shipments_are_rebuilt_from_the_saved_timeline(tmp_path):
    s = store_module.Store(str(tmp_path / "r.db"), url="")
    ev = {"awb": "A1", "reason_code": "CUSTOMER_NOT_REACHABLE", "address": {"pincode": "110016"}}
    s.event("A1", "c1", "tms_write_attempt", {"action": "reschedule", "payload": {"date": "2026-12-22", "slot": "evening"}})
    s.event("A1", "c1", "tms_write_ok", {"action": "reschedule"})
    s.event("A1", "c1", "tms_write_attempt", {"action": "mark_rto", "payload": {"reason": "refused"}})
    s.event("A1", "c1", "tms_write_failed", {"error": "x"})
    fake = FakeTMS([ev], today=date(2027, 1, 9))  # the booked day is long gone: still restored
    fake.restore("A1", s.timeline("A1"))
    ship = fake.shipments["A1"]
    assert ship["status"] == "REATTEMPT_SCHEDULED" and ship["next_attempt"]["slot"] == "evening"
    assert len(ship["timeline"]) == 2 and ship["timeline"][1]["at"] == s.timeline("A1")[1]["ts"]
    s.event("A1", "c1", "tms_opt_out")
    fake2 = FakeTMS([ev])
    fake2.restore("A1", s.timeline("A1"))
    assert fake2.shipments["A1"]["opted_out"] is True
