"""실시간 문헌 검색의 확인. LLM 0회. 결과는 .work/live_literature/에만 둔다.

  resolve  원고의 참고문헌을 OpenAlex에서 찾아 정답표를 만든다(문헌당 최대 1회).
  run      저장된 색인만 쓴 목록과 실시간 검색을 합친 목록을 만들고, 발행 연도까지로 묶어 인용 문헌을 몇 편 찾는지 센다.
검색어는 rag/terms.py가 만든 것을 그대로 쓴다. 정답표를 보고 고치지 않는다.
"""
import argparse
import json
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

from paper_agent.ingest.model import Manuscript
from paper_agent.paths import work_dir
from paper_agent.rag import live
from paper_agent.rag.corpus import _Memo
from paper_agent.rag.exclude import Known
from paper_agent.rag.http import PoliteClient
from paper_agent.rag.records import normalize_doi, normalize_title, short_openalex_id
from paper_agent.rag.retriever import load_retriever
from paper_agent.rag.sources import WORKS_URL, env_value
from paper_agent.rag.terms import clean_term, suggest

OUT = "live_literature"


def parse_reference(text: str) -> dict:
    """{title, year, doi}. 한국어 항목은 「저자(연도), 제목, ｢학술지｣」, 영어 항목은 「저자 (연도). 제목. 학술지」 꼴이다."""
    text = " ".join(text.split())
    doi = re.search(r"10\.\d{4,9}/\s?[^\s,;)]+", text)
    out = {"year": None, "title": "", "doi": normalize_doi(doi[0].replace(" ", "")).rstrip(".") if doi else ""}
    head = re.search(r"\(\s*((?:19|20)\d{2})[a-z]?(?:\.[\d.]+)?\s*\)\s*[.,]?\s*", text)
    if not head:
        return out
    out["year"], rest = int(head[1]), text[head.end():]
    if re.match(r"[｢「『]", rest):  # 단행본과 보고서: 제목이 낫표 안에 있다
        title = re.split(r"[｣」』]", rest[1:])[0]
    elif re.search("[가-힣]", rest[:40]):
        title = re.split(r",?\s*[｢「『]|,\s*(?=[^,]*\d+\s*[권호집])", rest)[0]
    else:
        title = re.split(r"(?<=[^A-Z])[.?!]\s", rest + " ", maxsplit=1)[0]
        title = re.sub(r",\s*(?:Journal|John Wiley|CRC|San Mateo|Westport|in J\.).*$", "", title)
    title = re.sub(r"(?<=\w)- (?=[a-z])", "", title)  # 줄 끝에서 갈라진 낱말
    out["title"] = title.strip(" .,")[:250]
    if len(out["doi"]) < 12:  # 줄바꿈으로 잘린 DOI
        out["doi"] = ""
    return out


def search_words(title: str, raw: str) -> str:
    """검색에 보낼 제목. 한글 제목은 줄 끝에서 낱말이 갈라졌을 수 있어 줄바꿈 양옆 낱말을 뺀다."""
    if not re.search("[가-힣]", title):
        return clean_term(title)
    place = re.search(r"\s+".join(map(re.escape, title.split())), raw)
    if not place:
        return clean_term(title)
    lines = place[0].split("\n")
    kept = [w for i, line in enumerate(lines)
            for w in (line.split() if line != line.rstrip() or i == len(lines) - 1 else line.split()[:-1])[
                1 if i and lines[i - 1] == lines[i - 1].rstrip() else 0:]]
    return clean_term(" ".join(kept)) or clean_term(title)


def ask(client, conditions: str, size: int) -> list[dict]:
    params = {"filter": conditions, "per-page": size, "select": "id,doi,title,publication_year,abstract_inverted_index,type,referenced_works"}
    if env_value("OPENALEX_API_KEY"):
        params["api_key"] = env_value("OPENALEX_API_KEY")
    return client.get(WORKS_URL, params, attempts=1).get("results") or []


def slim(work: dict) -> dict:
    return {"id": short_openalex_id(work["id"]), "doi": normalize_doi(work.get("doi")), "title": work.get("title"),
            "year": work.get("publication_year"), "has_abstract": bool(work.get("abstract_inverted_index")), "type": work.get("type")}


