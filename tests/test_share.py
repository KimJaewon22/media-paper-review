"""공유본(PDF, DOCX). 브라우저가 없는 PC에서는 PDF를 실제로 만드는 시험만 건너뛴다."""
import hashlib
import io
import json
import re
import subprocess
from datetime import date

import pytest
from docx import Document
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from test_api import HEAD, answers, make_pdf, upload

from paper_agent.api.app import create_app
from paper_agent.llm.fake import FakeBackend
from paper_agent.report import share_pdf
from paper_agent.report.docx_export import to_docx
from paper_agent.report.highlights import find_highlights
from paper_agent.report.share import build, file_stem, steps
from paper_agent.report.share_html import render

DAY = date(2026, 12, 24)
BROWSER = share_pdf.find_browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="Edge나 Chrome이 없다")
QUOTE = "Marker sentence on manuscript page"


def finding(i, severity, pages=(1,), **over):
    return {"id": f"F{i}", "severity": severity, "title": f"지적제목 {i}번", "claim": f"문제 설명 {i}. " + "원고의 해석이 자료를 넘어섭니다. " * 9,
            "why_it_matters": "결론이 달라집니다. " * 8, "evidence": [{"page": p, "quote": f"{QUOTE} {p}"} for p in pages],
            "fix": {"action": "1) 정의를 적습니다. 2) 문장을 낮춥니다. 3) 표를 더합니다.", "example_text": "이렇게 씁니다. " * 6,
                    "effort": "medium"}} | over


def report(**over):
    findings = [finding(i, ("major", "minor", "verify")[i % 3], pages=(1 + i % 3,)) for i in range(1, 13)]
    findings[0]["figure_evidence"] = [{"figure": "1", "page": 2, "reading": "막대값 57%", "precision": "exact"}]
    return {"title": "시험 논문: 할인 / 효과?", "overall": "총평입니다.", "strengths": ["강점 하나"], "findings": findings,
            "mode": "precise", "norms_verified": False, "hidden_text": [{"page": 2, "reason": "흰 글자", "count": 9}],
            "literature": [{"paper_id": "doi:10.1/x", "title": "Paper X", "already_cited": False}], "literature_scope": "일부 표본",
            "solvable_limitations": [{"kind": "now", "page": 3, "limitation": "저자가 밝힌 한계", "basis": [], "conditional": False,
                                      "method": "다시 분석", "effort": "low"}],
            "reviewer_questions": [{"question": "왜 그런가?", "answer_hint": "자료를 봅니다."}], "not_checked": ["그림은 직접 확인"],
            "models": [{"label": "검증", "cli_label": "Claude", "model": "claude-secret-model", "effort": "high"}],
            "removed": [{"claim": "뺀주장", "reason": "r"}]} | over


def make_manuscript(path, *, pages=3, rotate=False, crop=None):
    c = canvas.Canvas(str(path), pagesize=(600, 800))
    for n in range(1, pages + 1):
        c.setFont("Helvetica", 14)
        c.drawString(90, 600, f"{QUOTE} {n}")
        c.showPage()
    c.save()
    if rotate or crop:
        writer = PdfWriter(clone_from=PdfReader(path))
        for page in writer.pages:
            if crop:
                page.cropbox.lower_left, page.cropbox.upper_right = crop[:2], crop[2:]
            if rotate:
                page.rotate(90)
        writer.write(path)
    return path


def make(tmp_path, share, manuscript=None):
    count, rects = 0, []
    if manuscript:
        count = share_pdf.page_count(manuscript)
        rects = find_highlights(manuscript, [{"page": p, "quote": q} for c in share.cards for p, q in c.evidence])
    html = render(share, inline=True, manuscript_pages=count)
    return share_pdf.finish(share_pdf.print_pdf(html, tmp_path, BROWSER), "제목", manuscript, rects)


def links(data: bytes):
    """(출발 쪽, 링크 위의 글, 도착 쪽 또는 URI)."""
    import pypdfium2 as pdfium

    reader, document = PdfReader(io.BytesIO(data)), pdfium.PdfDocument(data)
    names = reader.named_destinations
    for number, page in enumerate(reader.pages):
        text = document[number].get_textpage()
        for ref in page.get("/Annots") or []:
            note = ref.get_object()
            assert note["/Subtype"] == "/Link"
            left, bottom, right, top = (float(v) for v in note["/Rect"])
            label = " ".join(text.get_text_bounded(left, bottom, right, top).split())
            action = note.get("/A")
            if action and action.get_object()["/S"] == "/URI":
                yield number, label, str(action.get_object()["/URI"])
                continue
            dest = note.get("/Dest") or action.get_object()["/D"]
            target = names[dest] if str(dest) in names else names[str(dest).lstrip("/")]
            yield number, label, reader.get_destination_page_number(target)


