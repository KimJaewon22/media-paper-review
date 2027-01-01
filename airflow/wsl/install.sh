#!/usr/bin/env bash
# WSL 홈에만 설치한다. sudo를 쓰지 않는다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="$HOME/pa-airflow"
mkdir -p "$BASE"
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
fi
uv --version
uv python install 3.12
[ -x "$BASE/venv/bin/python" ] || uv venv --python 3.12 "$BASE/venv"
PY="$BASE/venv/bin/python"
curl -LsSf https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt -o "$BASE/constraints.txt"
# torch는 CPU 저장소에서 받는다
uv pip install --python "$PY" --index-url https://download.pytorch.org/whl/cpu torch==2.16.0
# 저장소 버전(uv.lock)을 따르는 패키지는 constraints에서 뺀다
grep -v -i -E '^(sentence-transformers|transformers|qdrant-client|torch|huggingface[-_]hub|tokenizers)==' "$BASE/constraints.txt" > "$BASE/constraints.app.txt"
# 저장소 자체는 설치하지 않는다(PYTHONPATH로 읽는다). 의존성만 pyproject에서 읽는다
"$PY" - "$REPO/pyproject.toml" > "$BASE/deps.txt" <<'EOF'
import sys, tomllib
data = tomllib.load(open(sys.argv[1], "rb"))
print("\n".join(data["project"]["dependencies"] + data["dependency-groups"]["dev"]))
EOF
uv pip install --python "$PY" -c "$BASE/constraints.app.txt" \
  apache-airflow==3.4.1 -r "$BASE/deps.txt" \
  torch==2.16.0+cpu sentence-transformers==6.3.0 transformers==5.27.1 qdrant-client==1.21.0 \
  --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match
uv pip check --python "$PY" || true
uv pip freeze --python "$PY" > "$BASE/freeze.txt"
grep -i -E '^(apache-airflow|torch|sentence-transformers|transformers|qdrant-client|numpy|pydantic)==' "$BASE/freeze.txt"
du -sh "$BASE/venv"
echo INSTALL_DONE
