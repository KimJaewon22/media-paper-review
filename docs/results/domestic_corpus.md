# 국내 논문 늘리기 (1부, 2026-12-24)

상태: **2026-12-24에 사람의 승인을 받아 앱의 색인을 `corpus_2026-12-24`(5,358편)로 교체했다.** 아래 본문은 교체 전에 쓴 것이라 "교체하지 않았다", "3,000편 색인을 그대로 쓴다"는 말은 그때 상태다. 되돌리려면 `uv run python -m paper_agent.rag.cli rollback --date 2026-12-24`를 쓴다([결정 기록 007](../decisions/007-balanced-corpus.md)).
앱·평가용 LLM 호출 0회. KCI 호출 0회. 작업 폴더는 `media-paper-agent-rag`, 브랜치 `domestic-corpus`.

## 1. 추천: 3.4절의 질문 5개를 직접 본 뒤 교체한다
BM25 비중을 0.25로 바꾼 뒤(3.7절) 다시 잰 값이다. 비중을 바꾼 뒤에도 방향은 같다. 질문을 고른 기준에 따라 갈린다.

| 상위 10편의 실제 인용 문헌 수(결합) | 3,000편 → 5,358편 | 질문을 고른 기준 |
|---|---|---|
| 국내 논문, 공통 논문을 3편 이상 인용 (83개) | 0.783 → 0.747, 차이 불확실 | 이전 색인에 유리 |
| 한국어 초록, 같은 기준 (126개) | 0.77 → 0.754, 차이 불확실 | 이전 색인에 유리 |
| 해외 논문, 같은 기준 (200개) | 1.42 → 1.325, 감소 | 이전 색인에 유리 |
| 국내 논문, 새 색인의 논문을 3편 이상 인용 (200개) | 0.675 → 0.91, 증가 | 새 색인에 유리 |
| 한국어 초록, 같은 기준 (200개) | 0.645 → 0.86, 증가 | 새 색인에 유리 |

- **교체 쪽 근거:** 새 색인 기준으로 고른 국내·한국어 질의는 분명히 올랐고, 이전 색인 기준으로 고른 국내·한국어 질의의 감소는 작고 구간이 0을 걸친다. 국내 원고를 주로 본다면 교체가 낫다고 본다.
- **주의할 근거:** 해외 논문의 인용을 찾는 질의는 감소했다(새 색인 기준의 해외 질의는 재지 않았다). 3.2절의 전체 후보 Recall@10도 내려갔다. 한국어 질문 품질은 미측정이다.
- 교체하려면 사람의 승인이 필요하다. 편수가 약 79% 늘었고, 색인 점검의 전체 후보 Recall@10이 0.188에서 0.166으로 0.02 넘게 떨어졌다(이 점검은 dense만 쓰므로 BM25 비중과 무관하다). **교체도 승인 기록도 하지 않았다.**

## 2. 무엇을 넣었나
| | 이전 (12-23) | 새 (12-24) |
|---|---:|---:|
| 전체 | 3,000 | 5,358 |
| 국내 / 해외 | 2,000 / 1,000 | 4,358 / 1,000 |
| 국내 2021 / 2022 / 2023년 | 107 / 84 / 99 | 322 / 303 / 346 |
| 국내 한국어 초록 / 영어 초록 | 1,038 / 962 | 2,428 / 1,930 |

- 이전 색인의 논문은 4편을 빼고 모두 남겼다. 4편은 초록이 같은 중복 등록이다(3편은 국문·영문 제목, 1편은 국문 제목의 표기 차이). 해외 1,000편은 그대로다.
- 핵심 학술지 20종만 초록 있는 논문을 전부 받아 학술지당 최대 200편까지 채웠다. 연도가 적은 쪽부터, 같은 연도에서는 한국어 초록, 인용 많은 순으로 골랐다.
- 초록이 아닌 글(편집자의 글, 목차, 정정 등)과 제목·초록이 같은 중복을 거른다. 언어 표시는 제목을 빼고 초록만으로 판정한다(임베딩하는 글은 바꾸지 않았다).
- 20종은 언론·방송·커뮤니케이션·광고·PR 학술지 가운데 골랐다. 콘텐츠·디지털콘텐츠·엔터테인먼트·게임·만화애니메이션·문화산업처럼 범위가 넓은 곳은 늘리지 않았다. 광고학연구는 초록이 있는 논문이 31편뿐이다. 언론과 법, 미디어·젠더&문화 등은 20종 상한 때문에 이전 편수를 유지했다. 이 선정은 작업자의 판단이다.
- 핵심 여부와 무관하게 ISSN은 OpenAlex의 모든 ISSN으로 대조한다. 한국언론학보, PR연구, 영상기술연구, 지역과 커뮤니케이션은 대표 ISSN이 목록과 달랐다.

### 학술지별 편수
`초록 있음`은 `coverage`가 센 값(2015년 이후, 글 종류 구분 없음)이라 실제로 받는 편수보다 많을 수 있다.

| 학술지 | 핵심 | 초록 있음 | 이전 | 새 | 새 색인의 한국어 초록 |
|---|:---:|---:|---:|---:|---:|
| 언론과학연구 | ○ | 312 | 43 | 200 | 30 |
| PR연구 (구 홍보학연구) | ○ | 253 | 43 | 200 | 197 |
| 광고연구 | ○ | 265 | 43 | 200 | 87 |
| 한국광고홍보학보 | ○ | 357 | 43 | 200 | 87 |
| 한국언론학보 | ○ | 506 | 43 | 200 | 102 |
| 광고PR실학연구 | ○ | 330 | 43 | 200 | 199 |
| 커뮤니케이션학 연구 | ○ | 327 | 43 | 200 | 45 |
| 한국언론정보학보 | ○ | 465 | 43 | 200 | 116 |
| 언론정보연구 | ○ | 194 | 43 | 193 | 190 |
| 정보사회와 미디어 | ○ | 186 | 43 | 185 | 123 |
| 한국방송학보 | ○ | 168 | 43 | 168 | 56 |
| 정치커뮤니케이션연구 | ○ | 208 | 42 | 163 | 162 |
| 미디어 경제와 문화 | ○ | 159 | 43 | 159 | 45 |
| 사이버커뮤니케이션학보 | ○ | 141 | 43 | 140 | 45 |
| 한국소통학보 | ○ | 177 | 42 | 137 | 128 |
| 방송과 커뮤니케이션 | ○ | 129 | 42 | 129 | 93 |
| 커뮤니케이션 이론 | ○ | 123 | 42 | 123 | 31 |
| 언론과 사회 | ○ | 101 | 42 | 100 | 27 |
| 헬스커뮤니케이션연구 | ○ | 66 | 42 | 66 | 48 |
| 방송통신연구 | ○ | 50 | 42 | 50 | 15 |
| The Asian Journal for Public Opinion Research |  | 153 | 43 | 43 | 0 |
| 문화정책논총 |  | 231 | 43 | 43 | 15 |
| Asian Communication Research |  | 167 | 43 | 43 | 0 |
| 한국엔터테인먼트산업학회논문지 |  | 2786 | 43 | 43 | 18 |
| 한국출판학연구 |  | 213 | 43 | 43 | 4 |
| 정보화정책 |  | 213 | 43 | 43 | 41 |
| 영상기술연구 |  | 242 | 43 | 43 | 9 |
| 문화산업연구 |  | 825 | 43 | 43 | 19 |
| 문화경제연구 |  | 179 | 43 | 43 | 3 |
| 미디어, 젠더 & 문화 |  | 222 | 43 | 43 | 21 |
| 애니메이션연구 |  | 510 | 43 | 43 | 19 |
| 한국콘텐츠학회 논문지 |  | 8590 | 43 | 43 | 18 |
| 콘텐츠와산업 |  | 635 | 43 | 43 | 42 |
| 만화애니메이션연구 |  | 787 | 43 | 43 | 19 |
| 한국게임학회 논문지 |  | 833 | 43 | 43 | 16 |
| 디지털콘텐츠학회논문지 |  | 2909 | 43 | 43 | 4 |
| 영상문화 |  | 145 | 42 | 42 | 42 |
| OOH광고학연구 |  | 81 | 42 | 42 | 41 |
| 트랜스- |  | 60 | 42 | 42 | 38 |
| 만화웹툰연구 |  | 52 | 42 | 42 | 42 |
| 언론과 법 |  | 155 | 42 | 42 | 25 |
| 문화콘텐츠연구 |  | 223 | 42 | 42 | 41 |
| 정보통신정책연구 |  | 108 | 42 | 42 | 0 |
| 지역과 커뮤니케이션 |  | 139 | 42 | 42 | 12 |
| 방송문화연구 |  | 90 | 42 | 40 | 40 |
| 미디어와 인격권 |  | 32 | 32 | 32 | 32 |
| 광고학연구 |  | 31 | 31 | 31 | 25 |
| 미디어융합연구 |  | 18 | 18 | 18 | 16 |

## 3. 검색 비교
LLM 0회. 다시 돌리기: `uv run python -m evals.index_compare --dates 2026-12-22 2026-12-23 2026-12-24`.
정답은 자동 정답(논문이 인용한 논문)이며 사람 판정이 아니다. 결합은 앱의 방식(dense 50 + BM25 50의 RRF, BM25 비중 0.25)이다.

### 3.1 공통 논문만 후보
세 색인의 값이 모두 같다. 벡터를 그대로 다시 썼으므로 당연한 결과이며, **품질이 유지됐다는 근거가 아니다.**

### 3.2 정답을 공통 논문으로 고정, 후보는 색인 전체
새로 들어온 논문은 실제로 인용됐어도 오답으로 세므로 편수가 늘면 내려가기 쉽다. `차이`는 첫 색인 대비 Recall@10 차이의 95% 구간이다.

**397 공통: 해외 인용** (질의 185개, 공통 396편)

| 색인 | 후보 | 결합 R@10 / MRR | 차이 | dense R@10 / MRR |
|---|---|---|---|---|
| 397 | 공통 논문만 | 0.37 / 0.598 | [0.0, 0.0] | 0.361 / 0.562 |
| 397 | 색인 전체 | 0.37 / 0.598 | [-0.003, 0.002] | 0.36 / 0.562 |
| 3,000 | 공통 논문만 | 0.37 / 0.598 | [0.0, 0.0] | 0.361 / 0.562 |
| 3,000 | 색인 전체 | 0.264 / 0.475 | [-0.126, -0.086] | 0.255 / 0.45 |
| 5,358 | 공통 논문만 | 0.37 / 0.598 | [0.0, 0.0] | 0.361 / 0.562 |
| 5,358 | 색인 전체 | 0.247 / 0.46 | [-0.145, -0.103] | 0.231 / 0.437 |

**3,000 공통: 국내 논문의 인용** (질의 83개, 공통 2,996편)

