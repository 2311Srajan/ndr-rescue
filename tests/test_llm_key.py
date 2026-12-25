"""A badly pasted API key must still work, and must never reach the logs."""
import logging

import httpx

from app.llm import LLM, make_llm
from app.nlu import Parse


def test_pasted_whitespace_is_removed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "\n secret-key-123 \n")
    assert make_llm().key == "secret-key-123"
    monkeypatch.setenv("GEMINI_API_KEY", " \n")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert make_llm() is None


def test_the_key_is_never_logged(caplog):
    llm = LLM("gemini", "\nsecret-key-123", "m")  # an illegal header value: httpx puts it in the error
    with caplog.at_level(logging.INFO):  # the level the live app logs at
        assert llm.enrich(Parse(intents={"offtopic"}), "zzz", {}) is None
        assert llm.summarize([("customer", "hello")], {}) is None
    assert "llm failed" in caplog.text and "secret-key-123" not in caplog.text


def test_http_errors_log_only_the_status(caplog):
    llm = LLM("gemini", "secret-key-123", "m")
    llm.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403, text="secret-key-123")))
    assert llm.enrich(Parse(intents={"offtopic"}), "zzz", {}) is None
    assert "HTTP 403" in caplog.text and "secret-key-123" not in caplog.text