def page_texts(data: bytes) -> list[str]:
    import pypdfium2 as pdfium

    return [" ".join(p.get_textpage().get_text_bounded().split()) for p in pdfium.PdfDocument(data)]


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    work = tmp_path_factory.mktemp("plain")
    return make(work, build(report(), day=DAY)), work


@pytest.fixture(scope="module")
def attached(tmp_path_factory):
    work = tmp_path_factory.mktemp("attached")
    source = make_manuscript(work / "paper.pdf")
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    data = make(work, build(report(), day=DAY), source)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before  # 원본은 바꾸지 않는다
    return data


def check_links(data: bytes, texts: list[str], report_pages: int):
    """링크 글이 가리키는 것이 도착 쪽에 실제로 있는지 본다. 종류별 개수를 돌려준다."""
    seen = {"card": 0, "list": 0, "manuscript": 0, "back": 0}
    summary = next(i for i, t in enumerate(texts) if "지적 12개" in t)
    for source, label, target in links(data):
        if isinstance(target, str):
            assert target.startswith("https://doi.org/"), target
            continue
        if "목록으로" in label:
            assert target == summary and source < report_pages
            seen["list"] += 1
        elif "돌아가기" in label:
            assert target == summary and source >= report_pages
            seen["back"] += 1
        elif label.startswith("F") or label.startswith("지적제목"):
            number = label[1:] if label.startswith("F") else label.split()[1].rstrip("번")
            assert f"F{number}. 지적제목 {number}번" in texts[target], (label, target)
            seen["card"] += 1
        else:  # 원고의 쪽 번호. "2쪽", "2", "2쪽 그림 1에서 읽음"
            number = int(label.split()[0].rstrip("쪽,"))
            assert texts[target].startswith(f"원고 {number} /") or f"원고 {number} / 3쪽" in texts[target], (label, target)
            seen["manuscript"] += 1
    return seen


@needs_browser
def test_links_without_the_manuscript(plain):
    data, work = plain
    texts = page_texts(data)
    seen = check_links(data, texts, len(texts))
    assert seen["card"] == 24 and seen["list"] == 12 and seen["manuscript"] == seen["back"] == 0  # 쪽 번호는 링크가 아니다
    assert list(work.iterdir()) == []  # 임시 파일을 남기지 않는다


@needs_browser
def test_links_with_the_manuscript(attached):
    texts = page_texts(attached)
    report_pages = len(texts) - 3
    seen = check_links(attached, texts, report_pages)
    assert seen["card"] == 24 and seen["list"] == 12 and seen["back"] == 3
    assert seen["manuscript"] >= 24  # 근거 12개, 표와 카드의 쪽 번호
    for n in range(1, 4):
        page = texts[report_pages + n - 1]
        assert f"원고 {n} / 3쪽" in page and f"{QUOTE} {n}" in page and "학술지의 심사 결과가 아닙니다" in page


@needs_browser
def test_contents_bookmarks_footer_and_nothing_private(plain):
    data, work = plain
    reader, texts = PdfReader(io.BytesIO(data)), page_texts(data)
    full = " ".join(texts)
    for number, text in enumerate(texts, 1):
        assert f"{number} / {len(texts)}" in text and "학술지의 심사 결과가 아닙니다" in text
        assert len(text) > 60  # 빈 쪽이 없다
    for expected in ("전문가 검토 전 초안", "흰 글자", "확인", "지금 해결할 수 있는 한계", "빠졌을 수 있는 문헌", "심사위원이 물을 수 있는 질문",
                     "그림 1에서 읽음", "이렇게 고칠 수 있습니다"):
        assert expected in full
    everything = full + str(reader.metadata) + " ".join(t for _, _, t in links(data) if isinstance(t, str))
    for secret in ("claude-secret-model", "뺀주장", str(work), "share-tmp", "Users", "Mozilla"):
        assert secret not in everything

    def titles(outline):
        for item in outline:
            yield from titles(item) if isinstance(item, list) else [item.title]
    marks = " | ".join(titles(reader.outline))
    assert "투고 전 꼭 고칠 것" in marks and "F12. 지적제목 12번" in marks and "F1. 지적제목 1번" in marks
    assert "왜 중요한가" not in marks


