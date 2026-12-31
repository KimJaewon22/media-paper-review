"""원고를 저자가 가진 선행연구 PDF(최대 5편)와 비교한다. LLM은 1회만 부른다.

선행연구 조각은 작업 폴더에만 두고 문헌 색인에 넣지 않는다. 코드가 확인하는 것은 양쪽 인용문이 실제로
있는지까지이고, 비교 해석이 맞는지는 확인하지 않는다.
"""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from .checks.quotes import locate_quote
from .checks.refexists import split_reference
from .ingest.model import Manuscript
from .ingest.pdf import PdfError, read_pdf
from .llm.auth import AuthError
from .llm.base import LLMError, UsageLimitError, parse
from .llm.claude_cli import PaperContext
from .llm.context import load_prompt, neutralize, system_text
from .llm.ledger import CallCapReached
from .rag.bm25 import BM25, rrf
from .rag.embed import Embedder
from .rag.records import normalize_title
from .schema import Loose

STAGE = "compare_own"
EFFORT = "medium"
MAX_PAPERS = 5
# 원고(system.txt)와 과제를 합친 글자 수 상한. 한국어 1자를 1토큰으로 넉넉히 잡아 200k 창에서 출력 48k를
# 남긴 추정값이며 측정하지 않았다.
MAX_INPUT_CHARS = 150_000
MIN_PRIOR_CHARS = 2_000  # 원고를 싣고 남는 몫이 편당 이만큼도 안 되면 부르지 않는다
CHUNK_CHARS = 900
# 편당 임베딩할 조각 수. CPU에서 조각 하나에 초 단위가 걸려 긴 PDF 5편이면 작업 줄이 몇 시간 막힌다
MAX_EMBED = 40
FINAL_REASONS = ("schema", "bad_json", "no_json", "truncated", "paper_cap")  # 다시 불러도 같은 실패
MAX_CLAIMS, MAX_CLAIM_CHARS = 6, 1000

KINDS = ("same", "different", "explain", "strengthen")
ASPECTS = ("question", "sample", "measure", "analysis", "result", "other")
# 주장만으로 찾으면 표본, 측정, 분석 조각이 빠진다.
ASPECT_QUERIES = [
    "연구 문제 가설 research question hypothesis purpose",
    "표본 참여자 표집 sample participants respondents recruited",
    "측정 척도 문항 신뢰도 measure scale items reliability",
    "분석 방법 회귀 모형 analysis regression model method",
    "연구 결과 유의 효과 results findings significant effect",
]
_REF_HEADING = re.compile(r"[\W\dⅠ-Ⅷ]*(references|bibliography|참\s*고\s*문\s*헌)\W*", re.I)
_APPENDIX = re.compile(r"\W*(appendix|appendices|부\s*록)\b.{0,40}", re.I)
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+")
_HANGUL = re.compile("[가-힣]")


class Comparison(Loose):
    paper_id: str
    kind: str
    aspect: str = "other"
    text: str = ""
    manuscript_page: int | None = None
    manuscript_quote: str = ""
    prior_page: int | None = None
    prior_quote: str = ""


class Answer(Loose):
    items: list  # 항목 하나의 형식 오류로 유일한 답 전체를 버리지 않게 하나씩 검증한다


def body_pages(pages: dict[int, str]) -> dict[int, str]:
    """참고문헌 구역을 줄 단위로 뺀 본문. 같은 쪽의 결론과 뒤의 부록은 남긴다."""
    out, in_refs = {}, False
    for n, text in sorted(pages.items()):
        kept = []
        for line in text.splitlines():
            if _REF_HEADING.fullmatch(line.strip()):
                in_refs = True
            elif in_refs and _APPENDIX.fullmatch(line.strip()):
                in_refs = False
            if not in_refs:
                kept.append(line)
        out[n] = "\n".join(kept)
    return out if any(t.strip() for t in out.values()) else dict(pages)