| 색인 | 후보 | 결합 R@10 / MRR | 차이 | dense R@10 / MRR |
|---|---|---|---|---|
| 3,000 | 공통 논문만 | 0.178 / 0.293 | [0.0, 0.0] | 0.21 / 0.31 |
| 3,000 | 색인 전체 | 0.178 / 0.293 | [0.0, 0.0] | 0.21 / 0.31 |
| 5,358 | 공통 논문만 | 0.178 / 0.293 | [0.0, 0.0] | 0.21 / 0.31 |
| 5,358 | 색인 전체 | 0.149 / 0.242 | [-0.049, -0.011] | 0.16 / 0.236 |

**3,000 공통: 해외 논문의 인용** (질의 200개, 공통 2,996편)

| 색인 | 후보 | 결합 R@10 / MRR | 차이 | dense R@10 / MRR |
|---|---|---|---|---|
| 3,000 | 공통 논문만 | 0.199 / 0.389 | [0.0, 0.0] | 0.192 / 0.366 |
| 3,000 | 색인 전체 | 0.199 / 0.389 | [0.0, 0.0] | 0.192 / 0.366 |
| 5,358 | 공통 논문만 | 0.199 / 0.389 | [0.0, 0.0] | 0.192 / 0.366 |
| 5,358 | 색인 전체 | 0.188 / 0.376 | [-0.02, -0.002] | 0.173 / 0.351 |

**3,000 공통: 한국어 초록의 인용** (질의 126개, 공통 2,996편)

| 색인 | 후보 | 결합 R@10 / MRR | 차이 | dense R@10 / MRR |
|---|---|---|---|---|
| 3,000 | 공통 논문만 | 0.177 / 0.305 | [0.0, 0.0] | 0.211 / 0.326 |
| 3,000 | 색인 전체 | 0.177 / 0.305 | [0.0, 0.0] | 0.211 / 0.326 |
| 5,358 | 공통 논문만 | 0.177 / 0.305 | [0.0, 0.0] | 0.211 / 0.326 |
| 5,358 | 색인 전체 | 0.131 / 0.209 | [-0.066, -0.029] | 0.142 / 0.218 |

### 3.3 상위 10편에 든 실제 인용 문헌 수
정답에 새로 들어온 논문도 넣었다. **3.2의 결과를 본 뒤 추가한 지표다.** 질의당 평균(합계).

처음에는 3.2의 질문(공통 논문을 3편 이상 인용)을 그대로 썼다. 이 선정은 새 논문을 주로 인용하는 질문을 빼서 이전 색인에 유리하다. 실제로 국내 83개 질문의 정답 461편 중 새 논문은 65편뿐인데, 새 색인 기준으로 고른 국내 질문 280개에서는 1,508편 중 403편이다. 그래서 `새 색인 기준` 두 묶음(해시 순 200개씩)을 더 쟀다. 이쪽은 이전 색인에 없는 정답이 있으므로 새 색인에 유리하다.

| 질의 | 색인 | 결합 | 차이 95% | dense | 차이 95% |
|---|---|---|---|---|---|
| 국내 논문 83개 | 3,000 | 0.783 (65) | [0.0, 0.0] | 0.928 (77) | [0.0, 0.0] |
| 국내 논문 83개 | 5,358 | 0.747 (62) | [-0.133, 0.06] | 0.807 (67) | [-0.253, 0.012] |
| 해외 논문 200개 | 3,000 | 1.42 (284) | [0.0, 0.0] | 1.405 (281) | [0.0, 0.0] |
| 해외 논문 200개 | 5,358 | 1.325 (265) | [-0.15, -0.04] | 1.28 (256) | [-0.175, -0.08] |
| 한국어 초록 126개 | 3,000 | 0.77 (97) | [0.0, 0.0] | 0.913 (115) | [0.0, 0.0] |
| 한국어 초록 126개 | 5,358 | 0.754 (95) | [-0.127, 0.095] | 0.849 (107) | [-0.214, 0.071] |
| 국내 논문(새 색인 기준) 200개 | 3,000 | 0.675 (135) | [0.0, 0.0] | 0.745 (149) | [0.0, 0.0] |
| 국내 논문(새 색인 기준) 200개 | 5,358 | 0.91 (182) | [0.125, 0.35] | 0.885 (177) | [0.025, 0.255] |
| 한국어 초록(새 색인 기준) 200개 | 3,000 | 0.645 (129) | [0.0, 0.0] | 0.725 (145) | [0.0, 0.0] |
| 한국어 초록(새 색인 기준) 200개 | 5,358 | 0.86 (172) | [0.1, 0.335] | 0.9 (180) | [0.055, 0.3] |

- `한국어 초록` 질의는 한국어 논문이 인용한 논문을 찾는 자동 시험이다. 사람이 만든 한국어 질문이 아니다.
- 결합은 BM25 비중 0.25다(3.7절). 1:1이던 때의 결합 값은 국내 논문 83개 0.663 → 0.614, 해외 200개 1.335 → 1.25, 한국어 초록 126개 0.643 → 0.643, 새 색인 기준 국내 0.59 → 0.79, 새 색인 기준 한국어 초록 0.545 → 0.755였다.
- 한국어 초록 묶음은 비중을 낮춘 뒤에도 결합이 dense 단독보다 낮다.

### 3.4 질문 5개의 상위 10편 (앱의 결합 순위)
앞의 셋은 `ko_queries.csv`의 예시 줄이고 뒤의 둘은 작업자가 개발용 원고의 주제로 지었다. 점수는 유사도이며 **×는 하한 0.55 미만이라 앱에서는 버린다.** 순서는 검색 순위라 점수순이 아니다. 관련성 판정은 적지 않았다.

**알고리즘 추천 뉴스를 많이 이용할수록 언론에 대한 신뢰가 높아지는가**

| # | 3,000편 | 5,358편 |
|---:|---|---|
| 1 | Digital News Algorithm Platform’s News Reliability and False Consensus Effect: An Analysis of the Influence of Motivation, Perceived Usefulness, Perceived Risk and Perceived Bias (2019) 0.648 | Digital News Algorithm Platform’s News Reliability and False Consensus Effect: An Analysis of the Influence of Motivation, Perceived Usefulness, Perceived Risk and Perceived Bias (2019) 0.648 |
| 2 | A Study on the Factors Affecting the Trust of Portal News (2022) 0.64 | A Study on the Factors Affecting the Trust of Portal News (2022) 0.64 |
| 3 | 소셜 미디어 뉴스 이용이 선택적 노출에 미치는 영향: 비판적 미디어 리터러시의 조절 효과를 중심으로 (2025) 0.626 | The Influences of News Uses, Interactivity and Source Recognition on News Media Credibility : Focused on the Consumption of News via SNSs, Messengers, and YouTube (2022) 0.635 |
| 4 | 동영상 플랫폼에서의 능동적 뉴스 탐색과 사회 신뢰: 언론 신뢰의 매개효과 (2026) 0.609 | News Recommendations from Social Media Opinion Leaders: Effects on Media Trust and Information Seeking (2015) 0.693 |
| 5 | News Recommendations from Social Media Opinion Leaders: Effects on Media Trust and Information Seeking (2015) 0.693 | 소셜 미디어 뉴스 이용이 선택적 노출에 미치는 영향: 비판적 미디어 리터러시의 조절 효과를 중심으로 (2025) 0.626 |
| 6 | 온라인 동영상 플랫폼에 대한 언론성 인식: 미디어 불신과 뉴스 신뢰 격차의 역할 (2025) 0.606 | Algorithms in the newsroom? News readers’ perceived credibility and selection of automated journalism (2018) 0.667 |
| 7 | Algorithms in the newsroom? News readers’ perceived credibility and selection of automated journalism (2018) 0.667 | 알고리즘 추천서비스에 대한 효용⋅위험 인식과 지능형 서비스 이용 의향 및 거버넌스 요구의 관계: 정보성⋅오락성 디지털 미디어 콘텐츠 추천을 중심으로 (2026) 0.616 |
| 8 | The Impact of Trust in the News Media on Online News Consumption and Participation (2017) 0.661 | The Impact of Trust in the News Media on Online News Consumption and Participation (2017) 0.661 |
| 9 | Media Bias and Reputation (2006) 0.651 | Media Bias and Reputation (2006) 0.651 |
| 10 | U.S. News Audience’s Trust in AI-Generated Journalism Across Editorial Workflows, Data Structures, and Geographic Scope (2026) 0.634 | A Study on Voters' Media Usage and Trust in the Press and Opinion Poll (2018) 0.618 |

**유튜브 정치 채널 시청이 태도 극화에 미치는 영향**

| # | 3,000편 | 5,358편 |
|---:|---|---|
| 1 | Exploring factors and consequences of political attitude polarization and animosity: focusing on communication, political participation and social capital (2016) 0.72 | Selective Exposure to YouTube Political Channels, Political Attitude Polarization, and the Role of News Literacy (2026) 0.754 |
| 2 | 유튜브 이용 동기와 콘텐츠 정향이 시청에 미치는 영향 (2021) 0.625 | Exploring factors and consequences of political attitude polarization and animosity: focusing on communication, political participation and social capital (2016) 0.72 |
| 3 | 정치 유튜브방송 이용과 정치대화, 정치효능감, 정치참여간의 영향 관계분석 (2020) 0.66 | 정치 이슈에 관한 유튜브 이용 정도가 온라인 반시민적 행동의도에 미치는 영향: 집단 자부심의 매개효과, 내집단 대화의 조절효과 (2026) 0.673 |
| 4 | 부모의 시청 중재가 어린이들의 유튜브 시청 시간·시청 콘텐츠를 거쳐 정서적 불안정과 과잉 행동에 미치는 영향 (2023) 0.595 | Conservative Political YouTube Consumption, Belief in Election Fraud Conspiracy Theories, Affective Polarization, and Support for Anti-Democratic Actions during the December 3 Martial Law Crisis (2026) 0.65 |
| 5 | 유튜브 정치뉴스 추천서비스 이용과 온라인 및 오프라인 정치적 이견회피: 확증편향과 정서적 양극화의 매개경로 검토를 중심으로 (2026) 0.659 | 정치예능 프로그램의 콘텐츠와 시청행위가 투표의도에 미치는 영향 (2019) 0.633 |
| 6 | 유튜브 추천 알고리즘의 정치적 필터버블 현상 분석: 21대 대통령 선거 상황을 중심으로 (2025) 0.581 | Effects of Need for Emotion and Content Preference on Audience and Voter Behaviors (2018) 0.651 |
| 7 | 대선 후보별 유튜브 이슈 확산 네트워크, 뉴스 생산 주체･프레임･이용자 반응과 대선 후보 득표율 비교: 6･3 대통령선거 사례 연구 (2025) 0.575 | 유튜브 이용 동기와 콘텐츠 정향이 시청에 미치는 영향 (2021) 0.625 |
| 8 | Determinants of Attitudes Toward YouTube News Regulation : A Comparison Between Users and Non-Users (2026) 0.561 | The impact of selective exposure to YouTube political videos on confirmation bias and political participation: The moderating effect of political efficacy (2025) 0.697 |
| 9 | The Effects of YouTube Interactivity on Climate Change Perception, Information Seeking, and Users’ Behaviors : An application of Extended Risk Information Seeking and Processing Model (2025) 0.596 | The Relationship Between News Consumption Behavior and Broadcaster YouTube News Channel Use: The Mediating Role of Emotion (2026) 0.599 |
| 10 | Why Do Partisan Media Polarize Viewers? (2013) 0.591 | Impact of Political Expression on Political Attitude Polarization in the Social Viewing Process of YouTube News (2025) 0.674 |

