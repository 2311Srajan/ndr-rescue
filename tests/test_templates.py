import re
import string

from app import templates as tpl
from app.nlu import detect_language


def _fields(s):
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def test_every_reply_exists_in_every_language_with_same_placeholders():
    for key, by_lang in tpl.T.items():
        en = _fields(by_lang["en"])
        for lang in tpl.LANGS:
            assert lang in by_lang, f"{key} missing {lang}"
            assert _fields(by_lang[lang]) == en, f"{key}/{lang} placeholders differ"


def test_replies_are_in_their_own_script():
    kw = dict(name="Asha", brand="boAt", item="Item", amount="499", ops_contact="x", date="d",
              slot="s", line1="l", landmark="m", pincode="1", missing="m")
    for key, by_lang in tpl.T.items():
        for lang in ("hi", "ta", "bn", "te", "kn", "ml", "gu"):
            assert detect_language(by_lang[lang].format(**kw)) == lang, f"{key}/{lang}"


def test_no_template_promises_money():
    for by_lang in tpl.T.values():
        for text in by_lang.values():
            assert not re.search(r"(?i)\d+\s*% off|we will refund|free delivery for you", text)


def test_tables_cover_all_languages():
    for lang in tpl.LANGS:
        assert set(tpl.SLOT_NAMES[lang]) == {"morning", "afternoon", "evening"}
        assert len(tpl.WEEKDAY_NAMES[lang]) == 7 and lang in tpl.AND
        for m in tpl.MISSING.values():
            assert lang in m
