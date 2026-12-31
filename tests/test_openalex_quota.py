"""한도 오류에서 멈추고, 키를 어디에도 남기지 않는다. 네트워크 없이 돈다."""
import io
import json
import urllib.error

import pytest

from paper_agent.rag import cli, sources
from paper_agent.rag.http import PoliteClient, RateLimited

KEY = "secret-key-value"
QUOTA = {"api_key": "sec...lue", "rate_limit": {"daily_budget_usd": 1, "daily_used_usd": 0.1, "daily_remaining_usd": 0.9,
                                              "prepaid_balance_usd": 0, "resets_at": "2026-12-24T00:00:00Z"}}


class Opener:
    def __init__(self, status=200, body=QUOTA):
        self.urls, self.status, self.body = [], status, body

    def __call__(self, request, timeout=0):
        self.urls.append(request.full_url)
        if self.status != 200:
            raise urllib.error.HTTPError(request.full_url, self.status, "x", {}, io.BytesIO(b""))
        return io.BytesIO(json.dumps(self.body).encode())


@pytest.fixture(autouse=True)
def key(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path))
    monkeypatch.setenv("OPENALEX_API_KEY", KEY)


def test_a_limit_error_is_not_retried(tmp_path):
    opener = Opener(429)
    client = PoliteClient(interval=0, opener=opener, folder=tmp_path / "c")
    with pytest.raises(RateLimited) as caught:
        client.get("https://api.openalex.org/works", {"filter": "a", "api_key": KEY})
    assert len(opener.urls) == 1 and client.used() == 1 and KEY not in str(caught.value)


def test_quota_calls_once_and_never_shows_or_stores_the_key(tmp_path, capsys, monkeypatch):
    opener = Opener()
    monkeypatch.setattr(cli, "PoliteClient", lambda **k: PoliteClient(interval=0, opener=opener, folder=tmp_path / "c"))
    assert cli.main(["quota"]) == 0
    shown = capsys.readouterr()
    assert len(opener.urls) == 1 and "0.9" in shown.out and "sec" not in shown.out + shown.err
    assert not list((tmp_path / "c").glob("*.json"))  # 남은 한도는 저장하지 않는다
    assert all(KEY.encode() not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


@pytest.mark.parametrize("status", [401, 429, 503])
def test_quota_stops_after_one_failed_call(tmp_path, capsys, monkeypatch, status):
    opener = Opener(status)
    monkeypatch.setattr(cli, "PoliteClient", lambda **k: PoliteClient(interval=0, opener=opener, folder=tmp_path / "c"))
    assert cli.main(["quota"]) == 1 and len(opener.urls) == 1
    shown = capsys.readouterr()
    assert KEY not in shown.out + shown.err and str(status) in shown.err


def test_quota_needs_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY")
    monkeypatch.setattr(sources, "ENV_FILE", tmp_path / "no.env")
    assert cli.main(["quota"]) == 1