**가짜뉴스 노출 경험과 팩트체크 이용 의도의 관계에서 뉴스 리터러시의 조절효과**

| # | 3,000편 | 5,358편 |
|---:|---|---|
| 1 | Research on fake news perception and fact-checking effect - Role of prior-belief consistency (2018) 0.744 | Research on fake news perception and fact-checking effect - Role of prior-belief consistency (2018) 0.744 |
| 2 | Influence of News Literacy on the Perceived Impact and Regulatory Attitude of Fake News : Definition of Fake News as Moderator (2020) 0.733 | Influence of News Literacy on the Perceived Impact and Regulatory Attitude of Fake News : Definition of Fake News as Moderator (2020) 0.733 |
| 3 | A Study on the Predictive Factors Influencing the Exposure and Acceptance of Fake News (2020) 0.708 | A Study on the Predictive Factors Influencing the Exposure and Acceptance of Fake News (2020) 0.708 |
| 4 | Fake News and Fact Check News Differences : Focusing on News Usage, Perception, and Literacy in Multi-Media Environments (2020) 0.688 | Fake News and Fact Check News Differences : Focusing on News Usage, Perception, and Literacy in Multi-Media Environments (2020) 0.688 |
| 5 | 소셜 미디어 뉴스 이용이 선택적 노출에 미치는 영향: 비판적 미디어 리터러시의 조절 효과를 중심으로 (2025) 0.69 | 소셜 미디어 뉴스 이용이 선택적 노출에 미치는 영향: 비판적 미디어 리터러시의 조절 효과를 중심으로 (2025) 0.69 |
| 6 | The effects of fact-checking news on individuals’ perception of and attitude toward fake news: Focusing on the roles of news type and online comment type (2020) 0.677 | The effects of fact-checking news on individuals’ perception of and attitude toward fake news: Focusing on the roles of news type and online comment type (2020) 0.677 |
| 7 | The Effects of Fact-check News on Political Allegations during the Presidential Election: Persuasion or Boomerang Effect? (2018) 0.647 | 뉴스신뢰도, 뉴스관여도와 확증편향이 소셜 커뮤니케이션 행위에 미치는 영향: 가짜뉴스와 팩트뉴스 수용자 비교 (2019) 0.685 |
| 8 | The effects of fact-checker type on credibility in broadcast fact-checking news about obesity medications: Comparing human, AI, and human-AI fact-checkers and the moderating role of topic (2026) 0.637 | 뉴스 리터러시의 하위차원 역량이 허위정보와 정정정보 수용에 미치는 효과 (2022) 0.676 |
| 9 | Factors in the Deliberation of Broadcasting News Objectivity (2019) 0.619 | The Effects of Fact-check News on Political Allegations during the Presidential Election: Persuasion or Boomerang Effect? (2018) 0.647 |
| 10 | Digital News Algorithm Platform’s News Reliability and False Consensus Effect: An Analysis of the Influence of Motivation, Perceived Usefulness, Perceived Risk and Perceived Bias (2019) 0.607 | The effects of fact-checker type on credibility in broadcast fact-checking news about obesity medications: Comparing human, AI, and human-AI fact-checkers and the moderating role of topic (2026) 0.637 |

**'문화가 있는 날' 영화 할인이 국내 영화 관람을 늘리는가**

| # | 3,000편 | 5,358편 |
|---:|---|---|
| 1 | A Comparative Study on Anti-Discrimination Act for the Disabled : Focusing on the Access to Films (2017) 0.525 × | 동아시아 3국의 한류: 한국, 중국, 일본 수용자 분석을 중심으로 (2015) 0.543 × |
| 2 | A Study on Holdback Policy Directions for the Sustainable Development of the Domestic Film Industry (2026) 0.537 × | Niche Analysis of Competitive relationship among Film Windows: Movie theater, Pay-TV VOD, and OTT service (2021) 0.534 × |
| 3 | A Film Policy Study on Multiplex Chains to Enhance Cultural Diversity and Economic Fairness: -Focused on French Restriction and Support Policies- (2020) 0.52 × | A Study on Effects of Motivation of Watching Journalism Documentary Movie and Psycho-social Attributes on Changes to the Perception of Criticism and Intention of Recommendation: Application of the O1-S-O2-R Model (2018) 0.525 × |
| 4 | Global Performance of Korean Films : An Integrated Analysis of National- and Film-Level Factors (2026) 0.505 × | A Study on Holdback Policy Directions for the Sustainable Development of the Domestic Film Industry (2026) 0.537 × |
| 5 | The meaning of cinema and Netflix in ‘untact’ era : cinema as quality content in Netflix Original (2020) 0.504 × | A Comparative Study on Anti-Discrimination Act for the Disabled : Focusing on the Access to Films (2017) 0.525 × |
| 6 | An Analysis of Structural Changes in the Determinants of Korean Film Success : A Comparative Study of the Theater-Dominant, OTT Growth, and COVID-19 Periods (2026) 0.503 × | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation (2026) 0.532 × |
| 7 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie (2023) 0.574 | 신문광고시장의 요일효과와 기업규모효과 (2016) 0.523 × |
| 8 | The Effects of Cultural Heritage Entertainment Program Characteristics on Cultural Identity and Museum Visit Intention : A Case Study of <National Treasure> in China (2025) 0.547 × | How Do International Movie Flows Take Shape on Netflix? : Focusing on Cultural Discounts by Genre (2024) 0.591 |
| 9 | Movie Watching through Cinemas or OTT Services : Focused on the 2021 National Survey of Cultural Participation (2024) 0.545 × | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie (2023) 0.574 |
| 10 | CGI 영화 화면(scene)의 현실감이 관객 몰입에 미치는 영향 연구 - <아바타2>를 중심으로 (2024) 0.483 × | An Empirical Analysis of Factors Influencing Popular Domestic OTT Film Rankings : Based on the Home Market Model and Cultural Discount Theory (2023) 0.563 |

**전자담배 규제에 대한 온라인 여론의 프레임**

| # | 3,000편 | 5,358편 |
|---:|---|---|
| 1 | Regulation possibility of the hate speech in online game space - An exploratory study - (2019) 0.583 | Effects of News Frames and Trust in Government on Support for Tobacco Tax Policy. Implications for Media Advocacy (2015) 0.61 |
| 2 | Regulating Online Threatening Expression in Digital Spaces and the Speaker’s Subjective Mental State — An Analysis of Counterman v. Colorado and Its Implications for Korean Law — (2026) 0.544 × | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 (2023) 0.56 |
| 3 | A Study on Regulating Hate Speech and Legal Issues (2019) 0.553 | Regulation possibility of the hate speech in online game space - An exploratory study - (2019) 0.583 |
| 4 | The Present State and Improvement Direction of the Major Regulations on Internet Game (2018) 0.536 × | Regulatory Issues and Alternatives of Online Hate Speech (2020) 0.595 |
| 5 | 대선 후보별 유튜브 이슈 확산 네트워크, 뉴스 생산 주체･프레임･이용자 반응과 대선 후보 득표율 비교: 6･3 대통령선거 사례 연구 (2025) 0.522 × | 방송통신심의위원회의 혐오표현 통신심의에 대한 탐색적 고찰 :온라인 혐오표현의 실태 및 규제 현황 (2018) 0.555 |
| 6 | Why Do Korean Youth Emphasize With The Internet Comments? - Focusing on The On-line Comments Board Regarding Politics (2018) 0.526 × | 온라인게임의 확률형 아이템 규제 개선방안에 대한 연구 (2018) 0.543 × |
| 7 | 프라이버시 규제와 디지털 담론의 구조적 전환: GDPR 전후 이용자 집단의 참여 구조 변화와 이슈–관심 주기 분석 (2026) 0.525 × | Regulating Online Threatening Expression in Digital Spaces and the Speaker’s Subjective Mental State — An Analysis of Counterman v. Colorado and Its Implications for Korean Law — (2026) 0.544 × |
| 8 | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? (2004) 0.573 | K-방역평가와 외신 보도 프레임 유형이 온라인 커뮤니케이션 행동에 미치는 영향: 집단 나르시시즘과 자국명성을 고려하여 (2023) 0.533 × |
| 9 | Regulation of the Hate Speech - Focusing on the Application of the Crimes against Reputation - (2018) 0.52 × | The Present State and Improvement Direction of the Major Regulations on Internet Game (2018) 0.536 × |
| 10 | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) 0.545 × | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? (2004) 0.573 |

작업자가 제목만 보고 적은 관찰(AI, 사람 판정 아님):
- 유튜브·태도 극화 질문은 10편 중 8편이 바뀌었고 새 색인에 주제가 직접 겹치는 국내 논문이 올라왔다. 전자담배 질문도 담배 규제 논문이 올라왔고 0.55 이상이 3편에서 6편이 됐다.
- 유튜브 질문에서는 주제가 직접 겹치는 3,000편 쪽 논문도 밀려났다. 유튜브 정치뉴스 추천서비스와 정서적 양극화(0.659), 정치 유튜브방송 이용(0.66), 유튜브 추천 알고리즘의 정치적 필터버블(0.581), Why Do Partisan Media Polarize…(0.591)다.
- 알고리즘 추천·언론 신뢰 질문은 7편이 같다. 빠진 셋은 해외 1편(U.S. News Audience’s Trust, 0.634)과 국내 2편이다.
- 가짜뉴스·팩트체크 질문은 8편이 같다.
- '문화가 있는 날' 질문은 0.55 이상이 1편에서 3편이 됐지만 나머지는 하한 미만이라 앱에서 버린다. 새 색인에는 신문광고 요일효과처럼 먼 논문도 있다.

### 3.5 하한 0.55
바꾸지 않는다. 짧은 질의에는 정답이 없어 바꿀 근거가 없다.

| 질의 | 색인 | 1위 유사도 p10/p50/p90 | 상위 10편 중 0.55 이상(평균) | 0.55 미만 비율: 정답 / 그 밖 |
|---|---|---|---:|---|
| 긴 질의(초록) | 397 | 0.608 / 0.696 / 0.784 | 9.52 | 0.003 / 0.053 |
| 긴 질의(초록) | 3,000 | 0.669 / 0.742 / 0.807 | 10.0 | 0.0 / 0.0 |
| 긴 질의(초록) | 5,358 | 0.678 / 0.746 / 0.811 | 10.0 | 0.0 / 0.0 |
| 짧은 질의(한국어 제목 100개) | 397 | 0.463 / 0.532 / 0.589 | 1.76 | - / 0.824 |
| 짧은 질의(한국어 제목 100개) | 3,000 | 0.533 / 0.598 / 0.673 | 5.94 | - / 0.406 |
| 짧은 질의(한국어 제목 100개) | 5,358 | 0.547 / 0.626 / 0.682 | 6.94 | - / 0.306 |

