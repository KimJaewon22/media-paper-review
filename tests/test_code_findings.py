"""코드가 만든 후보 지적과 빠른 검토의 관련 문헌. LLM을 부르지 않는다."""
import json

from paper_agent.graph import code_findings
from paper_agent.graph.quick import RELATED_NOTICE, run_quick
from paper_agent.ingest.build import from_pages
from paper_agent.llm.fake import FakeBackend
from paper_agent.schema import Finding

PAGES = {
    1: "Introduction\nPrior work shows that news use matters (Ghost, 2019; Kim, 2020).\n"
       "In April (2020) the rule changed, as al.'s (2015) study noted.",
    2: "Results\nThe groups did not differ, t(141) = -1.10, p = 0.73, on salience.\n"
       "They were close, t(133) = -1.77, p = 0.078, and clear, t(120) = -5.05, p < .000.",
    3: "References\nKim, J. (2020). News and trust. Journal of News, 1(1), 1-10.\n"
       "Lee, S. (2018). Media use. Journal of Media, 2(1), 3-9.",
}


def manuscript():
    return from_pages(PAGES)


def base(claim, category, quote="", page=2):
    return Finding.model_validate({"id": "A1", "category": category, "severity": "minor", "claim": claim,
                                   "evidence": [{"page": page, "quote": quote}] if quote else [], "fix": {"action": "x"}})


def test_missing_references_and_statistics_become_minor_candidates():
    out = code_findings.build(manuscript(), None, [])
    assert [(f.category, f.severity) for f in out] == [("references", "minor"), ("statistics", "minor")]
    refs, stat = out
    assert "Ghost (2019)" in refs.claim and "April" not in refs.claim and "2015" not in refs.claim
    assert "-1.10" in stat.title and "1.77" not in stat.claim  # 반올림 차이와 p < .000은 뺀다
    for f in out:  # 인용문은 원문에 그대로 있어야 검증까지 간다
        assert f.evidence and all(e.quote in PAGES[e.page] for e in f.evidence)


def test_candidates_are_skipped_when_the_base_review_already_said_it():
    said = [base("Ghost (2019)가 참고문헌에 없다.", "references"),
            base("t(141) = 1.10의 p값이 계산과 다르다.", "statistics")]
    assert code_findings.build(manuscript(), None, said) == []


def test_quoting_the_same_sentence_is_not_the_same_problem():
    other = [base("표본이 작다.", "sampling", "The groups did not differ, t(141) = -1.10")]
    assert len(code_findings.build(manuscript(), None, other)) == 2


def answers():
    return {"single": {"title": "T", "summary": "총평", "findings": []},
            "verify": lambda task: {"verdicts": [{"id": i, "status": "supported", "severity": "minor", "reason": "맞음"}
                                                 for i in ("C1", "C2")]}}


class Index:
    def for_manuscript(self, m, title=""):
        hits = [{"paper_id": f"doi:10.1/{i}", "title": f"UNIQUE-RELATED-{i}", "year": 2020, "journal": "J",
                 "abstract": "", "score": 0.7, "source": "openalex", "already_cited": i == 0} for i in range(7)]
        return {"status": "ok", "claims": {"manuscript": hits}, "scope": "범위"}


def test_candidates_reach_verification_and_related_papers_do_not(tmp_path):
    fake = FakeBackend(answers())
    report = run_quick(manuscript(), tmp_path / "run", fake, retriever=Index)
    verify = next(c for c in fake.calls if c["stage"] == "verify")
    assert "Ghost (2019)" in str(verify) and "UNIQUE-RELATED" not in str(fake.calls)
    assert [f["category"] for f in report["findings"]] == ["references", "statistics"]
    related = report["related_literature"]
    assert related["notice"] == RELATED_NOTICE and len(related["items"]) == 5 and related["items"][0]["already_cited"]
    assert report["literature"] == []


def test_report_survives_a_failed_or_missing_index(tmp_path):
    def broken():
        raise OSError("locked")

    for name, retriever in (("a", broken), ("b", lambda: None)):
        report = run_quick(manuscript(), tmp_path / name, FakeBackend(answers()), retriever=retriever)
        assert report["related_literature"]["items"] == [] and report["related_literature"]["message"]
        assert len(report["findings"]) == 2
        json.dumps(report, ensure_ascii=False)


def test_tail_of_a_long_source_name_is_treated_as_an_extraction_error():
    pages = {1: "서론\n접근성이 다르다(영화소비자 형태조사, 2018). 홍길동(2019)도 같다. 선행연구(김철수, 2017; 박영희, 2016).", 3: PAGES[3]}
    claim = " ".join(f.claim for f in code_findings.build(from_pages(pages), None, []))
    assert "형태조사" not in claim and "홍길동" in claim and "박영희" in claim
