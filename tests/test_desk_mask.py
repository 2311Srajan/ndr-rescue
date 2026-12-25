"""What the desk sees before it asks for the address: no address, but readable dates and amounts."""
from app.pii import mask_desk, mask_record


def test_dates_and_amounts_stay_readable():
    assert mask_desk("2026-12-26 evening") == "2026-12-26 evening"
    assert mask_desk("Please keep \u20b91099 ready") == "Please keep \u20b91099 ready"


def test_personal_data_is_hidden():
    t = mask_desk("Flat 302, call 9876543210, pincode 560038")
    assert "302" not in t and "9876543210" not in t and "560038" not in t


def test_records_hide_address_fields_at_any_depth():
    r = mask_record({"action": "update_address", "idempotency_key": "ndr-19912345678",
                     "payload": {"line1": "Flat 302, Shanti Apartments", "landmark": "SBI ATM",
                                 "pincode": "411021", "date": "2026-12-26"}})
    p = r["payload"]
    assert "302" not in p["line1"] and "Shanti" not in p["line1"]
    assert p["landmark"] == "SB\u2022\u2022\u2022" and p["pincode"] == "411\u2022\u2022\u2022"
    assert p["date"] == "2026-12-26" and r["idempotency_key"] == "ndr-19912345678"
