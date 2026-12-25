"""The AI comparison must count failures honestly and use the harness's own calendar day."""
import json

import httpx
import pytest

import app.llm as llm_module
from app.llm import LLM
from eval.ai_lift import Counted, compare


def _set(tmp_path):
    rows = [{"conversation_id": "T1", "reason_code": "COD_NOT_READY", "language": "en", "city": "Delhi",
             "brand": "Snitch", "customer_turns": ["qwxz blorp", "yes"], "gold": {"action": "prepaid"}}]
    p = tmp_path / "s.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows))
    return str(p)


def _llm(call):
    llm = LLM("gemini", "k", "m")
    llm._call = call
    return Counted(llm, pause=0, sleep=lambda s: None)


def test_ai_fix_is_counted_and_weekday_matches_the_harness(tmp_path):
    prompts = []

    def call(prompt, json_mode=True):
        prompts.append(prompt)
        return '{"intent": "prepaid", "language": "en"}'
    llm = _llm(call)
    before = llm_module._weekday
    r = compare(_set(tmp_path), llm)
    assert r["fixed"] == ["T1"] and r["broken"] == [] and llm.calls == 1 and llm.failed == 0
    assert prompts[0].startswith("Today is Monday")
    assert llm_module._weekday is before


def test_failed_calls_are_reported_not_hidden(tmp_path):
    def call(*a, **k):
        raise httpx.ConnectError("down")
    llm = _llm(call)
    r = compare(_set(tmp_path), llm)
    assert r["fixed"] == [] and llm.failed == llm.calls >= 1


def test_rate_limit_is_retried_but_a_bad_key_is_not():
    n = {"c": 0}

    def call(*a, **k):
        n["c"] += 1
        code = 429 if n["c"] == 1 else 200
        r = httpx.Response(code, request=httpx.Request("POST", "https://x"))
        r.raise_for_status()
        return "ok"
    assert _llm(call)._call("p") == "ok" and n["c"] == 2

    def bad(*a, **k):
        n["c"] += 1
        httpx.Response(403, request=httpx.Request("POST", "https://x")).raise_for_status()
    n["c"] = 0
    with pytest.raises(RuntimeError):
        _llm(bad)._call("p")
    assert n["c"] == 1
