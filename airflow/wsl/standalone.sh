#!/usr/bin/env bash
# 복사본을 가리키는 설정으로 `airflow standalone`을 띄운다. 종료는 Ctrl+C.
# 사용: bash airflow/wsl/standalone.sh [이어받을 실행 날짜]
set -euo pipefail
cd "$(dirname "$0")/../.."
source airflow/wsl/env.sh real
[[ "$PAPER_AGENT_WORK" == "$HOME"/* ]] || { echo "원본을 가리킵니다: $PAPER_AGENT_WORK"; exit 1; }
# 같은 날짜 재실행을 첫 실행과 같은 조건으로 맞출 때만 지정한다
if [ -n "${1:-}" ]; then export CORPUS_CARRY_FROM="$1"; fi
cd "$PA_BASE"
exec airflow standalone
