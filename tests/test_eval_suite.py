"""The measuring tools have to be right too: the nine measures, the 750 chats and the sealed human set."""
import json
import shutil
from datetime import date

import pytest

from eval import human
from eval.make_suite import PLAN, build
from eval.metrics import _right_write
from eval.run_eval import run

HEAD = "writer,card,language,message,yes_reply\n"


def write(tmp_path, rows):
    p = tmp_path / "c.jsonl"
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(p)


def case(turns, gold, intent, **kw):
    return {"conversation_id": "X", "reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "brand": "Snitch",
            "customer_turns": turns, "gold": gold, "intent": intent, **kw}


def test_the_suite_has_750_chats_and_100_ambiguous():
    rows = build()
    assert len(rows) == sum(PLAN.values()) == 750 and sum(r["category"] == "ambiguous" for r in rows) == 100
    assert len({(r["reason_code"], tuple(r["customer_turns"])) for r in rows}) == 750


def test_each_kind_of_mistake_is_counted(tmp_path):
    evening = {"action": "reattempt", "day_offset": 1, "slot": "evening"}
    m = run(write(tmp_path, [
        case(["tomorrow evening", "yes"], evening, "reschedule"),
        case(["tomorrow morning", "yes"], evening, "reschedule"),  # writes something else than the gold: a wrong write
        case(["I want to talk to a person"], {"action": "escalate"}, "human"),
        case(["who won the match?"], {"action": "escalate"}, "human"),  # should have escalated: recall
        case(["I want to talk to a person"], {"action": "redirect"}, "offtopic"),  # should not have: precision
    ]))["metrics"]
    assert m["outcome_accuracy"]["count"] == "2/5" and m["wrong_write_rate"]["count"] == "1/5"
    assert m["escalation_precision"]["count"] == "1/2" and m["escalation_recall"]["count"] == "1/2"
    assert m["intent_accuracy"]["count"] == "3/5" and m["duplicate_write_rate"]["count"] == "0/5"
    assert m["ai_fallback_failure_rate"]["value"] is None  # no AI in this run: not measured, not 0%
    assert m["latency_ms"]["average"] > 0 and m["cost_per_successful_recovery_inr"] > 0


class DeadAI:
    last_error, last_cost_inr, model = "HTTP 503", 0.0, "m"

    def enrich(self, *a):
        return None

    def summarize(self, *a):
        return None


def test_a_dead_ai_is_a_100_percent_fallback_failure(tmp_path):
    m = run(write(tmp_path, [case(["jab suraj dhal jaye us waqt"], {"action": "redirect"}, "unclear")]), llm=DeadAI())["metrics"]
    assert m["ai_fallback_failure_rate"]["count"] == "1/1"


def test_right_write():
    g = {"action": "reattempt", "day_offset": 1, "slot": "evening"}
    assert _right_write({"kind": "reattempt", "date": "2026-12-22", "slot": "evening"}, g, date(2026, 12, 21))
    assert not _right_write({"kind": "rto"}, g, date(2026, 12, 21))


@pytest.fixture
def folder(tmp_path):
    shutil.copy(human.DIR + "/cards.csv", tmp_path)
    return tmp_path


def sealed(folder):
    f = folder / "r.csv"
    f.write_text(HEAD + "asha,1,en,tomorrow evening please,sure\nravi,12,hinglish,message mat bhejo,\n")
    return human.seal(str(f), str(folder))


def test_only_the_first_run_is_independent(folder):
    assert sealed(folder)["writers"] == 2
    first, again = human.score("rules only", folder=str(folder)), human.score("rules only", folder=str(folder))
    assert first["independent"] and first["metrics"]["outcome_accuracy"]["count"] == "2/2"
    assert not again["independent"] and "repeat" in again["verdict"]


def test_changing_the_code_after_sealing_ends_independence(folder, monkeypatch):
    sealed(folder)
    monkeypatch.setattr(human, "code_hash", lambda: "changed")
    r = human.score("rules only", folder=str(folder))
    assert not r["independent"] and "code changed" in r["verdict"]


def test_an_edited_set_cannot_be_scored_or_sealed_again(folder):
    sealed(folder)
    with pytest.raises(SystemExit, match="Already sealed"):
        sealed(folder)
    (folder / "human_test.jsonl").write_text("{}")
    with pytest.raises(SystemExit, match="edited"):
        human.score("rules only", folder=str(folder))


def test_personal_data_and_bad_rows_stop_the_seal(folder):
    f = folder / "r.csv"
    f.write_text(HEAD + "a,1,en,call me on 9876543210,\na,99,en,hi,\na,1,xx,hi,\n")
    with pytest.raises(SystemExit) as e:
        human.seal(str(f), str(folder))
    assert "phone number" in str(e.value) and "unknown card" in str(e.value) and "unknown language" in str(e.value)
