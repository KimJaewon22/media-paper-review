"""실시간 문헌 검색: 검색어, 동의, 후보 수, 제외, 결합. LLM과 네트워크를 쓰지 않는다."""
import io
import json
import threading
import urllib.parse

import numpy as np
import pytest
from test_api import HEAD, answers, client_for, make_pdf
from test_quick import quick_answers

from paper_agent.ingest.build import from_pages
from paper_agent.llm.fake import FakeBackend
from paper_agent.rag import live, terms
from paper_agent.rag.embed import HashEmbedder, embed_text
from paper_agent.rag.exclude import Known
from paper_agent.rag.http import PoliteClient
from paper_agent.rag.records import PaperRecord
from paper_agent.rag.retriever import Retriever
from paper_agent.report.render import to_markdown

KO = from_pages({
    1: "문화가 있는 날 영화 할인 혜택의 효과 분석\n홍길동․김영희\n[국문초록]\n본 연구는 영화 할인 정책이 관람 횟수를 늘렸는지 살폈다. "
       "할인 정책은 관람 횟수를 늘렸다.\n[주제어] 문화가 있는 날, 문화정책, 영화 관람\n투고일: 2020.6.10.\nhttps://doi.org/10.1234/abc.2020.1",
    2: "참고문헌\n고정민(2010), 영화 티켓 가격 민감도 분석, 문화경제연구, 13권 2호, 199-220.\n"
       "Moretti, E. (2011). Social learning and peer effects in consumption. Review of Economic Studies, 78, 356-393.",
    3: "[Abstract]\nCinema discounts were studied.\n[Keywords] culture day, cultural policy, movie attendance\n"
       "Hong, Gil Dong_Professor, Department of Economics, Some University (hong@some.ac.kr)"})
MAP = {"title": "문화가 있는 날 영화 할인 혜택의 효과 분석", "core_claims": [
    {"id": "K1", "claim": "c", "query_en": "discount policy → cinema attendance, increase", "query_ko": "영화 할인 정책 → 관람 횟수",
     "fallback_query": "ticket price discount → cultural attendance"}]}


def test_suggested_terms_are_short_and_hide_who_wrote_it():
    for paper_map in (MAP, {"title": MAP["title"]}):  # 빠른 검토에는 주장 목록이 없다
        found = terms.suggest(KO, paper_map)
        assert 1 <= len(found) <= 5 and "문화가 있는 날" in found and "culture day" in found
        joined = " ".join(found).casefold()
        assert not any(x in joined for x in ("홍길동", "김영희", "hong", "professor", "university", "@", "늘렸다"))
        assert all(len(t.split()) <= 5 and terms.problem(t, KO, paper_map) == "" for t in found)


@pytest.mark.parametrize("bad", [
    ["본 연구는 영화 할인 정책이 관람 횟수를 늘렸는지 살폈다"], ["할인은 관람을 늘렸다."], ["할인은 관람을 늘렸다"], [MAP["title"]],
    ["Some University cinema"], ["가" * 61], [" ", ""], [f"검색어 {i}" for i in range(6)]])
def test_edited_terms_are_checked_again(bad):
    with pytest.raises(terms.BadTerms):
        terms.checked(bad, KO, MAP)


def test_terms_cannot_add_other_filters():
    assert terms.checked(["movie, type:book|x", "  movie type book x ", "a NOT b"], KO, MAP) == ["movie type book x", "a not b"]


def work(n, title, abstract, year=2019, doi=None):
    return {"id": f"https://openalex.org/W{n}", "doi": f"https://doi.org/{doi or f'10.9/w{n}'}", "title": title, "publication_year": year,
            "abstract_inverted_index": {f"{w}": [i] for i, w in enumerate(dict.fromkeys((abstract + " " + " ".join(f"f{n}x{k}" for k in range(20))).split()))}}


class Opener:
    def __init__(self, works, fail_after=99):
        self.works, self.fail_after, self.queries = works, fail_after, []

    def __call__(self, request, timeout=0):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        self.queries.append(q)
        if len(self.queries) > self.fail_after:
            raise urllib.error.HTTPError(request.full_url, 429, "x", {}, io.BytesIO(b""))
        start = (len(self.queries) - 1) * int(q["per-page"])
        rows = (self.works * 20)[start:start + int(q["per-page"])] if len(self.works) > 60 else self.works
        return io.BytesIO(json.dumps({"meta": {"count": 999}, "results": rows}).encode())


class Counting(HashEmbedder):
    def __init__(self):
        super().__init__()
        self.sizes = []

    def encode(self, texts):
        self.sizes.append(len(texts))
        return super().encode(texts)


