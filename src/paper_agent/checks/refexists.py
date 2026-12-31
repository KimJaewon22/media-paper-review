"""참고문헌 실존 대조. 제목·저자·연도만 밖으로 보낸다. 못 찾은 것을 가짜라고 단정하지 않는다."""
import re
from difflib import SequenceMatcher

from ..rag.http import HttpCapReached
from ..rag.sources import env_value

NOTE = "등록되지 않은 문헌(특히 국내 학술지, 단행본)도 많습니다. '찾지 못함'은 가짜라는 뜻이 아닙니다."


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").casefold()).strip()


def split_reference(entry: str) -> dict:
    """저자, 연도, 제목을 나눈다. 연도 뒤 첫 문장을 제목으로 본다."""
    m = re.search(r"\(?\b((?:19|20)\d{2})[a-z]?\b\)?[.,]?\s*", entry)
    if not m:
        return {"author": "", "year": None, "title": ""}
    title = re.split(r"(?<=[^A-Z])[.?!]\s", entry[m.end():].strip() + " ", maxsplit=1)[0]
    return {"author": entry[:m.start()].strip(" .,(")[:80], "year": int(m.group(1)), "title": title.strip(" .\"“”‘’")[:250]}


def judge(ref: dict, candidates: list[dict]) -> dict:
    best, score = None, 0.0
    for c in candidates:
        s = SequenceMatcher(None, _norm(ref["title"]), _norm(c.get("title"))).ratio()
        if s > score:
            best, score = c, s
    year_ok = bool(best and best.get("year") and ref["year"] and abs(best["year"] - ref["year"]) <= 1)
    status = "matched" if score >= 0.9 and year_ok else "ambiguous" if score >= 0.7 else "not_found"
    return {"status": status, "similarity": round(score, 2), "year_ok": year_ok,
            "match": {k: best.get(k) for k in ("title", "year", "doi")} if best and status != "not_found" else None}


def crossref_candidates(client, ref: dict) -> list[dict]:
    data = client.get("https://api.crossref.org/works", {
        "query.bibliographic": f"{ref['title']} {ref['author'][:40]} {ref['year'] or ''}".strip(), "rows": 3,
        "select": "DOI,title,issued"})
    return [{"title": (i.get("title") or [""])[0], "doi": i.get("DOI"),
             "year": ((i.get("issued") or {}).get("date-parts") or [[None]])[0][0]} for i in data["message"]["items"]]


def openalex_candidates(client, ref: dict) -> list[dict]:
    title = re.sub(r"[^\w\s]", " ", ref["title"])
    params = {"filter": f"title.search:{title}", "per-page": 3, "select": "title,publication_year,doi"}
    key = env_value("OPENALEX_API_KEY")
    if key:  # 키 없이 부르면 남은 한도 확인이 익명 한도를 기준으로 잡힌다
        params["api_key"] = key
    data = client.get("https://api.openalex.org/works", params)
    return [{"title": w.get("title"), "year": w.get("publication_year"), "doi": w.get("doi")} for w in data["results"]]


def check_existence(entries: list[str], client, limit: int = 20) -> list[dict]:
    out = []
    for i, entry in enumerate(entries, 1):
        ref = split_reference(entry)
        row = {"id": f"REF{i}", "title": ref["title"], "year": ref["year"]}
        if i > limit or len(ref["title"]) < 12:
            out.append({**row, "status": "unchecked"})
            continue
        try:
            result = judge(ref, crossref_candidates(client, ref))
            if result["status"] != "matched":
                second = judge(ref, openalex_candidates(client, ref))
                result = max(result, second, key=lambda r: (r["status"] == "matched", r["similarity"]))
            out.append({**row, **result})
        except (HttpCapReached, RuntimeError):
            out.append({**row, "status": "unchecked"})
    return out
