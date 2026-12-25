"""Four weak spots found by playing blind4 against the live AI on 25 Dec."""
import json

from app.agent import _needs_llm
from app.llm import LLM
from app.nlu import Parse, parse
from tests.test_ai_slot import FakeAI, play  # noqa: F401  (play is a fixture)

OPEN = {"state": "awaiting_details"}


def test_a_clock_time_is_not_an_address():
    for t in ("Same day is fine too, I'm free post 6", "office se chhut ke hi mil paunga kal, 7 ke baad",
              "bachche school se aa jaye tab, kal 2 ke aaspaas", "not home, come after 5"):
        assert not parse(t).address_like, t


def test_addresses_still_never_reach_the_ai():
    for t in ("12, MG Road", "I live at 12, MG Road", "Shanti Apts, 5th floor", "7, Gandhi Nagar ke paas",
              "B-4, Park Street, after 6", "MG Road, 12 ke baad wali building", "302, Shanti Apartments"):
        p = parse(t)
        assert p.address_like and not _needs_llm(p, OPEN), t


def _llm(answer, seen=None):
    m = LLM("gemini", "k", "m")
    m._call = lambda prompt, json_mode=True: (seen.append(prompt) if seen is not None else None) or json.dumps(answer)
    return m


def test_the_ai_cannot_overrule_a_day_the_rules_found():
    out = _llm({"intent": "reschedule", "day_offset": 6, "slot": "evening"}).enrich(
        Parse(intents={"offtopic"}, day_offset=1), "zzz", {})
    assert (out.day_offset, out.slot) == (1, "evening")


def test_the_ai_is_told_why_the_delivery_failed():
    seen = []
    _llm({"intent": "prepaid"}, seen).enrich(Parse(intents={"offtopic"}), "zzz", {"reason_code": "COD_NOT_READY"})
    assert "pay online" in seen[0]


def test_no_cash_gets_a_closer_look_but_is_never_lost(play):  # noqa: F811
    msg = "नकद नहीं है, मोबाइल से चुका दूँगा"
    assert parse(msg).intents == {"no_cash"} and _needs_llm(parse(msg), OPEN)
    assert play(FakeAI(intents={"prepaid"}), msg, "हाँ").shipments["SLOT1"]["payment_mode"].startswith("PREPAID")
    # an unhelpful AI answer changes nothing: we still offer the two options and write nothing
    for bad in ("offtopic", "abuse", "stop", "yes"):
        s = play(FakeAI(intents={bad}), msg).shipments["SLOT1"]
        assert s["payment_mode"] == "COD" and not s["opted_out"], bad
