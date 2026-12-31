# 검색된 문헌 상위 5편: 이전 397편과 새 3,000편

2026-12-23. 저장된 원고 분석의 질의를 두 표본에 똑같이 넣었다. LLM 0회. **이 비교를 읽고 사용자가 새 색인으로 바꾸는 것을 승인했다**(`decisions/007`).

**판정은 AI 한 명이 제목과 초록(긴 것은 앞부분)을 읽고 했다. 사람 판정이 아니다.** 처음에는 일부를 제목만 보고 매겼다가, 초록을 읽고 두 곳을 "가까움"에서 "일부"로 낮췄다. 어느 표본의 결과인지 알고 판정했으므로 새 표본에 후했을 수 있다.
- 가까움: 같은 대상과 관계를 다뤄 선행연구로 검토할 만하다.
- 일부: 분야나 대상은 겹치지만 다른 질문을 다룬다.
- 멂: 주제가 다르다.

| 원고 | 표본 | 가까움 | 일부 | 멂 | 하한 0.55를 넘어 심사 자료에 들어가는 것 |
|---|---|---:|---:|---:|---|
| ko_movie | 이전 | 0 | 0 | 25 | 5편, 모두 멂 |
| ko_movie | 새 | 2 | 16 | 7 | 23편(가까움 2, 일부 14, 멂 7) |
| reddit | 이전 | 0 | 0 | 25 | 8편, 모두 멂 |
| reddit | 새 | 0 | 10 | 15 | 10편(일부 5, 멂 5) |

(주장 5개 × 5편. 같은 문헌이 여러 주장에 나오면 각각 센다.)

- **ko_movie는 나아졌지만 대부분 "일부"에 그친다.** 이전에는 인터넷 격차나 정치 양극화 논문만 나왔고, 새 표본에서는 국내 영화 수요와 문화 향유 연구가 나온다. 다만 "문화가 있는 날"을 직접 다룬 논문은 새 표본에도 없다.
- **reddit은 여전히 부족하다.** 새 표본의 제목과 초록에 전자담배(e-cig, electronic cigarette, vape, vaping, 전자담배)가 나오는 논문은 0편이고, "가까움"도 0편이다. 담배 광고나 청소년 흡연 연구가 일부 겹칠 뿐이다. 담배 정책과 공중보건 학술지가 수집 대상에 없어서로 보인다. 그렇다면 지금 목록에서 편수만 늘려서는 풀리지 않는다.
- 점수 옆의 ×는 하한 0.55에 못 미쳐 앱에서는 버리는 문헌이다. 순서는 검색 순위다(점수순이 아니다).

## ko_movie (‘문화가 있는 날’ 영화 할인)


**K1. ‘문화가 있는 날’ 영화 할인 → 영화 관람 횟수, 증가, 국내 영화 관람객**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.475 × | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 정치 정보·양극화 |
| 이전 | 0.491 × | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.471 × | Why Do Partisan Media Polarize Viewers? (2013) | 멂 | 정치 정보·양극화 |
| 이전 | 0.448 × | When less is more: the impact of macro and micro social media influencers’ disclosure (2020) | 멂 | 광고·인플루언서 |
| 이전 | 0.483 × | AUDIENCE ACTIVITY AND GRATIFICATIONS: A Conceptual Clarification and Exploration (1984) | 멂 | 미디어 이용 동기 일반론 |
| 새 | 0.573 | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 (2017) | 가까움 | 극장 반복 관람의 결정 요인 |
| 새 | 0.530 × | A Comparison of Determinants of Cultural Attendance through New Media and On-site (2020) | 일부 | 문화 관람 결정 요인, 할인은 다루지 않음 |
| 새 | 0.584 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie (2023) | 일부 | 코로나 이후 흥행 요인, 관람 횟수가 아님 |
| 새 | 0.529 × | A Study on Holdback Policy Directions for the Sustainable Development of the Domestic Film Industry (2026) | 일부 | 영화 유통 정책, 관람 빈도가 아님 |
| 새 | 0.660 | A Study on the Shifting Consumer Characteristics in the Film Industry: Centered on Price Elasticity (2026) | 가까움 | 국내 극장 수요의 가격 탄력성 |

