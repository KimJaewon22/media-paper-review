# 사전 조사: 실패하기 쉬운 지점과 설계 반영

조사일 2026-12-22. 자료 62건.
**읽은 깊이**: `●` 본문이나 원자료를 열어 확인, `○` 검색 결과의 초록·발췌만 확인. `○`의 세부 수치는 인용 전에 원문을 다시 본다.
이슈 보고와 개인 블로그는 재현 조건이 다를 수 있어 우리 환경에서 다시 잰다.

## 1. 결론: 설계에서 바꾼 것 12가지

| # | 조사 결과 | 바꾼 것 |
|---|---|---|
| 1 | `--fork-session`은 대화 캐시를 거의 못 쓴다는 재현 보고가 있고, 개발팀도 확인했다. 변경 기록에서 해결 항목을 찾지 못했다 [1, 2, 9] | 세션 분기를 기본안에서 내렸다. **원고를 시스템 프롬프트에 넣고 독립 호출끼리 앞부분을 공유**하는 방식이 1순위 |
| 2 | 추론 없이 끝난 턴 다음의 재개·분기에서 캐시를 잃는다 [3]. git 폴더에서는 상태가 바뀔 때마다 캐시가 깨진다 [4] | git이 아닌 전용 폴더에서 실행, CLI 버전 고정, 호출마다 캐시 적중 검사 |
| 3 | 심사평을 검색해 넣은 RAG는 Claude의 심사 품질을 떨어뜨렸다. 검색량이 늘수록 나빠졌다 [21] | 심사평 사례 300건을 프롬프트에 넣지 않는다. RAG는 문헌과 방법 기준에만, 주장당 최대 5건 |
| 4 | 전문가가 꼽은 AI 심사의 최대 약점은 분야 관행을 모르는 지적(54건), 다음은 과한 요구(46건), 원고에 있는데 없다고 하는 오독(37건) [20] | 분야 관행 표를 만들고, 검증 단계에 "관행상 정상인가", "범위를 넘는 요구인가" 항목 추가 |
| 5 | 위 오독은 다른 절이나 부록에 답이 있을 때 생겼다 [20] | 검증자에게 해당 페이지만 주던 설계를 폐기. **전문을 보고 "없음"을 반증**하게 한다 |
| 6 | LLM은 저자가 이미 밝힌 한계를 되풀이하는 경향이 사람보다 4.5배 강했다 [24] | 저자가 인정한 한계는 표시하고 순위를 내린다 |
| 7 | 같은 지적을 할 확률이 AI끼리 20.9%, 사람끼리 3.4% [20] | 심사위원 3인의 담당 범위와 받는 자료를 다르게 한다 |
| 8 | OpenAlex의 KCI 논문 수록률은 84.2%지만 2022년은 64.8%까지 떨어진다 [38] | KCI Open API를 선택에서 **필수**로 올렸다. 연도별 수록률을 먼저 잰다 |
| 9 | 재순위 모델이 CPU에서 후보 30개에 약 20초 걸렸다는 측정이 있다 [48] | 재순위는 기본 꺼짐. 후보를 합쳐 한 번만, int8로 시험 |
| 10 | LangGraph는 병렬 노드 하나가 예외를 내면 나머지를 취소한다 [53] | 심사 노드는 예외를 던지지 않고 실패 상태를 반환한다 |
| 11 | PyMuPDF는 AGPL이다. PyMuPDF와 opendataloader의 벤치마크는 각자 만든 쪽이 1등이다 [42, 43] | 공개 벤치마크를 믿지 않고 우리 논문으로 고른다. 라이선스를 선정 조건에 넣는다 |
| 12 | LLM 심판은 순서, 길이, 자기 모델 선호 편향이 있다 [30~34] | 최종 결론은 정답표와 사람이 낸다. LLM 심판은 순서를 바꿔 두 번 돌린 보조 지표로만 |

## 2. CLI 실행과 캐시

