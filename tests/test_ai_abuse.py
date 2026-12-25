"""The AI once read "bhai kaun ho tum" as abuse and the delivery was lost. One AI label must
never cost a customer the parcel: 'who are you' is not its call, and its abuse close can be undone."""
from app.nlu import parse
from tests.test_ai_slot import FakeAI, play  # noqa: F401  (play is a fixture)


def status(fake):
    return fake.shipments["SLOT1"]["status"]


def test_who_are_you_never_reaches_the_ai(play):  # noqa: F811
    for q in ("bhai kaun ho tum", "who are you?", "who is this", "aap kaun", "आप कौन हैं"):
        ai = FakeAI(intents={"abuse"})
        fake = play(ai, q, "achha kal shaam ko aa jao", "haan")
        assert ai.calls == 0, q
        assert status(fake) == "REATTEMPT_SCHEDULED", q


def test_customer_can_come_back_after_the_ai_closed_the_chat(play):  # noqa: F811
    msg = "arre yaar kya tamasha laga rakha"
    assert parse(msg).intents <= {"offtopic"}  # the rules see no abuse, only the AI does
    fake = play(FakeAI(intents={"abuse"}), msg, "kal shaam ko aa jao", "haan")
    assert status(fake) == "REATTEMPT_SCHEDULED"


def test_ai_abuse_alone_still_closes_without_a_write(play):  # noqa: F811
    assert status(play(FakeAI(intents={"abuse"}), "arre yaar kya tamasha laga rakha")) == "NDR"


def test_clear_abuse_found_by_the_rules_stays_closed(play):  # noqa: F811
    fake = play(FakeAI(intents={"offtopic"}), "you are idiots", "come tomorrow evening", "yes")
    assert status(fake) == "NDR"
