"""report.json(dict)을 마크다운과 독립 HTML로 바꾼다. 순서와 문구는 blocks() 한 곳에서 정한다(DOCX도 같이 쓴다)."""
import html
import re

from ..schema import short_title

SEVERITY = {"major": "중대", "minor": "보통", "verify": "확인 필요"}
EFFORT = {"low": "작음", "medium": "중간", "high": "큼"}
MODE = {"unified": "검토 방식: 통합 검토(기본 심사 + 필요하면 전문가 + 검증)",
        "quick": "검토 방식: 빠른 검토(단일 호출 + 검증)", "precise": "검토 방식: 정밀 검토(분야별 심사 3인 + 검증)"}
CONTRADICTS = "저자가 밝힌 한계와 결론이 서로 어긋난다는 지적입니다. 한계 문장과 단정한 문장을 차례로 인용했습니다."
SOLVABLE = {"now": "글 수정이나 가진 자료의 재분석으로 가능", "small_data": "작은 추가 자료로 가능"}
CONDITION = "조건: 필요한 자료를 원고에서 확인하지 못했습니다. 이 자료가 있다면 할 수 있습니다."
OBTAIN = "조건: 원고 밖의 자료가 필요합니다. 구할 수 있다면 할 수 있습니다."
NO_SOLVABLE = "지금 해결할 수 있다고 판단한 한계가 없습니다."
NORMS_DRAFT = "분야 관행 표는 전문가 검토 전 초안입니다. 관행에 기댄 판단은 직접 확인해 주세요."
HIDDEN_WARNING = "PDF에서 눈에 보이지 않는 글자를 발견했습니다. 분석에서는 뺐지만 파일을 직접 확인해 주세요."
# "인용하지 않음"은 쓰지 않는다. 참고문헌 대조는 번역 인용 등을 놓칠 수 있다
CITED = {"cited": "원고 참고문헌에 있음", "not_found": "참고문헌에서 찾지 못함", "unknown": "참고문헌에 있는지 확인하지 못함"}


KCI_NOTICE = "KCI(한국학술지인용색인) 데이터 활용"


def kci_shown(report: dict, findings: list[dict], reading: dict | None = None, *, brief: bool = False) -> bool:
    """문서에 실제로 보이는 문헌 가운데 KCI에서 온 것이 있는가. findings는 싣는 지적이다.

    brief에는 지적에 붙은 관련 문헌만 실린다. source가 없는 예전 보고서는 False다.
    """
    papers = report.get("literature") or []
    linked = {x.get("paper_id") for f in findings for x in f.get("literature") or []}
    shown = [p for p in papers if p.get("paper_id") in linked]
    if not brief:
        if report.get("mode") != "quick":
            shown += [p for p in papers if not p.get("already_cited")]
        shown += (report.get("related_literature") or {}).get("items") or []
        shown += (reading or {}).get("items") or []
    return any(p.get("source") == "kci" for p in shown)


def must_fix(findings: list[dict]) -> list[str]:
    """투고 전 꼭 고칠 지적 id. 앞쪽의 major 최대 5개, 3개가 안 되면 나머지에서 앞 순서로 채운다."""
    picked = [f for f in findings if f.get("severity") == "major"][:5]
    if len(picked) < 3:
        picked += [f for f in findings if f.get("severity") != "major"][: 3 - len(picked)]
    chosen = {f["id"] for f in picked}
    return [f["id"] for f in findings if f["id"] in chosen]


def _paper_url(paper_id: str) -> str:
    if paper_id.startswith("doi:"):
        return "https://doi.org/" + paper_id[4:]
    if paper_id.startswith("openalex:"):
        return "https://openalex.org/" + paper_id[9:]
    return ""


def _paper_block(p: dict) -> tuple:
    meta = ", ".join(str(v) for v in (p.get("journal"), p.get("year")) if v)
    text = (p.get("title") or p.get("paper_id", "")) + (f" ({meta})" if meta else "")
    url = _paper_url(p.get("paper_id", ""))
    return ("link", text, url) if url else ("bullet", text)


