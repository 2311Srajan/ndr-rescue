"""Everyday time and payment words the rules read without the AI, and look-alikes they must not."""
import pytest

from app.nlu import parse


@pytest.mark.parametrize("text,slot", [
    ("kal nashte ke time", "morning"), ("tomorrow around breakfast", "morning"),
    ("kal 2 ke aaspaas", "afternoon"), ("कल लंच में", "afternoon"),
    ("kal 7 ke baad", "evening"), ("कल 6 के बाद", "evening"), ("tomorrow post 6", "evening"),
    ("kal office se laut ke", "evening"), ("tomorrow after dinner", "evening"),
    ("tomorrow before lunch", "morning"), ("tomorrow after lunch", "afternoon"),
])
def test_time_words(text, slot):
    p = parse(text)
    assert p.slot == slot and p.day_offset == 1 and p.has("reschedule")


def test_days_are_not_hours():
    p = parse("2 din ke baad")
    assert p.day_offset == 2 and p.slot is None


def test_phone_payment_words_and_look_alikes():
    for t in ("phone se de dunga", "mobile se bhej deta hu", "can I do a bank transfer", "मोबाइल से चुका दूँगा"):
        assert parse(t).has("prepaid"), t
    for t in ("phone se baat karni hai", "mera phone kho gaya", "phone mat karo"):
        assert not parse(t).has("prepaid"), t
