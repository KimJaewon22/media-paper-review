# source해서 쓴다. 원본 .work를 가리키지 않게 여기서만 경로를 정한다.
# 사용: source airflow/wsl/env.sh real   (또는 fake)
_mode="${1:-real}"
export PA_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PA_BASE="$HOME/pa-airflow"
export PATH="$PA_BASE/venv/bin:$HOME/.local/bin:$PATH"
if [ "$_mode" = fake ]; then
  export AIRFLOW_HOME="$PA_BASE/fake/home"
  export PAPER_AGENT_WORK="$PA_BASE/fake/work"
  export AIRFLOW__CORE__DAGS_FOLDER="$PA_BASE/fake/dags"
else
  export AIRFLOW_HOME="$PA_BASE/home"
  export PAPER_AGENT_WORK="$PA_BASE/work"
  export AIRFLOW__CORE__DAGS_FOLDER="$PA_REPO/airflow/dags"
fi
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__USAGE_DATA_COLLECTION__ENABLED=False
export PYTHONPATH="$PA_REPO/src"
export PYTHONDONTWRITEBYTECODE=1
export HF_HOME="$PA_BASE/hf"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
# 이번 수동 실행의 안전 한도. 품질 기준은 바꾸지 않는다.
export CORPUS_RETRIES=0                  # 실패해도 다시 시도하지 않는다
export CORPUS_MAX_REQUESTS=198           # 마지막 호출의 재시도 2회를 더해도 200 이하
export CORPUS_MAX_NEW_EMBEDDINGS=1000
unset _mode