def stored(*titles):
    records = [PaperRecord(paper_id=f"doi:10.5/s{i}", title=t, abstract=t + " 문화 정책 영화 할인 관람", year=2018, source="openalex",
                           source_id=f"S{i}", license="x", collected_at="2026-01-01") for i, t in enumerate(titles)]
    embedder = Counting()
    vectors = HashEmbedder().encode([embed_text(r) for r in records])
    return Retriever([r.model_dump() for r in records], np.array(vectors), embedder)


@pytest.fixture(autouse=True)
def no_floor(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path / "work"))
    monkeypatch.setenv("OPENALEX_API_KEY", "secret")
    monkeypatch.setattr(live, "MIN_SCORE", -1.0)  # 해시 임베딩의 점수에는 하한이 뜻이 없다


def opened(tmp_path, opener):
    return PoliteClient(interval=0, opener=opener, folder=tmp_path / "c")


def test_at_most_60_candidates_and_only_20_are_embedded(tmp_path):
    opener = Opener([work(n, f"cinema paper number {n}", "cinema discount policy attendance") for n in range(100)])
    found = stored("영화 할인 정책 연구 하나", "다른 주제 연구 둘")
    out = live.reading_list(KO, MAP, found, ["a b", "c d", "e f", "g h", "i j"], opened(tmp_path, opener), show=50)
    assert len(opener.queries) == 5 and sum(int(q["per-page"]) for q in opener.queries) == 60
    assert sum(f["received"] for f in out["found"]) == 60 and out["embedded"] == 20 and max(found.embedder.sizes) == 20
    assert {i["origin"] for i in out["items"]} == {"stored", "live"}
    assert [i["score"] for i in out["items"]] == sorted((i["score"] for i in out["items"]), reverse=True)


def test_only_the_confirmed_terms_leave_the_pc(tmp_path):
    opener = Opener([work(1, "cinema", "cinema discount")])
    live.reading_list(KO, MAP, stored("가"), ["culture day"], opened(tmp_path, opener))
    (query,) = opener.queries
    assert query["filter"] == "title_and_abstract.search:culture day,has_abstract:true,type:article|review"
    assert set(query) == {"filter", "per-page", "select", "api_key"}


def test_itself_and_listed_references_are_dropped(tmp_path):
    works = [work(1, "Analysis of Culture Day Movie Discounts", "x", doi="10.1234/abc.2020.1"),
             work(2, "Social Learning and Peer Effects in Consumption", "x", 2011),
             work(3, "영화 티켓 가격 민감도 분석", "x", 2010), work(4, "Something new about cinema demand", "x")]
    out = live.reading_list(KO, MAP, stored("새 연구"), ["culture day"], opened(tmp_path, Opener(works)))
    assert {i["title"] for i in out["items"]} == {"새 연구", "Something new about cinema demand"}
    assert out["dropped"] == {"own": 1, "cited": 2}
    kept = live.reading_list(KO, MAP, stored("새 연구"), ["culture day"], opened(tmp_path, Opener(works)), drop_cited=False)
    assert len(kept["items"]) == 4 and kept["dropped"] == {"own": 1, "cited": 0}


def test_short_titles_need_the_same_year_and_doi_needs_an_exact_match():
    known = Known(KO)
    assert not known.cited({"title": "영화 티켓 가격 민감도 분석", "year": 2015})
    assert not known.own({"title": "x", "doi": "10.1234/abc.2020.11"}) and not known.own({"title": "x", "doi": "10.1234/abc.2020"})


def test_a_cited_paper_is_known_by_its_main_title_or_its_place():
    known = Known(KO)
    assert known.cited({"title": "영화 티켓 가격 민감도 분석: 콘텐츠 특성을 중심으로", "year": 2010})
    english = {"title": "Price Sensitivity of Movie Tickets", "year": 2010}
    assert known.cited(english | {"place": ("13", "2", "199")})
    for other in (("13", "2", "200"), ("3", "2", "199"), ("13", "1", "199")):
        assert not known.cited(english | {"place": other})
    assert not known.cited(english | {"year": 2011, "place": ("13", "2", "199")})


def test_a_common_phrase_in_the_text_is_not_a_paper():
    m = from_pages({1: "Vaping talk\nKeywords: electronic nicotine delivery systems, policy\nWe study electronic nicotine delivery systems.",
                    2: "References\nKim, A. (2019). Marketing of electronic nicotine delivery systems. Tob. J. 1, 2-3."})
    known, phrase = Known(m), {"title": "Electronic Nicotine Delivery Systems", "year": 2015}
    assert not known.own(phrase) and not known.cited(phrase)


