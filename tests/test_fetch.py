"""Block and bot-check handling in the HTTP client (no network)."""

import pytest

from zameen.config import load_config
from zameen.fetch import BlockedError, ChallengeError, Client, is_challenge

ZAMEEN_401 = {"www-authenticate": "hb-interstitialCheckbox, hb-interstitialCaptcha, hb-login"}


def test_is_challenge():
    assert is_challenge(401, ZAMEEN_401)            # what zameen sends since 2026-11-15
    assert is_challenge(401, {})                    # bare 401: no login wall on public pages either
    assert not is_challenge(200, ZAMEEN_401)
    assert not is_challenge(503, {})


class FakeResp:
    def __init__(self, status, headers=None, text=""):
        self.status_code, self.headers, self.text = status, headers or {}, text
        self.content, self.url = text.encode(), "https://www.zameen.com/x"


class FakeSession:
    def __init__(self, resp):
        self.resp, self.calls = resp, 0

    def get(self, url, **kw):
        self.calls += 1
        return self.resp


def test_challenge_stops_at_once_without_retrying(monkeypatch):
    client = Client(load_config().http)
    sess = FakeSession(FakeResp(401, ZAMEEN_401))
    monkeypatch.setattr(client, "_session", lambda: sess)
    monkeypatch.setattr("zameen.fetch.time.sleep", lambda s: pytest.fail("should not back off and retry"))
    with pytest.raises(ChallengeError) as e:
        client.get("https://www.zameen.com/x")
    assert isinstance(e.value, BlockedError)        # the CLI's existing "stop politely" path catches it
    assert sess.calls == 1 and client.stats["blocks"] == 1


def test_ok_page_still_returned(monkeypatch):
    client = Client(load_config().http)
    monkeypatch.setattr(client, "_session", lambda: FakeSession(FakeResp(200, text="<html>ok</html>")))
    assert client.get("https://www.zameen.com/x").status == 200
