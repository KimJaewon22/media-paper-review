"""색인에서 찾은 관련 문헌 절. 마크다운, HTML, DOCX, PDF에 들어가고 키가 없는 보고서는 그대로다."""
import io

from docx import Document
from pypdf import PdfReader
from test_share import DAY, make, needs_browser, report

from paper_agent.report.docx_export import to_docx
from paper_agent.report.render import blocks, to_html, to_markdown
from paper_agent.report.share import CITED, build
from paper_agent.report.share_html import render

HEAD = "색인에서 찾은 관련 문헌"
NOTICE = "읽어 볼 만한 후보이며, 빠진 문헌이라는 판정이 아닙니다."
EMPTY = "주제가 가까운 문헌을 찾지 못했습니다."


def paper(name, cited):
    return {"paper_id": f"doi:10.1/{name}", "title": name, "year": 2020, "journal": "J", "already_cited": cited,
            "score": 0.8, "source": "openalex", "abstract": "SECRET-ABSTRACT"}


def related(**over):
    return {"notice": NOTICE, "scope": "수집한 2편 범위", "message": "",
            "items": [paper("CitedPaper", True), paper("OtherPaper", False)]} | over


def quick(**over):
    return report(mode="quick", **over)


def docx_text(share):
    return "\n".join(p.text for p in Document(io.BytesIO(to_docx(share))).paragraphs)


def section(rows):
    start = next(i for i, b in enumerate(rows) if b[:2] == ("h2", HEAD))
    end = next((i for i in range(start + 1, len(rows)) if rows[i][0] == "h2"), len(rows))
    return rows[start:end]


def test_every_format_lists_candidates_and_marks_only_cited():
    data = quick(related_literature=related())
    share = build(data, day=DAY)
    for text in (to_markdown(data), to_html(data), docx_text(share), render(share, inline=False)):
        for part in (HEAD, NOTICE, "수집한 2편 범위", "CitedPaper", "OtherPaper"):
            assert part in text
        assert text.count(CITED["cited"]) == 1 and "SECRET-ABSTRACT" not in text
    items = [b for b in section(blocks(data)) if b[0] == "link"]
    assert [CITED["cited"] in b[1] for b in items] == [True, False]


@needs_browser
def test_pdf_has_the_section(tmp_path):
    data = make(tmp_path, build(quick(related_literature=related()), day=DAY))
    text = "".join("".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages).split())
    for part in (HEAD, NOTICE, "CitedPaper", "OtherPaper", CITED["cited"]):
        assert "".join(part.split()) in text


def test_failed_search_shows_only_the_message():
    rows = section(blocks(quick(related_literature=related(scope="", message="검색에 실패했습니다.", items=[]))))
    assert rows == [("h2", HEAD), ("p", NOTICE), ("warn", "검색에 실패했습니다.")]
    assert section(blocks(quick(related_literature=related(items=[]))))[-1] == ("p", EMPTY)


def test_brief_and_old_reports_are_unchanged():
    old, new = quick(), quick(related_literature=related())
    assert build(new, day=DAY, brief=True) == build(old, day=DAY, brief=True)
    for before, after in ((blocks(old), blocks(new)), (build(old, day=DAY).appendix, build(new, day=DAY).appendix)):
        added = section(after)
        start = after.index(added[0])
        assert after[:start] + after[start + len(added):] == before and HEAD not in str(before)
