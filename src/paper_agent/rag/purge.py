"""KCI에서 온 것만 골라 지운다. 기본은 목록만 만든다.

병합된 레코드에는 OpenAlex 논문이 섞여 있어 줄 단위로 지우지 않는다. harvest.jsonl에서 KCI 행을 빼고
파생 파일을 지운 뒤 `cli run --kci off`로 다시 만든다. 원고 결과(runs/)는 지우지 않고 알려만 준다.
"""
import json
import shutil
from pathlib import Path

from .store import Store

DERIVED = ("normalized.jsonl", "normalize_stats.json", "corpus.jsonl", "quality.json", "vectors_*", "parts_*",
           "upsert.json", "baseline.json", "shared_index_check.json", "approval.json", "report.json")


LEDGER = "requests.sqlite"


class PurgeRefused(RuntimeError):
    pass


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def _has_kci(run_dir: Path) -> bool:
    return (run_dir / "raw" / "kci").exists() or any(
        row.get("source") == "kci"
        for name in ("harvest.jsonl", "normalized.jsonl", "corpus.jsonl") for row in _rows(run_dir / name))


def scan(work: Path) -> dict:
    work = Path(work)
    dates = sorted(p.name for p in (work / "corpus").glob("*") if p.is_dir() and _has_kci(p))
    collections, live = [], None
    with Store(work) as store:
        for item in store.client.get_collections().collections:
            if any(p.get("source") == "kci" for p in store.payloads(item.name)):
                collections.append(item.name)
        live = store.live()
    runs = sorted(str(p.relative_to(work)) for name in ("literature.json", "reading.json")
                  for p in (work / "runs").glob(f"*/{name}")
                  if '"source": "kci"' in p.read_text(encoding="utf-8", errors="replace"))
    folders = [n for n in ("kci", "kci_probe")
               if (work / n).exists() and any(p.name != LEDGER for p in (work / n).iterdir())]
    return {"folders": folders, "dates": dates,
            "collections": sorted(collections), "live_has_kci": live in collections, "runs_to_check": runs}


def purge(work: Path) -> dict:
    work = Path(work)
    found = scan(work)
    if found["live_has_kci"]:
        raise PurgeRefused("서비스 중인 색인에 KCI 논문이 있습니다. KCI 없는 색인으로 먼저 교체(또는 rollback)하세요.")
    with Store(work) as store:
        for name in found["collections"]:
            store.client.delete_collection(name)
    for name in found["folders"]:
        for path in (work / name).iterdir():
            if path.name != LEDGER:  # 날짜와 시각뿐이다. 지우면 같은 날의 하루 상한이 0부터 다시 센다
                shutil.rmtree(path) if path.is_dir() else path.unlink()
    for date_ in found["dates"]:
        run_dir = work / "corpus" / date_
        harvest = run_dir / "harvest.jsonl"
        if harvest.exists():
            kept = [r for r in _rows(harvest) if r.get("source") != "kci"]
            harvest.write_bytes("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in kept).encode("utf-8"))
        meta = run_dir / "harvest_meta.json"
        if meta.exists():
            data = json.loads(meta.read_text(encoding="utf-8"))
            data["kci"] = "purged"
            data["params"]["kci"] = False
            data["params"].pop("kci_data", None)
            meta.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
        if (run_dir / "raw" / "kci").exists():
            shutil.rmtree(run_dir / "raw" / "kci")
        for pattern in DERIVED:
            for path in run_dir.glob(pattern):
                shutil.rmtree(path) if path.is_dir() else path.unlink()
    return found
