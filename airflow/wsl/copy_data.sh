#!/usr/bin/env bash
# 원본 .work와 BGE-M3 캐시를 WSL 홈으로 복사한다. 원본은 읽기만 한다.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="$HOME/pa-airflow"
SRC="$REPO/.work"
MODEL=models--BAAI--bge-m3
HFSRC="${HF_SOURCE:?HF_SOURCE에 Windows의 models--BAAI--bge-m3 경로를 지정하세요}"
[ -e "$BASE/work" ] && { echo "$BASE/work가 이미 있습니다. 덮어쓰지 않습니다."; exit 1; }
mkdir -p "$BASE/work" "$BASE/hf/hub"
# 원고가 든 폴더는 옮기지 않는다. approval.json은 복사본에도 만들지 않는다.
(cd "$SRC" && tar --exclude=approval.json -cf - corpus qdrant http_cache) | tar -xf - -C "$BASE/work"
cp -rL "$HFSRC" "$BASE/hf/hub/$MODEL"
du -sh "$BASE/work" "$BASE/hf"
