"""실행 산출물 위치. 모두 git에서 제외된 .work 아래에 둔다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def work_dir() -> Path:
    path = Path(os.environ.get("PAPER_AGENT_WORK", ROOT / ".work"))
    path.mkdir(parents=True, exist_ok=True)
    return path