def test_the_same_paper_in_two_languages_counts_once(tmp_path):
    works = [work(1, "문화 정책의 새 방향", "x"), work(2, "New Directions in Cultural Policy", "x"), work(3, "Another study of culture", "x")]
    for w in works[:2]:
        w["biblio"] = {"volume": "5", "issue": "1", "first_page": "7"}
    out = live.reading_list(KO, MAP, stored("저장된 논문"), ["culture day"], opened(tmp_path, Opener(works)))
    assert [i["title"] for i in out["items"] if i["origin"] == "live"].count("New Directions in Cultural Policy") == 0
    assert len(out["items"]) == 3


def test_year_limit_covers_stored_and_live(tmp_path):
    opener = Opener([work(1, "late paper", "x", 2022), work(2, "early paper", "x", 2016)])
    out = live.reading_list(KO, MAP, stored("저장된 2018년 논문"), ["culture day"], opened(tmp_path, opener), until=2017)
    assert [i["title"] for i in out["items"]] == ["early paper"] and "to_publication_date:2017-12-31" in opener.queries[0]["filter"]


def test_a_limit_error_keeps_what_was_found_and_stops(tmp_path):
    opener = Opener([work(1, "cinema demand study", "x")], fail_after=1)
    out = live.reading_list(KO, MAP, stored("저장된 논문"), ["a b", "c d", "e f"], opened(tmp_path, opener))
    assert len(opener.queries) == 2 and "429" in out["message"] and len(out["items"]) == 2 and out["sent"] == ["a b"]


# 화면 API -----------------------------------------------------------------
@pytest.fixture
def app(tmp_path):
    backend = FakeBackend(answers() | {"single": quick_answers()["single"], "verify": {"verdicts": []}})
    client, jobs = client_for(tmp_path, backend)
    opener = Opener([work(1, "platform trust study", "trust")])
    jobs.openalex_factory = lambda folder: PoliteClient(interval=0, opener=opener, folder=folder / "openalex")
    jobs.retriever_factory = lambda: stored("저장된 논문")
    head = {**HEAD, "X-Filename": "a.pdf"}
    job = client.post("/api/jobs?consent=true&mode=quick", content=make_pdf(tmp_path / "a.pdf"), headers=head).json()["id"]
    jobs.wait_idle()
    return client, jobs, opener, f"/api/jobs/{job}", backend


def test_it_is_off_by_default_and_needs_consent(app):
    client, jobs, opener, base, backend = app
    calls = len(backend.calls)
    assert client.get(base + "/report").json()["reading"] is None
    shown = client.get(base + "/reading/terms").json()
    assert shown["max"] == 5 and len(shown["terms"]) <= 5
    local = client.post(base + "/reading", json={"terms": ["trust news"]}, headers=HEAD).json()
    assert local["sent"] == [] and opener.queries == []
    for body in ({"live": True, "terms": ["trust news"]}, {"live": True, "consent": True, "terms": [" "]},
                 {"live": True, "consent": True, "terms": ["We surveyed 312 adults about their trust."]}):
        assert client.post(base + "/reading", json=body, headers=HEAD).status_code == 400
    assert opener.queries == []
    done = client.post(base + "/reading", json={"live": True, "consent": True, "terms": ["trust news", ""]}, headers=HEAD).json()
    assert done["sent"] == ["trust news"] and len(opener.queries) == 1 and len(backend.calls) == calls
    report = client.get(base + "/report").json()
    assert report["reading"] == done and "빠뜨린 선행연구라는 뜻이 아니며" in done["notice"]
    text = to_markdown(report["report"] | {"reading": done})
    assert "## 읽어 볼 만한 문헌" in text and "빠졌을 수 있는 문헌" not in text
    assert client.get(base + "/docx").status_code == 200


def test_without_an_index_nothing_is_sent(app):
    client, jobs, opener, base, _ = app
    jobs.retriever_factory = lambda: None
    reply = client.post(base + "/reading", json={"live": True, "consent": True, "terms": ["trust news"]}, headers=HEAD)
    assert reply.status_code == 503 and opener.queries == []


def test_two_searches_do_not_run_together(app):
    client, jobs, _, base, _ = app
    waiting, go = threading.Event(), threading.Event()

    def slow():
        waiting.set()
        go.wait(10)
        return stored("저장된 논문")

    jobs.retriever_factory = slow
    first = threading.Thread(target=client.post, args=(base + "/reading",), kwargs={"json": {}, "headers": HEAD})
    first.start()
    waiting.wait(10)
    assert client.post(base + "/reading", json={}, headers=HEAD).status_code == 409
    go.set()
    first.join()
