"""조회기 장부(count.sqlite)의 외부 요청 수를 상태별로 센다. 읽기 전용.

사용: python request_count.py <count.sqlite> [...]
"""
import sqlite3
import sys
from contextlib import closing

for path in sys.argv[1:]:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT host, status, COUNT(*) FROM requests GROUP BY host, status").fetchall()
        total = db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
    print(path, "total", total, rows)