def chunk_pages(pages: dict[int, str]) -> list[dict]:
    """쪽 안에서만 자른다. 되도록 문장 끝, 안 되면 빈칸에서."""
    chunks = []
    for n, text in sorted(pages.items()):
        rest = " ".join(text.split())
        while rest:
            cut = len(rest)
            if cut > CHUNK_CHARS:
                cut = rest.rfind(". ", CHUNK_CHARS // 2, CHUNK_CHARS) + 1
                if cut <= 0:
                    cut = rest.rfind(" ", CHUNK_CHARS // 2, CHUNK_CHARS)
                if cut <= 0:
                    cut = CHUNK_CHARS
            chunks.append({"page": n, "text": rest[:cut].strip()})
            rest = rest[cut:].strip()
    return chunks


def _candidates(rankings: list[list[int]], total: int) -> list[int]:
    """임베딩할 조각. 질의별 BM25 순위를 돌아가며 고르고, 남으면 문서 전체에서 고르게 채운다
    (한국어 주장과 영어 선행연구처럼 낱말이 겹치지 않는 경우)."""
    if total <= MAX_EMBED:
        return list(range(total))
    turns = (r[k] for k in range(total) for r in rankings if k < len(r))
    picked = list(dict.fromkeys([0, 1]))
    for i in turns:
        if len(picked) >= MAX_EMBED // 2:
            break
        if i not in picked:
            picked.append(i)
    rest = [i for i in range(total) if i not in set(picked)]
    need = MAX_EMBED - len(picked)
    return picked + [rest[k * len(rest) // need] for k in range(need)]


def rank_chunks(chunks: list[dict], claims: list[str], embedder: Embedder | None) -> list[int]:
    """첫 쪽 앞부분(제목, 초록), 측면별 1위, 그다음 전체 질의의 합친 순위."""
    texts = [c["text"] for c in chunks]
    queries = claims + ASPECT_QUERIES
    bm25 = BM25(texts)
    per_query = [[[i for i, _ in bm25.search(q)]] for q in queries]
    if embedder is not None:
        some = _candidates([r[0] for r in per_query], len(texts))
        vectors, asked = embedder.encode([texts[i] for i in some]), embedder.encode(queries)
        for rankings, q in zip(per_query, asked, strict=True):
            rankings.append([some[int(i)] for i in (-(vectors @ q)).argsort(kind="stable")])
    head = [i for i in range(min(2, len(chunks))) if chunks[i]["page"] == chunks[0]["page"]]
    # 전체를 한 번에 합치면 두루 중간인 조각이 표본, 측정 조각을 밀어낸다
    best = [i for rankings in per_query[len(claims):] for i in rrf(rankings)[:1]]
    merged = rrf([r for rankings in per_query for r in rankings])
    return list(dict.fromkeys([*head, *best, *merged, *range(len(chunks))]))


def citation_status(manuscript: Manuscript, pages: dict[int, str]) -> tuple[str, str]:
    """(cited | not_found | unknown, 맞은 참고문헌 ID). 원고 참고문헌을 선행연구 첫 쪽과 대조한다."""
    if not manuscript.references:
        return "unknown", ""
    numbers = sorted(pages)
    front = pages[numbers[0]]
    if len(front) < 1500 and len(numbers) > 1:  # 첫 쪽이 표지뿐인 PDF
        front += "\n" + pages[numbers[1]]
    squashed, lowered = normalize_title(front), front.casefold()
    unsure = False
    for ref in manuscript.references:
        for doi in _DOI.findall(ref.text):
            if re.search(re.escape(doi.rstrip(".,;)]").casefold()) + r"(?![\w/-])", lowered):
                return "cited", ref.id
        parts = split_reference(ref.text)
        title = normalize_title(parts["title"])
        if title and title in squashed:
            if len(title) >= (20 if _HANGUL.search(title) else 40):
                return "cited", ref.id
            unsure = True
        # 저자와 연도만 맞으면 번역한 제목으로 인용했을 수 있다
        name = re.split(r"[,\s·&(]+", parts["author"].strip())[0].casefold()
        if len(name) >= 2 and parts["year"] and str(parts["year"]) in front:
            found = name in lowered if _HANGUL.search(name) else re.search(rf"\b{re.escape(name)}\b", lowered)
            unsure = unsure or bool(found)
    korean_front = len(_HANGUL.findall(front)) > len(front) * 0.2
    if korean_front and not any(_HANGUL.search(r.text) for r in manuscript.references):
        unsure = True
    return ("unknown" if unsure else "not_found"), ""


def _read(paths: list[Path], names: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """names는 화면에 보일 이름. 저장한 파일 이름과 다를 때 준다."""
    papers, skipped = [], []
    names = names or [Path(p).name for p in paths]
    for i, (path, name) in enumerate(zip(map(Path, paths), names, strict=True), 1):
        if i > MAX_PAPERS:
            skipped.append({"file": name, "reason": f"{MAX_PAPERS}편 초과"})
            continue
        try:
            pages, _, hidden, warnings = read_pdf(path)
        except PdfError as exc:
            skipped.append({"file": name, "reason": str(exc)})
            continue
        except Exception as exc:  # noqa: BLE001  한 편이 안 읽혀도 나머지는 비교한다
            skipped.append({"file": name, "reason": f"파일을 읽지 못했습니다 ({type(exc).__name__})."})
            continue
        papers.append({"id": f"P{i}", "file": name, "all_pages": pages, "pages": body_pages(pages),
                       "hidden_pages": sorted({h.page for h in hidden}), "warnings": warnings})
    return papers, skipped


def _default_claims(manuscript: Manuscript) -> list[str]:
    start = next((s["start_page"] for s in manuscript.sections if s["name"] == "abstract"), min(manuscript.pages))
    first = " ".join(manuscript.pages[start].split())
    return [first[:MAX_CLAIM_CHARS], *(h.text for h in manuscript.hypotheses)]


def _row(paper_id: str, chunk: dict) -> str:
    return neutralize(json.dumps({"paper": paper_id, **chunk}, ensure_ascii=False))


def _select(papers: list[dict], budget: int) -> str:
    """편당 고르게 나눈다. 짧은 논문이 남긴 몫은 긴 논문이 쓴다."""
    left = len(papers)
    for p in sorted(papers, key=lambda p: sum(len(_row(p["id"], c)) + 1 for c in p["chunks"])):
        share, used, picked = budget // left, 0, []
        for i in p["order"]:
            size = len(_row(p["id"], p["chunks"][i])) + 1
            if used + size <= share:
                picked.append(i)
                used += size
        p["sent"] = sorted(picked)
        budget, left = budget - used, left - 1
    return "\n".join(_row(p["id"], p["chunks"][i]) for p in papers for i in p["sent"])


def _verify(answer: Answer, manuscript: Manuscript, papers: list[dict]) -> tuple[dict, list[dict]]:
    """양쪽 인용문이 각자의 문서에 있는 항목만 남기고 쪽 번호는 실제 위치로 고친다."""
    by_id = {p["id"]: p for p in papers}
    kept, removed = {i: [] for i in by_id}, []
    for raw in answer.items:
        try:
            item = Comparison.model_validate(raw)
        except ValueError:
            removed.append({"paper": "", "kind": "", "text": "", "reason": "항목 형식 오류"})
            continue
        mine = theirs = None
        if item.paper_id not in by_id:
            reason = "알 수 없는 선행연구 ID"
        elif item.kind not in KINDS:
            reason = "알 수 없는 항목 종류"
        elif not item.text:
            reason = "설명 없음"
        else:
            mine = locate_quote(item.manuscript_quote, manuscript.pages, item.manuscript_page)
            theirs = locate_quote(item.prior_quote, by_id[item.paper_id]["pages"], item.prior_page)
            reason = ("원고 인용문을 원고에서 찾지 못함" if mine is None
                      else "선행연구 인용문을 그 논문에서 찾지 못함" if theirs is None else "")
        if reason:
            removed.append({"paper": item.paper_id, "kind": item.kind, "text": item.text, "reason": reason})
            continue
        kept[item.paper_id].append({
            "kind": item.kind, "aspect": item.aspect if item.aspect in ASPECTS else "other", "text": item.text,
            "manuscript": {"page": mine, "quote": item.manuscript_quote},
            "prior": {"page": theirs, "quote": item.prior_quote}})
    return kept, removed


def compare_own(manuscript: Manuscript, paths: list[Path], backend, work_dir: Path, *,
                claims: list[str] | None = None, embedder: Embedder | None = None, run: str = "",
                names: list[str] | None = None, ask=None) -> dict:
    """LLM과 PDF의 실패는 예외 대신 결과에 담는다.

    status: ok | no_papers(읽은 PDF 없음) | too_long(원고가 길어 못 실음)
    | blocked(구독 한도, 호출 상한, 로그인, 호출 실패. 다시 하면 될 수 있다) | failed.
    embedder가 없으면 BM25로만 조각을 고른다. ask(과제, 프롬프트 버전) -> Answer를 주면 backend 대신 그것으로 부른다
    (앱은 편당 상한과 저장한 답을 쓰는 PaperCalls를 넘긴다).
    """
    papers, skipped = _read(paths, names)
    result = {"status": "ok", "message": "", "papers": [], "skipped": skipped, "removed": [],
              "warnings": [], "input_chars": 0}
    for p in papers:
        cited, ref = citation_status(manuscript, p.pop("all_pages"))
        p["chunks"] = chunk_pages(p["pages"])
        result["papers"].append({"id": p["id"], "file": p["file"], "cited": cited, "reference_id": ref,
                                 "pages": len(p["pages"]), "chunks_total": len(p["chunks"]), "chunks_sent": 0,
                                 "omitted": [], "hidden_pages": p["hidden_pages"],
                                 "warnings": p["warnings"], "items": []})
    if not papers:
        return result | {"status": "no_papers", "message": "읽을 수 있는 선행연구 PDF가 없습니다."}

    work = Path(work_dir) / "own_papers"
    work.mkdir(parents=True, exist_ok=True)
    (work / "chunks.json").write_text(json.dumps({p["id"]: p["chunks"] for p in papers}, ensure_ascii=False),
                                      encoding="utf-8")

    claims = [c[:MAX_CLAIM_CHARS] for c in (claims or _default_claims(manuscript)) if c.strip()][:MAX_CLAIMS]
    system = system_text(manuscript.pages)
    template = load_prompt(STAGE)
    head = template.replace("{{CLAIMS}}", neutralize(json.dumps(claims, ensure_ascii=False, indent=1)))
    budget = MAX_INPUT_CHARS - len(system) - len(head)  # 남는 몫은 모두 선행연구 조각에 쓴다
    if budget < MIN_PRIOR_CHARS * len(papers):
        return result | {"status": "too_long", "input_chars": len(system) + len(head),
                         "message": "원고가 길어 선행연구를 함께 실을 수 없어 비교하지 않았습니다."}

    if embedder is None:
        result["warnings"].append("임베딩 모델 없이 낱말 일치(BM25)로만 선행연구 조각을 골랐습니다.")
    for p in papers:
        try:
            p["order"] = rank_chunks(p["chunks"], claims, embedder)
        except Exception as exc:  # noqa: BLE001  모델이 없어도 BM25로 고른다
            embedder = None
            result["warnings"].append(f"임베딩을 쓰지 못해 BM25로만 골랐습니다 ({type(exc).__name__}).")
            p["order"] = rank_chunks(p["chunks"], claims, None)
    task = head.replace("{{PRIOR}}", _select(papers, budget), 1)
    result["input_chars"] = len(system) + len(task)
    for p, row in zip(papers, result["papers"], strict=True):
        row["chunks_sent"] = len(p["sent"])
        dropped = Counter(c["page"] for i, c in enumerate(p["chunks"]) if i not in set(p["sent"]))
        row["omitted"] = [{"page": n, "chunks": k} for n, k in sorted(dropped.items())]
    omitted = sum(r["chunks_total"] - r["chunks_sent"] for r in result["papers"])
    if omitted:
        result["warnings"].append(f"입력 길이 상한 때문에 선행연구 조각 {omitted}개를 싣지 않았습니다.")

    try:
        version = hashlib.sha256(template.encode()).hexdigest()[:8]
        if ask is not None:
            answer = ask(task, version)
        else:
            with PaperContext(system) as context:
                reply = backend.ask(context, task, stage=STAGE, effort=EFFORT, run=run, prompt_version=version)
            answer = parse(reply, Answer)  # 형식 수리는 두 번째 호출이 되므로 하지 않는다
    except (UsageLimitError, CallCapReached, AuthError) as exc:
        return result | {"status": "blocked", "message": str(exc)}
    except Exception as exc:  # noqa: BLE001  비교가 실패해도 심사 보고서는 나와야 한다
        reason = exc.reason if isinstance(exc, LLMError) else type(exc).__name__
        # 시간 초과나 CLI 실행 실패는 다시 하면 될 수 있다
        status = "blocked" if isinstance(exc, LLMError) and reason not in FINAL_REASONS else "failed"
        return result | {"status": status, "message": f"선행연구 비교에 실패했습니다 ({reason})."}

    kept, result["removed"] = _verify(answer, manuscript, papers)
    for row in result["papers"]:
        row["items"] = kept[row["id"]]
    return result
