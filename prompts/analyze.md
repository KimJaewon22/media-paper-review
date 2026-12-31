이 원고의 지도를 만든다. 비판은 하지 않는다. 다음 단계의 심사위원들이 어디를 깊게 볼지 정하는 자료다.

- design_types: survey, experiment, content_analysis, qualitative, platform_data 가운데 해당하는 것을 모두 고른다. 없으면 빈 목록.
- research_questions: 원고에 나온 연구문제와 가설을 하나도 빠뜨리지 않고 적는다. 각각에 대해 결과나 논의에서 답하는 쪽을 answered_page에 적고, 답이 없으면 null로 둔다.
- core_claims: 이 논문이 새로 주장하는 것 3~5개. 각 주장마다 선행연구를 찾을 검색 질의를 쓴다. 질의는 제목이 아니라 "변수 → 변수, 방향, 맥락" 꼴의 주장 단위로 쓴다. query_en, query_ko, 그리고 넓힌 예비 질의 fallback_query를 하나씩 쓴다.
- key_numbers: 초록과 본문, 표에 되풀이되는 표본 수, 비율, 주요 통계를 최대 15개 적는다. 같은 양을 가리키는데 쪽마다 값이 다르면 둘 다 적고 mismatch를 true로 한다.
- risk_zones: 검토가 특히 필요한 곳. area는 theory, methods, media 중 하나. 여러 단계의 통계 모형, 복잡한 설계, 앞뒤가 맞지 않는 구간처럼 깊은 추론이 필요하면 difficulty를 hard로 한다. 단순하면 normal.

아래 형식의 JSON 하나만 출력한다.
{
 "title": "", "summary": "세 문장 요약", "design_types": [], "strengths": ["원고에서 확인되는 강점, 최대 3개"],
 "research_questions": [{"id": "RQ1", "page": 1, "text": "", "answered_page": null}],
 "core_claims": [{"id": "K1", "page": 1, "claim": "", "query_en": "", "query_ko": "", "fallback_query": ""}],
 "key_numbers": [{"what": "", "value": "", "pages": [1], "mismatch": false}],
 "risk_zones": [{"area": "methods", "pages": [1], "why": "", "difficulty": "normal|hard"}]
}