def _reading_blocks(reading: dict) -> list[tuple]:
    out = [("h2", "읽어 볼 만한 문헌"), ("p", reading["notice"]), ("p", reading["scope"])]
    if reading.get("message"):
        out.append(("warn", reading["message"]))
    return out + ([_paper_block(p) for p in reading["items"]] or [("p", "주제가 가까운 문헌을 찾지 못했습니다.")])


def _related_blocks(related: dict) -> list[tuple]:
    """색인에서 찾은 후보. 검색에 실패했으면 안내만 적고 "없다"고 하지 않는다."""
    out = [("h2", "색인에서 찾은 관련 문헌"), ("p", related["notice"])]
    if related.get("scope"):
        out.append(("p", related["scope"]))
    if related.get("message"):
        out.append(("warn", related["message"]))
    for p in related.get("items") or []:
        kind, text, *url = _paper_block(p)
        out.append((kind, text + (f" · {CITED['cited']}" if p.get("already_cited") else ""), *url))
    if not related.get("items") and not related.get("message"):
        out.append(("p", "주제가 가까운 문헌을 찾지 못했습니다."))
    return out


EXPERTS = {"methods": "방법·통계", "theory": "이론·문헌"}


def _routing_blocks(report: dict) -> list[tuple]:
    """통합 검토가 고른 전문가와 이유. 고른 기록이며, 실패한 전문가는 not_checked에 적힌다."""
    if "routing" not in report:
        return []
    out = [("h2", "추가로 고른 전문가")]
    if not report["routing"]:
        return [*out, ("p", "추가 전문가를 고르지 않았습니다. 기본 심사와 검증만 했습니다.")]
    for row in report["routing"]:
        name = EXPERTS.get(row.get("expert"), row.get("expert", ""))
        out.append(("bullet", f"{name} 전문가: " + " / ".join(row.get("reasons") or [])))
    return out


def figure_cite(e: dict) -> str:
    name = f"그림 {e['figure']}" if e.get("figure") else "그림"
    return f"{e.get('page')}쪽 {name}에서 읽음" + (" (눈대중)" if e.get("precision") != "exact" else "")


def _finding_blocks(f: dict, titles: dict) -> list[tuple]:
    title, claim = short_title(f), f.get("claim", "")
    out = [("h3", f"{f.get('id', '')} [{SEVERITY.get(f.get('severity'), '보통')}] {title}")]
    if claim.rstrip(".") != title:
        out.append(("p", claim))
    if f.get("why_it_matters"):
        out.append(("p", "왜 중요한가: " + f["why_it_matters"]))
    out += [("quote", f"{e.get('page')}쪽: {e.get('quote', '')}") for e in f.get("evidence") or []]
    out += [("quote", f"{figure_cite(e)}: {e.get('reading', '')}") for e in f.get("figure_evidence") or []]
    fix = f.get("fix") or {}
    if fix.get("action"):
        out.append(("p", f"고치는 방법 (작업량 {EFFORT.get(fix.get('effort'), '중간')}): {fix['action']}"))
    if fix.get("example_text"):
        out.append(("p", "수정 예시: " + fix["example_text"]))
    if fix.get("example_note"):
        out.append(("p", "예시의 수치: " + fix["example_note"]))
    if f.get("contradicts_limitation"):
        out.append(("p", CONTRADICTS))
    for link in f.get("literature") or []:
        title = titles.get(link.get("paper_id"), link.get("paper_id", ""))
        out.append(("bullet", f"관련 문헌: {title}" + (f" ({link['relation']})" if link.get("relation") else "")))
    return out


