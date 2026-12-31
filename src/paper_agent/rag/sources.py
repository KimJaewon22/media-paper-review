"""OpenAlex 수집. 시드 논문과 그 참고문헌으로 인용이 연결된 표본을 만든다."""
import json
import math
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path

from ..paths import ROOT
from .records import clean, detect_language, normalize_title, restore_abstract, short_openalex_id

WORKS_URL = "https://api.openalex.org/works"
SOURCES_URL = "https://api.openalex.org/sources"
QUOTA_URL = "https://api.openalex.org/rate-limit"  # 이 조회는 한도를 쓰지 않는다
ENV_FILE = ROOT / ".env"
JOURNALS_FILE = Path(__file__).with_name("journals.json")
SEED_PER_PAGE = 100
BATCH = 50  # openalex_id를 |로 묶는 최대 개수
ASSUMED_YIELD = 0.6  # 참고문헌 중 초록이 있어 남는 비율. 가정값이며 미측정
SELECT = ("id,doi,title,publication_year,primary_location,authorships,biblio,"
          "abstract_inverted_index,referenced_works,cited_by_count")


def env_value(name: str) -> str | None:
    """환경변수, 없으면 .env. 값은 로그나 산출물에 남기지 않는다."""
    if os.environ.get(name):
        return os.environ[name]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("\"'") or None
    return None


def quota(client) -> dict:
    """키 확인과 남은 무료 한도. 1회만 부르고, 응답에 든 키 표시는 버린다."""
    key = env_value("OPENALEX_API_KEY")
    if not key:
        raise RuntimeError("OPENALEX_API_KEY가 없습니다.")
    limits = client.get(QUOTA_URL, {"api_key": key}, store=False, attempts=1, free=True).get("rate_limit") or {}
    return {k: limits.get(k) for k in ("daily_budget_usd", "daily_used_usd", "daily_remaining_usd", "prepaid_balance_usd",
                                       "resets_at")}


def load_journals() -> dict:
    return json.loads(JOURNALS_FILE.read_text(encoding="utf-8"))


