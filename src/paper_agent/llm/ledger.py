"""호출 장부. 실행 전에 한 줄을 예약하므로 실패, 시간 초과, 병렬 호출도 모두 상한에 들어간다.

scope가 eval이면 전체 누계로, app이면 하루 단위로 센다. 두 상한은 서로 영향을 주지 않는다.
"""
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta
from datetime import time as clock_time
from pathlib import Path

from ..paths import work_dir
from ..settings import APP_DAILY_CAP, TOTAL_CALL_CAP

SCHEMA = """CREATE TABLE IF NOT EXISTS calls(
 id INTEGER PRIMARY KEY, started REAL, run TEXT, stage TEXT, backend TEXT, model TEXT, effort TEXT,
 cli_version TEXT, prompt_version TEXT, context_hash TEXT,
 input_tokens INTEGER, cache_write_5m INTEGER, cache_write_1h INTEGER, cache_read INTEGER,
 output_tokens INTEGER, cost_usd REAL, seconds REAL, status TEXT, error TEXT)"""


class CallCapReached(RuntimeError):
    def __init__(self, message: str, cap: int = 0, reset_at: float | None = None):
        super().__init__(message)
        self.cap, self.reset_at = cap, reset_at


class Ledger:
    def __init__(self, path: Path | None = None, cap: int | None = None, scope: str = "eval", now=time.time):
        self.path = Path(path or work_dir() / "ledger.sqlite")
        self.scope, self.now = scope, now
        self.cap = cap if cap is not None else (APP_DAILY_CAP if scope == "app" else TOTAL_CALL_CAP)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(SCHEMA)
            if "scope" not in {row[1] for row in db.execute("PRAGMA table_info(calls)")}:
                db.execute("ALTER TABLE calls ADD COLUMN scope TEXT NOT NULL DEFAULT 'eval'")
            db.execute("COMMIT")

    def _day(self) -> tuple[float, float]:
        today = datetime.fromtimestamp(self.now()).date()
        start, end = (datetime.combine(d, clock_time()) for d in (today, today + timedelta(days=1)))
        return start.timestamp(), end.timestamp()

    @property
    def reset_at(self) -> float | None:
        """상한이 다시 풀리는 시각. 평가용 누계는 풀리지 않는다."""
        return self._day()[1] if self.scope == "app" else None

    def _used(self, db) -> int:
        since = self._day()[0] if self.scope == "app" else 0
        return db.execute("SELECT COUNT(*) FROM calls WHERE scope=? AND started>=?", (self.scope, since)).fetchone()[0]

    def _connect(self):
        return sqlite3.connect(self.path, timeout=60, isolation_level=None)

    def reserve(self, *, run="", stage="", backend="claude", model="", effort="", cli_version="",
                prompt_version="", context_hash="") -> int:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if self._used(db) >= self.cap:
                db.execute("ROLLBACK")
                raise CallCapReached(f"LLM 호출 상한 {self.cap}회에 도달했습니다.", self.cap, self.reset_at)
            row = db.execute(
                "INSERT INTO calls(started,run,stage,backend,model,effort,cli_version,prompt_version,"
                "context_hash,scope,status) VALUES(?,?,?,?,?,?,?,?,?,?,'reserved')",
                (self.now(), run, stage, backend, model, effort, cli_version, prompt_version, context_hash,
                 self.scope)).lastrowid
            db.execute("COMMIT")
            return row

    def finish(self, row: int, status: str, usage=None, seconds=0.0, error="", model="") -> None:
        u = usage or {}
        with closing(self._connect()) as db:
            db.execute(
                "UPDATE calls SET input_tokens=?,cache_write_5m=?,cache_write_1h=?,cache_read=?,output_tokens=?,"
                "cost_usd=?,seconds=?,status=?,error=?,model=COALESCE(NULLIF(?,''),model) WHERE id=?",
                (u.get("input"), u.get("write_5m"), u.get("write_1h"), u.get("read"), u.get("output"),
                 u.get("cost"), round(seconds, 1), status, error[:200], model, row))

    def record_external(self, count: int, **meta) -> None:
        """다른 프로그램(v2)이 쓴 호출을 합계에 넣는다. 이미 쓴 호출이라 상한을 넘어도 기록한다."""
        with closing(self._connect()) as db:
            for _ in range(count):
                db.execute("INSERT INTO calls(started,run,stage,backend,model,scope,status) VALUES(?,?,?,?,?,?,'external')",
                           (self.now(), meta.get("run", ""), meta.get("stage", "v2"),
                            meta.get("backend", "claude"), meta.get("model", ""), self.scope))

    def total(self) -> int:
        """평가용은 전체 누계, 앱은 오늘 쓴 횟수."""
        with closing(self._connect()) as db:
            return self._used(db)

    def remaining(self) -> int:
        return max(0, self.cap - self.total())

    def rows(self, run_prefix: str = "") -> list[dict]:
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT * FROM calls WHERE run LIKE ? ORDER BY id",
                                                (run_prefix + "%",))]


def main() -> None:
    ledger = Ledger()
    groups: dict = {}
    for r in ledger.rows():
        g = groups.setdefault(("app:" if r["scope"] == "app" else "") + (r["run"].split("/")[0] or "-"), [0, 0, 0, 0, 0, 0.0])
        g[0] += 1
        for i, k in enumerate(("input_tokens", "cache_read", "output_tokens"), 1):
            g[i] += r[k] or 0
        g[4] += (r["cache_write_5m"] or 0) + (r["cache_write_1h"] or 0)
        g[5] += r["cost_usd"] or 0
    app = Ledger(ledger.path, scope="app")
    print(f"LLM 호출 누계 {ledger.total()} / 상한 {ledger.cap}")
    print(f"앱 오늘 {app.total()} / 하루 상한 {app.cap}")
    print("run | 호출 | 입력 | 캐시읽기 | 출력 | 캐시쓰기 | API 환산 USD")
    for name, g in groups.items():
        print(name, *g[:5], round(g[5], 3), sep=" | ")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
