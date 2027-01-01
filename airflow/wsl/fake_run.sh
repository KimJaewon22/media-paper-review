#!/usr/bin/env bash
# 가짜 OpenAlex와 hash 임베더로 8단계를 Airflow에서 돌린다. 별도 폴더를 쓴다.
set -uo pipefail
cd "$(dirname "$0")/../.."
source airflow/wsl/env.sh fake
if [ -e "$PA_BASE/fake" ]; then echo "$PA_BASE/fake가 이미 있습니다. 옮긴 뒤 다시 실행하세요."; exit 1; fi
mkdir -p "$AIRFLOW_HOME" "$PAPER_AGENT_WORK" "$AIRFLOW__CORE__DAGS_FOLDER"
cp airflow/wsl/fake_dag.py "$AIRFLOW__CORE__DAGS_FOLDER/"
cd "$PA_BASE/fake"
airflow db migrate > migrate.log 2>&1 || { tail -20 migrate.log; exit 1; }
echo "== import errors (실제 dags 폴더)"
AIRFLOW__CORE__DAGS_FOLDER="$PA_REPO/airflow/dags" airflow dags list-import-errors --local 2>&1 | tail -5
echo "== import errors (시험 dags 폴더)"
airflow dags list-import-errors --local 2>&1 | tail -5
# 날짜가 DAG의 start_date(2026-12-27)보다 앞이면 태스크 없이 success가 된다.
echo "== 8단계"
airflow dags test corpus_refresh 2026-12-28 > run1.log 2>&1; echo "exit $?"
python "$PA_REPO/airflow/wsl/states.py"
python -c 'import json,os,pathlib; d=pathlib.Path(os.environ["PAPER_AGENT_WORK"])/"corpus/2026-12-28"; print("papers", json.loads((d/"report.json").read_text())["papers"], "raw", len(list((d/"raw").glob("*.json"))))'
echo "== 임베딩 상한 0 (embed에서 멈추고 다시 시도하지 않아야 한다)"
FAKE_EMBED_LIMIT=0 PAPER_AGENT_WORK="$PA_BASE/fake/work2" airflow dags test corpus_refresh 2026-12-29 > run2.log 2>&1; echo "exit $?"
python "$PA_REPO/airflow/wsl/states.py"
grep -E "EmbedLimit|새로 임베딩" run2.log | head -3