def _solvable_blocks(items: list[dict]) -> list[tuple]:
    """저자가 밝힌 한계 가운데 지금 풀 수 있는 것. 결함이 아니므로 등급을 붙이지 않는다."""
    out = [("h2", "지금 해결할 수 있는 한계")]
    if not items:
        return [*out, ("p", NO_SOLVABLE)]
    out.append(("p", "저자가 스스로 밝힌 한계입니다. 결함 지적이 아니라 투고 전에 줄일 수 있는 것만 골랐습니다."))
    for i, x in enumerate(items, 1):
        label = SOLVABLE[x["kind"]] + (" (일부 보완)" if x.get("partial") else "")
        out += [("h3", f"{i}. {label}"), ("quote", f"{x['page']}쪽: {x['limitation']}")]
        if x.get("basis_note"):
            out.append(("p", "풀 수 있다고 보는 근거: " + x["basis_note"]))
        out += [("quote", f"{e['page']}쪽: {e['quote']}") for e in x["basis"]]
        if x.get("external_data"):
            out.append(("p", "필요한 외부 자료의 종류: " + x["external_data"]))
        if x["conditional"]:
            out.append(("p", OBTAIN if x["kind"] == "small_data" else CONDITION))
        out.append(("p", f"방법 (작업량 {EFFORT.get(x['effort'], '중간')}): {x['method']}"))
        if x.get("example_text"):
            out.append(("p", "한계 절을 고쳐 쓸 예시: " + x["example_text"]))
        if x.get("partial"):
            out.append(("p", "보완해도 남는 한계: " + (x.get("remaining") or "범위를 확인하지 못했습니다.")))
    return out


def removed_text(row: dict) -> str:
    text = f"{row.get('claim', '')} / 이유: {row.get('reason', '')}"
    return text + (f" / {row['page']}쪽: {row['quote']}" if row.get("quote") else "")


def blocks(report: dict) -> list[tuple]:
    """(종류, 글[, 주소]) 목록. 종류: h1 h2 h3 p quote bullet warn link fold endfold."""
    findings = report.get("findings") or []
    papers = report.get("literature") or []
    titles = {p.get("paper_id"): p.get("title") or p.get("paper_id") for p in papers}
    out = [("h1", report.get("title") or "원고 검토 보고서")]
    if report.get("mode") in MODE:
        out.append(("p", MODE[report["mode"]]))
    if not report.get("norms_verified"):
        out.append(("warn", NORMS_DRAFT))
    hidden = report.get("hidden_text") or []
    if hidden:
        out.append(("warn", HIDDEN_WARNING))
        out += [("bullet", f"{h.get('page')}쪽: {h.get('reason')} {h.get('count')}자") for h in hidden]
    out += [("h2", "총평"), ("p", report.get("overall") or "")]
    if report.get("strengths"):
        out.append(("h3", "강점"))
        out += [("bullet", s) for s in report["strengths"]]

    top = set(must_fix(findings))
    for heading, group in (("투고 전 꼭 고칠 것", [f for f in findings if f["id"] in top]),
                           ("나머지 지적", [f for f in findings if f["id"] not in top])):
        out.append(("h2", heading))
        if not group:
            out.append(("p", "해당하는 지적이 없습니다."))
        for f in group:
            out += _finding_blocks(f, titles)

    out += _routing_blocks(report)

    if "solvable_limitations" in report:
        out += _solvable_blocks(report["solvable_limitations"])

    if report.get("mode") != "quick":  # 빠른 검토의 LLM은 문헌을 보지 않는다
        out.append(("h2", "빠졌을 수 있는 문헌"))
        if report.get("literature_scope"):
            out.append(("p", report["literature_scope"]))
        missing = [p for p in papers if not p.get("already_cited")]
        out += [_paper_block(p) for p in missing] or [("p", "제시할 문헌이 없습니다.")]
    if report.get("related_literature"):
        out += _related_blocks(report["related_literature"])
    if report.get("reading"):
        out += _reading_blocks(report["reading"])
    if kci_shown(report, report.get("findings") or [], report.get("reading")):
        out.append(("p", KCI_NOTICE))

    out.append(("h2", "심사위원이 물을 질문과 답변 준비"))
    if not report.get("reviewer_questions"):
        out.append(("p", "정리된 질문이 없습니다."))
    for q in report.get("reviewer_questions") or []:
        out.append(("h3", q.get("question", "")))
        if q.get("answer_hint"):
            out.append(("p", "답변 준비: " + q["answer_hint"]))

    out.append(("h2", "확인하지 못한 것"))
    out += [("bullet", t) for t in report.get("not_checked") or []] or [("p", "따로 적을 것이 없습니다.")]

    if report.get("models"):
        out.append(("h2", "단계별 사용 모델"))
        out += [("bullet", f"{m['label']}: {m['cli_label']} {m['model']} (추론 강도 {m['effort']})") for m in report["models"]]

    for summary, rows in (("검증에서 뺀 지적", report.get("removed") or []),
                          ("분야 관행으로 보아 참고로만 남긴 것", report.get("field_norm_notes") or [])):
        if rows:
            out.append(("fold", f"{summary} ({len(rows)})"))
            out += [("bullet", removed_text(r)) for r in rows]
            out.append(("endfold", ""))
    return out


