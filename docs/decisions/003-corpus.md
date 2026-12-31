# 003. 문헌 코퍼스 구현 (2026-12-22)

상태: 코드와 단위 시험까지. 실제 OpenAlex·KCI 조회, 모델 임베딩, 실제 적재, 컨테이너 실행은 **미실행**.

## 정한 것
- 표본은 인용이 연결되게 뽑는다. 해외 시드 학술지에서 인용 많은 논문(목표의 1/4)을 받고, 시드가 많이 공유하는 참고문헌부터 50개씩 묶어 받는다. 인용 많은 쪽으로 치우친 표본이라 검색 품질의 일반화에 쓰지 않는다.
- 발행일 상한은 run_date. 원본 응답은 `run_dir/raw/`, 요청 장부(누계 300회)는 날짜와 무관하게 하나다. `http.py`는 고치지 않았다.
- 병합: DOI, 없으면 정규화 제목·연도(KCI 영문 제목 포함). DOI가 서로 다르면 합치지 않는다. KCI 우선. 코퍼스 안 참고문헌은 `paper_id`로 바꿔 저장한다.
- 벡터는 `vectors_<임베더>.npy`와 ids·본문 해시를 담은 `.json`. 모델·접두어·해시가 같은 행만 재사용한다(Colab 반입도 같은 경로).
- 회귀: 새 컬렉션과 기존 alias를 **둘 다에 있는 논문**의 같은 질의·정답으로 비교한다. 0.02 넘게 떨어지거나 공통 질의가 없으면 실패. 질의는 최대 200개. 빠진 논문은 이 비교에 안 잡히므로 최소 편수 검사에 맡긴다.
- 서비스 중인 컬렉션은 지우지 않는다. 같은 날짜에 내용이 달라지면 `corpus_<날짜>_<해시>`를 만든다. 과거 날짜 실행은 최신 alias를 덮지 않는다.
- Qdrant 로컬 모드는 alias를 디스크에 유지한다(프로세스를 나눠 확인, qdrant-client 1.21.0). 포인터 파일은 만들지 않았다.
- 옛 컬렉션은 자동으로 지우지 않는다.

## KCI Open API

출처: [목록](https://www.kci.go.kr/kciportal/po/openapi/openApiList.kci), [상세](https://www.kci.go.kr/kciportal/po/openapi/openDataView.kci?datasetBean.dtstSeqNo=1) (번호 1, 2, 21).

| 확인함 | 내용 |
|---|---|
| 주소 | `https://open.kci.go.kr/po/openapi/openApiSearch.kci` (상세 페이지의 샘플 URL 스크립트) |
| apiCode | articleSearch, referenceSearch, articleDetail, citation, citationDetail |
| articleSearch 필수 | key, apiCode, **title** |
| 선택 | author, journal, doi, institution, affiliation, keyword, abstract, dateFrom/dateTo(YYYYMM), page, displayCount(최대 100) 등 |
| 초록 | articleSearch와 articleDetail 응답에 original/english 제공 |
| 참고문헌 | referenceSearch 있음. 응답은 "참고문헌 원형"과 `article-id`로만 설명 |

| UNVERIFIED | 내용 |
|---|---|
| 하루 호출 한도 | 문서에 없음. data.go.kr의 5,000회는 별도의 인용지수 서비스(15084727) 것 |
| 이용 조건 | 상세 페이지의 저작자표시·비영리 문구는 HTML 주석 안에 있어 확정할 수 없음. 레코드의 license는 `UNVERIFIED` |
| XML 루트, 샘플, 오류 형식 | 문서 샘플이 비어 있음. `record`를 위치와 무관하게 찾고, record도 total도 없으면 오류로 본다 |
| title 없이 학술지 전체 조회 | 안 되는 것으로 보고, 넓은 제목어 6개로 훑는다. **누락이 있다** |
| 초록 검색 파라미터 | 표는 `abstract`, 스크립트는 `abs`. 쓰지 않음 |
| 참고문헌 구조 | `article-id`의 뜻이 모호해 수집하지 않음 |
| ISSN | 검색 응답 명세에 없음(상세에만). 조회한 학술지의 카탈로그 ISSN을 붙인다 |
| 활용가이드 PDF | 읽지 못함 |

시험 XML(`tests/fixtures/kci_*.xml`)은 명세의 요소 이름으로 만든 가짜이며 루트 이름은 임의다. 키를 받으면 1회 호출해 구조부터 확인한다.

## 남은 것
- 학술지별 초록 보유율: `coverage` 명령 미실행. KCI는 전체 나열이 확인되지 않아 세는 기능이 없다.
- 100편 속도·메모리: `benchmark` 미실행(모델 없음).
- 요청 장부 상한 300회는 누계라 주간 실행을 계속하면 언젠가 막힌다. 상한 정책은 사람이 정한다. → **2026-12-23에 사용자가 OpenAlex를 하루 500회로 바꿨다.**
  - 하루는 이 PC의 자정에 바뀐다. OpenAlex의 무료 한도는 다른 시각에 채워지므로 따로 본다.
  - 응답 머리글(`X-RateLimit-Remaining-USD` ÷ `X-RateLimit-Limit-USD`)을 장부에 적고, 20% 아래면 다시 채워질 때까지 새 요청을 보내지 않는다. 이미 받은 답은 쓴다. 머리글이 없으면 이 정지는 걸리지 않고 하루 500회만 막는다.
  - Crossref는 바꾸라는 말이 없어 누계 300회를 그대로 둔다(지금까지 0회).