@needs_browser
def test_highlight_lands_on_the_quote_in_rotated_and_cropped_pages(tmp_path):
    import pypdfium2 as pdfium

    for name, options in (("plain", {}), ("turned", {"rotate": True}), ("cropped", {"crop": (50, 100, 550, 700)})):
        source = make_manuscript(tmp_path / f"{name}.pdf", pages=1, **options)
        share = build(report(findings=[finding(1, "major")]), day=DAY)
        document = pdfium.PdfDocument(make(tmp_path, share, source))
        image = document[len(document) - 1].render(scale=2).to_pil().convert("RGB")
        pixels = image.load()
        yellow = [(x, y) for x in range(image.width) for y in range(image.height) if pixels[x, y][0] > 240 and pixels[x, y][2] < 200]
        assert yellow, name
        xs, ys = [p[0] for p in yellow], [p[1] for p in yellow]
        dark = sum(sum(pixels[x, y]) < 300 for x in range(min(xs), max(xs)) for y in range(min(ys), max(ys)))
        assert dark > 50, name  # 형광 안에 글자가 있다


def test_choosing_what_goes_in():
    everything = build(report(), day=DAY)
    assert len(everything.cards) == 12 and everything.excluded == []
    less = build(report(), day=DAY, brief=True, wrong={"F3", "F4"})
    assert [c.severity for c in less.cards] == ["major"] * len(less.cards) and less.appendix == []
    majors = [f["id"] for f in report()["findings"] if f["severity"] == "major"]
    assert [c.id for c in less.cards] == [i for i in majors if i not in ("F3", "F4")]
    assert "2개는 뺐습니다" in less.excluded[0] and f"{10 - len(less.cards)}개는 뺐습니다" in less.excluded[1]
    assert less.not_checked and len(less.warnings) == 2 and any("'전체' 보고서에" in t for t in less.excluded)
    none = build(report(findings=[finding(1, "minor")]), day=DAY, brief=True)
    assert "실을 지적이 없습니다" in render(none, inline=True)
    old = report()
    del old["solvable_limitations"]
    assert "지금 해결할" not in render(build(old, day=DAY), inline=True)


def test_text_is_escaped_and_nothing_is_fetched():
    bad = '<script>alert(1)</script><img src="http://evil.example/x">'
    html = render(build(report(overall=bad, title=bad, strengths=[bad], findings=[finding(1, "major", claim=bad, title=bad)],
                               literature=[{"paper_id": 'doi:10.1/"><script>', "title": bad, "already_cited": False}]),
                        day=DAY), inline=True)
    assert "<script" not in html and "<img" not in html and "default-src 'none'" in html
    head = html.split("</style>")[0]
    assert "http://" not in head and "https://" not in head and "url(P" not in head
    assert all(u.startswith("data:font/woff2;base64,") for u in re.findall(r"url\(([^)]*)\)", head))


def test_steps_and_file_name():
    assert steps("먼저 확인합니다. 1) 하나. 2) 둘.") == ("먼저 확인합니다.", ["하나.", "둘."])
    assert steps("① 하나 ② 둘 ③ 셋")[1] == ["하나", "둘", "셋"]
    for text in ("표 2) 참고", "값 (3) 그대로", "1) 하나뿐"):
        assert steps(text) == (text, [])
    assert file_stem('가: 나/다\\라?*"<>|\x00 .', DAY) == "가 나 다 라_사전점검_20261224"
    assert file_stem("", DAY) == "원고_사전점검_20261224" and len(file_stem("긴" * 300, DAY)) < 90


def test_docx_has_links_to_headings_numbered_lists_and_repeating_header():
    doc = Document(io.BytesIO(to_docx(build(report(), day=DAY))))
    body = doc.element.body
    marks = {m.get(qn("w:name")) for m in body.iter(qn("w:bookmarkStart"))}
    anchors = [h.get(qn("w:anchor")) for h in body.iter(qn("w:hyperlink"))]
    assert len(anchors) == 24 and set(anchors) <= marks
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    assert all(f"F{i}. 지적제목 {i}번" in headings for i in range(1, 13))
    for mark in body.iter(qn("w:bookmarkStart")):  # 책갈피는 제 제목에 있다
        assert mark.getparent().xpath("string(.)").startswith(mark.get(qn("w:name")) + ".")
    ids = {p._p.pPr.numPr.numId.val for p in doc.paragraphs if p.style.name == "List Number"}
    assert len(ids) == 12  # 목록마다 1부터
    assert next(body.iter(qn("w:tblHeader")), None) is not None
    text = "\n".join(p.text for p in doc.paragraphs) + doc.sections[0].footer.paragraphs[0].text
    assert "학술지의 심사 결과가 아닙니다" in text and "claude-secret-model" not in text and doc.core_properties.author == ""


