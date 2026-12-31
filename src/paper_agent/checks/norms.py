"""설계 유형별 관행 표와 방법 기준을 고른다. 심사평 사례는 프롬프트에 넣지 않는다."""
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
PITFALL_DESIGN = {"platform_data": "computational"}
DESIGNS = ("survey", "experiment", "content_analysis", "qualitative", "platform_data")


@lru_cache
def _load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def norms_verified() -> bool:
    return bool(_load("norms.json")["verified"])


def norms_for(designs: list[str]) -> dict:
    data = _load("norms.json")
    picked = [data["designs"][d] for d in designs if d in data["designs"]] + [data["all"]]
    return {"verified": data["verified"],
            **{k: [{"id": x["id"], "text": x["text"]} for block in picked for x in block[k]] for k in ("normal", "problem")}}


def standards_for(designs: list[str]) -> list[dict]:
    items = _load("knowledge/reporting_standards.json")["items"]
    return [{"id": i["id"], "text": i["text"]} for i in items
            if set(i["applies_to"]) & set(designs) or "all" in i["applies_to"]]


def pitfalls_for(designs: list[str], limit: int = 24) -> list[dict]:
    wanted = {PITFALL_DESIGN.get(d, d) for d in designs}
    items = [i for i in _load("knowledge/method_pitfalls.json")["items"] if i["design"] in wanted]
    items.sort(key=lambda i: {"치명적": 0, "중요": 1}.get(i["severity_hint"], 2))
    return [{"id": i["id"], "text": i["pitfall"]} for i in items[:limit]]
