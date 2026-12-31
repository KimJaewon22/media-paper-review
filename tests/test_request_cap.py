"""OpenAlex 하루 500회, 남은 무료 한도 20% 아래면 정지. 네트워크 없이 돈다."""
import io
import json
import sqlite3
import time
from contextlib import closing

import pytest

from paper_agent.rag import http, sources
from paper_agent.rag.http import FreeQuotaLow, HttpCapReached, PoliteClient

WORKS, CROSSREF = "https://api.openalex.org/works", "https://api.crossref.org/works"


class Response(io.BytesIO):
    headers = {}


class Opener:
    def __init__(self, remaining=None, limit="1", reset="3600"):
        self.count, self.remaining, self.limit, self.reset = 0, remaining, limit, reset

    def __call__(self, request, timeout=0):
        self.count += 1
        out = Response(json.dumps({"n": self.count}).encode())
        if self.remaining is not None:
            out.headers = {"X-RateLimit-Limit-USD": self.limit, "X-RateLimit-Remaining-USD": str(self.remaining),
                           "X-RateLimit-Reset": self.reset}
        return out


def client(folder, opener, **options):
    return PoliteClient(interval=0, opener=opener, folder=folder, **options)


def add(c, count, at, host="api.openalex.org"):
    with closing(sqlite3.connect(c.db)) as db, db:
        db.executemany("INSERT INTO requests VALUES(?,?,200)", [(at, host)] * count)


def test_the_cap_is_500_a_day_and_yesterday_does_not_count(tmp_path):
    c = client(tmp_path, Opener())
    add(c, 900, time.time() - 2 * 86400)
    assert c.cap == 500 and c.used() == 0 and c.total() == 900
    add(c, 499, time.time())
    c.get(WORKS, {"q": "a"})
    with pytest.raises(HttpCapReached, match="하루 500회"):
        c.get(WORKS, {"q": "b"})
    assert c.opener.count == 1


def test_crossref_keeps_its_own_total_cap(tmp_path):
    c = client(tmp_path, Opener())
    add(c, 300, time.time() - 9 * 86400, "api.crossref.org")
    with pytest.raises(HttpCapReached, match="누계 300회"):
        c.get(CROSSREF, {"q": "a"})
    assert c.get(WORKS, {"q": "a"})


def test_it_stops_when_the_free_quota_is_low_even_in_another_client(tmp_path):
    opener = Opener(0.19)
    first = client(tmp_path / "a", opener)
    assert first.get(WORKS, {"q": "a"})  # 이미 받은 답은 쓴다
    other = client(tmp_path / "b", opener).share_ledger(first)
    for c in (first, other, client(tmp_path / "a", opener)):
        with pytest.raises(FreeQuotaLow, match="19%"):
            c.get(WORKS, {"q": "b"})
    assert opener.count == 1
    assert first.get(WORKS, {"q": "a"})  # 저장된 응답은 한도와 상관없다


@pytest.mark.parametrize("opener", [Opener(0.2), Opener(None), Opener("이상한 값"), Opener(0.1, reset="-1")])
def test_it_goes_on_at_20_percent_without_headers_or_after_the_reset(tmp_path, opener):
    c = client(tmp_path, opener)
    c.get(WORKS, {"q": "a"})
    c.get(WORKS, {"q": "b"})
    assert opener.count == 2


def test_run_budget_survives_midnight(tmp_path, monkeypatch):
    c = client(tmp_path, Opener())
    add(c, 400, time.time())
    budget = sources._Budget(c, 2)
    budget.get({"a": 1})
    monkeypatch.setattr(http, "_midnight", lambda: time.time() + 1)  # 날이 바뀌어 오늘 센 수가 0이 됐다
    assert c.used() == 0 and budget.left()
    budget.get({"a": 2})
    assert not budget.left()
