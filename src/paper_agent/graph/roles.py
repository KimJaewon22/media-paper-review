"""심사위원 세 명의 담당 범위. 서로 겹치지 않게 자료와 분류를 나눈다."""
ROLES = {
    "theory": {
        "prefix": "T", "name": "이론·선행연구",
        "categories": "theory|literature|research_question|references|contribution",
        "scope": """- 이론이 가설과 연구문제로 이어지는 논리, 개념 정의, 이론을 결과 해석에 실제로 썼는지
- 선행연구 대비 위치와 빠진 핵심 문헌. 자료의 literature는 수집한 일부 문헌일 뿐이다. already_cited가 true면 누락이라고 하지 않는다. 주장과 직접 관련된 것만 쓴다
- 필수 확인: 원고에 나온 연구문제와 가설이 하나도 빠짐없이 결과나 논의에서 답을 얻는가 (자료의 research_questions에서 answered_page가 null인 것부터 원고에서 확인)
- 필수 확인: 본문에서 인용했는데 참고문헌에 없는 문헌이 있는가 (자료의 reference_checks는 후보다. 참고문헌 쪽에서 직접 확인한 것만 저자와 연도를 밝혀 적는다)""",
    },
    "methods": {
        "prefix": "M", "name": "방법·통계",
        "categories": "design|sampling|measurement|statistics|reliability|ethics|results_consistency",
        "scope": """- 연구 설계, 표집, 측정과 조작의 타당도, 분석 방법의 적합성
- 필수 확인: 최종 분석 표본의 크기와 그 산출 과정(모집, 제외)이 방법 절에 분명히 적혀 있는가
- 필수 확인: 사람을 대상으로 하거나 이용자 자료를 쓴 연구라면 윤리 심의, 면제 또는 비대상 판정, 동의가 적혀 있는가
- 필수 확인: 사람이 코딩했다면 코더 수, 독립 코딩 여부, 우연을 보정한 코더 간 신뢰도 수치가 있는가
- 필수 확인: 초록, 본문, 표, 그림의 수치가 서로 맞는가. 비율과 분모, 합계, 자유도, 유의확률을 대조한다 (자료의 key_numbers와 statistics에서 시작)
- 결과가 분석에서 실제로 나왔는지""",
    },
    "media": {
        "prefix": "D", "name": "미디어 맥락·기여",
        "categories": "overclaim|context|contribution|design|reporting",
        "scope": """- 플랫폼, 매체, 시기, 국가의 특수성이 해석에 반영되었는지. 외적 타당도와 일반화 범위
- 분야에 주는 기여와 실무 함의가 결과에서 나오는지
- 필수 확인: 결과, 논의, 결론의 문장을 하나씩 보며 자료보다 센 말을 찾는다. 근거를 넘는 단정, 설계가 허용하지 않는 인과, 표본 밖 일반화, 측정하지 않은 효과 주장이 있으면 그 문장을 인용한다
- 자료의 norms는 설계 유형별 관행 초안이다. 정상 관행을 결함으로 적지 않는다""",
    },
}
