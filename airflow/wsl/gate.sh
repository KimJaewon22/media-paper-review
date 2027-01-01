#!/usr/bin/env bash
# 실제 데이터 실행 전 확인. DB를 만들고 import 오류를 본다. 외부 요청 없음.
set -euo pipefail
cd "$(dirname "$0")/../.."
source airflow/wsl/env.sh real
mkdir -p "$AIRFLOW_HOME"
cd "$PA_BASE"
airflow version
airflow db migrate > migrate.log 2>&1 || { tail -20 migrate.log; exit 1; }
echo "== import errors"; airflow dags list-import-errors --local 2>&1 | tail -5
echo "== dags"; airflow dags list --local 2>&1 | grep -v "^ *20" | tail -5
python "$PA_REPO/airflow/wsl/gate.py"
free -h | head -2
