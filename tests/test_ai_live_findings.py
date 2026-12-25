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


def test_a_busy_model_is_retried_once_on_the_next_model():
    import httpx
    for code in (503, 429):
        used = []

        def handler(req):
            used.append(str(req.url).split("/models/")[1].split(":")[0])
            if len(used) == 1:
                return httpx.Response(code)
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"intent": "prepaid"}'}]}}]})
        m = LLM("gemini", "k", "gemini-3.5-flash-lite")
        m.http = httpx.Client(transport=httpx.MockTransport(handler))
        assert m.enrich(Parse(intents={"offtopic"}), "zzz", {}).intents == {"prepaid"}
        assert used == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
        assert m.model == "gemini-3.5-flash-lite"  # back to the first choice next time


def test_a_model_that_stays_busy_falls_back_to_the_rules():
    import httpx
    used = []
    m = LLM("gemini", "k", "gemini-3.5-flash-lite")
    m.http = httpx.Client(transport=httpx.MockTransport(lambda r: used.append(1) or httpx.Response(503)))
    assert m.enrich(Parse(intents={"offtopic"}), "zzz", {}) is None and len(used) == 2


def test_until_a_time_is_not_an_address():
    assert not parse("kal college se laut ke, 6 tak pahunch jaunga").address_like
