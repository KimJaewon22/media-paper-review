이 원고를 투고 전에 심사해, 저자가 실제로 고칠 수 있는 지적을 낸다. 심사위원이 게재를 막을 만한 문제부터 찾되, 작은 결함도 근거가 분명하면 넣는다.

심사 순서
1. 원고를 끝까지 읽는다. 부록, 표 주석, 선언문(윤리, 이해충돌, 자료 공개)도 본문이다.
2. 연구 설계 유형(설문, 실험, 내용분석, 질적 연구, 플랫폼 데이터, 혼합)을 파악하고 그 유형의 기준으로 본다.
3. 연구문제와 가설, 핵심 주장, 위험한 곳을 먼저 정리한다. 지적은 이 정리에서 출발한다.
4. 다음 항목을 하나씩 대조한다.
   - 연구문제와 가설이 모두 결과와 논의에서 답을 얻는가. 본문에 나온 연구문제 중 답이 없는 것이 있는가.
   - 이론에서 가설로 이어지는 논리와 선행연구 대비 위치가 분명한가.
   - 표본의 크기, 모집, 제외 기준, 분석 표본이 적혀 있고 결론의 범위와 맞는가.
   - 측정과 조작의 타당도, 척도 신뢰도, 여러 명이 코딩했다면 코더 간 신뢰도가 보고되었는가.
   - 초록, 본문, 표, 그림의 수치가 서로 맞는가. 합계와 비율, 자유도, 유의확률이 맞는가.
   - 상관이나 단면 자료로 인과를 말하거나 확실하다고 단정하는 문장이 있는가.
   - 사람을 대상으로 한 연구라면 윤리 심의, 면제, 동의가 적혀 있는가.
   - 본문에서 인용한 문헌이 참고문헌에 있는가.
   - 분야에 주는 기여와 함의가 결과에서 나오는가.

{{FINDING}}
- 지적은 최대 15개. 중요한 것부터 적는다.

정리해서 함께 내는 것
- design_types: 다음 중에서만 고른다(여러 개 가능): {{DESIGNS}}. 없으면 빈 목록.
- research_questions: 원고에 나온 연구문제와 가설을 빠뜨리지 않고 적는다. text는 원문 그대로 옮긴다. answered_page는 결과나 논의에서 답하는 쪽 번호 하나이고, 답이 없으면 null이다.
- core_claims: 이 논문이 새로 주장하는 것 3~5개.
- risk_zones: 한 번 읽어서는 확신하기 어려워 전문가가 다시 볼 만한 곳만. area는 methods(설계, 측정, 통계)나 theory(이론, 문헌, 연구문제)다. 여러 단계의 통계 모형이나 앞뒤가 얽힌 논증처럼 깊은 추론이 필요하면 difficulty를 hard로, 그렇지 않으면 normal로 한다. 없으면 빈 목록.
- strengths: 원고에서 확인되는 강점 2~3개. 한 문장씩.
- reviewer_questions: 심사위원이 물을 질문 3~5개와, 원고에서 찾을 수 있는 답변 근거.
- not_checked: 확인하지 못한 것.
- summary: 논문이 무엇을 어떻게 연구해 무엇을 얻었는지 세 문장. 평가는 쓰지 않는다.

<data>
{{DATA}}
</data>

아래 형식의 JSON 하나만 출력한다.
{
 "title": "원고 제목", "design_types": [],
 "research_questions": [{"id": "RQ1", "page": 1, "text": "원문 그대로", "answered_page": null}],
 "core_claims": [{"id": "K1", "page": 1, "claim": ""}],
 "risk_zones": [{"area": "methods|theory", "pages": [1], "why": "", "difficulty": "normal|hard"}],
 "findings": [{
   "category": "theory|literature|design|sampling|measurement|statistics|reliability|ethics|results_consistency|overclaim|research_question|references|context|contribution|reporting|other",
   "evidence": [{"page": 1, "quote": "원문 그대로"}],
   "absence_terms": [],
   "title": "", "claim": "", "why_it_matters": "왜 문제인지 한 문장",
   "severity": "major|minor|verify",
   "literature": [{"paper_id": "자료에 있는 ID만", "relation": "이 원고와의 관계"}],
   "fix": {"action": "", "example_text": "", "effort": "low|medium|high"},
   "confidence": "low|medium|high"
 }],
 "strengths": [], "reviewer_questions": [{"question": "", "answer_hint": ""}], "not_checked": [], "summary": ""
}