def _md(text) -> str:
    text = " ".join(str(text).split())
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"([\\`*_\[\]#|~])", r"\\\1", text)
    return re.sub(r"^([-+]|\d+(?=[.)]))", lambda m: m[1] + "\\" if m[1].isdigit() else "\\" + m[1], text)


def to_markdown(report: dict) -> str:
    prefix = {"h1": "# ", "h2": "## ", "h3": "### ", "p": "", "quote": "> ", "bullet": "- ", "warn": "> **주의** "}
    out, previous = [], ""
    for kind, text, *rest in blocks(report):
        if kind == "fold":
            line = f"<details>\n<summary>{html.escape(text)}</summary>\n"
        elif kind == "endfold":
            line = "</details>"
        elif kind == "link":
            url = rest[0].replace(" ", "%20").replace("(", "%28").replace(")", "%29")
            line = f"- [{_md(text)}]({url.replace('<', '%3C').replace('>', '%3E')})"
        else:
            line = prefix[kind] + _md(text)
        listed = kind in ("bullet", "link")
        out.append(line if listed and previous == "list" else "\n" + line)
        previous = "list" if listed else ""
    return "\n".join(out).strip() + "\n"


CSS = """body{font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif;line-height:1.7;max-width:46rem;margin:2rem auto;
padding:0 1rem;color:#1f2328;background:#fff}h1{font-size:1.5rem}h2{font-size:1.2rem;margin-top:2.5rem;border-bottom:1px solid #d0d7de}
h3{font-size:1rem;margin-top:1.5rem}blockquote{margin:.5rem 0;padding-left:.75rem;border-left:3px solid #d0d7de;color:#4b535c}
.warn{border:1px solid #9a6700;background:#fff8e5;padding:.5rem .75rem}summary{cursor:pointer;margin-top:1.5rem}"""


def to_html(report: dict, *, notice: tuple = ()) -> str:
    """독립 HTML. notice는 제목 아래에 넣을 블록(공개 데모의 출처 표시 등)."""
    content = blocks(report)
    content[1:1] = list(notice)
    body, in_list = [], False
    for kind, text, *rest in content:
        listed = kind in ("bullet", "link")
        if listed != in_list:
            body.append("<ul>" if listed else "</ul>")
            in_list = listed
        safe = html.escape(str(text))
        if kind == "link":
            url = rest[0]
            if url.lower().startswith(("http://", "https://")):
                safe = f'<a href="{html.escape(url)}" rel="noopener noreferrer">{safe}</a>'
            body.append(f"<li>{safe}</li>")
        elif kind == "bullet":
            body.append(f"<li>{safe}</li>")
        elif kind == "fold":
            body.append(f"<details><summary>{safe}</summary>")
        elif kind == "endfold":
            body.append("</details>")
        elif kind == "quote":
            body.append(f"<blockquote>{safe}</blockquote>")
        elif kind == "warn":
            body.append(f'<p class="warn" role="note">{safe}</p>')
        else:
            body.append(f"<{kind}>{safe}</{kind}>")
    if in_list:
        body.append("</ul>")
    title = html.escape(str(report.get("title") or "원고 검토 보고서"))
    return ('<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{title}</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>\n"
            + "\n".join(body) + "\n</main>\n</body>\n</html>\n")
