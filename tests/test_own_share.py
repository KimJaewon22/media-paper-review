"""공유본의 선행연구 비교 절."""
import io
from datetime import date

import pytest
from docx import Document
from pypdf import PdfReader
from test_share import BROWSER, QUOTE, links, make, make_manuscript, needs_browser, page_texts, report

from paper_agent.report.docx_export import to_docx
from paper_agent.report.share import COMPARE_LIMIT, COMPARE_UNFINISHED, build
from paper_agent.report.share_html import render

DAY = date(2026, 12, 24)


def item(kind, text, page=2, aspect="sample"):
    return {"kind": kind, "aspect": aspect, "text": text, "manuscript": {"page": page, "quote": f"{QUOTE} {page}"},
            "prior": {"page": 1, "quote": f"prior quote {kind}"}}


def paper(**over):
    return {"id": "P1", "file": "prior_a.pdf", "cited": "not_found", "pages": 9, "chunks_total": 10, "chunks_sent": 7,
            "omitted": [{"page": 3, "chunks": 1}, {"page": 5, "chunks": 2}], "hidden_pages": [4], "warnings": ["읽기 경고"],
            "items": [item("strengthen", "보강 설명", page=3, aspect="other"), item("same", "같은 설명"),
                      item("explain", "해명 설명"), item("different", "다른 설명")]} | over


def compare(**over):
    return {"status": "ok", "message": "", "papers": [paper()], "skipped": [{"file": "scan.pdf", "reason": "스캔 PDF"}],
            "removed": [{"paper": "P1", "text": "뺀비교항목", "reason": "r"}] * 2, "warnings": ["조각 경고"]} | over


def html_of(value, **kw):
    return render(build(report(), day=DAY, compare=value, **kw), inline=False)


def docx_text(value):
    doc = Document(io.BytesIO(to_docx(build(report(), day=DAY, compare=value))))
    return doc, "\n".join(p.text for p in doc.paragraphs)


def test_without_compare_nothing_changes():
    for brief in (False, True):
        before = build(report(), day=DAY, brief=brief)
        assert build(report(), day=DAY, brief=brief, compare=None) == before
        assert "선행연구" not in render(before, inline=False)
    assert build(report(), day=DAY, brief=True).excluded[1] == "해결할 수 있는 한계, 문헌, 심사위원 질문은 '전체' 보고서에 있습니다."


def test_everything_about_the_comparison_is_written():
    html, (doc, text) = html_of(compare()), docx_text(compare())
    order = ["<h2>선행연구 비교</h2>", "<h3>P1 · prior_a.pdf</h3>", "같은 점", "다른 점", "원고에서 설명할 것", "보강할 수 있는 부분",
             "<h2>심사위원이 물을 수 있는 질문</h2>"]
    found = [html.index(t) for t in order]
    assert found == sorted(found) and html.index("빠졌을 수 있는 문헌") < found[0]
    for expected in ("참고문헌에서 찾지 못함", "scan.pdf", "스캔 PDF", "조각 10개 중 7개", "3쪽 1개, 5쪽 2개", "읽기 경고", "조각 경고",
                     "보이지 않는 글자를 발견했습니다: 4쪽", "뺀 비교 항목 2개", "표본: 같은 설명", "보강 설명", "원고 2쪽", "prior_a.pdf 1쪽",
                     "prior quote same"):
        assert expected in html and expected in text, expected
    for body in (html, text):
        assert body.count(COMPARE_LIMIT) == 1
        assert "인용하지 않" not in body and "뺀비교항목" not in body
    assert {"P1 · prior_a.pdf"} <= {p.text for p in doc.paragraphs if p.style.name == "Heading 2"}
    assert "선행연구 비교" in [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert any(p.style.name == "Quote" and p.text.startswith("원고 2쪽") for p in doc.paragraphs)


@pytest.mark.parametrize("cited, label", [("cited", "원고 참고문헌에 있음"), ("not_found", "참고문헌에서 찾지 못함"),
                                          ("unknown", "참고문헌에 있는지 확인하지 못함")])
def test_reference_status(cited, label):
    assert f"<p>{label}</p>" in html_of(compare(papers=[paper(cited=cited)]))


@pytest.mark.parametrize("status", ["no_papers", "too_long", "failed", "blocked"])
def test_states_that_did_not_finish(status):
    for value in ({"status": status, "message": f"{status} 안내"},
                  compare(status=status, message=f"{status} 안내", papers=[paper(items=[], omitted=[])])):
        html, (_, text) = html_of(value), docx_text(value)
        for body in (html, text):
            assert "선행연구 비교" in body and f"{status} 안내" in body
            assert (COMPARE_UNFINISHED in body) == (status == "blocked")
            assert COMPARE_LIMIT not in body and "확인된 비교 항목이 없습니다" not in body


def test_brief_leaves_it_out_and_says_so():
    html = html_of(compare(), brief=True)
    assert "prior_a.pdf" not in html and "<h2>선행연구 비교</h2>" not in html
    assert "문헌, 선행연구 비교, 심사위원 질문은" in html


def test_quick_mode_has_the_section_too():
    assert "<h2>선행연구 비교</h2>" in render(build(report(mode="quick"), day=DAY, compare=compare()), inline=False)


def test_comparison_text_is_escaped():
    bad = '<script>alert(1)</script>\x00'
    value = compare(papers=[paper(file=bad, warnings=[bad], items=[item("same", bad) | {"prior": {"page": 1, "quote": bad}}])],
                    skipped=[{"file": bad, "reason": bad}], warnings=[bad])
    assert "<script" not in html_of(value)
    assert "<script>alert(1)</script>" in docx_text(value)[1]


def test_manuscript_pages_link_only_when_the_manuscript_is_attached():
    share = build(report(findings=[]), day=DAY, compare=compare())
    assert "#ms-" not in render(share, inline=False)
    linked = render(share, inline=False, manuscript_pages=3)
    assert '<a href="#ms-2">원고 2쪽</a>' in linked and '<a href="#ms-3">원고 3쪽</a>' in linked
    assert "prior_a.pdf 1쪽</span>" in linked and "#ms-1\">prior" not in linked  # 선행연구 쪽은 링크가 아니다


@needs_browser
def test_pdf_links_and_bookmarks(tmp_path):
    assert BROWSER
    share = build(report(findings=[]), day=DAY, compare=compare())
    alone = make(tmp_path, share)
    assert not [t for _, label, t in links(alone) if "원고" in label]
    assert "참고문헌에서 찾지 못함" in " ".join(page_texts(alone))
    data = make(tmp_path, share, make_manuscript(tmp_path / "m.pdf"))
    texts = page_texts(data)
    targets = [(label, t) for _, label, t in links(data) if label.startswith("원고")]
    assert len(targets) == 4
    for label, target in targets:
        number = label.split()[1].rstrip("쪽")
        assert f"원고 {number} / 3쪽" in texts[target]
    assert not [label for _, label, _ in links(data) if "prior_a" in label]

    def titles(outline):
        for entry in outline:
            yield from titles(entry) if isinstance(entry, list) else [entry.title]
    marks = list(titles(PdfReader(io.BytesIO(data)).outline))
    assert "선행연구 비교" in marks and "P1 · prior_a.pdf" in marks