### 3.6 한국어 질문 품질: 미측정
`evals/ko_queries.csv`에 정답이 채워진 줄이 0개다. 정답을 대신 만들지 않았다.

### 3.7 결합 검색의 BM25 비중: 0.25로 바꿨다
dense 순위의 비중을 1로 두고 BM25 순위의 비중만 바꿨다. LLM 0회, 외부 요청 0회. 다시 돌리기:
`uv run python -m evals.bm25_weight --date 2026-12-24 --live 2026-12-23 --runs <저장된 실행 폴더>`.
질의는 색인 속 논문의 초록과 제목(초록 언어별로 학술지를 돌아가며 200편까지), 정답은 그 논문이 인용한 색인 안의 논문(3편 이상)이다. 논문 ID 해시로 절반은 비중을 고르고 나머지 절반으로 확인했다. 값은 `상위 10편 / 상위 5편`에 든 실제 인용 문헌 수의 질의당 평균이다.

**새 색인(5,358편)**

| 절반 | 질의 | 개수 | 0 | 0.1 | 0.25 | 0.5 | 1 |
|---|---|---:|---|---|---|---|---|
| 고르기 | 한국어 초록 | 92 | 1.054 / 0.598 | 1.022 / 0.630 | 0.978 / 0.576 | 0.870 / 0.576 | 0.837 / 0.511 |
| 고르기 | 영어 초록 | 95 | 1.105 / 0.611 | 1.189 / 0.684 | 1.358 / 0.779 | 1.295 / 0.800 | 1.263 / 0.779 |
| 고르기 | 한국어 제목 | 36 | 1.000 / 0.722 | 1.056 / 0.806 | 1.056 / 0.833 | 1.028 / 0.750 | 1.056 / 0.694 |
| 고르기 | 영어 제목 | 151 | 0.980 / 0.623 | 1.020 / 0.629 | 1.007 / 0.629 | 0.960 / 0.616 | 0.987 / 0.616 |
| 고르기 | 네 칸 평균 | | 1.035 / 0.638 | 1.072 / 0.687 | 1.100 / 0.704 | 1.038 / 0.685 | 1.036 / 0.650 |
| 확인 | 한국어 초록 | 108 | 0.806 / 0.519 | 0.833 / 0.537 | 0.750 / 0.491 | 0.731 / 0.481 | 0.676 / 0.417 |
| 확인 | 영어 초록 | 105 | 1.314 / 0.905 | 1.429 / 0.990 | 1.486 / 0.914 | 1.390 / 0.819 | 1.352 / 0.800 |
| 확인 | 한국어 제목 | 26 | 0.692 / 0.500 | 0.615 / 0.462 | 0.577 / 0.462 | 0.615 / 0.385 | 0.615 / 0.423 |
| 확인 | 영어 제목 | 187 | 0.968 / 0.636 | 0.989 / 0.642 | 0.973 / 0.668 | 0.973 / 0.647 | 0.968 / 0.615 |
| 확인 | 네 칸 평균 | | 0.945 / 0.640 | 0.967 / 0.658 | 0.947 / 0.634 | 0.927 / 0.583 | 0.903 / 0.564 |

**지금 앱의 색인(3,000편)**, 같은 질의에서 이 색인에 있는 정답이 3편 이상인 것

| 절반 | 질의 | 개수 | 0 | 0.1 | 0.25 | 0.5 | 1 |
|---|---|---:|---|---|---|---|---|
| 고르기 | 한국어 초록 | 56 | 1.107 / 0.714 | 1.071 / 0.625 | 0.821 / 0.536 | 0.732 / 0.554 | 0.714 / 0.536 |
| 고르기 | 영어 초록 | 94 | 1.266 / 0.681 | 1.362 / 0.787 | 1.404 / 0.883 | 1.383 / 0.862 | 1.351 / 0.862 |
| 고르기 | 한국어 제목 | 18 | 0.944 / 0.667 | 1.056 / 0.667 | 1.111 / 0.722 | 1.056 / 0.778 | 1.056 / 0.667 |
| 고르기 | 영어 제목 | 132 | 1.144 / 0.705 | 1.189 / 0.697 | 1.205 / 0.712 | 1.114 / 0.735 | 1.129 / 0.697 |
| 고르기 | 네 칸 평균 | | 1.115 / 0.692 | 1.169 / 0.694 | 1.135 / 0.713 | 1.071 / 0.732 | 1.062 / 0.691 |
| 확인 | 한국어 초록 | 64 | 0.734 / 0.500 | 0.750 / 0.500 | 0.719 / 0.469 | 0.641 / 0.406 | 0.578 / 0.375 |
| 확인 | 영어 초록 | 104 | 1.442 / 0.952 | 1.538 / 1.038 | 1.548 / 0.952 | 1.462 / 0.865 | 1.433 / 0.913 |
| 확인 | 한국어 제목 | 14 | 0.929 / 0.643 | 0.929 / 0.643 | 0.857 / 0.643 | 0.714 / 0.571 | 0.714 / 0.571 |
| 확인 | 영어 제목 | 154 | 1.084 / 0.708 | 1.123 / 0.721 | 1.104 / 0.766 | 1.110 / 0.760 | 1.091 / 0.714 |
| 확인 | 네 칸 평균 | | 1.047 / 0.701 | 1.085 / 0.726 | 1.057 / 0.708 | 0.982 / 0.650 | 0.954 / 0.643 |

**정한 방법과 근거**
- 규칙(결과를 보기 전에 정함): 고르기 절반에서 네 칸의 상위 10편 평균이 가장 높은 비중을 고르고, 확인 절반에서 전체가 오르고 어느 칸도 내려가지 않을 때만 적용한다.
- 고르기 절반은 0.25를 골랐다. **확인 절반에서 처음 규칙은 통과하지 못했다.** 한국어 제목(26개) 상위 10편이 0.615 → 0.577(합계 16편 → 15편)로 내려갔다. 같은 칸의 상위 5편은 0.423 → 0.462로 올랐다.
- 그 뒤에 판정 방법을 바꿨다. 같은 논문의 초록과 제목은 독립 질의가 아니므로 논문 단위로 평균 낸 구간을 보고, 상위 10편·5편 중 하나의 하한이 0보다 크고 다른 하나가 내려가지 않으면 적용하기로 했다. **결과를 본 뒤 바꾼 기준이라는 점을 감안해야 한다.**
- 확인 절반, 1.0 → 0.25, 논문 213편: 상위 10편 0.967 → 1.019 [0.005, 0.094], 상위 5편 0.599 → 0.671 [0.031, 0.117].
- 한국어 질의(108편)만: 상위 10편 0.676 → 0.736 [-0.009, 0.134], 상위 5편 0.421 → 0.486 [-0.005, 0.139]. 영어 질의(187편): 0.995 → 1.051 [0.0, 0.115], 0.626 → 0.69 [0.016, 0.112]. 한국어만으로는 구간이 0을 걸친다.
- 초록 질의는 올랐고(상위 10편 1.009 → 1.113 [0.038, 0.169]), 제목 질의의 상위 10편은 그대로다(0.925 → 0.925 [-0.056, 0.056]).
- 3,000편 색인(168편)에서도 상위 10편 1.083 → 1.158 [0.018, 0.128], 상위 5편 0.705 → 0.762 [0.009, 0.104].
- 논문 단위 구간은 위 명령이 아니라 커밋에 없는 `.work/ci2.py`로 계산했다.
- 0.1은 확인 절반의 평균이 더 높았지만 고르기 절반의 1등이 아니므로 택하지 않았다. 아래 키워드 질의에서도 0.25보다 나쁘다.

코드: `retriever.py`의 `BM25_WEIGHT = 0.25`. `live.py`의 저장된 색인 검색은 `Retriever.rank`를 거치므로 같은 값이 적용된다. `live.py`가 새로 받은 OpenAlex 후보에 쓰는 RRF는 BM25 순위끼리 합치는 것이라 비중을 줄 dense 순위가 없어 그대로다. `own_papers.py`의 결합은 바꾸지 않았다.

**키워드가 필요한 질의**: 상위 10편 중 그 낱말이 제목·초록에 든 편수다. 관련성 판정이 아니다. 그 낱말이 든 논문이 없는 질의는 뺐다.

| 색인 | 질의 | 낱말이 든 논문 | 0 | 0.1 | 0.25 | 0.5 | 1 |
|---|---|---:|---:|---:|---:|---:|---:|
| 5,358 | 카카오톡 이용 동기 | 6 | 1 | 1 | 2 | 2 | 2 |
| 5,358 | 넷플릭스 이용 만족 | 41 | 7 | 7 | 8 | 8 | 7 |
| 5,358 | 챗GPT 이용 의도 | 3 | 1 | 2 | 2 | 2 | 2 |
| 5,358 | 청탁금지법 언론 보도 | 1 | 1 | 1 | 1 | 1 | 1 |
| 5,358 | 세월호 보도 프레임 | 13 | 3 | 3 | 3 | 3 | 2 |
| 5,358 | 먹방 시청 효과 | 10 | 5 | 5 | 5 | 5 | 5 |
| 5,358 | 팬데믹 시기 코로나19 보도 | 74 | 7 | 7 | 10 | 10 | 10 |
| 5,358 | TikTok use among youth | 24 | 6 | 7 | 9 | 9 | 9 |
| 5,358 | MeToo movement media coverage | 4 | 4 | 4 | 4 | 3 | 3 |
| 3,000 | 카카오톡 이용 동기 | 3 | 1 | 2 | 2 | 2 | 2 |
| 3,000 | 넷플릭스 이용 만족 | 28 | 5 | 6 | 7 | 7 | 8 |
| 3,000 | 챗GPT 이용 의도 | 2 | 1 | 1 | 1 | 1 | 1 |
| 3,000 | 세월호 보도 프레임 | 5 | 0 | 1 | 1 | 1 | 1 |
| 3,000 | 먹방 시청 효과 | 7 | 5 | 5 | 5 | 5 | 5 |
| 3,000 | 팬데믹 시기 코로나19 보도 | 29 | 5 | 5 | 6 | 8 | 8 |
| 3,000 | TikTok use among youth | 20 | 7 | 8 | 9 | 9 | 9 |
| 3,000 | MeToo movement media coverage | 3 | 3 | 3 | 3 | 2 | 2 |

5,358편에서는 1.0 → 0.25에서 줄어든 질의가 없다(0과 0.1에서는 코로나19와 TikTok이 줄었다). 3,000편에서는 1.0 → 0.25에서 넷플릭스 8 → 7, 코로나19 8 → 6으로 줄었고 MeToo는 2 → 3으로 늘었다.

### 3.8 긴 질의와 핵심어 질의: 부록
저장된 실행의 `core_claims`로 만든 결과를 9절에 제목만 적었다. 정답이 없어 점수를 만들지 않았고 관련성도 판정하지 않았다.
아래는 비중 0.25에서 상위 10편 중 유사도 0.55 이상인 편수다. **하한을 넘은 편수일 뿐 관련성 점수가 아니며, 앱의 질의를 핵심어로 바꿀 근거도 아니다.**

