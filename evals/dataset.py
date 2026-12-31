"""평가 자료 접근. 개발용 목록에 있고 해시가 맞는 파일만 연다. 홀드아웃은 목록이 없으면 무조건 거부한다."""
import hashlib
import json
from pathlib import Path

from paper_agent.ingest.pdf import read_pdf
from paper_agent.paths import work_dir

from .faultbench.inject import TYPES, inject, write_pdf

HERE = Path(__file__).parent


class HoldoutLocked(RuntimeError):
    pass


def dev_papers() -> list[dict]:
    return json.loads((HERE / "manifest_dev.json").read_text(encoding="utf-8"))["papers"]


def open_dev_file(path: Path) -> Path:
    path = Path(path).resolve()
    if any("holdout" in part.casefold() or "mpr_eval_data" in part.casefold() for part in path.parts):
        raise HoldoutLocked("개발 스크립트는 홀드아웃을 열 수 없습니다.")
    known = {p["file"]: p.get("sha256") for p in dev_papers()}
    if path.name not in known:
        raise HoldoutLocked(f"개발용 목록에 없는 파일입니다: {path.name}")
    if known[path.name] != hashlib.sha256(path.read_bytes()).hexdigest():
        raise HoldoutLocked(f"해시가 목록과 다릅니다: {path.name}")
    return path


def open_holdout():
    raise HoldoutLocked("홀드아웃은 관행 표 검토와 프롬프트 고정 뒤에 사용자가 목록을 등록해야 열 수 있습니다.")


def build_case(paper: dict, clean: bool = False) -> Path:
    """주입본(pages.json, answer_key.json, mutated.pdf)을 .work/cases에 만든다. 결정적이다."""
    folder = work_dir() / "cases" / (paper["id"] + ("_clean" if clean else ""))
    if (folder / "answer_key.json").exists():
        return folder
    pages, _, _, _ = read_pdf(open_dev_file(work_dir() / "papers" / paper["file"]))
    mutated, key = inject(list(pages.values()), () if clean else TYPES, paper["seed"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pages.json").write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
    write_pdf(mutated, folder / "mutated.pdf")
    (folder / "answer_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder
