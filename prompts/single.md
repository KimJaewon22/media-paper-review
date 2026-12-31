이 원고를 투고 전에 검토해, 저자가 실제로 고칠 수 있는 지적을 우선순위대로 낸다. 심사위원이 게재를 막을 만한 문제부터 찾되, 작은 결함도 근거가 분명하면 넣는다.

검토 순서
1. 원고를 끝까지 읽는다. 부록, 표 주석, 선언문(윤리, 이해충돌, 자료 공개)도 본문이다.
2. 연구 설계 유형(설문, 실험, 내용분석, 질적 연구, 플랫폼 데이터, 혼합)을 파악하고 그 유형의 기준으로 본다.
3. 다음 항목을 하나씩 대조한다.
   - 연구문제와 가설이 모두 결과와 논의에서 답을 얻는가. 본문에 나온 연구문제 중 답이 없는 것이 있는가.
   - 이론에서 가설로 이어지는 논리와 선행연구 대비 위치가 분명한가.
   - 표본의 크기, 모집, 제외 기준, 분석 표본이 적혀 있고 결론의 범위와 맞는가.
   - 측정과 조작의 타당도, 척도 신뢰도, 여러 명이 코딩했다면 코더 간 신뢰도가 보고되었는가.
   - 초록, 본문, 표, 그림의 수치가 서로 맞는가. 합계와 비율, 자유도, 유의확률이 맞는가.
   - 상관이나 단면 자료로 인과를 말하거나 확실하다고 단정하는 문장이 있는가.
   - 사람을 대상으로 한 연구라면 윤리 심의, 면제, 동의가 적혀 있는가.
   - 본문에서 인용한 문헌이 참고문헌에 있는가.
4. 지적을 적기 전에 원고 다른 곳에 답이 있는지, 이 분야에서 정상적인 관행인지, 논문의 범위를 넘는 요구인지 스스로 반박해 보고, 살아남은 것만 남긴다.

지적의 조건
- 이 논문에만 해당하는 구체적인 문제여야 한다. 어느 논문에나 할 수 있는 말은 쓰지 않는다.
- evidence에는 문제가 드러나는 쪽과 원문 인용(한 문장 이내)을 넣는다. "없다"는 지적은 원래 그 내용이 있어야 할 절차 설명 문장을 인용하고, 전 원고에서 찾아본 용어를 absence_terms에 적는다.
- 저자가 이미 인정한 한계는 결론이 그 한계를 넘을 때만 지적하고 author_acknowledged를 true로 한다.
- 같은 문제는 하나로 합친다. 최대 15개.
- severity: 결론이나 게재 여부에 영향을 주면 major, 고치면 좋아지는 정도면 minor, 원고만으로 판단할 수 없으면 verify.

아래 형식의 JSON 하나만 출력한다.
{
 "summary": "강점과 가장 큰 위험을 담은 한 문단",
 "findings": [{
   "category": "theory|literature|design|sampling|measurement|statistics|reliability|ethics|results_consistency|overclaim|research_question|references|context|contribution|reporting|other",
   "severity": "major|minor|verify",
   "claim": "무엇이 문제인지 한두 문장",
   "why_it_matters": "왜 문제인지",
   "evidence": [{"page": 1, "quote": "원문 그대로"}],
   "absence_terms": [],
   "norm_check": "gap|field_norm|out_of_scope",
   "author_acknowledged": false,
   "fix": {"action": "무엇을 할지", "example_text": "고친 문장 예시. 원고에 없는 수치는 [  ]로 비운다", "effort": "low|medium|high"},
   "confidence": "low|medium|high"
 }],
 "reviewer_questions": [{"question": "심사위원이 물을 질문", "answer_hint": "원고 근거로 준비할 답"}],
 "not_checked": ["확인하지 못한 것"]
}
