"""KCI 수집·병합·삭제. 지어낸 응답만 쓰고 네트워크는 없다."""
import io
import json
import urllib.parse
import urllib.request

import pytest

from paper_agent.rag import cli, corpus, kci, purge, sources
from paper_agent.rag.embed import embed_text
from paper_agent.rag.records import PaperRecord, kci_to_record
from paper_agent.rag.store import Store

JOURNALS = [{"name": "가짜학보", "issn": "0000-0001"}, {"name": "옛이름 (구 학보)", "issn": "0000-0002", "kci_name": "옛이름"}]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path))
    for name in ("KCI_API_KEY", "KCI_DAILY_CAP", "QDRANT_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sources, "ENV_FILE", tmp_path / "no.env")
    monkeypatch.setattr(corpus, "kci_journals", lambda: JOURNALS)


def xml(total, records=(), message: str = "", ask: dict | None = None) -> bytes:
    body = "".join(
        f"<record><journalInfo><journal-name>{journal}</journal-name><pub-year>{when[0] if when else 2020}</pub-year>"
        f"<pub-mon>{when[1] if when else '03'}</pub-mon></journalInfo>"
        f'<articleInfo article-id="ART{n}"><title-group><article-title lang="original">지어낸 제목 {n}</article-title>'
        f'</title-group><abstract-group><abstract lang="original">지어낸 초록 {n} {"가" * 120}</abstract>'
        f'<abstract lang="english">made up abstract {n}</abstract></abstract-group></articleInfo></record>'
        for n, journal, *when in records)
    result = f"<resultMsg>{message}</resultMsg>" if message else "" if total is None else f"<total>{total}</total>"
    echo = "".join(f"<{k}>{v}</{k}>" for k, v in (ask or {}).items() if k != "key")
    return f"<MetaData><inputData>{echo}</inputData><outputData><result>{result}</result>{body}</outputData></MetaData>".encode()


def rows(journal: str, start: int, count: int, year: int = 2020, month: int | None = None) -> list[tuple]:
    """(id, 학술지, 연도, 월). month가 없으면 열두 달에 고르게."""
    return [(start + i, journal, year, f"{month or i % 12 + 1:02d}") for i in range(count)]


class FakeKci:
    """journal은 부분 일치, 기간 조건을 지키고, 저자순이 아니면 2쪽부터 앞쪽과 겹친다."""

    def __init__(self, data: list[tuple], flaky: dict | None = None):
        self.data, self.flaky, self.queries, self.updated = data, flaky or {}, [], {}

    def __call__(self, request, timeout=0):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        self.queries.append(query)
        found = [r for r in self.data if query["journal"] in r[1]]
        whole = lambda r: (query["dateFrom"][4:], query["dateTo"][4:]) == ("01", "12")  # noqa: E731
        found = [r for r in found if (query["dateFrom"] <= f"{r[2]}{r[3]}" <= query["dateTo"]) or (
            not r[3] and whole(r) and int(query["dateFrom"][:4]) <= r[2] <= int(query["dateTo"][:4]))]
        for kind in ("reg", "mod"):
            if f"{kind}DateFrom" in query:
                found = [r for r in found if query[f"{kind}DateFrom"] <= self.updated.get((kind, r[0]), "") <= query[f"{kind}DateTo"]]
        if not found:
            return io.BytesIO(xml(None, message="No Data", ask=query))
        page = int(query["page"])
        shift = 0 if query.get("sortNm") == "author" or page == 1 else 40  # 불안정한 쪽 나눔
        shown = found[(page - 1) * 100 - shift:page * 100 - shift]
        bad = self.flaky.get((query["journal"], query["dateFrom"]), 0)
        if bad:  # 같은 논문이 두 번, 다른 하나는 빠진 응답
            self.flaky[(query["journal"], query["dateFrom"])] = bad - 1
            shown = [shown[0], *shown[:-1]]
        return io.BytesIO(xml(len(found), shown, ask=query))


def client(tmp_path, opener, cap=1000) -> kci.KciClient:
    return kci.KciClient(tmp_path / "kci", key="SECRET KEY", interval=0, cap=cap, opener=opener)


def small() -> list[tuple]:
    return rows("가짜학보", 0, 150) + rows("옛이름", 500, 1) + rows("다른옛이름", 501, 1)


def test_small_journal_takes_one_request_and_large_one_is_split(tmp_path):
    fake = FakeKci(rows("가짜학보", 0, 80, 2016) + rows("가짜학보", 100, 70, 2018) + rows("가짜학보", 200, 130, 2019)
                   + rows("옛이름", 500, 30))
    result = kci.fetch(client(tmp_path, fake), JOURNALS)
    assert result["complete"] and result["papers_by_journal"] == {"가짜학보": 280, "옛이름": 30}
    assert sum(q["journal"] == "옛이름" for q in fake.queries) == 1
    assert all(q["page"] == "1" and "sortNm" not in q and q["displayCount"] == "100" for q in fake.queries)
    assert len(kci.fetched(tmp_path / "kci", JOURNALS)) == 310
    for path in (tmp_path / "kci" / "cache").iterdir():
        assert b"SECRET" not in path.read_bytes()
    before = len(fake.queries)
    assert kci.fetch(client(tmp_path, fake), JOURNALS)["requests"] == 0 and len(fake.queries) == before


def test_plan_and_split_have_no_gap_or_overlap():
    def months(intervals):
        return [f"{y}{m:02d}" for a, b in intervals for y in range(int(a[:4]), int(b[:4]) + 1) for m in range(1, 13)
                if a <= f"{y}{m:02d}" <= b]

    every = [f"{y}{m:02d}" for y in range(2015, 2027) for m in range(1, 13)]
    for yearly in ({}, {y: 40 for y in range(2015, 2027)}, {2015: 500, 2020: 91, 2026: 95}, {2026: 10}):
        planned = kci.plan_intervals(yearly, 2015, 2026)
        assert months(planned) == every, yearly
    assert kci.plan_intervals({y: 40 for y in range(2015, 2019)}, 2015, 2018) == [["201501", "201612"], ["201701", "201812"]]
    for first, last in (("201501", "202612"), ("202001", "202012"), ("202001", "202002"), ("202011", "202102")):
        assert months(kci.split(first, last)) == months([[first, last]])


def test_flaky_interval_is_retried_once_then_left_incomplete(tmp_path):
    once = FakeKci(small(), {("옛이름", "201501"): 1})
    once.data += rows("옛이름", 600, 3)
    assert kci.fetch(client(tmp_path, once), JOURNALS[1:])["complete"]
    assert len(once.queries) == 2

    always = FakeKci(small() + rows("옛이름", 600, 3), {("옛이름", "201501"): 9})
    other = tmp_path / "other"
    result = kci.fetch(client(other, always), JOURNALS[1:])
    assert not result["complete"] and "고유 ID" in result["incomplete"]["옛이름"] and len(always.queries) == 2
    with pytest.raises(kci.KciNotFetched):
        kci.fetched(other / "kci", JOURNALS[1:])
    assert kci.fetch(client(other, always), JOURNALS[1:])["requests"] == 0


def test_month_over_100_is_paged_by_author(tmp_path):
    fake = FakeKci(rows("가짜학보", 0, 150, 2020, 5) + rows("가짜학보", 200, 10, 2021))
    result = kci.fetch(client(tmp_path, fake), JOURNALS[:1])
    assert result["complete"] and result["papers"] == 160
    paged = [q for q in fake.queries if q.get("sortNm") == "author"]
    assert [q["page"] for q in paged] == ["1", "2"] and {q["dateFrom"] for q in paged} == {"202005"}


def test_papers_without_month_keep_the_journal_incomplete(tmp_path):
    fake = FakeKci([(900, "가짜학보", 2020, "")] + rows("가짜학보", 0, 150))
    result = kci.fetch(client(tmp_path, fake), JOURNALS[:1])
    assert not result["complete"] and "합 150 != 전체 total 151" in result["incomplete"]["가짜학보"]
    assert "발행월이 빈 것 1편" in result["incomplete"]["가짜학보"]


def test_ignored_month_filter_stops_without_splitting_down(tmp_path):
    fake = FakeKci(rows("가짜학보", 0, 150, 2020))

    def years_only(request, timeout=0):
        url = request.full_url
        for name, month in (("dateFrom", "01"), ("dateTo", "12")):
            value = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))[name]
            url = url.replace(f"{name}={value}", f"{name}={value[:4]}{month}")
        return fake(urllib.request.Request(url))

    yearly = {"0000-0001": {2020: 150}}
    result = kci.fetch(client(tmp_path, years_only), JOURNALS, gate="가짜학보", yearly=yearly)
    assert "기간 조건이 듣지 않는다" in result["stopped"] and result["requests"] <= 6
    assert not any("sortNm" in q for q in fake.queries)