| 논문 | 주장 | 긴 질의 | 핵심어 질의 |
|---|---|---:|---:|
| 영화 할인 | K1 | 7 | 2 |
| 영화 할인 | K2 | 7 | 4 |
| 영화 할인 | K3 | 10 | 4 |
| 영화 할인 | K4 | 10 | 10 |
| 영화 할인 | K5 | 10 | 9 |
| 전자담배 Reddit | K1 | 1 | 1 |
| 전자담배 Reddit | K2 | 6 | 3 |
| 전자담배 Reddit | K3 | 6 | 2 |
| 전자담배 Reddit | K4 | 2 | 1 |
| 전자담배 Reddit | K5 | 10 | 10 |
| 뉴스 프레임 | K1 | 10 | 10 |
| 뉴스 프레임 | K2 | 10 | 10 |
| 뉴스 프레임 | K3 | 10 | 10 |
| 뉴스 프레임 | K4 | 10 | 10 |
| 뉴스 프레임 | K5 | 10 | 10 |
| 합계 | 15개 주장 | 119 | 96 |

핵심어 규칙은 완전하지 않다. 일부 질의에는 방향 표현("증가와", "low frequency" 등)이 남았고 괄호 짝이 맞지 않는 곳이 있다.

## 4. 외부 요청과 비용
- 이 작업의 OpenAlex 요청은 수집 56회와 한도 확인 2회다(하루 250회 이하). OpenAlex 본문(PDF)은 받지 않았다.
- 끝난 뒤 확인한 값: 하루 무료 예산 $1 중 $0.0053 사용, 선불 잔액 $0. 같은 키를 쓰는 다른 작업의 사용량이 있다면 합쳐진 값이다. **추가 과금 0원.**
- 요청 장부는 원래 폴더의 것을 복사해 따로 쓴다. 두 폴더는 서로의 요청 수를 모른다.

## 5. Airflow
- DAG 기본값을 `core` 구성(직전 실행을 모두 이어받음, 학술지당 200편, KCI 끔)으로 바꾸고 `catchup`을 껐다. `test_dag.py`의 `catchup` 단언 한 줄도 같이 바꿨다.
- 편수가 크게 준 색인은 승인 없이 교체되지 않는 것을 시험했다(`tests/test_core_corpus.py`). Airflow와 컨테이너는 실행하지 않았다.
- 주간 실행은 핵심 20종만 새로 받는다. 그 밖의 국내 학술지와 해외 논문은 갱신되지 않는다.

## 6. 선행연구 PDF 비교 (`own_papers.py`)
화면·API·그래프에는 연결하지 않았다. LLM 1회로 설계했고 형식 수리를 하지 않는다. 항목마다 원고와 선행연구 양쪽의 인용문이 실제로 있는지 코드가 확인한다. 해석이 맞는지는 확인하지 않는다.
입력 상한은 원고와 과제 합계 150,000자, 그중 선행연구 조각 40,000자다(추정값, 미측정).

2부에서 할 일:
- 올라와 있는 임베더를 `compare_own(..., embedder=)`로 넘기고 `core_claims`는 문자열로 바꿔 넘긴다.
- `graph/calls.py`에 수리를 끈 호출 경로를 두고 편당 상한에 반영한다.
- `settings.py`에 `compare_own` 단계의 모델 한 줄, 호출 상한 두 값에 +1.
- `blocked` 결과는 완료로 저장하지 않는다.
- 업로드, 동의 문구와 서버 확인, "문헌" 탭, DOCX 연결.
- 인용 상태 `not_found`는 "참고문헌에서 찾지 못함"으로 표시한다. "인용하지 않음"이라고 쓰지 않는다.
- `README.md` 갱신. 결정 기록을 `docs/decisions/`로 옮길지 정한다.

## 7. 확인하지 못한 것
- 실제 LLM의 비교 품질과 실제 논문 PDF에서의 참고문헌 제거·인용 판정.
- 새 색인의 한국어 검색 품질, 새로 넣은 논문의 관련성에 대한 사람 판정.
- 앱을 새 색인으로 띄웠을 때의 시작 시간과 메모리(서버를 띄우지 않았다).
- Airflow 실행.

## 8. 그 밖에 정한 것
- CPU를 나눠 쓰려고 임베딩 스레드를 8코어 중 4개로 제한했다(`PAPER_AGENT_THREADS`). 새로 계산한 약 2,360편에 약 3시간 20분이 걸렸다.
- 요청 상한은 `--daily-cap 250`으로 걸었다.

## 9. 부록: 주장 질의의 상위 10편 (5,358편, BM25 비중 0.25)
저장된 실행 가운데 공개 논문 3편만 싣는다. 긴 질의는 `query_en`·`query_ko` 그대로, 핵심어 질의는 거기서 화살표와 방향·효과 낱말을 규칙으로 뺀 것이다(`evals/bm25_weight.py`의 `keywords`). 저장된 `fallback_query`는 영어뿐이고 내용이 달라 쓰지 않았다. 두 질의 모두 영어와 한국어 순위를 앱처럼 합치고 원고 자신은 뺐다. **×는 유사도 0.55 미만**이다. 1.0일 때의 결과는 `.work/bm25_weight.json`에 있다.

### '문화가 있는 날' 영화 할인
원고 제목: ‘문화가 있는 날’ 영화 할인 혜택 효과 및 이용자 시장세분화 분석

- **제목 제목**  (비중 1.0과 7편 겹침)

| # | 제목 |
|---:|---|
| 1 | 신문광고시장의 요일효과와 기업규모효과 × |
| 2 | Factors Influencing the Consumption of Korean Films on Netflix: Focusing on Holdback and Box Office Revenue × |
| 3 | 공연 콘텐츠 영상화 사업의 시장성과 소비자 효과 × |
| 4 | A Film Policy Study on Multiplex Chains to Enhance Cultural Diversity and Economic Fairness: -Focused on French Restriction and Support Policies- × |
| 5 | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation × |
| 6 | Global Performance of Korean Films : An Integrated Analysis of National- and Film-Level Factors × |
| 7 | An Empirical Analysis of Factors Influencing Popular Domestic OTT Film Rankings : Based on the Home Market Model and Cultural Discount Theory |
| 8 | 이용자 특성이 영화 소비 창구에 미치는 영향 : 소비자 혁신성, 자아, 콘텐츠 변인을 중심으로 × |
| 9 | Niche Analysis of Competitive relationship among Film Windows: Movie theater, Pay-TV VOD, and OTT service |
| 10 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie |

