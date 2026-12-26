"""Outside tools must be able to see that the site is up and which commit it runs."""
import pytest

from tests.test_api import client  # noqa: F401


@pytest.mark.parametrize("path", ["/", "/ops", "/healthz", "/robots.txt"])
def test_head_works_like_get_without_a_body(client, path):  # noqa: F811
    c, _ = client
    get, head = c.get(path), c.head(path)
    assert get.status_code == head.status_code == 200 and head.content == b""
    assert head.headers["content-type"] == get.headers["content-type"]


def test_head_does_not_open_other_methods(client):  # noqa: F811
    c, _ = client
    assert c.head("/api/demo/start").status_code == 405 and c.head("/nope").status_code == 404


def test_the_live_commit_is_shown(client, monkeypatch):  # noqa: F811
    c, m = client
    assert c.get("/healthz").json()["commit"] is None  # not on Render: say nothing rather than guess
    monkeypatch.setattr(m, "COMMIT", "a" * 40)
    h = c.get("/healthz").json()
    assert h["commit"] == "a" * 7 and h["source"].endswith("/commit/" + "a" * 40)