def seed_count_for(target: int) -> int:
    return max(1, target // 4)


def estimate_requests(target: int = 400, max_requests: int = 60, seeds: int | None = None) -> dict:
    seeds = min(seeds or seed_count_for(target), target)
    seed_pages = math.ceil(seeds / SEED_PER_PAGE)
    need = target - seeds
    minimum = seed_pages + math.ceil(need / BATCH)
    expected = seed_pages + math.ceil(need / (BATCH * ASSUMED_YIELD))
    return {"target": target, "seeds": seeds, "seed_requests": seed_pages, "min_requests": minimum,
            "expected_requests": expected, "max_requests": max_requests,
            "planned_requests": min(expected, max_requests), "assumed_yield": ASSUMED_YIELD,
            "cap_may_truncate": expected > max_requests}


class _Budget:
    """호출 수와 장부 증가분(재시도 포함) 양쪽으로 상한을 건다."""

    def __init__(self, client, limit: int):
        self.client, self.limit, self.calls = client, limit, 0
        self.start = getattr(client, "sent", 0)

    def left(self) -> bool:
        spent = getattr(self.client, "sent", 0) - self.start
        return max(self.calls, spent) < self.limit

    def get(self, params: dict) -> dict:
        self.calls += 1
        key = env_value("OPENALEX_API_KEY")
        if key:
            params = {**params, "api_key": key}
        return self.client.get(WORKS_URL, params)


def harvest_openalex(client, issns: list[str], run_date: str, year_from: int, target: int = 400,
                     max_requests: int = 60) -> list[dict]:
    """인용 많은 시드를 받고, 시드들이 많이 공유하는 참고문헌부터 묶어 받는다."""
    budget = _Budget(client, max_requests)
    seed_goal = min(seed_count_for(target), target)
    base = (f"primary_location.source.issn:{'|'.join(sorted(issns))},from_publication_date:{year_from}-01-01,"
            f"to_publication_date:{run_date},has_abstract:true,type:article")
    works: dict[str, dict] = {}
    page = 1
    while len(works) < seed_goal and budget.left():
        data = budget.get({"filter": base, "sort": "cited_by_count:desc", "per-page": SEED_PER_PAGE,
                           "page": page, "select": SELECT})
        results = data.get("results") or []
        for work in results:
            if len(works) < seed_goal:
                works.setdefault(short_openalex_id(work["id"]), work)
        if len(results) < SEED_PER_PAGE:
            break
        page += 1
    shared = Counter(short_openalex_id(r) for w in works.values() for r in set(w.get("referenced_works") or []))
    queue = sorted((i for i in shared if i not in works), key=lambda i: (-shared[i], i))
    for start in range(0, len(queue), BATCH):
        if len(works) >= target or not budget.left():
            break
        batch = queue[start:start + BATCH]
        data = budget.get({"filter": f"openalex_id:{'|'.join(batch)},has_abstract:true", "per-page": BATCH,
                           "select": SELECT})
        found = {short_openalex_id(w["id"]): w for w in data.get("results") or []}
        for work_id in batch:  # 공유가 많은 순서를 유지하며 채운다
            if work_id in found and len(works) < target:
                works[work_id] = found[work_id]
    return [works[i] for i in sorted(works)]


def coverage(client, journals: list[dict], year_from: int, year_to: int) -> list[dict]:
    """학술지별·연도별 논문 수와 초록 보유 수. 학술지당 2회 조회한다."""
    rows = []
    for journal in journals:
        base = f"primary_location.source.issn:{journal['issn']},publication_year:{year_from}-{year_to}"
        counts = []
        for extra in ("", ",has_abstract:true"):
            params = {"filter": base + extra, "group_by": "publication_year"}
            key = env_value("OPENALEX_API_KEY")
            if key:
                params["api_key"] = key
            data = client.get(WORKS_URL, params)
            counts.append({int(g["key"]): g["count"] for g in data.get("group_by") or []})
        total, with_abstract = counts
        for year in sorted(total):
            rows.append({"journal": journal["name"], "issn": journal["issn"], "year": year, "works": total[year],
                         "with_abstract": with_abstract.get(year, 0),
                         "abstract_rate": round(with_abstract.get(year, 0) / total[year], 3) if total[year] else 0.0})
    return rows


RECENT_YEARS = 3
PAGE = 100  # 한 번에 받는 최대 편수이자 openalex_id를 |로 묶는 최대 개수
RECENT_SHARE = 0.6  # 해외에서 새로 채울 몫 중 최근 논문의 비율. 나머지는 여럿이 함께 인용한 문헌이다


def water_fill(available: dict[str, int], goal: int) -> dict[str, int]:
    """작은 곳은 전부, 큰 곳은 똑같은 몫. 합이 goal을 넘지 않는다."""
    out, left = {}, goal
    order = sorted(available, key=lambda k: (available[k], k))
    for i, key in enumerate(order):
        out[key] = min(available[key], left // (len(order) - i))
        left -= out[key]
    return out


def _foreign_split(target: int, domestic: int, carried: int) -> tuple[int, int]:
    """해외에서 새로 채울 (최근 논문, 참고문헌) 편수."""
    need = max(0, target - domestic - carried)
    recent = round(need * RECENT_SHARE)
    return recent, need - recent


def balanced_requests(home: list[dict], abroad: list[dict], held: dict[str, int], target: int, domestic: int,
                      carried: int) -> dict:
    """부르기 전에 세는 요청 수. held는 coverage가 센 초록 보유 편수이고, 모르는 곳은 2회로 잡는다."""
    recent, references = _foreign_split(target, domestic, carried)
    counts = {"domestic": sum(0 if held.get(j["issn"]) == 0 else 1 if held.get(j["issn"], PAGE + 1) <= PAGE else 2 for j in home),
              "foreign_recent": len(abroad) if recent else 0,
              "references": math.ceil(references / (PAGE * ASSUMED_YIELD)) + 1 if references else 0}
    return {**counts, "total": sum(counts.values())}


def _usable(works: list[dict], titles: set[str]) -> list[dict]:
    """제목이 있고 초록이 100자 이상이며 앞에서 나오지 않은 논문. 받은 순서를 지킨다."""
    out = []
    for work in works:
        key = normalize_title(clean(work.get("title")))
        if key and key not in titles and len(restore_abstract(work.get("abstract_inverted_index"))) >= 100:
            titles.add(key)
            out.append(work)
    return out


def _mix(cited: list[dict], recent: list[dict], quota: int) -> list[dict]:
    """절반은 최근 논문, 나머지는 인용이 많은 논문. 한쪽이 모자라면 다른 쪽으로 채운다."""
    chosen = {w["id"]: w for w in recent[:quota // 2]}
    for work in [*cited, *recent]:
        if len(chosen) >= quota:
            break
        chosen.setdefault(work["id"], work)
    return list(chosen.values())


def harvest_balanced(client, home: list[dict], abroad: list[dict], held: dict[str, int], run_date: str, year_from: int,
                     target: int, domestic: int, max_requests: int, carried: list[dict] = ()) -> list[tuple[str, dict]]:
    """[(domestic|foreign, 논문)]. 요청이 모자라면 일부만 받지 않고 부르기 전에 멈춘다."""
    plan = balanced_requests(home, abroad, held, target, domestic, len(carried))
    if plan["total"] > max_requests:
        raise RuntimeError(f"요청이 모자랍니다: 예상 {plan['total']}회 > 상한 {max_requests}회. 수집하지 않았습니다.")
    budget = _Budget(client, max_requests)
    today = date.fromisoformat(run_date)
    since = f"{today.year - RECENT_YEARS}{run_date[4:]}" if run_date[5:] != "02-29" else f"{today.year - RECENT_YEARS}-02-28"
    seed = today.toordinal()  # 같은 날짜로 다시 돌리면 같은 표본

    def ask(issn: str, start: str, **extra) -> list[dict]:
        if not budget.left():
            raise RuntimeError(f"요청 상한 {max_requests}회에 닿아 멈췄습니다. 받은 응답은 저장되어 있습니다.")
        return budget.get({"filter": f"primary_location.source.issn:{issn},from_publication_date:{start},"
                                     f"to_publication_date:{run_date},has_abstract:true,type:article",
                           "per-page": PAGE, "select": SELECT + ",publication_date", **extra}).get("results") or []

    titles: set[str] = set()
    foreign = _usable(list(carried), titles)
    pools = {}
    for journal in home:
        issn = journal["issn"]
        if held.get(issn) == 0:
            continue
        cited = _usable(ask(issn, f"{year_from}-01-01", sort="cited_by_count:desc"), titles)
        recent = [w for w in cited if (w.get("publication_date") or "") >= since]
        if held.get(issn, PAGE + 1) > PAGE:
            recent = _usable(ask(issn, since, sample=PAGE, seed=seed), titles) + recent
        pools[issn] = (cited, recent)
    quotas = water_fill({k: len({w["id"] for pool in v for w in pool}) for k, v in pools.items()}, domestic)
    rows = [("domestic", w) for issn, (cited, recent) in pools.items() for w in _mix(cited, recent, quotas[issn])]

    recent_goal, _ = _foreign_split(target, domestic, len(carried))
    if recent_goal:
        fresh = {j["issn"]: _usable(ask(j["issn"], since, sample=PAGE, seed=seed), titles) for j in abroad}
        share = water_fill({k: len(v) for k, v in fresh.items()}, recent_goal)
        foreign += [w for issn, works in fresh.items() for w in works[:share[issn]]]
    have = {short_openalex_id(w["id"]) for w in [*foreign, *(w for _, w in rows)]}
    shared = Counter(short_openalex_id(r) for w in foreign for r in set(w.get("referenced_works") or []))
    queue = sorted((i for i in shared if i not in have), key=lambda i: (-shared[i], i))
    goal = target - domestic
    for start in range(0, len(queue), PAGE):
        if len(foreign) >= goal or not budget.left():
            break
        batch = queue[start:start + PAGE]
        data = budget.get({"filter": f"openalex_id:{'|'.join(batch)},has_abstract:true", "per-page": PAGE,
                           "select": SELECT + ",publication_date"})
        found = {short_openalex_id(w["id"]): w for w in data.get("results") or []}
        foreign += _usable([found[i] for i in batch if i in found], titles)[:goal - len(foreign)]
    rows += [("foreign", w) for w in foreign]
    return sorted(rows, key=lambda r: short_openalex_id(r[1]["id"]))


# 논문이 아닌 글. "Correction of misinformation" 같은 연구 제목은 걸리지 않게 뒤에 오는 글자까지 본다
_NOT_PAPER = re.compile(
    r"^\W*((편집자?|편집위원회)\s*(의\s*글|후기|의\s*말|위원)|권두(언|사)|발간사|(목차|차례|서평|editorial|contents)\s*($|[:\]|\-–])"
    r"|논문\s*(투고|작성)\s*(규정|안내)|연구\s*윤리\s*(규정|지침)|(table of contents|front matter|back matter|issue information)"
    r"|erratum|corrigendum|(correction|retraction)\s*(to\b|:|$)|announcements?$|book reviews?\b)", re.I)
_CONTENTS = re.compile(r"^\W*(목\s*차|차\s*례|table of contents|contents\s)", re.I)


def usable_paper(work: dict, titles: set[str], abstracts: set[str]) -> bool:
    """제목과 100자 이상의 초록이 있는 논문이고, 제목도 초록도 앞에서 나오지 않았는가."""
    title, abstract = clean(work.get("title")), restore_abstract(work.get("abstract_inverted_index"))
    key, body = normalize_title(title), normalize_title(abstract)
    if not key or len(abstract) < 100 or _NOT_PAPER.search(title) or _CONTENTS.search(abstract):
        return False
    if key in titles or body in abstracts:
        return False
    titles.add(key)
    abstracts.add(body)
    return True


def journal_issn(work: dict, issns: set[str]) -> str | None:
    """목록의 ISSN 중 이 논문의 것. 대표 ISSN(issn_l)이 목록과 다른 학술지가 있어 전부 본다."""
    source = (work.get("primary_location") or {}).get("source") or {}
    return next((i for i in [source.get("issn_l"), *(source.get("issn") or [])] if i in issns), None)


def core_requests(core: list[str], held: dict[str, int]) -> int:
    """핵심 학술지를 전부 받는 데 드는 요청 수. 편수를 모르는 곳은 10회로 잡는다."""
    return sum(max(1, math.ceil(held[i] / PAGE)) if i in held else 10 for i in core)


def _pick(pool: list[dict], room: int, years: Counter) -> list[dict]:
    """지금 가장 적은 연도부터 한 편씩 채운다. 같은 연도에서는 한국어 초록, 인용 많은 순."""
    by_year: dict[int, list[dict]] = {}
    for work in sorted(pool, key=lambda w: (
            detect_language(restore_abstract(w.get("abstract_inverted_index"))) != "ko",
            -(w.get("cited_by_count") or 0), w["id"])):
        by_year.setdefault(work.get("publication_year") or 0, []).append(work)
    held, out = Counter(years), []
    while len(out) < room and by_year:
        year = min(by_year, key=lambda y: (held[y], -y))
        out.append(by_year[year].pop(0))
        held[year] += 1
        if not by_year[year]:
            del by_year[year]
    return out


def harvest_core(client, core: list[str], held: dict[str, int], run_date: str, year_from: int, per_journal: int,
                 max_requests: int, carried: list[tuple[str, dict]] = (), carried_date: str = "") -> list[tuple[str, dict]]:
    """이전 색인의 논문을 모두 두고, 핵심 국내 학술지만 학술지당 per_journal편까지 채운다.

    핵심 학술지는 초록 있는 논문을 전부 받은 뒤 여기서 고른다. 이전 실행 뒤에 나온 논문은 상한과 상관없이 넣는다.
    """
    planned = core_requests(core, held)
    if planned > max_requests:
        raise RuntimeError(f"요청이 모자랍니다: 예상 {planned}회 > 상한 {max_requests}회. 수집하지 않았습니다.")
    budget = _Budget(client, max_requests)
    titles: set[str] = set()
    abstracts: set[str] = set()
    rows = [(region, w) for region, w in carried if usable_paper(w, titles, abstracts)]
    have = {short_openalex_id(w["id"]) for _, w in carried}
    wanted = set(core)
    for issn in core:
        found, page = [], 1
        while True:
            if not budget.left():
                raise RuntimeError(f"요청 상한 {max_requests}회에 닿아 멈췄습니다. 받은 응답은 저장되어 있습니다.")
            results = budget.get({"filter": f"primary_location.source.issn:{issn},from_publication_date:{year_from}-01-01,"
                                            f"to_publication_date:{run_date},has_abstract:true,type:article",
                                  "per-page": PAGE, "page": page, "sort": "publication_date:desc",
                                  "select": SELECT + ",publication_date"}).get("results") or []
            found += results
            if len(results) < PAGE:
                break
            page += 1
        pool = [w for w in found if short_openalex_id(w["id"]) not in have and usable_paper(w, titles, abstracts)]
        mine = [w for _, w in rows if journal_issn(w, wanted) == issn]
        fresh = [w for w in pool if carried_date and (w.get("publication_date") or "") > carried_date]
        rest = [w for w in pool if w not in fresh]
        chosen = fresh + _pick(rest, per_journal - len(mine) - len(fresh),
                               Counter(w.get("publication_year") or 0 for w in mine + fresh))
        rows += [("domestic", w) for w in chosen]
        have |= {short_openalex_id(w["id"]) for w in chosen}
    return sorted(rows, key=lambda r: short_openalex_id(r[1]["id"]))


def registered_sources(client, journals: list[dict]) -> dict[str, dict]:
    """ISSN → OpenAlex에 등록된 학술지. ISSN을 추측하지 않고, 적힌 ISSN이 있는지만 본다. 100개마다 1회."""
    out = {}
    issns = sorted({j["issn"] for j in journals})
    for start in range(0, len(issns), 100):
        params = {"filter": f"issn:{'|'.join(issns[start:start + 100])}", "per-page": 100,
                  "select": "id,display_name,issn,issn_l,works_count"}
        key = env_value("OPENALEX_API_KEY")
        if key:
            params["api_key"] = key
        for row in client.get(SOURCES_URL, params).get("results") or []:
            for issn in {*(row.get("issn") or []), row.get("issn_l")}:
                if issn in issns and (issn not in out or row["works_count"] > out[issn]["works_count"]):
                    out[issn] = {"name": row["display_name"], "works_count": row["works_count"]}
    return out


def coverage_summary(journals: list[dict], rows: list[dict], registered: dict[str, dict]) -> list[dict]:
    """학술지마다 한 줄. 0편인 곳도 이유와 함께 남긴다."""
    table = []
    for journal in journals:
        mine = [r for r in rows if r["issn"] == journal["issn"]]
        works, held = sum(r["works"] for r in mine), sum(r["with_abstract"] for r in mine)
        source = registered.get(journal["issn"])
        status = ("있음" if works else "ISSN이 OpenAlex에 없음" if source is None
                  else "기간 안에 0편" if source["works_count"] else "등록만 되고 논문 0편")
        table.append({"journal": journal["name"], "issn": journal["issn"], "works": works, "with_abstract": held,
                      "abstract_rate": round(held / works, 3) if works else None,
                      "openalex_name": source["name"] if source else None, "status": status})
    return table
