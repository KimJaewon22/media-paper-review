"""OpenAlex·Crossref용 공손한 조회기: 요청 상한, 1초 간격, 디스크 캐시. 연락처는 보내지 않는다.

OpenAlex는 하루 500회이고, 응답이 알려 주는 남은 무료 한도가 20% 아래면 멈춘다. 하루는 이 PC의 자정에 바뀐다.
Crossref는 예전처럼 누계 300회다.
"""
import hashlib
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime

from ..paths import work_dir

USER_AGENT = "paper-agent-research-prototype/0.3"
OPENALEX, CROSSREF = "api.openalex.org", "api.crossref.org"
ALLOWED = (OPENALEX, CROSSREF)
OPENALEX_DAILY_CAP = 500
CROSSREF_TOTAL_CAP = 300
MIN_FREE_SHARE = 0.2
_SECRET = re.compile(r"([?&](?:api_key|key|mailto)=)[^&]+", re.I)


class HttpCapReached(RuntimeError):
    pass


class FreeQuotaLow(HttpCapReached):
    """하루 무료 한도가 거의 남지 않았다. 유료로 넘어가지 않도록 멈춘다."""


class RateLimited(RuntimeError):
    """상대 서버의 한도 오류(429). 다시 시도하지 않고 전체를 멈춘다."""


def _midnight() -> float:
    return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _free_quota(headers) -> tuple[float, float] | None:
    """(남은 비율, 다시 채워지는 시각). 머리글이 없거나 읽을 수 없으면 None."""
    for suffix in ("-USD", ""):
        try:
            limit = float(headers[f"X-RateLimit-Limit{suffix}"])
            remaining = float(headers[f"X-RateLimit-Remaining{suffix}"])
            return remaining / limit, time.time() + float(headers["X-RateLimit-Reset"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return None


class PoliteClient:
    def __init__(self, cap: int = OPENALEX_DAILY_CAP, interval: float = 1.1, opener=urllib.request.urlopen, folder=None):
        self.cap, self.interval, self.opener = cap, interval, opener
        self.folder = folder or work_dir() / "http_cache"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = self.folder / "count.sqlite"
        self.lock = threading.Lock()
        self.sent = 0  # 이 조회기가 실제로 보낸 수. 자정이 지나도 줄지 않는다
        self._prepare()

    def share_ledger(self, other: "PoliteClient") -> "PoliteClient":
        """응답은 따로 두고 요청 장부와 남은 무료 한도는 같이 쓴다."""
        self.db = other.db
        return self

    def _prepare(self) -> None:
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS requests(at REAL, host TEXT, status INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS free_quota(host TEXT PRIMARY KEY, share REAL, reset_at REAL)")

    def used(self, host: str = OPENALEX) -> int:
        """OpenAlex는 오늘 보낸 수, Crossref는 누계."""
        with closing(sqlite3.connect(self.db)) as db:
            return self._count(db, host)

    @staticmethod
    def _count(db, host: str) -> int:
        since = _midnight() if host == OPENALEX else 0
        return db.execute("SELECT COUNT(*) FROM requests WHERE host=? AND at>=?", (host, since)).fetchone()[0]

    def total(self) -> int:
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]

    def free_share(self) -> float | None:
        """마지막 응답이 알려 준 남은 무료 한도의 비율. 모르거나 그 뒤에 다시 채워졌으면 None."""
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT share, reset_at FROM free_quota WHERE host=?", (OPENALEX,)).fetchone()
        return row[0] if row and row[1] > time.time() else None

    def _reserve(self, host: str) -> int:
        """상한을 확인하고 보낼 자리를 잡는다. 다른 프로세스와 함께 써도 상한과 간격을 넘지 않는다."""
        with closing(sqlite3.connect(self.db, timeout=60, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                cap = self.cap if host == OPENALEX else CROSSREF_TOTAL_CAP
                if self._count(db, host) >= cap:
                    kind = "하루" if host == OPENALEX else "누계"
                    raise HttpCapReached(f"외부 조회 상한에 도달했습니다({host}, {kind} {cap}회).")
                now = time.time()
                last = db.execute("SELECT MAX(at) FROM requests").fetchone()[0] or 0
                at = max(now, last + self.interval)
                row = db.execute("INSERT INTO requests VALUES(?,?,0)", (at, host)).lastrowid
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        time.sleep(at - now)
        self.sent += 1
        return row

    def get(self, base: str, params: dict, *, store: bool = True, attempts: int = 3, free: bool = False) -> dict:
        """store=False면 저장된 응답을 읽지도 쓰지도 않는다. free는 한도를 쓰지 않는 조회(한도 확인)다."""
        host = urllib.parse.urlsplit(base).hostname
        if host not in ALLOWED or not base.startswith("https://"):
            raise ValueError(f"허용되지 않은 주소: {host}")
        url = base + "?" + urllib.parse.urlencode(sorted(params.items()))
        cached = self.folder / (hashlib.sha256(_SECRET.sub(r"\1*", url).encode()).hexdigest()[:32] + ".json")
        if store and cached.exists():
            return json.loads(cached.read_text(encoding="utf-8"))
        for attempt in range(attempts):
            share = self.free_share() if host == OPENALEX and not free else None
            if share is not None and share < MIN_FREE_SHARE:
                raise FreeQuotaLow(f"OpenAlex의 하루 무료 한도가 {share:.0%}만 남아 멈췄습니다. 유료로 쓰지 않습니다.")
            with self.lock:
                row = self._reserve(host)
            headers = None
            try:
                request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with self.opener(request, timeout=40) as response:
                    headers = getattr(response, "headers", None)
                    data = json.loads(response.read().decode("utf-8"))
                status = 200
            except urllib.error.HTTPError as exc:
                status, data, headers = exc.code, None, exc.headers
            except (urllib.error.URLError, TimeoutError, ValueError):
                status, data = -1, None
            quota = _free_quota(headers) if host == OPENALEX else None
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("UPDATE requests SET status=? WHERE rowid=?", (status, row))
                if quota:
                    db.execute("INSERT OR REPLACE INTO free_quota VALUES(?,?,?)", (host, *quota))
            if data is not None:
                if store:
                    cached.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return data
            if status == 429:
                raise RateLimited(f"{host}의 한도 오류(429)입니다. 다시 시도하지 않고 멈춥니다.")
            if status in (400, 401, 403, 404):
                break
            if attempt + 1 < attempts:
                time.sleep(2 ** (attempt + 1))
        raise RuntimeError(f"조회 실패 ({host}, {status})")
