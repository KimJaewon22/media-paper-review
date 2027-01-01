# corpus_refresh를 WSL의 Airflow에서 실행한 기록 (2026-12-31)

실제 데이터로 세 번 돌렸다. 처음은 **`airflow dags test`로 1회 수동 실행**(B), 그 뒤 `airflow standalone`에서
DAG를 켤 때 생긴 예약 실행 1회(C)와 CLI로 요청해 스케줄러가 돌린 같은 날짜 재실행 1회(D)다.
화면에서의 조작, 주간 자동 실행, 반복 운영은 확인하지 않았다.
LLM 호출과 유료 API는 쓰지 않았다. 실행은 복사본에서 했고 원본 `.work`의 서비스 색인은 `corpus_2026-12-24` 그대로다.

## 환경

| 항목 | 값 |
|---|---|
| OS | WSL2, Ubuntu 26.04.1 LTS, 커널 6.18.58.1 |
| CPU, 메모리 | 8스레드, WSL에 7.6GiB (실행 전 가용 7.03GiB). GPU 없음 |
| 도구 | uv 0.14.0, Python 3.12.16 (모두 WSL 홈, sudo 안 씀) |
| 패키지 | apache-airflow 3.4.1, torch 2.16.0+cpu, sentence-transformers 6.3.0, transformers 5.27.1, qdrant-client 1.21.0, numpy 2.5.5, pydantic 2.14.4 |
| 의존성 확인 | `uv pip check` 호환 |
| 코드 | 이 공개본으로 옮기기 전의 개발 저장소. Windows 저장소를 `/mnt/c`에서 `PYTHONPATH`로 읽음 |
| 데이터 | `.work`의 `corpus`, `qdrant`, `http_cache`와 BGE-M3 캐시를 `~/pa-airflow/`로 복사. 원고 폴더와 `approval.json`은 복사하지 않음 |
| 디스크 | 실행 전 C: 여유 22GiB. `~/pa-airflow` 4.3GB(실패한 시험 폴더 포함), uv 캐시 2.1GB |

`airflow dags list-import-errors`: 0건. 원본 `.work/corpus`, `qdrant`, `http_cache`의 파일 해시는 실행 전후가 같다.

## A. 가짜 데이터 시험

`tests/test_corpus.py`의 가짜 OpenAlex와 hash 임베더를 실제 DAG 코드에 끼워 `airflow dags test`로 돌렸다
(`airflow/wsl/fake_run.sh`, 별도 폴더). 검색 품질이나 소요 시간의 근거가 아니다.

| 실행 | 결과 |
|---|---|
| 2026-12-28 | 8단계 모두 success, 40편 |
| 2026-12-29, 새 임베딩 상한 0 | `embed` failed (1회만 시도, "새로 임베딩할 논문 40편 > 상한 0편"), 뒤 4단계 upstream_failed |

## B. 실제 데이터 실행 (실행 날짜 2026-12-31, UTC)

06:36:12Z부터 06:58:52Z까지(22분 40초). 종료 코드 0.

| 단계 | 상태 | 시도 | 소요(초) |
|---|---|---|---|
| harvest | success | 1 | 100.1 |
| normalize | success | 1 | 7.8 |
| quality_gate | success | 1 | 0.9 |
| embed | success | 1 | 0.8 |
| upsert_new_collection | success | 1 | 152.2 |
| shared_index_check | success | 1 | 1066.6 |
| swap_alias | success | 1 | 4.6 |
| report | success | 1 | 4.7 |

### 편수, 요청, 임베딩

| 항목 | 값 |
|---|---|
| 논문 편수 | 5,358 (국내 4,358, 해외 1,000 / 영어 2,930, 한국어 2,428) |
| 2026-12-24와 비교 | 추가 0편, 제외 0편 |
| 외부 요청 | OpenAlex 56회, 모두 200 (상한 198). 429 없음. 마지막 응답의 남은 무료 한도 99.4% |
| 새로 임베딩한 문서 | 0편 (`embed`의 `computed`) |
| KCI | 끔 |

응답 4,549건 중 가장 늦은 발행일은 2026-12-20이고, 12-24 이후 발행은 0건이었다.

### 품질 검사

- `quality_gate`: 입력 5,358, 통과 5,358, 빈 제목 0, 짧은 초록 0, 중복률 0.0, 실패 0건.
- `shared_index_check`: 통과. 질의 200개, 공통 논문 5,358편. Recall@10이 이전 색인 0.168132, 새 색인 0.168132.
  이 검사는 공통 논문의 색인이 망가졌는지만 본다.
- `swap_alias`: **승인 없이 교체됐다.** 편수 변화와 Recall 하락이 없어 승인 조건에 해당하지 않았다.
  바뀐 것은 WSL 복사본의 alias(`corpus_2026-12-24` → `corpus_2026-12-31`)뿐이다.

## C. DAG를 켤 때 생긴 예약 실행 (실행 날짜 2026-12-27)

`bash airflow/wsl/standalone.sh 2026-12-24`로 띄웠다(`CORPUS_CARRY_FROM=2026-12-24`). DAG를 켜자 요청한 적 없는
`scheduled__2026-12-27` 실행이 먼저 시작됐고, 요청한 재실행은 그 뒤에 돌았다(`max_active_runs=1`).
07:09:10Z부터 07:31:45Z까지, 8단계 모두 success(시도 1회).

- OpenAlex 56회(모두 200), 5,358편, 새 임베딩 문서 0편.
- `shared_index_check` 통과: Recall@10이 비교 대상(`corpus_2026-12-31`)과 같은 0.168132.
- `swap_alias`는 `skipped: older run_date`. 더 새 날짜의 alias를 덮지 않았다.
- 소요(초): harvest 98.5, normalize 7.6, quality_gate 2.0, embed 1.7, upsert 170.0, shared_index_check 1053.4, swap_alias 10.5, report 3.6.

## D. 같은 날짜 재실행 (실행 날짜 2026-12-31)

logical date `2026-12-31T06:00Z`로 `airflow dags trigger`를 했다(첫 실행은 00:00Z). 07:31:46Z부터 07:50:22Z까지,
8단계 모두 success(시도 1회).

| 비교 항목 | 첫 실행(B) | 재실행(D) |
|---|---|---|
| OpenAlex 요청 | 56 | 0 |
| 새 임베딩 문서 | 0 | 0 |
| harvest(초) | 100.1 | 3.2 |
| upsert_new_collection(초) | 152.2 | 10.2 |
| shared_index_check(초) | 1066.6 | 1067.6 |

`work/corpus/2026-12-31`의 파일 69개(`sqlite` 제외)는 첫 실행 직후 떠 둔 사본과 해시가 모두 같다. alias도
`corpus_2026-12-31` 그대로다. 저장한 수집 결과, 벡터, 컬렉션을 재사용했지만 **`shared_index_check`는 질의를 다시 임베딩해
시간이 줄지 않았다.** 첫 실행이 새 문서 0편이었으므로, 새 벡터를 만든 실행의 재실행은 확인하지 못했다.

실행 뒤 DAG를 다시 끄고 `standalone`을 종료했다.

## 실패와 원인

모두 가짜 데이터 시험에서 났다. 실제 데이터 실행의 실패는 0건이다. 실패한 시험에서 외부 요청은 0회였다(장부로 확인).
폴더는 `~/pa-airflow/fake.failed-1`~`3`에 남겨 두었다.

| 실행 | 증상 | 원인 |
|---|---|---|
| 1 | 첫 DAG run이 태스크 0개인데 success | 실행 날짜 12-22가 DAG의 `start_date`(12-27)보다 앞 |
| 1 | 둘째 DAG run의 `harvest` 실패("예상 200회 > 상한 198회") | 시험용 DAG가 실제 DAG 파일 경로로 코드를 올려, 태스크가 실제 설정으로 돌았음 |
| 2 | 1과 같음 | 수정 스크립트가 실패해 아무것도 바뀌지 않은 채 재실행 |
| 3 | `harvest` 실패(같은 메시지) | 날짜만 바뀌고 시험용 DAG는 고쳐지지 않음(파일 쓰기가 훅에 막힘) |
| 4 | 성공 | 시험용 DAG를 다시 씀 |

**주의:** `start_date`보다 앞선 날짜의 `dags test`는 아무것도 하지 않고 success로 끝난다. 종료 코드만 보면 안 된다.

## 실행 전에 바꾼 코드

- `CORPUS_MAX_NEW_EMBEDDINGS`: 새로 계산할 벡터가 이보다 많으면 계산 전에 멈춘다. 이번 값 1,000. 기본은 상한 없음.
- `CORPUS_RETRIES`: DAG의 재시도 횟수. 이번 값 0(429에서 다시 시도하지 않게). 기본은 2 그대로.
- `CORPUS_MAX_REQUESTS=198`: 마지막 호출의 내부 재시도 2회를 더해도 200을 넘지 않게.

품질 기준과 기존 시험은 바꾸지 않았다. 시험 3개를 더했다. 개발 저장소의 Windows에서 `uv run pytest` 650개 통과, `ruff` 통과.
결정 기록: `docs/decisions/018-airflow-run-limits.md`.

## 확인하지 못한 것

- **새 논문이 있는 실행.** 0편이어서 BGE-M3 문서 임베딩, 상한 1,000의 실제 동작, 새 벡터가 든 색인은 확인하지 못했다.
  (`shared_index_check`의 질의 임베딩은 실행됐다.)
- 승인 요구로 `swap_alias`가 멈추는 경우, 429·무료 한도 부족으로 멈추는 경우 (실제 실행에서 발생하지 않음).
- Airflow 화면의 로그인과 조작, 주기대로 도는 자동 실행, 재시도 동작, Docker Compose.
- WSL에서의 전체 시험(`pytest`)은 돌리지 않았다.
