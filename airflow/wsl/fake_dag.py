"""실제 DAG 코드를 그대로 실행하고 설정만 가짜로 바꾼다. 시험용 dags 폴더에만 복사해 쓴다. 외부 요청 없음."""
import os
import sys
from pathlib import Path

_REPO = Path(os.environ["PA_REPO"])
sys.path[:0] = [str(_REPO / "src"), str(_REPO), str(_REPO / "tests")]

from test_corpus import config as _fake_config  # noqa: E402  가짜 OpenAlex와 hash 임베더

from paper_agent.rag import sources  # noqa: E402

sources.ENV_FILE = Path(os.environ["PAPER_AGENT_WORK"]) / "no.env"  # 실제 키를 읽지 않는다

_real = _REPO / "airflow" / "dags" / "corpus_refresh.py"
# 파일 이름을 이 파일로 둔다. 실제 경로로 두면 Airflow가 태스크를 돌릴 때 실제 DAG를 다시 읽어 가짜 설정이 빠진다.
exec(compile(_real.read_text(encoding="utf-8"), __file__, "exec"), globals())


def _config():  # 위에서 정의한 실제 _config를 덮는다
    limit = os.environ.get("FAKE_EMBED_LIMIT")
    return _fake_config(max_new_embeddings=int(limit) if limit else None)