**K2. 영화 할인 정책 → 식사·간식 등 부대비용 지출, 증가, 영화관 방문객과 주변 상권**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.514 × | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 정치 정보·양극화 |
| 이전 | 0.490 × | Why Do Partisan Media Polarize Viewers? (2013) | 멂 | 정치 정보·양극화 |
| 이전 | 0.478 × | Do you “like” my photo? Facebook use maintains eating disorder risk (2014) | 멂 | SNS와 섭식장애 |
| 이전 | 0.474 × | Going Native: Effects of Disclosure Position and Language on the Recognition and Evaluation of Online Native Advertising (2015) | 멂 | 광고·인플루언서 |
| 이전 | 0.482 × | When less is more: the impact of macro and micro social media influencers’ disclosure (2020) | 멂 | 광고·인플루언서 |
| 새 | 0.579 | A Study on the Shifting Consumer Characteristics in the Film Industry: Centered on Price Elasticity (2026) | 일부 | 가격 탄력성, 부대 지출은 다루지 않음 |
| 새 | 0.571 | 대학생들의 영화 반복 소비 결정 요인에 대한 탐색적 연구 (2017) | 일부 | 반복 관람, 지출은 다루지 않음 |
| 새 | 0.571 | The Relationship between Movie Media Repertoire and Movie Consumption (2018) | 일부 | 매체별 영화 이용자, 지출은 다루지 않음 |
| 새 | 0.564 | An Analysis of the Box Office Determinants after Lifting COVID-19 Social Distancing: The Case of Concert Movie (2023) | 일부 | 흥행 요인 |
| 새 | 0.552 | Understanding the Interaction Effects of Sexual Appeals and Social Eating Cues in Food Advertisements on Attention, Memory, and Purchase Intention (2024) | 멂 | 음식 광고의 성적 소구 |

**K3. 직업 유무·시간 제약 → 문화 할인 혜택 이용 횟수, 직장인이 더 많음, 저녁 시간대 영화 할인**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.572 | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.574 | Digital Distinction: Status‐Specific Types of Internet Usage (2009) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.503 × | The emergence of a “digital underclass” in Great Britain and Sweden: Changing reasons for digital exclusion (2016) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.519 × | A review of Internet use among older adults (2018) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.530 × | Recommended for you: The Netflix Prize and the production of algorithmic culture (2014) | 멂 | 추천 알고리즘 |
| 새 | 0.612 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness (2018) | 일부 | 소득·학력별 문화 참여와 시간 제약 |
| 새 | 0.571 | A Study on the Relationship between Institutional Factors and Stress in Popular Culture Artists (2024) | 멂 | 대중문화예술인의 스트레스 |
| 새 | 0.564 | A Study on Job Satisfaction of Workers in Publication Industries (2017) | 멂 | 출판 노동자의 직무 만족 |
| 새 | 0.572 | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 새 | 0.569 | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis (2025) | 일부 | 노동·여가시간과 여가 만족, 할인 이용은 다루지 않음 |

