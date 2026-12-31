import io
import json
import re
from datetime import date

import pytest
from docx import Document
from docx.oxml.ns import qn

from evals.build_demo import build
from paper_agent.report.docx_export import to_docx
from paper_agent.report.render import must_fix, to_html, to_markdown
from paper_agent.report.share import build as build_share

DAY = date(2026, 12, 24)


def finding(i, severity="minor", claim="", quote="This is a quoted sentence."):
    return {"id": f"F{i}", "severity": severity, "claim": claim or f"claim {i}", "why_it_matters": "why",
            "evidence": [{"page": 1, "quote": quote}], "literature": [{"paper_id": "doi:10.1/x", "relation": "rel"}],
            "fix": {"action": "do it", "example_text": "", "effort": "low"}, "author_acknowledged": False}


def report(**over):
    base = {"title": "T", "overall": "overall", "strengths": [], "findings": [finding(1, "major")],
            "literature": [{"paper_id": "doi:10.1/x", "title": "Paper X", "year": 2020, "journal": "J",
                            "abstract": "SECRET-ABSTRACT", "already_cited": False}],
            "literature_scope": "scope", "reviewer_questions": [{"question": "q?", "answer_hint": "hint"}],
            "not_checked": ["nc"], "removed": [{"id": "M2", "claim": "gone", "reason": "r"}],
            "field_norm_notes": [], "hidden_text": [], "norms_verified": True}
    return base | over


def test_must_fix_takes_leading_majors_then_tops_up():
    many = [finding(i, "major") for i in range(1, 8)]
    assert must_fix(many) == ["F1", "F2", "F3", "F4", "F5"]
    mixed = [finding(1), finding(2, "major"), finding(3), finding(4)]
    assert must_fix(mixed) == ["F1", "F2", "F3"]
    assert must_fix([]) == []


def test_section_order_and_warnings():
    text = to_markdown(report(norms_verified=False, hidden_text=[{"page": 2, "reason": "tiny", "count": 9}],
                              findings=[finding(i, "major") for i in range(1, 7)]))
    heads = ["## 총평", "## 투고 전 꼭 고칠 것", "## 나머지 지적", "## 빠졌을 수 있는 문헌",
             "## 심사위원이 물을 질문과 답변 준비", "## 확인하지 못한 것", "검증에서 뺀 지적"]
    positions = [text.index(h) for h in heads]
    assert positions == sorted(positions)
    assert "전문가 검토 전 초안" in text and "보이지 않는 글자" in text and "<details>" in text
    assert "전문가 검토 전 초안" not in to_markdown(report())


def test_everything_is_escaped():
    bad = '<script>alert("x")</script>'
    data = report(title=bad, overall=bad, strengths=[bad], not_checked=[bad],
                  findings=[finding(1, "major", claim=bad, quote=bad)],
                  literature=[{"paper_id": 'doi:10.1/"><script>', "title": bad, "already_cited": False}],
                  reviewer_questions=[{"question": bad, "answer_hint": bad}],
                  removed=[{"claim": bad, "reason": bad}])
    for text in (to_html(data), to_markdown(data)):
        assert "<script" not in text
    link = [("link", "x", "javascript:alert(1)")]
    assert "href" not in to_html(report(literature=[]), notice=link)


def test_docx_has_korean_font_and_drops_control_characters():
    data = report(overall="앞\x00\x0b뒤\ud800\ufffe", norms_verified=False)
    doc = Document(io.BytesIO(to_docx(build_share(data, day=DAY))))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "앞뒤" in text and "전문가 검토 전 초안" in text and "gone" not in text  # 검증에서 뺀 지적은 공유본에 없다
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        fonts = doc.styles[name].element.rPr.rFonts
        assert fonts.get(qn("w:eastAsia")) == "맑은 고딕"
        assert not any(key.endswith("Theme") for key in fonts.attrib)


def test_build_demo(tmp_path):
    run = tmp_path / "runs" / "paper-1"
    run.mkdir(parents=True)
    (run / "report.json").write_text(json.dumps(report(), ensure_ascii=False), encoding="utf-8")
    (run / "manuscript.json").write_text('{"pages": {"1": "FULL-TEXT"}}', encoding="utf-8")
    args = ["paper-1", "10.1/abc", "CC BY 4.0", "A <Title>", "https://example.org/a", "Kim & Lee"]
    written = build([args], tmp_path, tmp_path / "demo")
    page = written[0].read_text(encoding="utf-8")
    for expected in ("저자나 학술지의 의견이 아닙니다", "CC BY 4.0", "10.1/abc", "https://example.org/a",
                     "This is a quoted sentence.", "A &lt;Title&gt;", "Kim &amp; Lee", "licenses/by/4.0/"):
        assert expected in page
    assert "FULL-TEXT" not in page and "SECRET-ABSTRACT" not in page and not re.search(r"<script", page)
    for wrong in (["../x", *args[1:]], [*args[:4], "javascript:1", "Kim"], [*args[:2], "CC BY-NC", *args[3:]], [*args[:5], " "]):
        with pytest.raises(ValueError):
            build([wrong], tmp_path, tmp_path / "other")
    assert not (tmp_path / "other").exists()
