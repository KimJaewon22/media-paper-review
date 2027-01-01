"""Airflow 메타데이터 DB에서 태스크 상태와 소요 시간을 읽어 출력한다. 읽기 전용."""
import os
import sqlite3
from contextlib import closing

with closing(sqlite3.connect(f"file:{os.environ['AIRFLOW_HOME']}/airflow.db?mode=ro", uri=True)) as db:
    for row in db.execute("SELECT run_id, task_id, state, try_number, ROUND(duration,1), start_date, end_date "
                          "FROM task_instance ORDER BY start_date IS NULL, start_date"):
        print(*row, sep=" | ")
