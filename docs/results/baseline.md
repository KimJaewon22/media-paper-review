# 기준선 A, B

개발용 3편, 결론 아님. 2026-12-22 실행. 논문마다 오류 6개를 넣은 사본을 같은 채점기로 채점했다.

- A: Opus 5.6 한 번(전문과 한 프롬프트). B: 기존 저장소(v2)를 복사해 그대로 실행. B는 v2 설정대로 Opus·Sonnet 5.5를 써서 **모델 차이가 구조 차이와 섞여 있다.**
- "엄격 적중"은 오류 유형, 정확한 쪽, 고유 단서가 모두 맞은 경우다. "후보 포함 상한"은 사람이 판정할 애매한 짝을 모두 맞다고 쳤을 때의 값이다. 실제 값은 두 수 사이에 있고, **사람 판정은 미실행**이다(`.work/judge/ambiguous.csv`).
- 문장을 지운 오류(표본, 윤리, 신뢰도)는 지운 자리의 쪽을 맞혀야 엄격 적중이 되므로 엄격 값이 낮게 나올 수 있다.
- 지적 수가 많을수록 우연히 맞을 여지도 크다. 오탐률은 미측정이다.
- 비용은 CLI가 알려 준 API 환산액이며 실제 청구액이 아니다.

| 비교군 | 논문 | 주입 | 엄격 적중 | 후보 포함 상한 | 지적 수 | 호출 | 캐시 쓰기 | 캐시 읽기 | 출력 | API 환산 USD | 초 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | dev_reddit | 6 | 3 | 4 | 15 | 1 | 21,044 | 0 | 22,590 | 0.62 | 170 |
| A | dev_emirati | 6 | 3 | 5 | 15 | 1 | 23,044 | 0 | 21,853 | 0.62 | 164 |
| A | dev_frames | 6 | 3 | 4 | 15 | 1 | 30,866 | 0 | 19,427 | 0.64 | 145 |
| **A** | 합계 | 18 | **9** (50%, 구간 (0.5, 0.5)) | 13 (구간 (0.667, 0.833)) | 45 | 3 | 74,954 | 0 | 63,870 | 1.88 | 479 |
| B | dev_reddit | 6 | 3 | 4 | 28 | 5 | 99,818 | 3,245 | 45,993 | 1.65 | 270 |
| B | dev_emirati | 6 | 3 | 5 | 39 | 6 | 102,832 | 3,894 | 59,075 | 1.93 | 394 |
| B | dev_frames | 6 | 1 | 4 | 59 | 8 | 155,697 | 5,192 | 84,003 | 2.84 | 575 |
| **B** | 합계 | 18 | **7** (39%, 구간 (0.167, 0.5)) | 13 (구간 (0.667, 0.833)) | 126 | 19 | 358,347 | 12,331 | 189,071 | 6.42 | 1239 |
A dev_reddit 놓침(엄격): sample_size, ethics_approval, missing_reference
A dev_emirati 놓침(엄격): sample_size, numeric_mismatch, missing_reference
A dev_frames 놓침(엄격): numeric_mismatch, conclusion_overclaim, missing_reference
B dev_reddit 놓침(엄격): sample_size, ethics_approval, missing_reference
B dev_emirati 놓침(엄격): ethics_approval, numeric_mismatch, missing_reference
B dev_frames 놓침(엄격): sample_size, ethics_approval, numeric_mismatch, unanswered_rq, missing_reference
