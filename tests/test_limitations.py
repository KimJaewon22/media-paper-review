"""저자가 밝힌 한계 추출. 합성 원고는 늘 돌리고, 실제 논문 네 편은 .work/papers에 PDF가 있을 때만 본다."""
import re
from functools import lru_cache

import pytest
from pypdf import PdfReader

from paper_agent.ingest.limitations import extract_limitations
from paper_agent.paths import ROOT

FILES = {"ko_movie": "ko_movie", "ko_fitness": "ko_fitness", "reddit-policy": "fc_reddit", "visual-frames": "fc_frames"}
BACK_MATTER = re.compile(r"raw data supporting|ethics committee|informed consent|Conceptualization|Writing –|grant|conflict of interest|"
                         r"재정을 포함한|이해상충", re.I)

KO = {
    1: "가상학보 11호 1\n서론\n본 연구는 가상의 정책을 다룬다.",
    2: "가상학보 11호 2\n분석 결과\n한계지불의사액과 한계효용, 한계비용을 추정하였으며 한계 \n지불의사액이 가장 높은 속성을 확인하였다.",
    3: "가상학보 11호 3\nⅥ. 결론\n일찍 퇴근하는 행사를 열었다.4) 이는 공공기관에 한정되었다. \n그럼에도 본 연구는 다음과 같은 한계점을 \n"
       "가지고 있어 개선이 필요하다. 첫째, 일 년 동안 전체 국민 가운데 몇 명이 참여했는지 측정하지 못하였다. \n"
       "둘째, 본 연구는 조사 여건으로 인해 문\n4) 가상일보, 어느 행사 시행, 2016.03.28.\nhttp://news.example.org/view?id=1",
    4: "가상학보 11호 4\n화 장르 중 한 가지만 다루었다. 셋째, 조사기간이 열 달로 짧아 연말을 포함하지 못하였다. \n"
       "연구비 지원\n이 논문은 어느 재단의 한계 없는 지원을 받아 수행되었다.\n[참고문헌]\n김가나(2010), 정책의 한계와 과제, 가상논총.",
}
EN = {
    1: "Doe et al. 10.1/x\nJournal 01 example.org\nIntroduction\nWe study posts.",
    2: "Doe et al. 10.1/x\nJournal 02 example.org\nLimitations\nThis study has several limitations. We used one platform only, so the "
       "findings may not travel. This study did not code",
    3: "Doe et al. 10.1/x\nJournal 03 example.org\nfor illicit sales in the U.S. Census regions or elsewhere. Our \nresults \nmay change over time.\n"
       "Data availability statement\nThe raw data supporting the conclusions will be made available.\nEthics statement\nThe study was limited to "
       "approved procedures by the committee.\nFunding\nSupport was limited to one grant from a foundation.\nReferences\nDoe, J. (2010). Limits.",
}


def texts(pages):
    return [(i.page, i.text) for i in extract_limitations(pages)]


def test_korean_enumerated_limitations_without_header_or_footnote():
    found = texts(KO)
    assert [t[:2] for _, t in found] == ["첫째", "둘째", "셋째"] and [p for p, _ in found] == [3, 3, 4]
    assert found[1][1] == "둘째, 본 연구는 조사 여건으로 인해 문화 장르 중 한 가지만 다루었다."
    assert not re.search(r"가상학보|가상일보|http|지불|효용|재단", " ".join(t for _, t in found))


def test_english_section_continues_over_the_page_and_stops_at_back_matter():
    found = texts(EN)
    assert [p for p, _ in found] == [2, 2, 3]
    assert found[1][1] == "This study did not code for illicit sales in the U.S. Census regions or elsewhere."
    assert "Our results may change over time." == found[2][1]


def test_wrapped_line_is_not_taken_as_a_limitation_heading():
    pages = {1: "Introduction\nA.", 2: "결론\n이 점은 분명한\n한계점을 지닌다.\n아래 문장은 정책 제안이며 지원을 늘려야 한다는 내용을 담고 있다."}
    assert [t for _, t in texts(pages)] == ["이 점은 분명한 한계점을 지닌다."]


@lru_cache
def real(name):
    path = ROOT / ".work" / "papers" / f"{FILES[name]}.pdf"
    if not path.exists():
        pytest.skip("공개 논문 PDF가 이 PC에 없습니다")
    # 표와 숨은 글자 검사는 여기서 필요 없어 글자만 읽는다
    return texts({i: (p.extract_text() or "").replace("\0", " ") for i, p in enumerate(PdfReader(path).pages, 1)})


@pytest.mark.parametrize("name", FILES)
def test_real_papers_have_no_back_matter_or_running_heads(name):
    joined = "\n".join(t for _, t in real(name))
    assert joined and not BACK_MATTER.search(joined)
    assert not re.search(r"frontiersin|10\.3389|10\.24985|시장세분화 분석\s+\d|2020제34집|http|D\.-i\. Lee|한계\s*지불", joined)


def test_ko_movie_has_all_four_limitations():
    found = real("ko_movie")
    heads = {t[:2]: p for p, t in found if re.match("(?:첫|둘|셋|넷)째", t)}
    assert heads == {"첫째": 24, "둘째": 24, "셋째": 25, "넷째": 25}
    assert any("문화예술 장르 중 가장 대중적인" in t for _, t in found)


def test_ko_fitness_takes_the_suggestions_but_not_the_economics_terms():
    assert [t[:2] for p, t in real("ko_fitness") if p == 8 and re.match("(?:첫|둘|셋)째", t)] == ["첫째", "둘째", "셋째"]


def test_reddit_sentence_over_the_page_break_is_whole():
    found = real("reddit-policy")
    assert any(p == 7 and "did not code for illicit retail sales" in t for p, t in found)
    assert any("U.S. Food and Drug Administration" in t for _, t in found) and "other time periods" in found[-1][1]


def test_visual_frames_stops_before_the_data_statement():
    found = real("visual-frames")
    assert any("stronger emotional responses from participants" in t for _, t in found)
    assert all(p <= 11 for p, _ in found) and "stronger framing effects" in found[-1][1]
