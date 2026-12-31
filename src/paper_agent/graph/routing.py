"""갈림길: 전문가를 부를 이유를 코드로 정한다. LLM을 부르지 않는다. 근거는 docs/decisions의 통합 검토 기록.

보통의 원고에서는 0~1명이 되도록, 기본 심사가 스스로 풀지 못했거나 코드가 확인한 신호만 쓴다.
"""
import re

from ..checks.quotes import squash
from ..ingest.model import Manuscript
from .figure_stage import NUMERIC
from .figures import numbers

# 원고와 '가깝다'고 볼 유사도. 검색 하한 0.55는 먼 문헌도 거의 통과시켜 따로 둔다. 색인에서 고른 400편의 가장 가까운 다른 논문은
# 점수의 중앙값이 0.72, 위 25%가 0.76이었다. 전문가를 드물게 부르려고 그 사이에서 골랐다. 개발용 3편의 최고점은 0.60, 0.65, 0.71이고
# 뒤의 둘은 주제가 닿는 문헌이라, 이 값이면 관련 문헌이 있어도 부르지 않을 수 있다. 잠정값이며 국문 원고에서는 재지 않았다.
CLOSE_SCORE = 0.75
# 여러 단계의 모형이나 특수한 추정법. 본문에서 두 쪽 이상에 나올 때만 센다
COMPLEX = re.compile(
    r"\bmediat(?:ion|or|ing|ed)\b|\bmoderat(?:ion|or)\b|structural equation|path analys[ie]s|multi-?level|hierarchical linear|"
    r"mixed[- ]effects|latent (?:class|profile|growth|variable)|fixed[- ]effects|difference[- ]in[- ]differences|"
    r"instrumental variable|propensity score|time[- ]series|cross[- ]lagged|"
    r"매개\s*(?:효과|모형|분석|변인|변수)|조절\s*(?:효과|모형|변인|변수)|구조\s*방정식|경로\s*분석|다층\s*(?:모형|분석)|위계적\s*선형|"
    r"잠재\s*(?:계층|프로파일|성장|변인|변수)|고정\s*효과|이중\s*차분|도구\s*변수|성향\s*점수|시계열|교차\s*지연", re.I)


def _pages(rows) -> str:
    return ", ".join(map(str, sorted(set(rows)))) + "쪽"


def complex_pages(m: Manuscript) -> list[int]:
    sections = {n: s["name"] for s in m.sections for n in range(s["start_page"], s["end_page"] + 1)}
    return [n for n, text in sorted(m.pages.items()) if sections.get(n) != "references" and COMPLEX.search(" ".join(text.split()))]


def methods_reasons(m: Manuscript, base: dict, figures: dict | None) -> list[str]:
    out = []
    wrong = [s for s in m.statistics if s["check"] != "rounding_difference"]
    if wrong:
        out.append(f"통계 재계산이 보고된 유의확률과 맞지 않음({_pages(s['page'] for s in wrong)})")
    # 기본 심사가 의심했지만 확정하지 못한 수치
    doubts = [e["page"] for f in base["findings"] if f["category"] in NUMERIC and f["severity"] == "verify" for e in f["evidence"]]
    # 그림에 글자로 적힌 값인데 원고의 어느 문장과 견줬는지 확인되지 않은 것
    doubts += [d["page"] for d in ((figures or {}).get("checked") or {}).get("needs_check", [])
               if d["detail"]["precision"] == "exact" and numbers(d["detail"]["figure_value"])]
    if doubts:
        out.append(f"확정하지 못한 수치 문제가 있음({_pages(doubts)})")
    hard = [z for z in base["risk_zones"] if z["area"] == "methods" and z["difficulty"] == "hard"]
    found = complex_pages(m) if hard else []
    if len(found) >= 2:
        out.append(f"여러 단계의 분석 모형을 씀({_pages(found)})")
    return out


def _in_manuscript(question: dict, m: Manuscript, flat: str) -> bool:
    """기본 심사가 적은 연구문제가 원고에 실제로 있는가."""
    text = squash(question["text"])
    label = squash(question["id"]).upper()
    return len(text) >= 12 and text[:40] in flat or label in {squash(h.id).upper() for h in m.hypotheses}


def theory_reasons(m: Manuscript, base: dict, literature: dict) -> list[str]:
    out, flat = [], squash("".join(m.pages[n] for n in sorted(m.pages)))
    open_questions = [q for q in base["research_questions"] if q["answered_page"] is None and _in_manuscript(q, m, flat)]
    if open_questions:
        out.append("결과에서 답을 찾지 못한 연구문제나 가설이 있음(" + ", ".join(q["id"] for q in open_questions[:5]) + ")")
    close = [h for hits in literature["claims"].values() for h in hits if h["score"] >= CLOSE_SCORE and not h["already_cited"]]
    if close:
        out.append("주제가 가까운데 인용하지 않은 문헌이 있음(" + "; ".join(h["title"][:80] for h in close[:3]) + ")")
    return out


def pick(reasons: dict[str, list[str]], allowed, limit: int, fallback: str = "") -> dict:
    """{"picked": [...], "skipped": [...]}. 둘 다 걸리면 방법이 먼저다. fallback은 비교 실험에서만 쓴다."""
    fired = [{"expert": name, "reasons": rows} for name, rows in reasons.items() if rows]
    picked = [r for r in fired if r["expert"] in allowed][:limit]
    skipped = [r for r in fired if r not in picked]
    if not picked and fallback:
        picked = [{"expert": fallback, "reasons": ["갈림길에서 고른 전문가가 없어 비교를 위해 부름"]}]
    return {"picked": picked, "skipped": skipped}