@pytest.mark.parametrize("data", [[], [(1, "다른가짜학보", 2020, "03")]])
def test_zero_match_journals_are_reported_and_fail_the_gate(tmp_path, data):
    fake = FakeKci(data)
    result = kci.fetch(client(tmp_path, fake), JOURNALS)
    assert result["zero_journals"] == ["가짜학보", "옛이름"]
    gated = kci.fetch(client(tmp_path / "g", fake), JOURNALS, gate="가짜학보")
    assert "0편" in gated["stopped"]


def test_gate_stops_before_the_next_journal(tmp_path):
    fake = FakeKci([(901, "가짜학보", 2020, "")] + small())
    result = kci.fetch(client(tmp_path, fake), JOURNALS, gate="가짜학보")
    assert "통과하지 못해" in result["stopped"] and not any(q["journal"] == "옛이름" for q in fake.queries)
    again = kci.fetch(client(tmp_path, fake), JOURNALS, gate="가짜학보")
    assert again["requests"] == 0 and again["stopped"] == result["stopped"]


def test_daily_cap_is_shared_and_resumes_without_resending(tmp_path, monkeypatch):
    fake = FakeKci(small())
    probe = kci.KciClient(tmp_path / "probe", key="k", interval=0, cap=1000, opener=fake)
    probe.search(journal="옛이름", dateFrom="201501", dateTo="201512", page=1, displayCount=10)
    assert client(tmp_path, fake).used_today() == 1  # 다른 폴더의 확인 호출도 센다
    first = kci.fetch(client(tmp_path, fake, cap=3), JOURNALS)
    assert "상한 3회" in first["stopped"] and first["used_today"] == 3 and first["pending"] == 2
    assert first["remaining_requests_estimate"]["total_known"] > 0
    sent = [urllib.parse.urlencode(sorted(q.items())) for q in fake.queries]

    class NextDay(kci.date):
        @classmethod
        def today(cls):
            return cls(2099, 1, 1)

    monkeypatch.setattr(kci, "date", NextDay)
    assert kci.fetch(client(tmp_path, fake), JOURNALS)["complete"]
    later = [urllib.parse.urlencode(sorted(q.items())) for q in fake.queries[len(sent):]]
    assert not set(sent) & set(later) and all(q["dateTo"] < "209901" for q in fake.queries)


