#!/usr/bin/env bash
# 복사본으로 corpus_refresh를 `airflow dags test`로 한 번 돌린다. 날짜를 인자로 받는다. approve는 하지 않는다.
set -uo pipefail
DATE="${1:?실행 날짜 YYYY-MM-DD}"
cd "$(dirname "$0")/../.."
source airflow/wsl/env.sh real
if [ -e "$PAPER_AGENT_WORK/corpus/$DATE" ]; then echo "$DATE 실행이 이미 있습니다. 같은 날짜 재실행은 하지 않습니다."; exit 1; fi
cd "$PA_BASE"
echo "== 실행 전"; python "$PA_REPO/airflow/wsl/request_count.py" "$PAPER_AGENT_WORK/http_cache/count.sqlite"
date -u +"start %FT%TZ"
airflow dags test corpus_refresh "$DATE" > "$PA_BASE/real_$DATE.log" 2>&1; echo "exit $?"
date -u +"end %FT%TZ"
echo "== 실행 후"; python "$PA_REPO/airflow/wsl/request_count.py" "$PAPER_AGENT_WORK/http_cache/count.sqlite"
python "$PA_REPO/airflow/wsl/states.py"
ls "$PAPER_AGENT_WORK/corpus/$DATE"