**K4. 문화예술교육 경험 → 문화정책 할인 혜택 이용, 정적 관계, 동일 직업·소득 집단 내**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.505 × | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.557 | Reinforcing Spirals: The Mutual Influence of Media Selectivity and Media Effects and Their Impact on Individual Behavior and Social Identity (2007) | 멂 | 정치 정보·양극화 |
| 이전 | 0.534 × | Recommended for you: The Netflix Prize and the production of algorithmic culture (2014) | 멂 | 추천 알고리즘 |
| 이전 | 0.554 | Digital Distinction: Status‐Specific Types of Internet Usage (2009) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.514 × | Virtual Nature Experiences as Emotional Benefits in Green Product Consumption: The Moderating Role of Environmental Attitudes (2008) | 멂 | 친환경 소비 |
| 새 | 0.708 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness (2018) | 일부 | 문화 참여와 행복, 예술교육은 다루지 않음 |
| 새 | 0.629 | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital (2015) | 일부 | 저소득층 문화 여가의 효과 |
| 새 | 0.603 | The Influence of Accompanied Types on Arts and Cultural Participation by Genres (2024) | 일부 | 동반 유형과 문화예술 참여 |
| 새 | 0.592 | A Study on Cultural Policies for Supporting Inclusive & Innovative Growth-Focusing on Policies to Support Disabled Artists (2020) | 멂 | 장애 예술인 지원 정책 |
| 새 | 0.576 | A Study on the Diversity of Cultural Consumption - Focusing on Hybridity and Equality - (2018) | 일부 | 문화 향유의 다양성 |

**K5. 직업·소득·연령 → 문화 할인 정책의 시간대 확대·주말 시행 요구, 집단별 차이, ‘문화가 있는 날’ 이용자**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.580 | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.534 × | A nuanced understanding of Internet use and non-use among the elderly (2015) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.543 × | Second-Level Digital Divide: Differences in People's Online Skills (2002) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.517 × | Recommended for you: The Netflix Prize and the production of algorithmic culture (2014) | 멂 | 추천 알고리즘 |
| 이전 | 0.528 × | Digital Na(t)ives? Variation in Internet Skills and Uses among Members of the “Net Generation” (2010) | 멂 | 인터넷 이용 격차 |
| 새 | 0.612 | The Role of Participation in Arts and Cultural Activities in the Determinants of Happiness (2018) | 일부 | 소득·학력별 문화 참여 |
| 새 | 0.620 | Effects of Working Hours, Leisure Time, Leisure Expenditure, and Leisure Activity Patterns on Leisure Satisfaction and Happiness : PDS‑LASSO‑Based Empirical Analysis (2025) | 일부 | 노동·여가시간과 여가 만족 |
| 새 | 0.574 | Heterogeneous Effects of Public Library Use on Adult Reading Behavior (2025) | 멂 | 공공도서관과 독서 |
| 새 | 0.580 | The digital divide shifts to differences in usage (2013) | 멂 | 인터넷 이용 격차 |
| 새 | 0.630 | Impacts of Cultural and Leisure Activities of the Economically Disadvantaged Groups on Happiness and Social Capital (2015) | 일부 | 저소득층 문화 여가의 효과 |

## reddit 원본 (미국 전자담배 가향 규제)


**K1. 가향 카트리지형 전자담배 단속 정책 → 개방형 탱크·리필형 기기로의 전환 증가, 미국 ENDS 이용자**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.503 × | Virtual Nature Experiences as Emotional Benefits in Green Product Consumption: The Moderating Role of Environmental Attitudes (2008) | 멂 | 친환경 소비 |
| 이전 | 0.464 × | Celebrity vs. Influencer endorsements in advertising: the role of identification, credibility, and Product-Endorser fit (2019) | 멂 | 광고·인플루언서 |
| 이전 | 0.449 × | Marketing through Instagram influencers: the impact of number of followers and product divergence on brand attitude (2017) | 멂 | 광고·인플루언서 |
| 이전 | 0.452 × | User-generated visibility: Secondary gatekeeping in a shared media space (2013) | 멂 | 뉴스 공유 |
| 이전 | 0.447 × | When less is more: the impact of macro and micro social media influencers’ disclosure (2020) | 멂 | 광고·인플루언서 |
| 새 | 0.533 × | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 (2025) | 일부 | 담배 유해성 공개 광고, 규제 뒤 기기 전환은 아님 |
| 새 | 0.508 × | A Study on Disposable Product Use Reduction Behaviors : Based on the Extended Theory of Planned Behavior (2025) | 멂 | 일회용품 줄이기 |
| 새 | 0.525 × | 청소년 흡연은 계획된 선택인가, 상황적 반응인가? TPB 및 PWM 관련 요인과 흡연의향․현재 흡연상태의 탐색적 분석 (2026) | 일부 | 청소년 흡연 의향, 전자담배 규제는 아님 |
| 새 | 0.491 × | Politically Motivated Reinforcement Seeking: Reframing the Selective Exposure Debate (2009) | 멂 | 정치 정보 선택 |
| 새 | 0.464 × | From Online Political Information Reception to Offline Political Participation : The Moderating Roles of SNS Types and Publicness of SNS Accounts (2024) | 멂 | SNS와 정치 참여 |

