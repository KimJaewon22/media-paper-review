"""이전 색인을 모두 두고 핵심 국내 학술지를 더하는 수집. 네트워크 없이 돈다."""
import io
import json
import urllib.parse
from collections import Counter

import pytest
from test_corpus import config, isolated, live  # noqa: F401 - isolated는 자동으로 쓰는 고정 장치다

from paper_agent.rag import corpus, sources
from paper_agent.rag.http import PoliteClient

CORE = "1111-1111"


def paper(number, year, title="", korean=False, cited=0, date="", abstract=""):
    words = abstract.split() if abstract else [f"{'단어' if korean else 'word'}{number}" + "x" * 8 for _ in range(20)]
    return {"id": f"https://openalex.org/W{number}", "title": title or f"title {number}", "publication_year": year,
            "publication_date": date or f"{year}-01-01", "cited_by_count": cited,
            "primary_location": {"source": {"display_name": "J", "issn_l": "0000-0000", "issn": ["0000-0000", CORE]}},
            "abstract_inverted_index": {f"{w}_{i}": [i] for i, w in enumerate(words)}, "referenced_works": []}


class Fake:
    def __init__(self, works):
        self.works, self.queries = works, []

    def __call__(self, request, timeout=0):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        self.queries.append(q)
        start = (int(q["page"]) - 1) * sources.PAGE
        return io.BytesIO(json.dumps({"results": self.works[start:start + sources.PAGE]}).encode())


def run(tmp_path, works, per_journal=4, carried=(), carried_date="", held=None, max_requests=20):
    fake = Fake(works)
    client = PoliteClient(folder=tmp_path / "http", opener=fake, interval=0)
    rows = sources.harvest_core(client, [CORE], held or {CORE: len(works)}, "2026-12-24", 2015, per_journal,
                                max_requests, list(carried), carried_date)
    return rows, fake


def numbers(rows):
    return {int(w["id"].rsplit("W", 1)[-1]) for _, w in rows}


def test_thin_years_are_filled_first_and_korean_abstracts_win(tmp_path):
    works = [paper(1, 2025, cited=99), paper(2, 2025, korean=True), paper(3, 2025),
             paper(4, 2022, cited=1), paper(5, 2022, korean=True)]
    carried = [("domestic", paper(10, 2025)), ("domestic", paper(11, 2025)), ("foreign", paper(12, 2001))]
    rows, _ = run(tmp_path, works, per_journal=6, carried=carried)
    assert {10, 11, 12} <= numbers(rows)  # 이전 색인의 논문은 모두 남는다
    assert numbers(rows) - {10, 11, 12} == {2, 4, 5}  # 2022년 두 편이 먼저, 그다음 2025년의 한국어 초록
    assert Counter(region for region, _ in rows) == {"domestic": 5, "foreign": 1}


def test_the_journal_is_found_by_any_issn_and_papers_after_the_last_run_get_in(tmp_path):
    carried = [("domestic", paper(n, 2020)) for n in (1, 2)]
    works = [paper(3, 2020), paper(4, 2026, date="2026-12-20")]
    rows, _ = run(tmp_path, works, per_journal=2, carried=carried, carried_date="2026-12-01")
    assert numbers(rows) == {1, 2, 4}


def test_non_papers_and_repeats_are_dropped(tmp_path):
    same = "a sufficiently long abstract " * 6
    works = [paper(1, 2020, title="편집자의 글"), paper(2, 2020, title="Correction to: a study"),
             paper(3, 2020, title="Correction of misinformation on social media"),
             paper(4, 2020, title="Editorial slant in newspapers"), paper(5, 2020, title="Editorial"),
             paper(6, 2020, abstract="목차 " + same), paper(7, 2020, abstract=same), paper(8, 2020, abstract=same),
             paper(9, 2020, title="Title 3")]
    rows, _ = run(tmp_path, works, per_journal=20)
    assert numbers(rows) == {3, 4, 7, 9}


def test_every_page_is_read_and_the_cap_stops_before_asking(tmp_path):
    works = [paper(n, 2020) for n in range(150)]
    rows, fake = run(tmp_path, works, per_journal=200)
    assert len(rows) == 150 and [q["page"] for q in fake.queries] == ["1", "2"]
    with pytest.raises(RuntimeError, match="수집하지 않았습니다"):
        run(tmp_path / "b", works, held={CORE: 5000}, max_requests=3)


def test_latest_carries_the_previous_run(tmp_path):
    corpus.run_pipeline(corpus.run_dir_for("2026-12-01"), config(target=24), until="harvest")
    folder = corpus.run_dir_for("2026-12-08")
    assert corpus.carry_date(folder, config(carry_from="latest")) == "2026-12-01"
    assert corpus.carry_date(corpus.run_dir_for("2026-11-01"), config(carry_from="latest")) is None
    assert len(corpus.carried_rows(folder, "2026-12-01")) == 24


def test_a_shrunken_index_is_not_swapped_in_without_approval(tmp_path):
    corpus.run_pipeline(corpus.run_dir_for("2026-12-01"), config())
    folder = corpus.run_dir_for("2026-12-08")
    corpus.run_pipeline(folder, config(target=24), until="shared_index_check")
    with pytest.raises(corpus.SwapRefused, match="승인 기록이 필요"):
        corpus.swap_alias(folder, config())
    assert live(tmp_path) == "corpus_2026-12-01"