def test_earlier_paged_downloads_are_reused(tmp_path):
    fake = FakeKci(rows("가짜학보", 0, 30) + rows("다른가짜학보", 200, 120))  # 겹치는 것은 다른 학술지 논문뿐
    old = client(tmp_path, fake)
    for page in (1, 2):  # 예전 방식: 전체 기간을 쪽으로. 2쪽은 앞과 겹쳐 다른 학술지 논문이 빠진다
        old.search(journal="가짜학보", dateFrom="201501", dateTo="202612", page=page, displayCount=100)
    (tmp_path / "kci" / "state.json").write_text(json.dumps({"base": {"year_from": 2015, "year_to": 2026}}), "utf-8")
    journals = [JOURNALS[0], {"name": "다른가짜학보", "issn": "0000-0003"}]
    result = kci.fetch(client(tmp_path, fake), journals[:1])
    assert result["complete"] and result["requests"] == 0 and result["papers"] == 30
    result = kci.fetch(client(tmp_path, fake), journals)
    assert result["complete"] and result["requests"] == 1  # 전체를 한 번 보고 모아 둔 수와 같아 나누지 않는다


@pytest.mark.parametrize("message", ["사용기간이 종료되었습니다", "필수 요청 파라미터가 없음", "일일 요청 제한을 초과했습니다"])
def test_server_errors_stop_at_once(tmp_path, message):
    sent = []

    def opener(request, timeout=0):
        sent.append(1)
        return io.BytesIO(xml(0, message=message))

    with pytest.raises(kci.KciError, match=message):
        kci.fetch(client(tmp_path, opener), JOURNALS)
    assert len(sent) == 1
    assert kci.parse_search(xml(None, message="No Data")) == (0, [])
    with pytest.raises(kci.KciError, match="total"):
        kci.parse_search(xml(None, [(1, "가짜학보")]))


def test_incremental_update_is_split_and_overrides(tmp_path):
    fake = FakeKci(rows("가짜학보", 0, 150) + rows("옛이름", 500, 2))
    with pytest.raises(kci.KciError, match="전체 받기"):
        kci.fetch(client(tmp_path, fake), JOURNALS, since="20260101")
    kci.fetch(client(tmp_path, fake), JOURNALS)
    fake.updated = {("reg", i): "20260115" for i in range(120)}
    before = len(fake.queries)
    result = kci.fetch(client(tmp_path, fake), JOURNALS, since="20260101", until="20260131")
    new = fake.queries[before:]
    assert result["complete"] and not kci.load_state(tmp_path / "kci")["pending"]
    assert all(q["page"] == "1" for q in new) and {q["journal"] for q in new} == {"가짜학보", "옛이름"}
    assert sum("regDateFrom" in q for q in new) > 2 and len(kci.fetched(tmp_path / "kci", JOURNALS)) == 152