def client_for(tmp_path, browser=lambda: None):
    app = create_app(tmp_path / "work", lambda: FakeBackend(answers()), lambda: None, browser=browser)
    client = TestClient(app)
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    app.state.jobs.wait_idle()
    return client, app.state.jobs, job_id


def test_api_without_a_browser(tmp_path):
    client, jobs, job_id = client_for(tmp_path)
    assert client.get(f"/api/jobs/{job_id}/report").json()["pdf"] is False
    assert client.post(f"/api/jobs/{job_id}/share/pdf", headers=HEAD).status_code == 503
    assert client.post(f"/api/jobs/{job_id}/share/pdf").status_code == 403
    page = client.get(f"/api/jobs/{job_id}/share/print")
    assert "학술지의 심사 결과가 아닙니다" in page.text
    assert page.status_code == 200 and "/static/share.css" in page.text and "<style" not in page.text and job_id not in page.text
    assert client.get("/static/share.css").status_code == 200
    jobs.add_feedback(job_id, "F1", "wrong")
    docx = client.get(f"/api/jobs/{job_id}/docx")
    assert "%EC%82%AC%EC%A0%84%EC%A0%90%EA%B2%80" in docx.headers["content-disposition"]
    text = "\n".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)
    assert "'틀림'으로 판정한 지적 1개는 뺐습니다" in text and job_id not in text
    kept = client.get(f"/api/jobs/{job_id}/docx?keep_wrong=true").content
    assert "뺐습니다" not in "\n".join(p.text for p in Document(io.BytesIO(kept)).paragraphs)


def test_temporary_files_are_removed_when_printing_fails(tmp_path):
    def broken(args, **kw):
        raise subprocess.TimeoutExpired(args, 1)
    with pytest.raises(share_pdf.PdfFailed):
        share_pdf.print_pdf("<p>x</p>", tmp_path, "browser", runner=broken)
    with pytest.raises(share_pdf.PdfFailed):
        share_pdf.print_pdf("<p>x</p>", tmp_path, "browser", runner=lambda *a, **k: None)
    assert list(tmp_path.iterdir()) == []


@needs_browser
def test_api_makes_a_pdf_with_and_without_the_manuscript(tmp_path):
    client, jobs, job_id = client_for(tmp_path, share_pdf.find_browser)
    for query, extra in (("", 0), ("?manuscript=true", 2)):
        response = client.post(f"/api/jobs/{job_id}/share/pdf{query}", headers=HEAD)
        assert response.status_code == 200 and response.content.startswith(b"%PDF-")
        pages = page_texts(response.content)
        assert sum("원고 1 / 2쪽" in t or "원고 2 / 2쪽" in t for t in pages) == extra
    assert not list(jobs.path(job_id).glob("share-tmp-*"))


def test_screen_gets_the_same_numbered_steps_as_the_shared_report(tmp_path):
    client, jobs, job_id = client_for(tmp_path)
    saved = jobs.path(job_id) / "report.json"
    data = json.loads(saved.read_text(encoding="utf-8"))
    first = data["findings"][0]
    first["fix"]["action"] = "1) 정의를 적습니다. 2) 문장을 낮춥니다."
    data["findings"] = [first, first | {"id": "F9", "fix": first["fix"] | {"action": "표 2) 참고"}}]
    saved.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    body = client.get(f"/api/jobs/{job_id}/report").json()
    for f in data["findings"]:
        intro, rows = steps(f["fix"]["action"])
        assert body["fix_steps"][f["id"]] == {"intro": intro, "steps": rows}
    assert body["fix_steps"][first["id"]]["steps"] and body["fix_steps"]["F9"] == {"intro": "표 2) 참고", "steps": []}
    assert json.loads(saved.read_text(encoding="utf-8")) == data  # 저장된 보고서는 그대로다