**K2. 전자담배 가향 규제 → 새 온라인 판매처 이용·해외 구매·사재기 증가, 소셜미디어 대화**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.526 × | Maximizing Opportunities and Minimizing Risks for Children Online: The Role of Digital Skills in Emerging Strategies of Parental Mediation (2017) | 멂 | 아동 온라인 위험 |
| 이전 | 0.530 × | Following the Fashionable Friend: The Power of Social Media (2011) | 멂 | 광고·인플루언서 |
| 이전 | 0.515 × | Social Media Use for News and Individuals' Social Capital, Civic Engagement and Political Participation (2012) | 멂 | 정치 정보·양극화 |
| 이전 | 0.576 | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 정치 정보·양극화 |
| 이전 | 0.515 × | Country classification: opportunities, risks, harm and parental mediation (2013) | 멂 | 아동 온라인 위험 |
| 새 | 0.576 | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 뉴스 필터 버블 |
| 새 | 0.543 × | Regulation possibility of the hate speech in online game space - An exploratory study - (2019) | 멂 | 게임 공간의 혐오표현 규제 |
| 새 | 0.551 | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles (2025) | 일부 | 대마 식품 게시물의 경고 표시와 공유 |
| 새 | 0.545 × | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? (2004) | 멂 | 온라인 구전 동기 |
| 새 | 0.527 × | Legal Issues Concerning the Risks of Communication in the Digital Age and the Protection of Personal Rights — Focusing on Discussions in Germany — (2025) | 멂 | 인격권 침해 법리 |

**K3. 2020년 FDA 가향 카트리지 단속 정책 → 일회용·멘톨 전자담배 판매 증가와 소셜미디어 전환 언급의 차이**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.558 | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 정치 정보·양극화 |
| 이전 | 0.571 | When less is more: the impact of macro and micro social media influencers’ disclosure (2020) | 멂 | 광고·인플루언서 |
| 이전 | 0.508 × | Tweeting From Left to Right: Is Online Political Communication More Than an Echo Chamber? (2015) | 멂 | 정치 정보·양극화 |
| 이전 | 0.510 × | Sharing the small moments: ephemeral social interaction on Snapchat (2015) | 멂 | 스냅챗 이용 |
| 이전 | 0.500 × | Sustainable Marketing and Social Media: A Cross-Country Analysis of Motives for Sustainable Behaviors (2012) | 멂 | 친환경 소비 |
| 새 | 0.605 | Pictorial warning labels reduce sharing intentions, blunt self-relevance processes elicited by social media posts promoting cannabis edibles (2025) | 일부 | 대마 식품 게시물의 경고 표시와 공유 |
| 새 | 0.547 × | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 (2025) | 일부 | 담배 유해성 공개 광고 |
| 새 | 0.558 | Filter Bubbles, Echo Chambers, and Online News Consumption (2016) | 멂 | 뉴스 필터 버블 |
| 새 | 0.550 | Eudaimonic media for social good: the influence of meaningful media experiences on connectedness and health persuasion (2024) | 멂 | 의미 추구 오락과 건강 설득 |
| 새 | 0.535 × | Subtle momentary effects of social media experiences: an experience sampling study of posting and social comparisons on connectedness and self-esteem (2024) | 멂 | SNS 사회 비교 |

