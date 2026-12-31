"""한글 참고문헌. 문헌은 모두 지어낸 것이다."""
from paper_agent.checks.refcheck import check_references
from paper_agent.ingest.build import from_pages
from paper_agent.ingest.sections import detect_sections, page_section_map

HEADER = "‘어느 정책’의 효과 분석    18"
REFS_1 = f"""{HEADER}4
[참고문헌]
가나다․라마바․사아자(2011), 의사결정나무와 신경망 모형 결합에 의한 운전자 우
회결정요인 분석, ｢가상학회논문집｣, 13권 3호, 167-176.
강산들·바다솔(2012), 공공미술 지원제도의 문제, ｢가상논총｣, 31권 2호, 31-52.
고운별・노을빛(2013), 잠재계층 연구, ｢가상연구｣, 36권 4호.
한국가상문화진흥연구원(2015), ｢정책의 성과와 과제｣.
배 영(2013), 여가활동에서 문화 콘텐츠 소비에 영향을 미치는 요인, ｢가상사회｣, 14권 1호."""
REFS_2 = f"""{HEADER}5
가상문화관광부(2018), ｢2018 사업계획｣.
통계가상청(2018), ｢2018 가계가상동향조사.｣
통계가상청(2018), ｢2018년 임금근로일자리 소득(보수) 결과.｣"""
REFS_3 = f"""{HEADER}6
하오늘․박내일(2010), 처리시간 예측모형, ｢가상논문지｣, 9권 1호, 101-110.
Berry, M. J., & Linoff, G. S.(2004), Data mining techniques, John Wiley & Sons."""
BODY = """서론
가나다 외(2011)와 강산들·바다솔(2012), 고운별・노을빛(2013)이 이를 다루었다. 배영(2013)도 같다.
한국가상문화진흥연구원(2015)의 보고서와 하오늘․박내일(2010), Berry & Linoff(2004)를 참고했다.
소득의 경우, 통계가상청(2018)의 자료를 썼다. 가계가상동향조사(2018)에 따르면 그렇다(가상문화관광부, 2018)."""
PAGES = {1: BODY, 2: REFS_1, 3: REFS_2, 4: REFS_3, 5: "[Abstract]\nThis study investigates the effects."}


def missing(pages):
    return [x["evidence"] for x in check_references(pages) if x["kind"] == "cited_but_missing"]


def test_reference_section_is_not_cut_by_a_title_ending_in_a_section_word():
    names = page_section_map(detect_sections(PAGES))
    assert [names[p] for p in (2, 3, 4)] == ["references"] * 3 and names[5] == "abstract"


def test_korean_entries_are_split():
    refs = [r.text for r in from_pages(PAGES).references]
    starts = ["가나다․", "강산들·", "고운별・", "한국가상문화진흥연구원(", "배 영(", "가상문화관광부(", "통계가상청(2018), ｢2018 가계",
              "통계가상청(2018), ｢2018년", "하오늘․", "Berry,"]
    assert len(refs) == len(starts)
    assert all(r.startswith(s) for r, s in zip(refs, starts, strict=True))
    assert not any("어느 정책" in r for r in refs)  # 되풀이되는 머리글


def test_listed_korean_references_are_not_missing():
    assert missing(PAGES) == []


def test_really_missing_korean_references_are_still_found():
    pages = PAGES | {1: BODY + "\n없는이․바다솔(2012)과 한국가상콘텐츠진흥원(2018), 가나다(1999)도 있다."}
    found = " ".join(missing(pages))
    assert "없는이" in found and "한국가상콘텐츠진흥원 (2018)" in found
    assert any(x["kind"] in ("cited_but_missing", "year_mismatch") and "1999" in x["evidence"] for x in check_references(pages))


def test_removing_one_entry_is_detected():
    pages = PAGES | {2: REFS_1.replace("강산들·바다솔(2012), 공공미술 지원제도의 문제, ｢가상논총｣, 31권 2호, 31-52.\n", "")}
    assert len(missing(pages)) == 1 and "강산들" in missing(pages)[0]


def test_methods_after_references_still_ends_the_section():
    pages = {1: "References\nKim, J. (2020). A title. J, 1.", 2: "Methods\nWe did this.", 3: "More text."}
    names = page_section_map(detect_sections(pages))
    assert names[2] == "method" and names[3] == "method"


def test_names_broken_by_line_wrap_and_spaced_names():
    body = BODY.replace("배영(2013)", "배 영(2013)").replace("한국가상문화진흥연구원(2015)", "한국가상문\n화진흥연구원(2015)")
    body = body.replace("강산들·바다솔", "강\n산들·바다솔")
    assert missing(PAGES | {1: body}) == []


def test_uncited_entry_is_reported_once_with_its_page():
    pages = PAGES | {1: BODY.replace("하오늘․박내일(2010)", "그 연구")}
    rows = [x for x in check_references(pages) if x["kind"] == "listed_but_uncited"]
    assert len(rows) == 1 and rows[0]["page"] == 4 and "하오늘" in rows[0]["evidence"]
