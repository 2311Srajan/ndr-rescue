"""What the first run of the 750 synthetic chats found (26 Dec). General rules, with the traps beside them."""
import pytest

from app.nlu import parse


@pytest.mark.parametrize("t", ["Hello, STOP", "?? STOP", "stop!!", "bhai stop karo", "stop karo ye sab", "please stop", "Stop it", "stop kar do"])
def test_stop_with_a_greeting_is_still_stop(t):
    assert "stop" in parse(t).intents


@pytest.mark.parametrize("t", ["near the bus stop, tomorrow evening", "bus stop ke paas aa jao", "don't stop trying, come tomorrow evening"])
def test_the_word_stop_in_another_meaning_is_not_an_opt_out(t):
    assert "stop" not in parse(t).intents


@pytest.mark.parametrize("t", ["is that right?", "ok wait", "sahi hai kya?", "yes?", "haan ruko", "theek hai na?", "ठीक है रुकिए"])
def test_a_question_or_a_pause_is_never_a_yes(t):
    p = parse(t)
    assert "yes" not in p.intents and not p.affirms


@pytest.mark.parametrize("t", ["yes", "haan sahi hai", "ok confirm", "जी, सही है", "yes please", "theek hai bhej do"])
def test_a_plain_yes_still_works(t):
    assert "yes" in parse(t).intents or parse(t).affirms


@pytest.mark.parametrize("t", ["no don't cancel, come tomorrow evening", "nahi mat karo, kal shaam ko bhej do", "cancel mat karo, kal shaam ko aana"])
def test_dont_cancel_keeps_the_parcel(t):
    assert parse(t).intents == {"reschedule"}


@pytest.mark.parametrize("t,want", [("cancel it", True), ("please don't deliver, cancel", True), ("wapas bhej do", True), ("वापस भेज दीजिए", True),
                                    ("already bought it from a shop, not needed", True), ("kal wapas bhej dena shaam ko", False)])
def test_sending_it_back(t, want):
    assert ("dont_want" in parse(t).intents) is want


def test_greetings_are_not_a_delivery_slot():
    assert parse("good morning bhai").intents == {"offtopic"}
    p = parse("good morning, please come tomorrow evening")
    assert (p.day_offset, p.slot) == (1, "evening")


@pytest.mark.parametrize("t", ["kal office ke baad aa jao", "कल ऑफिस के बाद आ जाइए"])
def test_after_office_is_the_evening(t):
    assert parse(t).slot == "evening"


def test_other_words_learned():
    assert "not_ordered" in parse("this is not my order").intents
    assert parse("I got an empty box").issue == "missing"
    assert "abuse" in parse("bewakoof ho tum log").intents
    assert "prepaid" in parse("ഓൺലൈനായി പണമടയ്ക്കാം").intents
    assert parse("budhwar ko 11 baje tak bhej dena").language == "hinglish"