**K4. 전자담배 가향 규제 → 제한된 향을 대체하기 위한 액상 직접 제조(DIY) 증가, 전자담배 이용자**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.499 × | Gaming the Quantified Self (2013) | 멂 | 자기 추적 |
| 이전 | 0.494 × | A Quantitative Examination of Explanations for Reasons for Internet Nonuse (2012) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.484 × | A nuanced understanding of Internet use and non-use among the elderly (2015) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.476 × | A review of Internet use among older adults (2018) | 멂 | 인터넷 이용 격차 |
| 이전 | 0.465 × | Maximizing Opportunities and Minimizing Risks for Children Online: The Role of Digital Skills in Emerging Strategies of Parental Mediation (2017) | 멂 | 아동 온라인 위험 |
| 새 | 0.520 × | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 (2025) | 일부 | 담배 유해성 공개 광고 |
| 새 | 0.523 × | A Study on Regulating Hate Speech and Legal Issues (2019) | 멂 | 혐오표현 규제 |
| 새 | 0.496 × | Regulation of the Hate Speech - Focusing on the Application of the Crimes against Reputation - (2018) | 멂 | 혐오표현 규제 |
| 새 | 0.527 × | 청소년 흡연은 계획된 선택인가, 상황적 반응인가? TPB 및 PWM 관련 요인과 흡연의향․현재 흡연상태의 탐색적 분석 (2026) | 일부 | 청소년 흡연 의향 |
| 새 | 0.511 × | Electronic word-of-mouth via consumer-opinion platforms: What motivates consumers to articulate themselves on the Internet? (2004) | 멂 | 온라인 구전 동기 |

**K5. 소셜미디어 자료 모니터링 → 설문·판매 자료를 보완한 담배 규제 정책의 의도치 않은 결과 탐지**

| 표본 | 점수 | 문헌 | 판정 | 이유 |
|---|---:|---|---|---|
| 이전 | 0.556 | Partisan Selective Sharing: The Biased Diffusion of Fact-Checking Messages on Social Media (2017) | 멂 | 정치 정보·양극화 |
| 이전 | 0.559 | Polarization and Partisan Selective Exposure (2010) | 멂 | 정치 정보·양극화 |
| 이전 | 0.588 | “News comes across when I’m in a moment of leisure”: Understanding the practices of incidental news consumption on social media (2018) | 멂 | 우연한 뉴스 노출 |
| 이전 | 0.597 | Accidental exposure to politics on social media as online participation equalizer in Germany, Italy, and the United Kingdom (2016) | 멂 | 정치 정보·양극화 |
| 이전 | 0.559 | Troubling Consequences of Online Political Rumoring (2011) | 멂 | 정치 정보·양극화 |
| 새 | 0.620 | Analyzing Public Opinion With Social Media Data During Election Periods: A Selective Literature Review (2018) | 일부 | 소셜미디어 자료와 여론조사 비교, 분야는 선거 |
| 새 | 0.592 | Looking the Other Way: Selective Exposure to Attitude-Consistent and Counterattitudinal Political Information (2009) | 멂 | 정치 정보 선택 |
| 새 | 0.584 | 유해성 정보공개 효과연구: 흡연정도와 메시지 소구 전략을 중심으로 (2025) | 일부 | 담배 유해성 공개 광고, 자료 감시는 아님 |
| 새 | 0.581 | Designing a News Big Data-Based Issue Monitoring System for Social Policy Agenda Setting (2025) | 일부 | 뉴스 자료로 정책 이슈 감시, 소셜미디어·담배는 아님 |
| 새 | 0.598 | The combined well-being effects of social media activities: how self-affirmation can buffer against upward social comparisons on Instagram (2025) | 멂 | SNS와 안녕감 |