def test_order_lists_every_journal_once():
    data = json.loads(sources.JOURNALS_FILE.read_text("utf-8"))
    assert sorted(data["kci_order"]) == sorted(j["journal_id"] for j in data["catalog"]) and len(data["kci_order"]) == 50
    assert cli.kci_order()[0]["name"] != ""


def test_english_abstract_is_stored_but_not_embedded():
    item = kci.parse_search(xml(1, [(1, "가짜학보")]))[1][0]
    record = kci_to_record(item, "2026-12-28")
    assert record.abstract_english == "made up abstract 1" and "made up" not in embed_text(record)
    assert record.row()["abstract_english"] and "abstract_english" not in PaperRecord(
        paper_id="x", source="openalex", source_id="W1", license="", collected_at="d").row()


def test_same_title_kci_papers_stay_apart_and_openalex_joins():
    item = {**kci.parse_search(xml(1, [(1, "가짜학보")]))[1][0], "title": "서평"}
    twins = [kci_to_record({**item, "article_id": i}, "d") for i in ("ART1", "ART2")]
    openalex = PaperRecord(paper_id="hash:o", title="서평", year=2020, source="openalex", source_id="W1",
                           license="", collected_at="d")
    merged, ids = corpus.merge_records([(twins[0], []), (twins[1], []), (openalex, [])])
    assert [r.source for r in merged] == ["kci", "kci", "openalex"] and ids["W1"] == merged[2].paper_id
    single, joined = corpus.merge_records([(twins[0], []), (openalex, [])])
    assert [r.source for r in single] == ["kci"] and joined["W1"] == single[0].paper_id
    run_dir = corpus.run_dir_for("2026-12-28")
    run_dir.mkdir(parents=True)
    rows = [{"source": "kci", "work": {**item, "article_id": i}} for i in ("ART1", "ART2")]
    (run_dir / "harvest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
    assert corpus.normalize(run_dir, corpus.CorpusConfig())["count"] == 2


def openalex_row() -> dict:
    words = [f"madeup{i}" for i in range(30)]
    return {"source": "openalex", "work": {"id": "https://openalex.org/W1", "title": "made up", "publication_year": 2020,
                                          "abstract_inverted_index": {w: [i] for i, w in enumerate(words)}}}


def test_purge_removes_only_kci(tmp_path, monkeypatch):
    kci.fetch(client(tmp_path, FakeKci(small())), JOURNALS)
    monkeypatch.setattr(sources, "harvest_openalex", lambda *a, **k: [openalex_row()["work"]])
    run_dir = corpus.run_dir_for("2026-12-28")
    cfg = corpus.CorpusConfig(target=1, kci="on", embedder="hash", min_papers=1)
    corpus.run_pipeline(run_dir, cfg, until="upsert_new_collection")
    name = "corpus_2026-12-28"
    found = purge.scan(tmp_path)
    assert found["collections"] == [name] and found["dates"] == ["2026-12-28"] and not found["live_has_kci"]
    with Store(tmp_path) as store:
        store.swap(name)
    with pytest.raises(purge.PurgeRefused):
        purge.purge(tmp_path)
    assert (tmp_path / "kci").exists()
    with Store(tmp_path) as store:
        store.recreate("clean", 4)
        store.swap("clean")
    assert cli.main(["kci-purge"]) == 0 and (tmp_path / "kci").exists()  # 기본은 목록만
    assert cli.main(["kci-purge", "--delete"]) == 0
    assert [p.name for p in (tmp_path / "kci").iterdir()] == ["requests.sqlite"] and not (run_dir / "corpus.jsonl").exists()
    assert [json.loads(x)["source"] for x in (run_dir / "harvest.jsonl").read_text("utf-8").splitlines()] == ["openalex"]
    assert purge.scan(tmp_path)["collections"] == [] and purge.scan(tmp_path)["dates"] == []
    off = corpus.CorpusConfig(target=1, embedder="hash", min_papers=1)
    assert corpus.run_pipeline(run_dir, off, until="quality_gate")["quality_gate"]["count"] == 1


def test_run_never_requests_kci_and_plan_prints_only(monkeypatch, capsys):
    monkeypatch.setenv("KCI_API_KEY", "k")
    monkeypatch.setattr(kci.KciClient, "_reserve", lambda self: pytest.fail("요청하면 안 된다"))
    with pytest.raises(kci.KciNotFetched):
        corpus.harvest(corpus.run_dir_for("2026-12-28"), corpus.CorpusConfig(kci="on"))
    assert cli.main(["kci-fetch"]) == 0
    assert "--run" in capsys.readouterr().err