- **K1 긴 질의** monthly discount day policy → cinema attendance frequency, increase, moviegoers in South Korea / ‘문화가 있는 날’ 영화 할인 → 영화 관람 횟수, 증가, 국내 영화 관람객 (비중 1.0과 5편 겹침)
- **K1 짧은 질의** monthly discount day policy cinema attendance frequency moviegoers in South Korea / ‘문화가 있는 날’ 영화 할인 영화 관람 횟수 국내 영화 관람객 (비중 1.0과 5편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie | 동아시아 3국의 한류: 한국, 중국, 일본 수용자 분석을 중심으로 × |
| 2 | 동아시아 3국의 한류: 한국, 중국, 일본 수용자 분석을 중심으로 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie |
| 3 | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 | An Empirical Analysis of Factors Influencing Popular Domestic OTT Film Rankings : Based on the Home Market Model and Cultural Discount Theory |
| 4 | Effects of Exposure to Taiwanese Media Content on the Perceptions of Taiwan and Intention to Visit It Among the South Korean People : With a Focus on College Student Groups | A Comparison of Determinants of Cultural Attendance through New Media and On-site × |
| 5 | The usage motivations and behaviors of Netflix users in Korea | A Comparative Analysis of Box Office Prediction for Korean Films During the Market Recovery Period (2023-2025): Production, Distribution, and Exhibition Stage Perspectives × |
| 6 | A Study on the Shifting Consumer Characteristics in the Film Industry: Centered on Price Elasticity | The Relationship between Movie Media Repertoire and Movie Consumption × |
| 7 | A Comparison of Determinants of Cultural Attendance through New Media and On-site × | Impact of K-Pop Consumption Attributes on National Image and Behavioral Intention to Visit: Targeting Americans, British, South Africans and Filipinos × |
| 8 | The Relationship between Movie Media Repertoire and Movie Consumption | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 × |
| 9 | A Study on Holdback Policy Directions for the Sustainable Development of the Domestic Film Industry × | What Makes Audiences Pay More for Immersive Cinema? A Conjoint Analysis of ScreenX Preferences and Willingness-to-Pay × |
| 10 | Factors Influencing the Consumption of Korean Films on Netflix: Focusing on Holdback and Box Office Revenue × | Factors Influencing the Consumption of Korean Films on Netflix: Focusing on Holdback and Box Office Revenue × |

- **K2 긴 질의** movie ticket discount policy → ancillary spending on food and nearby businesses, increase, cinema visitors / 영화 할인 정책 → 식사·간식 등 부대비용 지출, 증가, 영화관 방문객과 주변 상권 (비중 1.0과 10편 겹침)
- **K2 짧은 질의** movie ticket discount policy ancillary spending on food and nearby businesses cinema visitors / 영화 할인 정책 식사·간식 등 부대비용 지출 영화관 방문객과 주변 상권 (비중 1.0과 10편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 |
| 2 | A Study on the Shifting Consumer Characteristics in the Film Industry: Centered on Price Elasticity | The Relationship between Movie Media Repertoire and Movie Consumption |
| 3 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie | A Study on the Shifting Consumer Characteristics in the Film Industry: Centered on Price Elasticity |
| 4 | The Relationship between Movie Media Repertoire and Movie Consumption | Niche Analysis of Competitive relationship among Film Windows: Movie theater, Pay-TV VOD, and OTT service × |
| 5 | Niche Analysis of Competitive relationship among Film Windows: Movie theater, Pay-TV VOD, and OTT service | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie |
| 6 | Understanding the Interaction Effects of Sexual Appeals and Social Eating Cues in Food Advertisements on Attention, Memory, and Purchase Intention | Understanding the Interaction Effects of Sexual Appeals and Social Eating Cues in Food Advertisements on Attention, Memory, and Purchase Intention × |
| 7 | The Effects of IPTV VOD’s Price Increase on Viewing: An Event Study | Movie Watching through Cinemas or OTT Services : Focused on the 2021 National Survey of Cultural Participation × |
| 8 | 극장의 3면 스크린 광고가 지각된 즐거움, 흥분, 광고 평가에 미치는 영향 : 물리적 현존감의 매개효과 × | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation × |
| 9 | Movie Watching through Cinemas or OTT Services : Focused on the 2021 National Survey of Cultural Participation × | 이용자 특성이 영화 소비 창구에 미치는 영향 : 소비자 혁신성, 자아, 콘텐츠 변인을 중심으로 × |
| 10 | The Effects of Musical Actor Recognition, Cultural Consumption Propensity, and Perceived Cost on Clip Video Satisfaction and Musical Viewing Intention × | The Effects of Musical Actor Recognition, Cultural Consumption Propensity, and Perceived Cost on Clip Video Satisfaction and Musical Viewing Intention × |

- **K3 긴 질의** employment status and time constraints → use of cultural discount programs, higher among workers, evening cinema discounts / 직업 유무·시간 제약 → 문화 할인 혜택 이용 횟수, 직장인이 더 많음, 저녁 시간대 영화 할인 (비중 1.0과 10편 겹침)
- **K3 짧은 질의** employment status and time constraints use of cultural discount programs among workers evening cinema discounts / 직업 유무·시간 제약 문화 할인 혜택 이용 횟수 직장인이 저녁 시간대 영화 할인 (비중 1.0과 9편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation |
| 2 | Media Multitasking Research in Korea : Uses and Effects Research | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness |
| 3 | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists |
| 4 | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis × |
| 5 | The digital divide shifts to differences in usage | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital |
| 6 | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis | The Influences of Facebook Use on Job Performance : Moderating Effect of Task Characteristics × |
| 7 | A Study on Job Satisfaction of Workers in Publication Industries | The Relationship between Movie Media Repertoire and Movie Consumption × |
| 8 | How Do International Movie Flows Take Shape on Netflix? : Focusing on Cultural Discounts by Genre | How Do International Movie Flows Take Shape on Netflix? : Focusing on Cultural Discounts by Genre × |
| 9 | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital | Change to the Labor-intensive Cost Structure: Focusing on the Broadcast Entertainment Market × |
| 10 | Information Seeking and Sharing while Media Multitasking : Demographic, Psychological, and Cultural Predictors | Media Multitasking Research in Korea : Uses and Effects Research × |

- **K4 긴 질의** arts education experience → use of cultural policy benefits, positive, within same occupation and income group / 문화예술교육 경험 → 문화정책 할인 혜택 이용, 정적 관계, 동일 직업·소득 집단 내 (비중 1.0과 10편 겹침)
- **K4 짧은 질의** arts education experience use of cultural policy benefits within same occupation and income group / 문화예술교육 경험 문화정책 할인 혜택 이용 동일 직업·소득 집단 내 (비중 1.0과 10편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital |
| 2 | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness |
| 3 | The Influence of Accompanied Types on Arts and Cultural Participation by Genres | The Influence of Accompanied Types on Arts and Cultural Participation by Genres |
| 4 | 문화자본과 확장된 '문화소비' | 문화자본과 확장된 '문화소비' |
| 5 | A Study on Cultural Policies for Supporting Inclusive & Innovative Growth-Focusing on Policies to Support Disabled Artists | Exploring New Directions for Gender Equality Support Policies in the Cultural and Art Sectors through Local Gender Equality Policy Cases |
| 6 | A Study on the Diversity of Cultural Consumption - Focusing on Hybridity and Equality - | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists |
| 7 | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists | 소득수준과 문화적 여건이 행복감에 미치는 영향 |
| 8 | 소득수준과 문화적 여건이 행복감에 미치는 영향 | A Comparison of Determinants of Cultural Attendance through New Media and On-site |
| 9 | The Relationship between Arts-based CSR, Psychological Healing, Perceived Organizational Support, Customer Orientation, and Service Performance of Customer Service Agent | A Study on Cultural Policies for Supporting Inclusive & Innovative Growth-Focusing on Policies to Support Disabled Artists |
| 10 | Exploring New Directions for Gender Equality Support Policies in the Cultural and Art Sectors through Local Gender Equality Policy Cases | A Study on the Diversity of Cultural Consumption - Focusing on Hybridity and Equality - |

- **K5 긴 질의** occupation, income and age → demand for extended hours or weekend scheduling of cultural discount programs, differing by group, South Korea / 직업·소득·연령 → 문화 할인 정책의 시간대 확대·주말 시행 요구, 집단별 차이, ‘문화가 있는 날’ 이용자 (비중 1.0과 8편 겹침)
- **K5 짧은 질의** occupation income and age demand for extended hours weekend scheduling of cultural discount programs differing by group South Korea / 직업·소득·연령 문화 할인 정책의 시간대 확대·주말 시행 요구 집단별 ‘문화가 있는 날’ 이용자 (비중 1.0과 9편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness |
| 2 | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis | Heterogeneous Effects of Public Library Use on Adult Reading Behavior |
| 3 | Heterogeneous Effects of Public Library Use on Adult Reading Behavior | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis |
| 4 | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists |
| 5 | The digital divide shifts to differences in usage | A Study on Omnivore by the Type of Leisure Activities Using Latent Class Analysis - Focusing on Cultural Arts Viewing and Sports Participation |
| 6 | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital |
| 7 | A Study on Omnivore by the Type of Leisure Activities Using Latent Class Analysis - Focusing on Cultural Arts Viewing and Sports Participation | Exploring the Connection between Labor Issues in the Cultural Industry and ESG |
| 8 | Media Multitasking Research in Korea : Uses and Effects Research | The digital divide shifts to differences in usage × |
| 9 | A Reflective Discussion on Tourism as Experience of Cultural Content in Pursuit of Authenticity of the Socially Disadvantaged* - A Comparison of Perceptions of Safety in Tourism Activities and a Relationship Analysis between Tourism Activities and Life Satisfaction - | A Study on Strategies for Promoting Reading Culture Based on the Online and Offline Reading Behaviors of Senior Readers |
| 10 | A Study on Strategies for Promoting Reading Culture Based on the Online and Offline Reading Behaviors of Senior Readers | Media Multitasking Research in Korea : Uses and Effects Research |

### 전자담배 규제와 Reddit
원고 제목: Content analysis of conversations on Reddit: reactions to FDA’s ENDS prioritized enforcement policy

- **제목 제목**  (비중 1.0과 6편 겹침)

| # | 제목 |
|---:|---|
| 1 | Human versus machine as content moderators: examining the effects of moderation strategies on Reddit × |
| 2 | #Gamergate and The Fappening: How Reddit’s algorithm, governance, and culture support toxic technocultures × |
| 3 | 프라이버시 규제와 디지털 담론의 구조적 전환: GDPR 전후 이용자 집단의 참여 구조 변화와 이슈–관심 주기 분석 |
| 4 | Text Mining Analysis of News and Social Media Posts on Euthanasia and Death with Dignity |
| 5 | Analysis of Anger and Hate Emotions in News Comments on Doctors'Collective Action Using a Deep Learning–Based Sentiment Analysis Model |
| 6 | Yoga Discourse and Emotional Responses on Social Media After COVID-19: LDA Topic Modeling Analysis × |
| 7 | A Content Analysis of Violent Penalties and their Role in Sanitizing NFL Broadcasts × |
| 8 | The Discourse Analyses of the Online News Articles and Replies on the Fine Dust Risk Issue : Based on the Issue Life Cycle Model × |
| 9 | 코로나19 위험 커뮤니케이션 탐색 연구 : 소셜 미디어 의존 이론을 응용한 정부와 일반인 유튜브 콘텐츠와 댓글 내 담론 분석 × |
| 10 | Understanding Consumer Responses to SNS Advertising and User Comments : A Grounded Theory Approach × |

- **K1 긴 질의** flavored cartridge e-cigarette enforcement policy → increased switching to open tank or refillable devices among ENDS users, United States 2020 / 가향 카트리지형 전자담배 단속 정책 → 개방형 탱크·리필형 기기로의 전환 증가, 미국 ENDS 이용자 (비중 1.0과 9편 겹침)
- **K1 짧은 질의** flavored cartridge e-cigarette enforcement policy switching to open tank refillable devices among ENDS users United States 2020 / 가향 카트리지형 전자담배 단속 정책 개방형 탱크·리필형 기기로의 전환 미국 ENDS 이용자 (비중 1.0과 10편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 |
| 2 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × |
| 3 | Understanding Older Adults’ Intentions to Adopt Healthcare Wearable Devices : An Exploratory Study Based on the Modified Health Belief Model × | 청소년 흡연은 계획된 선택인가, 상황적 반응인가? TPB 및 PWM 관련 요인과 흡연의향․현재 흡연상태의 탐색적 분석 × |
| 4 | The Effects of NFT Characteristics on the Intention to Purchase NFT: An Extended Technology Acceptance Model × | A Study on Disposable Product Use Reduction Behaviors : Based on the Extended Theory of Planned Behavior × |
| 5 | A Study on Disposable Product Use Reduction Behaviors : Based on the Extended Theory of Planned Behavior × | Understanding Older Adults’ Intentions to Adopt Healthcare Wearable Devices : An Exploratory Study Based on the Modified Health Belief Model × |
| 6 | 청소년 흡연은 계획된 선택인가, 상황적 반응인가? TPB 및 PWM 관련 요인과 흡연의향․현재 흡연상태의 탐색적 분석 × | The Effects of NFT Characteristics on the Intention to Purchase NFT: An Extended Technology Acceptance Model × |
| 7 | The Effect of Felt Emotions from Graphic Cigarette Warning Labels on Smoker’s Quitting Intention × | A Study on the Factors Influencing the Consumption and Attitudes of Heated Tobacco Products : Based on the Survey of Smokers’ Perceptions × |
| 8 | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets × | The Attitudes and Intentions to Stop Smoking by the Messages Types toward the Smoking Behaviors × |
| 9 | A Study on the Factors Influencing the Consumption and Attitudes of Heated Tobacco Products : Based on the Survey of Smokers’ Perceptions × | The Effect of Felt Emotions from Graphic Cigarette Warning Labels on Smoker’s Quitting Intention × |
| 10 | 지각된 위협과 지각된 효능감이 친환경 태도 및 행동에 미치는 영향 예기된 죄책감을 통한 EPPM의 확장 가능성 × | The Effects of Message Styles on TV Advertising for Household Chemical Products on Attitude and Purchase Intentions × |

- **K2 긴 질의** e-cigarette flavor restriction policy → purchasing from new online retailers, cross-border purchasing and stockpiling, social media discussions / 전자담배 가향 규제 → 새 온라인 판매처 이용·해외 구매·사재기 증가, 소셜미디어 대화 (비중 1.0과 9편 겹침)
- **K2 짧은 질의** e-cigarette flavor restriction policy purchasing from new online retailers cross-border purchasing and stockpiling social media discussions / 전자담배 가향 규제 새 온라인 판매처 이용·해외 구매·사재기 소셜미디어 대화 (비중 1.0과 10편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets | Regulatory Issues and Alternatives of Online Hate Speech |
| 2 | Filter Bubbles, Echo Chambers, and Online News Consumption | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets |
| 3 | Regulatory Issues and Alternatives of Online Hate Speech | Regulation possibility of the hate speech in online game space - An exploratory study - × |
| 4 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 |
| 5 | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles | A Study on the Self-Regulation for Internet Personal Broadcasting × |
| 6 | A Study on the Self-Regulation for Internet Personal Broadcasting | Filter Bubbles, Echo Chambers, and Online News Consumption × |
| 7 | Regulation possibility of the hate speech in online game space - An exploratory study - × | Legal Review and Future Policy Directions on Dark Patterns of Digital Platforms: Focusing on the Analysis of Consumer Dark Pattern Damage Types and Comparison of Overseas Legislation Examples × |
| 8 | The Influence of the Use of Online Shopping Mall Comments on Impulse-buying: Focusing on the Moderation Roles of Prior Knowledge and Autonomy × | Legal Issues Concerning the Risks of Communication in the Digital Age and the Protection of Personal Rights — Focusing on Discussions in Germany — × |
| 9 | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? × | A Discourse Study on the Law and Regulation of Out-of-Home (OOH) Advertising : A Big Data Approach and Semantic Network Analysis × |
| 10 | Censored, suspended, shadowbanned: User interpretations of content moderation on social media platforms × | Censored, suspended, shadowbanned: User interpretations of content moderation on social media platforms × |

- **K3 긴 질의** FDA 2020 flavored cartridge enforcement policy → increased disposable and menthol e-cigarette sales versus low frequency of social media mentions of switching / 2020년 FDA 가향 카트리지 단속 정책 → 일회용·멘톨 전자담배 판매 증가와 소셜미디어 전환 언급의 차이 (비중 1.0과 9편 겹침)
- **K3 짧은 질의** FDA 2020 flavored cartridge enforcement policy disposable and menthol e-cigarette sales versus low frequency of social media mentions of switching / 2020년 FDA 가향 카트리지 단속 정책 일회용·멘톨 전자담배 판매 증가와 소셜미디어 전환 언급의 (비중 1.0과 7편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 × |
| 2 | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets |
| 3 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × |
| 4 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles |
| 5 | A Study on the Advertising Attitudes of ZEPETO Users according to Their Lifestyle Types : Focusing on the Moderating Effects of Positive and Negative Perceptions of Advertising Effects | A Study on the Advertising Attitudes of ZEPETO Users according to Their Lifestyle Types : Focusing on the Moderating Effects of Positive and Negative Perceptions of Advertising Effects × |
| 6 | Filter Bubbles, Echo Chambers, and Online News Consumption | Exploratory Study on Pro-environmental Awareness and Behaviors of MZ Generation : The Role of Social Media and Pro-environmental Campaigns × |
| 7 | The Effects of Usage of Podcasts, Perceptions of Podcast Advertising, and Variables of Theory of Planned Behavior on the Effects of Podcast Advertising - With a Focus on Intention to Search Out and Purchase Products in Advertisements × | The Effects of Usage of Podcasts, Perceptions of Podcast Advertising, and Variables of Theory of Planned Behavior on the Effects of Podcast Advertising - With a Focus on Intention to Search Out and Purchase Products in Advertisements × |
| 8 | Exploratory Study on Pro-environmental Awareness and Behaviors of MZ Generation : The Role of Social Media and Pro-environmental Campaigns × | 프라이버시 침해 우려와 자아효능감이 소셜미디어 이용․전자상거래에 미치는 영향 연구: 미디어 활용 능력의 조절된 매개효과를 중심으로 × |
| 9 | Consumer Satisfaction, Dissatisfaction, and Channel-Switching Intention in Accordance with Shopping Channels × | 온라인게임의 확률형 아이템 규제 개선방안에 대한 연구 × |
| 10 | Eudaimonic media for social good: the influence of meaningful media experiences on connectedness and health persuasion | The Effects of Social Media Usage Motives, Persuasion Knowledge, and Product Type on the Effectiveness of Native Advertising × |

- **K4 긴 질의** e-cigarette flavor restrictions → increased do-it-yourself e-liquid mixing to replace restricted flavors among vapers / 전자담배 가향 규제 → 제한된 향을 대체하기 위한 액상 직접 제조(DIY) 증가, 전자담배 이용자 (비중 1.0과 9편 겹침)
- **K4 짧은 질의** e-cigarette flavor restrictions do-it-yourself e-liquid mixing to replace restricted flavors among vapers / 전자담배 가향 규제 제한된 향을 대체하기 위한 액상 직접 제조(DIY 전자담배 이용자 (비중 1.0과 8편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 | 궐련형 전자담배와 연초에 대한 유해성 인식과 각종 담배 규제 방식에 대한 인식 비교 |
| 2 | A Study on the Self-Regulation for Internet Personal Broadcasting | A Study on the Self-Regulation for Internet Personal Broadcasting × |
| 3 | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets × | A Study on Regulating Hate Speech and Legal Issues × |
| 4 | 온라인게임의 확률형 아이템 규제 개선방안에 대한 연구 × | 온라인게임의 확률형 아이템 규제 개선방안에 대한 연구 × |
| 5 | A Study on Regulating Hate Speech and Legal Issues × | Regulatory Issues and Alternatives of Online Hate Speech × |
| 6 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × | Regulation possibility of the hate speech in online game space - An exploratory study - × |
| 7 | Regulatory Issues and Alternatives of Online Hate Speech × | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 × |
| 8 | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? × | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? × |
| 9 | 청소년 흡연은 계획된 선택인가, 상황적 반응인가? TPB 및 PWM 관련 요인과 흡연의향․현재 흡연상태의 탐색적 분석 × | A Study on Effective Pictorial Warnings on Cigarette Packages : Focusing on Korean Contexts Using the Conjoint Analysis × |
| 10 | The Effect of Felt Emotions from Graphic Cigarette Warning Labels on Smoker’s Quitting Intention × | The Effects of Price Discount and Time Limit on Consumer Responses in Abandoned Cart Emails: The Moderating Role of Purchase Motivation × |

- **K5 긴 질의** social media data monitoring → earlier or complementary detection of unintended consequences of tobacco policy compared with survey and sales data / 소셜미디어 자료 모니터링 → 설문·판매 자료를 보완한 담배 규제 정책의 의도치 않은 결과 탐지 (비중 1.0과 8편 겹침)
- **K5 짧은 질의** social media data monitoring earlier complementary detection of unintended consequences of tobacco policy compared with survey and sales data / 소셜미디어 자료 모니터링 설문·판매 자료를 보완한 담배 규제 정책의 의도치 않은 결과 탐지 (비중 1.0과 10편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Effects of News Frames and Trust in Government on Support for Tobacco Tax Policy. Implications for Media Advocacy | Effects of News Frames and Trust in Government on Support for Tobacco Tax Policy. Implications for Media Advocacy |
| 2 | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets | Comparison of Diffusion Characteristics between Commercial Tweets and Non-Commercial Tweets : Focusing on E-Cigarette related Tweets |
| 3 | Analyzing Public Opinion With Social Media Data During Election Periods: A Selective Literature Review | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles |
| 4 | A Study on Effective Pictorial Warnings on Cigarette Packages : Focusing on Korean Contexts Using the Conjoint Analysis | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 |
| 5 | The Impact of Perception of Environmental Problem through Participation in Social Media Campaigns on Carbon-Neutrality Activism Intention: The Mediating Effect of Carbon-Neutrality Policy Preference and the Moderating Effect of Green Consumption Value | Dual Mediation of ‘Cognition’ and ‘Emotion’ in Framing Effect Mechanism : through the Case of Tobacco Litigation News |
| 6 | Effects of Youth-Targeted Antismoking Public Service Announcements: The Moderating Role of a Sense of Belonging to a Peer Group in Persuasion and Priming Effects | A Study on Effective Pictorial Warnings on Cigarette Packages : Focusing on Korean Contexts Using the Conjoint Analysis |
| 7 | Looking the Other Way: Selective Exposure to Attitude-Consistent and Counterattitudinal Political Information | Effects of Youth-Targeted Antismoking Public Service Announcements: The Moderating Role of a Sense of Belonging to a Peer Group in Persuasion and Priming Effects |
| 8 | Designing a News Big Data-Based Issue Monitoring System for Social Policy Agenda Setting | Analyzing Public Opinion With Social Media Data During Election Periods: A Selective Literature Review |
| 9 | Dual Mediation of ‘Cognition’ and ‘Emotion’ in Framing Effect Mechanism : through the Case of Tobacco Litigation News | The Impact of Perception of Environmental Problem through Participation in Social Media Campaigns on Carbon-Neutrality Activism Intention: The Mediating Effect of Carbon-Neutrality Policy Preference and the Moderating Effect of Green Consumption Value |
| 10 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 | Effects of Risk Information Seeking and Processing on MERS Preventive Behaviors and Moderating Roles of SNS Use during 2015 MERS Outbreak in Korea |

### 일화적·주제적 뉴스 프레임
원고 제목: Catch me if you can: how episodic and thematic multimodal news frames shape policy support by stimulating visual attention and responsibility attributions

- **제목 제목**  (비중 1.0과 6편 겹침)

| # | 제목 |
|---:|---|
| 1 | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception |
| 2 | The Dynamics of Visual Attention to Advertising Messages in Video Stories |
| 3 | News Frames in the Coverage of Social Service Agency Policy : Complementary Application of Structural Topic Modeling and Content Analysis |
| 4 | Pixels of Prejudice: Decoding Embedded Biases in AI-Generated News Imagery and Their Implications for Visual Journalism—Toward an Algorithmic-Mediated Visual Framing |
| 5 | Quantifying perceived toxicity in multimodal memes through crowdsourced paired comparisons |
| 6 | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects |
| 7 | Interaction effects of frame and ideological tendency of news users on policy support and intention to share in economic news |
| 8 | Reinforcing Spirals: The Mutual Influence of Media Selectivity and Media Effects and Their Impact on Individual Behavior and Social Identity |
| 9 | The Effect of Responsibility Attribution Message and Emotion on the Policy Support and Health Behavior in Obesity Circumstance: An Application of Attribution Theory and Theory of Planned Behavior |
| 10 | Effects of Gain and Loss Frame of Economic News’ Text and Photograph on Issue Perception and Trust toward Government |

- **K1 긴 질의** episodic vs thematic news frame images → longer visual attention (dwell time), positive effect, eye-tracking of multimodal news articles / 일화적(대 주제적) 뉴스 사진 프레임 → 시각적 주의(응시 시간) 증가, 멀티모달 뉴스 아이트래킹 실험 (비중 1.0과 8편 겹침)
- **K1 짧은 질의** episodic vs thematic news frame images visual attention dwell time eye-tracking of multimodal news articles / 일화적(대 주제적 뉴스 사진 프레임 시각적 주의(응시 시간 멀티모달 뉴스 아이트래킹 실험 (비중 1.0과 7편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Excessive Scrolling but Attentive News Reading? How Short Video Use and Awareness of Its Negative Impact Shape News Engagement Across Devices | Excessive Scrolling but Attentive News Reading? How Short Video Use and Awareness of Its Negative Impact Shape News Engagement Across Devices |
| 2 | The Dynamics of Visual Attention to Advertising Messages in Video Stories | An Exploratory Study of Press Reports of Mental Health Related Issues : Bigdata Analysis Based on Thematic vs Episodic Framing |
| 3 | Multitasking and Information Gain : Effects of Relevance between Tasks | Pixels of Prejudice: Decoding Embedded Biases in AI-Generated News Imagery and Their Implications for Visual Journalism—Toward an Algorithmic-Mediated Visual Framing |
| 4 | An Exploratory Study of Press Reports of Mental Health Related Issues : Bigdata Analysis Based on Thematic vs Episodic Framing | Which AI Content Gains Attention?: A Cluster Analysis of AI-Related Short-Form Content Based on Visual and Engagement Features |
| 5 | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects | Big Data Analytics of Broadcasting News |
| 6 | Pixels of Prejudice: Decoding Embedded Biases in AI-Generated News Imagery and Their Implications for Visual Journalism—Toward an Algorithmic-Mediated Visual Framing | The Dynamics of Visual Attention to Advertising Messages in Video Stories |
| 7 | News Framing and Efficacy Information in Climate Change News Coverage | Visual Framing Analysis of News Photographs Using Computer Vision and Multimodal LLM : A Comparative Study of Trump’s Image in Korean and US Media |
| 8 | Looking the Other Way: Selective Exposure to Attitude-Consistent and Counterattitudinal Political Information | Fusing theory-guided machine learning and bio-sensing: considering time in how children learn science from dynamic multimedia |
| 9 | Effects of Gain and Loss Frame of Economic News’ Text and Photograph on Issue Perception and Trust toward Government | 모바일 플랫폼 시대의 TV 뉴스 |
| 10 | Advertising Effect According to Virtual Advertisement Type, Broadcasting Program Type, and Context Matching: Focusing on Visual Attention Using Eye Trackers | News User's News Selection Process and Type in a Multiple-Media Environment |

- **K2 긴 질의** episodic framing → individual and political responsibility attribution, simultaneous increase, news experiments on social issues / 일화적 프레임 → 개인 책임 귀인과 정치적 책임 귀인 동시 증가, 사회 문제 뉴스 실험 (비중 1.0과 8편 겹침)
- **K2 짧은 질의** episodic framing individual and political responsibility attribution news experiments on social issues / 일화적 프레임 개인 책임 귀인과 정치적 책임 귀인 사회 문제 뉴스 실험 (비중 1.0과 8편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Beyond blame: Extending crisis responsibility through multi-stakeholder responsibility, cause attribution, and solution attribution | Frames and Issue Attributes of Newspaper Editorials Reporting Local University Issues : Comparative Analysis of National and Local Dailies |
| 2 | Information and Expression in a Digital Age: Modeling Internet Effects on Civic Participation | Effects of Exemplars and Frames on Readers’ Perception and Judgment of Social Issues |
| 3 | Biased assimilation and attitude polarization: The effects of prior theories on subsequently considered evidence. | Biased assimilation and attitude polarization: The effects of prior theories on subsequently considered evidence. |
| 4 | The Effect of Responsibility Attribution Message and Emotion on the Policy Support and Health Behavior in Obesity Circumstance: An Application of Attribution Theory and Theory of Planned Behavior | Beyond blame: Extending crisis responsibility through multi-stakeholder responsibility, cause attribution, and solution attribution |
| 5 | Selective Exposure in the Age of Social Media: Endorsements Trump Partisan Source Affiliation When Selecting News Online | Is Anyone Responsible? How Television Frames Political Issues |
| 6 | Effects of Exemplars and Frames on Readers’ Perception and Judgment of Social Issues | The Effect of Responsibility Attribution Message and Emotion on the Policy Support and Health Behavior in Obesity Circumstance: An Application of Attribution Theory and Theory of Planned Behavior |
| 7 | Polarization and Partisan Selective Exposure | Information and Expression in a Digital Age: Modeling Internet Effects on Civic Participation |
| 8 | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception | Polarization and Partisan Selective Exposure |
| 9 | Exploring factors and consequences of political attitude polarization and animosity: focusing on communication, political participation and social capital | Reinforcing Spirals: The Mutual Influence of Media Selectivity and Media Effects and Their Impact on Individual Behavior and Social Identity |
| 10 | Frames and Issue Attributes of Newspaper Editorials Reporting Local University Issues : Comparative Analysis of National and Local Dailies | Cross-cutting Social Networks: Testing Democratic Theory in Practice |

- **K3 긴 질의** episodic visual frame → visual attention → political responsibility attribution → policy support, positive serial mediation, multimodal news / 일화적 시각 프레임 → 시각적 주의 → 정치적 책임 귀인 → 정책 지지, 정적 직렬 매개, 멀티모달 뉴스 (비중 1.0과 7편 겹침)
- **K3 짧은 질의** episodic visual frame visual attention political responsibility attribution policy support serial mediation multimodal news / 일화적 시각 프레임 시각적 주의 정치적 책임 귀인 정책 지지 직렬 매개 멀티모달 뉴스 (비중 1.0과 9편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Polarization and Partisan Selective Exposure | Polarization and Partisan Selective Exposure |
| 2 | Media and Political Polarization | Media and Political Polarization |
| 3 | Selective Exposure in the Age of Social Media: Endorsements Trump Partisan Source Affiliation When Selecting News Online | Interaction effects of frame and ideological tendency of news users on policy support and intention to share in economic news |
| 4 | Designing a News Big Data-Based Issue Monitoring System for Social Policy Agenda Setting | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects |
| 5 | The Contingency of the Mass Media's Political Agenda Setting Power: Toward a Preliminary Theory | Designing a News Big Data-Based Issue Monitoring System for Social Policy Agenda Setting |
| 6 | The New Visibility | Selective Exposure in the Age of Social Media: Endorsements Trump Partisan Source Affiliation When Selecting News Online |
| 7 | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception |
| 8 | Selective Exposure to YouTube Political Channels, Political Attitude Polarization, and the Role of News Literacy | Selective Exposure to YouTube Political Channels, Political Attitude Polarization, and the Role of News Literacy |
| 9 | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception | Facilitating Communication across Lines of Political Difference: The Role of Mass Media |
| 10 | Interaction effects of frame and ideological tendency of news users on policy support and intention to share in economic news | Seeing the forest for the trees: Visualizing platformization and its governance |

- **K4 긴 질의** thematic vs episodic news frames → stronger discrete emotional responses (anger, joy), reversed direction, multimodal or visual news / 주제적(대 일화적) 뉴스 프레임 → 분노·기쁨 등 개별 감정 반응 강화, 통념과 반대 방향, 멀티모달 뉴스 (비중 1.0과 9편 겹침)
- **K4 짧은 질의** thematic vs episodic news frames discrete emotional responses anger joy multimodal visual news / 주제적(대 일화적 뉴스 프레임 분노·기쁨 등 개별 감정 반응 강화 통념과 멀티모달 뉴스 (비중 1.0과 5편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | Awesome, Awful: Emotional Flow in Environmental Messaging | An Exploratory Study of Press Reports of Mental Health Related Issues : Bigdata Analysis Based on Thematic vs Episodic Framing |
| 2 | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception |
| 3 | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects |
| 4 | An Exploratory Study of Press Reports of Mental Health Related Issues : Bigdata Analysis Based on Thematic vs Episodic Framing | The News Frame Type by Qualitative Meta-Synthesis : On Korean News Frame Studies |
| 5 | The Influencing Path of The Types of Climate Change Reporting on Behavioral Intentions : A Focus on the Cognitive Appraisal Theory of Emotion | Dual Mediation of ‘Cognition’ and ‘Emotion’ in Framing Effect Mechanism : through the Case of Tobacco Litigation News |
| 6 | Political knowledge and affective polarization: a spillover mechanism through emotions toward partisan media | The Relationship Between News Consumption Behavior and Broadcaster YouTube News Channel Use: The Mediating Role of Emotion |
| 7 | 감정이 인지적 해석 수준과 광고 정보 처리에 미치는 영향: 확실성과 구조적 정렬을 중심으로 | Theory of Mind, Empathy, and Eudaimonic Media Preferences |
| 8 | News Audiences’ Psychological Proximity to News - Focusing on the Variables of Empathy and Compassion | The Influencing Path of The Types of Climate Change Reporting on Behavioral Intentions : A Focus on the Cognitive Appraisal Theory of Emotion |
| 9 | The News Frame Type by Qualitative Meta-Synthesis : On Korean News Frame Studies | Awesome, Awful: Emotional Flow in Environmental Messaging |
| 10 | User-Type Differential Paths for a Media Effect Model: A Test of Self-Regulation Deficiency in Drama Watching for Different Motive-Driven Users | User-Type Differential Paths for a Media Effect Model: A Test of Self-Regulation Deficiency in Drama Watching for Different Motive-Driven Users |

- **K5 긴 질의** viewing time on news image vs article text → policy support, positive effect for image only, multimodal framing eye-tracking / 뉴스 이미지(대 기사 텍스트) 관찰 시간 → 정책 지지 증가, 이미지에서만 효과, 멀티모달 프레이밍 (비중 1.0과 10편 겹침)
- **K5 짧은 질의** viewing time on news image vs article text policy support for image only multimodal framing eye-tracking / 뉴스 이미지(대 기사 텍스트 관찰 시간 정책 지지 이미지에서만 멀티모달 프레이밍 (비중 1.0과 8편 겹침)

| # | 긴 질의 | 짧은 질의 |
|---:|---|---|
| 1 | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects | Visual Framing Analysis of News Photographs Using Computer Vision and Multimodal LLM : A Comparative Study of Trump’s Image in Korean and US Media |
| 2 | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception | A Clearer Picture: The Contribution of Visuals and Text to Framing Effects |
| 3 | Effects of Gain and Loss Frame of Economic News’ Text and Photograph on Issue Perception and Trust toward Government | Climate Change News Frames and Policy Support : The Mediating Paths of Discrete Emotions and Risk Perception |
| 4 | Looking the Other Way: Selective Exposure to Attitude-Consistent and Counterattitudinal Political Information | News Framing and Efficacy Information in Climate Change News Coverage |
| 5 | Visual Framing Analysis of News Photographs Using Computer Vision and Multimodal LLM : A Comparative Study of Trump’s Image in Korean and US Media | A Study on the visual framing of Kim Jong-Uns news photographs according to media system and political orientation: A comparative analysis of international media using a multimodal LLM |
| 6 | Echo chambers online?: Politically motivated selective exposure among Internet news users | Effects of Gain and Loss Frame of Economic News’ Text and Photograph on Issue Perception and Trust toward Government |
| 7 | Selective Exposure in the Age of Social Media: Endorsements Trump Partisan Source Affiliation When Selecting News Online | Effects of News Frames and Trust in Government on Support for Tobacco Tax Policy. Implications for Media Advocacy |
| 8 | Effects of News Frames and Trust in Government on Support for Tobacco Tax Policy. Implications for Media Advocacy | Big Data Analytics of Broadcasting News |
| 9 | The Impact of Media Framing in Complex Information Environments | A Study on the Differentiation of Visual Images in News Stories Depending on Types of Online Newspaper: Focusing on the News Stories of Homepages in Daily Online Newspapers |
| 10 | The Dynamics of Visual Attention to Advertising Messages in Video Stories | Designing a News Big Data-Based Issue Monitoring System for Social Policy Agenda Setting |