| # | 자료 | 핵심 |
|---|---|---|
| 1 ● | [claude-code #77306](https://github.com/anthropics/claude-code/issues/77306) | 분기 시 시스템 프롬프트에 세션 ID 경로가 들어가 앞부분이 달라진다. 일반 재개는 53,652토큰을 캐시로 읽었고 분기는 35,513을 읽고 18,660을 다시 썼다. 2.1.247에서도 재현 |
| 2 ● | [Claude Code CHANGELOG](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md) | 2.1.267부터 `--system-prompt` 세션은 프롬프트를 한 번만 기록. 2.1.354에서 `claude -p`의 캐시 누락 1건 수정. 키워드로 찾은 범위에서 #77306, #100065의 해결 항목은 없었음 |
| 3 ● | [claude-code #100065](https://github.com/anthropics/claude-code/issues/100065) | Opus 5.5, Sonnet 5.5, Fable 5.1에서 추론 없는 턴 뒤 재개·분기하면 메시지 캐시를 잃음. 10회 중 10회 |
| 4 ○ | [#78720](https://claudeissues.com/issue/78720-bug-p-resume-from-a-git-repo-any-git-status-change-between-turns-invalidates-the) | git 폴더에서는 상태 변화가 시스템 프롬프트를 바꿔 캐시가 무효화. git이 아닌 폴더에서는 정상 |
| 5 ○ | [#91971](https://claudeissues.com/issue/91971-prompt-cache-never-hits-across-chained-p-resume-calls-even-at-minimum-config) | `-p --resume`을 이어도 대화 부분이 캐시로 읽히지 않음 |
| 6 ○ | [#93490](https://claudeissues.com/issue/93490-bug-resume-never-hits-the-prompt-cache-past-the-static-prefix-on-fable-5-1-opus) | 재개할 때마다 전체 대화를 다시 씀 |
| 7 ○ | [#34629](https://claudeissues.com/issue/34629-bug-prompt-cache-regression-in-print-resume-since-v2-1-69-cache-read-never-grows) | 2.1.69 무렵 회귀로 비용이 약 20배. 버전에 따라 동작이 바뀐다는 증거 |
| 8 ○ | [#87137](https://claudeissues.com/issue/87137-bash-tool-description-embeds-the-per-session-url-so-every-resume-invalidates-the) | 도구 설명에 세션별 주소가 들어가 캐시 전체 무효화. 도구를 끄는 근거 |
| 9 ● | [프롬프트 캐싱 문서](https://code.claude.com/docs/en/prompt-caching) | 앞부분이 완전히 같아야 적중. 같은 폴더의 병렬 세션은 서로의 캐시를 읽을 수 있음. 모델마다 캐시가 따로 |
| 10 ● | [CLI 참조](https://code.claude.com/docs/en/cli-reference) | `--system-prompt-file`, `--effort`, `--tools ""`의 공식 동작 |
| 11 ○ | [Windows에서 claude -p 실행기](https://dstreefkerk.github.io/2026-01-running-claude-code-from-windows-cli) | 긴 내용은 stdin, 짧은 시스템 프롬프트, UTF-8 명시. `claude -p` 안에서 에이전트를 중첩하면 멈춤 |
| 12 ○ | [#42538](https://github.com/anthropics/claude-code/issues/42538) | CP949 Windows에서 한글 출력 깨짐 보고 |
| 13 ○ | [Cursor 포럼: stdin 한글 손상](https://forum.cursor.com/t/windows-cursor-hooks-stdin-corrupts-utf-8-text-before-hook-script-receives-it/162295) | 다른 도구에서도 CP949 환경의 stdin이 한글을 손상. 왕복 시험이 필요 |
| 14 ○ | [Anthropic 릴리스 요약](https://releasebot.io/updates/anthropic) | `claude -p`가 답의 마지막 부분만 돌려주던 버그 수정. 최신 버전과 잘림 검사가 필요 |
| 15 ● | [구독으로 Agent SDK 사용](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan) | `claude -p`는 현재 구독 한도에서 차감 |
| 16 ● | [법률·준수 안내](https://code.claude.com/docs/en/legal-and-compliance) | 내 구독으로 타인의 요청을 처리할 수 없음 |

## 3. 논문 검토 AI의 성능과 약점

| # | 자료 | 핵심 |
|---|---|---|
| 17 ● | [Skepthical 벤치마크](https://arxiv.org/abs/2611.17052) | 다중 에이전트 70.6% 대 최고 단일 모델 61.3%(천체물리, 유의), ML에서는 유의차 없음. 구조화 프롬프트만으로 Claude Code가 32~39%p 상승 |
| 18 ● | [ScholarPeer](https://arxiv.org/abs/2601.22638) | 질문·답변 단계 제거 시 하락폭 최대(85→59%) |
| 19 ● | [PAT](https://arxiv.org/abs/2606.28277) | 전문을 본 채 구간별 추론량 배분. 저자 90% 이상이 도움이 됐다고 답했지만 "대체로 근거 있음"은 56~65% |
| 20 ● | [AI 심사위원 전문가 평가](https://arxiv.org/abs/2605.20668) | 정확도 82~86%(최고 평점 인간 92.3%). 약점 분류는 위 표 참고 |
| 21 ● | [PeerCheck (ACL Findings 2026)](https://aclanthology.org/2026.findings-acl.1170.pdf) | RAG 역설. 사람 평가에서 RAG 5.90점, 구조화 프롬프트 6.68점. 시험한 Claude는 3.7 Sonnet이라 최신 모델은 다를 수 있음 |
| 22 ● | [DIAGPaper](https://arxiv.org/abs/2601.07611) | 저자 반박 단계 제거 시 F1 50.2→45.2로 하락폭 최대 |
| 23 ● | [PaperOrchestra](https://arxiv.org/abs/2604.05018) | 작성 에이전트. 실존 문헌 대조, 점수 하락 시 되돌리기 |
| 24 ○ | [LLM 심사의 위험 분석](https://arxiv.org/abs/2412.01708) | 저자가 밝힌 한계를 되풀이. 불완전한 원고에 높은 점수 |
| 25 ○ | [PRAIB](https://arxiv.org/abs/2605.29815) | 리뷰 11,000건 분석. LLM 평점은 편차가 작고 긍정 편향, 과신 |
| 26 ○ | [자동 심사의 장단점](https://arxiv.org/abs/2509.19326) | 1,683편. 강점은 잘 쓰지만 약점 발견과 품질에 따른 조절이 약함 |
| 27 ○ | [LLM이 심사위원일 때](https://arxiv.org/abs/2509.09912) | 사람은 신규성·명료성, LLM은 실증 엄밀성에 치우침 |
| 28 ○ | [Liang 외, NEJM AI](https://arxiv.org/abs/2310.01783) | 82.4%가 일부 인간 심사평보다 유용하다고 응답. 방법론 비판의 깊이는 부족 |
| 29 ○ | [Thelwall: 부서 심사와 비교](https://arxiv.org/abs/2601.18945) | 정보·저널리즘·커뮤니케이션 학과 소속 연구. 출간 논문 평가에서 LLM 보고서의 통찰이 전문가보다 낮음 |

## 4. 평가 방법과 다중 에이전트

| # | 자료 | 핵심 |
|---|---|---|
| 30 ○ | [LLM 심판 편향 완화 평가](https://arxiv.org/abs/2604.23178) | 문체 편향이 가장 큼(0.76~0.92) |
| 31 ○ | [위치 편향 연구](https://arxiv.org/abs/2406.07791) | 위치 편향은 우연이 아니며 심판과 과제에 따라 다름 |
| 32 ○ | [LLM 심판 평가 체계](https://arxiv.org/abs/2408.13006) | 같은 입력에도 판정이 뒤집히는 자체 불일치 |
| 33 ○ | [LLM 심판 조사 논문](https://arxiv.org/abs/2411.15594) | 편향 6종과 위치 편향 측정법 |
| 34 ○ | [자기 선호 편향](https://arxiv.org/abs/2604.22891) | 자기 출력을 체계적으로 선호하거나 기피 |
| 35 ○ | [MAST: 다중 에이전트 실패 원인](https://arxiv.org/abs/2503.13657) | 실패 14종, 원인은 설계·에이전트 간 불일치·검증. 단일 에이전트 대비 이득이 작은 경우가 많음 |

## 5. 문헌 데이터와 검색

| # | 자료 | 핵심 |
|---|---|---|
| 36 ○ | [LitSearch](https://arxiv.org/abs/2407.18940) | 의미 검색이 BM25보다 recall@5 24.8%p 높음. LLM 재순위는 +4.4%p. 인용문을 그대로 질의로 쓰면 잡음이 큼 |
| 37 ● | [Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval) (발췌) | 검색 실패 49%, 재순위 포함 67% 감소. 자사 데이터 결과 |
| 38 ● | [KCI 논문의 OpenAlex 수록 분석](https://journal.kci.go.kr/kslis/archive/articleView?artiId=ART003408251) | 454,471편 중 84.2%. 2019년 96.1%에서 2022년 64.8%. 초록 보유율은 보고하지 않음 |
| 39 ○ | [OpenAlex 언어 메타데이터](https://arxiv.org/abs/2409.10633) | 언어 표기가 부정확하고 영어를 과대 추정. 언어는 본문으로 판별 |
| 40 ○ | [OpenAlex 요금·키](https://developers.openalex.org/api-reference/authentication) | 무료 키로 하루 1달러어치 |
| 41 ○ | [KCI 인용정보 API (공공데이터포털)](https://www.data.go.kr/en/data/15084727/openapi.do) | 공식 API가 있음. 초록 제공 여부는 확인 못 함 |
| 42 ○ | [opendataloader-bench](https://github.com/opendataloader-project/opendataloader-bench) | 종합 0.907, docling 0.882. 만든 쪽의 측정. AGPL 엔진은 목록에서 제외 |
| 43 ○ | [PyMuPDF 대 Docling 정리 글](https://discuss.pytorch.kr/t/pymupdf-vs-docling/12120) | PyMuPDF 쪽 측정에서는 PyMuPDF 우세. Docling은 버전에 따라 표 점수가 약 9점 차이 |
| 44 ○ | [표 추출 벤치마크](https://arxiv.org/abs/2603.18652) | 파서 21종, 표 451개. 파서 간 격차가 큼 |
| 45 ○ | [PDF 파서 비교 연구](https://arxiv.org/abs/2410.09871) | 과학 문서는 규칙 기반 파서에 특히 어려움 |
| 46 ○ | [Kiwi 검색 실측](https://wikidocs.net/389782) | "규제를" 검색이 원문 색인에서는 0건, Kiwi 색인에서는 적중. 복합명사 분리는 따로 확인 필요 |
| 47 ○ | [Kiwi 앙상블 검색 예제](https://wikidocs.net/231609) | Kiwi 토크나이저를 BM25에 붙이는 방법 |
| 48 ○ | [재순위 비용 실측](https://myforgelabs.github.io/myforge-vault-1111/wiki/reranker-cost-optimization-not-size.en/) | v2-m3 CPU 20.9초, base 5.4초(후보 30개). 메모리 약 4.5GB |
| 49 ○ | [BGE-M3 ONNX](https://huggingface.co/a-ivanovitch/bge-m3-onnx) | CPU에서 약 1.27배 빨라지는 데 그침 |
| 50 ○ | [INT8 이식성 연구](https://arxiv.org/abs/2609.16085) | CPU 명령어 지원에 따라 int8이 더 느릴 수도 있음 |
| 51 ○ | [한국어 재순위 모델](https://huggingface.co/dragonkue/bge-reranker-v2-m3-ko) | 한국어 최적화, Apache-2.0 |
| 52 ○ | [Qdrant 하이브리드 검색](https://qdrant.tech/documentation/search-tuning/hybrid-search/) | 의미·키워드 후보를 서버에서 결합 |

## 6. 실행 구조와 보안

| # | 자료 | 핵심 |
|---|---|---|
| 53 ○ | [LangGraph 포럼: 병렬 실패](https://forum.langchain.com/t/parallel-nodes-how-to-manage-failures-or-exceptions/3226) | 한 노드의 예외가 형제 노드를 취소 |
| 54 ○ | [LangGraph 체크포인트 문서](https://docs.langchain.com/oss/python/langgraph/checkpointers) | 성공한 병렬 노드의 결과는 저장되어 재개 때 다시 실행하지 않음 |
| 55 ○ | [체크포인트 운영 회고](https://pub.towardsai.net/langgraph-checkpointing-is-not-free-a-production-postmortem-398bc86861f4) | 상태가 커져 저장소가 급증. 원고 본문을 상태에 넣지 않을 근거 |
| 56 ○ | [LangGraph 재작성 회고](https://dev.to/elenarevicheva/three-langgraph-rewrites-what-production-checkpointing-actually-taught-me-ok9) | 모든 노드를 멱등으로 |
| 57 ● | [Airflow 설치 조건](https://airflow.apache.org/docs/apache-airflow/stable/installation/prerequisites.html) (발췌) | 메모리 4GB 권장, Windows는 WSL2나 컨테이너 |
| 58 ○ | [Airflow 3 Compose 실수 5가지](https://dev.to/de_clerke/5-docker-compose-mistakes-that-broke-my-airflow-3-setup-20n1) | `db init`이 사라지고 `db migrate`로 바뀜. 지연 작업이 오류 없이 멈추는 사례 |
| 59 ○ | [Airflow 문서 수집 예제](https://pyimagesearch.com/2026/06/08/run-an-apache-airflow-dag-with-docker-compose-and-postgresql/) | 해시로 중복을 막는 RAG 수집 DAG |
| 60 ○ | [숨은 지시문 사례 분석](https://arxiv.org/abs/2507.06185) | arXiv 원고 18편에서 AI 심사를 조종하는 숨은 지시문 발견 |
| 61 ○ | [원고 내 지시문 공격과 방어](https://arxiv.org/abs/2511.01287) | 탐지로 크게 줄지만 적응형 공격은 일부 통과 |
| 62 ○ | [심사 조종과 2단계 방어](https://arxiv.org/abs/2512.20405) | PDF에 숨긴 지시로 심사를 유리하게 유도 |

## 7. 조사로 풀지 못해 직접 재야 하는 것

1. 시스템 프롬프트에 원고를 넣는 방식이 이 PC의 CLI 버전에서 실제로 캐시를 공유하는지 (1번 프롬프트)
2. 캐시 읽기가 구독 한도에서 얼마로 계산되는지
3. 국내 미디어 학술지의 초록 보유율과 KCI API의 초록 제공 여부 (4번 프롬프트)
4. 한국어 미디어 논문에서의 AI 심사 품질. 찾은 연구는 대부분 영어 ML 논문이다
5. 이 PC에서 임베딩·재순위 속도