def resolve(client, m: Manuscript, own_doi: str) -> dict:
    rows = [{"n": i, "text": r.text[:160], **parse_reference(r.text)} for i, r in enumerate(m.references, 1)]
    raw = "\n".join(m.pages[n] for n in sorted(m.pages))
    dois = [r["doi"] for r in rows if r["doi"]]
    by_doi = {normalize_doi(w["doi"]): w for w in (ask(client, "doi:" + "|".join(dois), 100) if dois else [])}
    for r in rows:
        hit = by_doi.get(r["doi"]) if r["doi"] else None
        if hit:
            r |= {"status": "found", "by": "doi", "work": slim(hit)}
            continue
        # 띄어쓰기가 갈라진 한글 제목은 붙여 견주고, 검색에는 글자만 보낸다
        words = search_words(r["title"], raw)
        if len(normalize_title(r["title"])) < 6 or not r["year"]:
            r["status"] = "unparsed"
            continue
        best, score = None, 0.0
        for w in ask(client, f"title.search:{words}", 5):
            mine, theirs = normalize_title(r["title"]), normalize_title(w.get("title") or "")
            s = 1.0 if len(mine) > 20 and theirs.startswith(mine) else SequenceMatcher(None, mine, theirs).ratio()
            if s > score:
                best, score = w, s
        near = best and abs((best.get("publication_year") or 0) - r["year"]) <= 1
        r["status"] = "found" if score >= 0.9 and near else "ambiguous" if score >= 0.7 else "not_found"
        r |= {"similarity": round(score, 2)} | ({"by": "title", "work": slim(best)} if best and r["status"] != "not_found" else {})
    # OpenAlex가 이 논문의 참고문헌으로 이어 둔 것. 제목으로 못 찾은 것을 보탠다
    own = ask(client, f"doi:{own_doi}", 1)
    linked = [short_openalex_id(x) for x in (own[0].get("referenced_works") or [])] if own else []
    have = {r["work"]["id"] for r in rows if r["status"] == "found"}
    extra = [i for i in linked if i not in have]
    more = [slim(w) for w in ask(client, "openalex_id:" + "|".join(extra[:100]), 100)] if extra else []
    return {"own_in_openalex": bool(own), "linked": len(linked), "references": rows, "linked_only": more}


def gold_keys(table: dict) -> list[dict]:
    """원고의 참고문헌 번호(n)를 단 정답. 한 문헌이 한글과 영어로 따로 등록돼 있으면 같은 번호가 두 번 나온다."""
    return ([r["work"] | {"n": r["n"]} for r in table["references"] if r["status"] == "found"]
            + [w | {"n": w.get("n") or w["id"]} for w in table["linked_only"]])


def hits(records: list[dict], gold: list[dict]) -> list[str]:
    ids = {r.get("source_id") for r in records} | {r["paper_id"].removeprefix("doi:") for r in records}
    titles = {normalize_title(r["title"]) for r in records}
    return list({g["n"]: g["title"] for g in gold if g["id"] in ids or (g["doi"] and g["doi"] in ids)
                 or normalize_title(g["title"] or "") in titles}.values())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["resolve", "run"])
    ap.add_argument("--only", nargs="+", default=["stored", "merged", "stored_until", "merged_until"])
    ap.add_argument("--papers", nargs="+", required=True, help="이름=실행 폴더=발행연도=DOI")
    ap.add_argument("--memo", action="store_true", help="같은 글을 다시 임베딩하지 않는다. 걸린 시간은 믿을 수 없게 된다")
    ap.add_argument("--save", default="result.json")
    args = ap.parse_args()
    folder = work_dir() / OUT
    client = PoliteClient(folder=folder / "http").share_ledger(PoliteClient())
    found = load_retriever() if args.step == "run" else None
    if found and args.memo:
        found.embedder = _Memo(found.embedder)
    out = {}
    for item in args.papers:
        name, path, year, doi = item.split("=")
        m = Manuscript.model_validate_json((Path(path) / "manuscript.json").read_text(encoding="utf-8"))
        before, started = client.sent, time.perf_counter()
        target = folder / f"gold_{name}.json"
        if args.step == "resolve":
            table = resolve(client, m, doi)
            target.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
            count = {}
            for r in table["references"]:
                count[r["status"]] = count.get(r["status"], 0) + 1
            print(name, len(m.references), count, "이어진 것", table["linked"], "보탠 것", len(table["linked_only"]),
                  "초록 있음", sum(bool(g["has_abstract"]) for g in gold_keys(table)))
        else:
            paper_map = json.loads((Path(path) / "map.json").read_text(encoding="utf-8"))
            sent, gold = suggest(m, paper_map), gold_keys(json.loads(target.read_text(encoding="utf-8")))
            result = {"terms": sent, "gold": len({g["n"] for g in gold}), "gold_with_abstract": len({g["n"] for g in gold if g["has_abstract"]})}
            for label, terms, until in (("stored", [], None), ("merged", sent, None), ("stored_until", [], int(year)),
                                        ("merged_until", sent, int(year))):
                if label not in args.only:
                    continue
                trace, sent_before = {}, client.sent
                shown = live.reading_list(m, paper_map, found, terms, client, until=until, drop_cited=until is None, show=30, trace=trace)
                stage = {k: hits([r if isinstance(r, dict) else r.model_dump() for r in trace[k]], gold)
                         for k in ("received", "kept", "stored")}
                stage |= {f"top{n}": hits(trace["ranked"][:n], gold) for n in (5, 10, 20)}
                result[label] = shown | {"requests": client.sent - sent_before, "hits": stage}
                leaked = Known(m, paper_map.get("title", ""))
                result[label]["leaked"] = hits(shown["items"][:10], gold) if until is None else []
                result[label]["dropped_titles"] = [r.title for r in trace["received"] if leaked.own(r.model_dump()) or leaked.cited(r.model_dump())]
                print(name, label, "요청", client.sent - sent_before, shown["seconds"], "제외", shown["dropped"],
                      {k: len(v) for k, v in stage.items()}, "이미 인용했는데 남은 것", result[label]["leaked"], flush=True)
            out[name] = result
        print(name, "요청", client.sent - before, "초", round(time.perf_counter() - started, 1))
    if out:
        path = folder / args.save
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        path.write_text(json.dumps(saved | out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("오늘 요청", client.used(), "/", client.cap, "남은 무료 한도", client.free_share())


if __name__ == "__main__":
    main()
