"""KCI 출처 표시와 관련 문헌의 인용 표시. 화면, PDF, DOCX, 빠른 검토와 정밀 검토."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader
from test_related_report import docx_text, paper, related
from test_share import DAY, finding, make, needs_browser, report

from paper_agent.ingest.build import from_pages
from paper_agent.rag.retriever import front_queries
from paper_agent.report.render import KCI_NOTICE, blocks, to_html, to_markdown
from paper_agent.report.share import build
from paper_agent.report.share_html import render

APP = Path(__file__).resolve().parents[1] / "src" / "paper_agent" / "api" / "static" / "app.js"
MODES = ["quick", "precise"]


def data(mode: str, source: str, **over):
    rows = [paper("Linked", False) | {"source": source}]
    return report(mode=mode, literature=[], related_literature=related(items=rows)) | over


def texts(made: dict, **options):
    share = build(made, day=DAY, **options)
    return [docx_text(share), render(share, inline=False)]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("source", ["kci", "openalex"])
def test_notice_only_when_a_shown_paper_is_from_kci(mode, source):
    made = data(mode, source)
    for text in [to_markdown(made), to_html(made), *texts(made)]:
        assert text.count(KCI_NOTICE) == (1 if source == "kci" else 0)


def test_hidden_papers_do_not_count_and_linked_ones_do():
    kci = paper("Hidden", True) | {"source": "kci"}
    hidden = report(mode="precise", literature=[kci])  # 인용한 문헌은 '빠졌을 수 있는 문헌'에 나오지 않는다
    assert ("p", KCI_NOTICE) not in blocks(hidden) and KCI_NOTICE not in "".join(texts(hidden))
    link = [{"paper_id": kci["paper_id"], "relation": "r"}]
    linked = report(mode="precise", literature=[kci], findings=[finding(1, "major", literature=link)])
    assert ("p", KCI_NOTICE) in blocks(linked) and all(KCI_NOTICE in t for t in texts(linked, brief=True))
    assert KCI_NOTICE not in "".join(texts(linked, wrong={"F1"}, brief=True))
    listed = report(mode="quick", literature=[])
    reading = {"notice": "n", "scope": "s", "message": "", "items": [paper("R", False) | {"source": "kci"}]}
    assert all(KCI_NOTICE in t for t in texts(listed, reading=reading))
    assert KCI_NOTICE not in "".join(texts(listed, reading=reading, brief=True))


@needs_browser
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("source", ["kci", "openalex"])
def test_pdf_notice(tmp_path, mode, source):
    pdf = make(tmp_path, build(data(mode, source), day=DAY))
    text = "".join("".join(p.extract_text() for p in PdfReader(__import__("io").BytesIO(pdf)).pages).split())
    assert ("".join(KCI_NOTICE.split()) in text) == (source == "kci")


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없다")
def test_screen_functions(tmp_path):
    """app.js의 문헌 목록 함수를 가짜 DOM에서 그대로 돌린다."""
    script = APP.read_text(encoding="utf-8")
    cut = lambda start, end: script[script.index(start):script.index(end, script.index(start)) + len(end)]  # noqa: E731
    parts = [cut("const CITED = ", "};"), cut("function paperUrl(", "\n}\n"), cut("const ORIGIN = ", "};"),
             cut("const KCI_NOTICE", ";"), cut("function kciNote(", "\n}\n"), cut("function papers(", "\n}\n")]
    stub = """const el = (tag, text) => ({ tag, text: text || "", kids: [], append(...k) { this.kids.push(...k); },
      set textContent(v) { this.text = v; } });
const all = (n) => n.text + n.kids.map(all).join("");
const rows = [{ paper_id: "x", title: "A", already_cited: true }, { paper_id: "y", title: "B", already_cited: false },
  { paper_id: "z", title: "C" }];
console.log(JSON.stringify([all(papers(rows, "", true)), kciNote(rows).length, kciNote([{ source: "kci" }]).map(all)]));
"""
    path = tmp_path / "run.js"
    path.write_text("\n".join(parts) + "\n" + stub, encoding="utf-8")
    out = subprocess.run(["node", str(path)], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    listed, none, note = json.loads(out)
    assert listed.count("원고 참고문헌에 있음") == 1 and "찾지 못함" not in listed and "확인하지 못함" not in listed
    assert none == 0 and note == [KCI_NOTICE]
    assert len(re.findall(r"\.\.\.kciNote\(", script)) == 4  # 빠졌을 수 있는 문헌, 관련 문헌, 읽어 볼 문헌, 지적 상세


KO = "이 연구는 청소년의 뉴스 이용이 정치 신뢰에 미치는 영향을 살펴보았다. " * 8
EN = "This study examines how news use among adolescents relates to political trust over time. " * 5
TITLE_KO = "청소년의 뉴스 이용과 정치 신뢰의 관계에 대한 종단 연구"
TITLE_EN = "News Use and Political Trust among Adolescents: A Longitudinal Study"


@pytest.mark.parametrize("keywords", ["주제어: 뉴스, 신뢰\n", ""])
def test_english_query_has_no_korean_abstract_tail(keywords):
    page = f"{TITLE_KO}\n국문초록\n{KO}\n{keywords}{TITLE_EN}\nGildong Hong\nAbstract\n{EN}\nKeywords: news"
    en, ko = front_queries(from_pages({1: page, 2: "x"}))
    assert en == f"{TITLE_EN} {' '.join(EN.split())}"
    assert ko.startswith(TITLE_KO) and "Gildong" not in ko and "This study" not in ko


def test_korean_after_english_and_missing_or_given_title():
    page = f"Abstract\n{EN}\nKeywords: news, trust\n국문초록\n{KO}\n서론"
    m = from_pages({1: page, 2: "x"})
    en, ko = front_queries(m)
    assert en.startswith("This study") and ko.startswith("이 연구는")  # 제목을 못 찾으면 초록만
    en, ko = front_queries(m, TITLE_KO)
    assert ko.startswith(f"{TITLE_KO} 이 연구는") and en.startswith("This study")
    assert front_queries(from_pages({1: f"Abstract\n{EN}", 2: "x"}), TITLE_KO)[0].startswith(TITLE_KO)
