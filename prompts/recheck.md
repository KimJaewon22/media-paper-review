아래는 중요도가 높지만 1차 검증에서 일부만 맞다고 나온 지적이다. 원고를 처음부터 다시 확인해 최종 판정한다. 이번에는 partial로 남길 수 없다.
- supported: 남길 만큼 근거가 있다. corrected_claim에 원고로 뒷받침되는 만큼만 정확하게 쓴다.
- refuted: 원고에 답이 있거나 근거가 모자란다.
- 고치면 최종 추정치나 초록의 수치가 바뀌는 계산 오류는 차이가 작고 결론의 방향이 그대로여도 major다.

<data>
{{DATA}}
</data>

아래 형식의 JSON 하나만 출력한다.
{"verdicts": [{"id": "", "status": "supported|refuted", "severity": "major|minor|verify", "norm_check": "gap|field_norm|out_of_scope", "answer_page": null, "answer_quote": "", "corrected_claim": "", "corrected_title": "", "reason": "한두 문장"}]}
