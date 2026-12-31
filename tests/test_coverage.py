"""학술지별 수록과 초록 보유율. 0편인 곳을 빠뜨리지 않고 이유를 나눈다."""
from paper_agent.rag import sources

JOURNALS = [{"name": "가", "issn": "1111-1111"}, {"name": "나", "issn": "2222-2222"}, {"name": "다", "issn": "3333-3333"},
            {"name": "라", "issn": "4444-4444"}]


class Client:
    def __init__(self):
        self.calls = []

    def get(self, url, params):
        self.calls.append((url, params))
        if url == sources.SOURCES_URL:
            return {"results": [
                {"display_name": "Ga Journal", "issn": ["1111-1111"], "issn_l": "1111-1111", "works_count": 9},
                {"display_name": "Na Journal", "issn": ["2222-2222", "2222-000X"], "issn_l": "2222-000X", "works_count": 5},
                {"display_name": "Other", "issn": ["4444-4444"], "issn_l": "4444-4444", "works_count": 0}]}
        if "1111-1111" not in params["filter"]:
            return {"group_by": []}
        n = 3 if "has_abstract" in params["filter"] else 4
        return {"group_by": [{"key": "2020", "count": n}, {"key": "2021", "count": n}]}


def test_summary_keeps_empty_journals_and_says_why():
    client = Client()
    rows = sources.coverage(client, JOURNALS, 2015, 2026)
    table = sources.coverage_summary(JOURNALS, rows, sources.registered_sources(client, JOURNALS))
    assert len(client.calls) == 2 * len(JOURNALS) + 1
    assert table[0] == {"journal": "가", "issn": "1111-1111", "works": 8, "with_abstract": 6, "abstract_rate": 0.75,
                        "openalex_name": "Ga Journal", "status": "있음"}
    assert [t["status"] for t in table[1:]] == ["기간 안에 0편", "ISSN이 OpenAlex에 없음", "등록만 되고 논문 0편"]
