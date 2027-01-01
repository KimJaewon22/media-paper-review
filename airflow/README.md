# corpus_refresh

**컨테이너 미실행.** 이 PC에는 Docker가 없다. 컨테이너는 Compose의 YAML 구문만 확인했고 이미지 빌드와 컨테이너 안의
실행은 미실행이다. DAG 파싱과 태스크 실행은 WSL의 Airflow 3.4.1에서 확인했다([기록](../docs/results/airflow_run.md)).
Airflow 없이도 CLI로 전부 실행된다.

## WSL (Docker 없이, sudo 없이)

Ubuntu에서 저장소 폴더로 가서 차례로 돌린다. 설치와 데이터는 `~/pa-airflow/`에 두며 원본 `.work`는 읽기만 한다.

    bash airflow/wsl/install.sh                                    # uv, Python 3.12, Airflow 3.4.1, torch(CPU)
    HF_SOURCE=/mnt/c/Users/<사용자>/.cache/huggingface/hub/models--BAAI--bge-m3 bash airflow/wsl/copy_data.sh
    bash airflow/wsl/fake_run.sh                                   # 가짜 데이터 8단계
    bash airflow/wsl/gate.sh                                       # 실제 실행 전 확인
    bash airflow/wsl/real_run.sh <YYYY-MM-DD>                      # dags test 1회
    bash airflow/wsl/standalone.sh                                 # 화면: http://localhost:8080 (사용자 admin)

- 비밀번호는 `~/pa-airflow/home/simple_auth_manager_passwords.json.generated`에 생긴다.
- 같은 날짜를 같은 조건으로 다시 돌리려면 그 실행의 `harvest_meta.json`에 적힌 `carry_from`을 넘긴다(2026-12-31은
  `bash airflow/wsl/standalone.sh 2026-12-24`). 빼면 그 사이에 생긴 실행을 이어받아 다시 수집한다. logical date는 같은
  UTC 날짜의 다른 시각으로 고른다.
- DAG를 켜면 지난 주기의 예약 실행이 하나 바로 생긴다. 요청을 쓰고 20분 남짓 걸렸다.
- `start_date`(2026-12-27)보다 앞선 날짜의 `dags test`는 태스크 0개로 success가 된다.
- `env.sh`를 읽지 않은 터미널에서 `airflow`를 쓰면 원본 `.work`를 가리킬 수 있다.

`env.sh`가 정하는 한도(결정 기록 [018](../docs/decisions/018-airflow-run-limits.md)):

| 환경변수 | 값 | 뜻 |
|---|---|---|
| `CORPUS_RETRIES` | 0 | DAG 재시도 횟수(기본 2) |
| `CORPUS_MAX_NEW_EMBEDDINGS` | 1000 | 새로 계산할 벡터가 넘으면 계산 전에 멈춤(기본 상한 없음) |
| `CORPUS_MAX_REQUESTS` | 198 | 실행 하나의 OpenAlex 요청 상한 |

## CLI

    uv run python -m paper_agent.rag.cli plan --target 400
    uv run python -m paper_agent.rag.cli coverage --set seed
    uv run python -m paper_agent.rag.cli run --date 2026-12-22 --embedder bge-m3
    uv run python -m paper_agent.rag.cli benchmark

KCI는 `run`이 받지 않는다. 먼저 `kci-fetch --run`으로 받고(하루 100회, 다음 날 같은 명령으로 이어받는다), 다 받은 뒤
`run --kci on`으로 넣는다. `kci-fetch`에 `--run`이 없으면 요청 없이 현재 상태와 남은 요청 추정만 출력한다. 하루 한도는 UNVERIFIED다.

DAG의 기본값은 `core` 구성이다. 직전 실행의 논문을 모두 이어받고(`CORPUS_CARRY_FROM=latest`), 핵심 국내 학술지
20종만 다시 받아 학술지당 200편까지 채운다. 직전 실행 뒤에 나온 논문은 상한과 상관없이 넣는다. 핵심이 아닌 학술지와
해외 논문은 새로 받지 않는다. KCI는 꺼 둔다(`CORPUS_KCI=off`, 승인 전).
이어받을 실행이 없으면 핵심 학술지만 모이며, 편수가 2,500보다 적으면 품질 검사에서, 지금 색인과 20% 넘게 다르면
`swap_alias`에서 멈춘다.
bge-m3는 `uv sync --group models`와 로컬 모델 캐시가 필요하다(코드는 내려받지 않는다).

산출물은 `.work/corpus/<날짜>/`에 있다. 같은 날짜로 다시 돌리면 저장한 응답과 벡터를 재사용한다.

## Docker

`.env`에 다음을 넣는다. 저장소에는 기본값이 없다.

    AIRFLOW_DB_PASSWORD=    # URL에 들어가므로 영숫자만
    AIRFLOW_ADMIN_PASSWORD=
    AIRFLOW_FERNET_KEY=     # python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
    AIRFLOW_JWT_SECRET=     # 긴 임의 문자열
    # 선택: OPENALEX_API_KEY, KCI_API_KEY, QDRANT_URL, HF_CACHE_DIR

컨테이너는 BGE-M3를 내려받지 않는다. `HF_CACHE_DIR`(기본 `./.work/hf`)은 컨테이너의 `HF_HOME`이 되므로
그 아래 `hub/`에 모델이 있어야 한다. 없으면 `embed` 태스크가 실패한다.

    docker compose up -d qdrant                     # 상시
    docker compose --profile airflow up -d --build  # 수집할 때만
    docker compose --profile airflow stop airflow-apiserver airflow-scheduler airflow-dag-processor airflow-triggerer postgres

화면은 http://127.0.0.1:8080 (사용자 `admin`). DAG는 꺼진 상태로 만들어진다.
Qdrant 서버를 CLI에서도 쓰려면 `.env`에 `QDRANT_URL=http://127.0.0.1:6333`을 넣는다. 없으면 `.work/qdrant` 로컬 모드다.
로컬 모드와 서버는 데이터를 공유하지 않는다.

## 백필과 재실행

- `catchup=False`, `max_active_runs=1`. 켜는 시점이 늦어도 밀린 주를 한꺼번에 돌리지 않는다.
- 과거 날짜 실행은 발행일 상한만 그 날짜로 둔다. OpenAlex의 그 시점 상태를 되돌리는 것은 아니다.
- 과거 날짜 실행은 더 최신 날짜의 alias를 덮지 않는다.
- 회귀 시험에 실패하면 `swap_alias`가 예외를 내고 alias는 그대로다.

## KCI 색인으로 바꾼 뒤의 주간 실행 (아직 만들지 않았다)

지금 DAG는 `CORPUS_KCI=off`가 기본이고 직전 실행에서 OpenAlex 행만 이어받는다. KCI가 든 색인으로 바꾼 뒤 그대로 돌면
KCI 없는 색인을 만든다(편수가 20% 넘게 줄면 `swap_alias`에서 멈춘다). 빠뜨리지 않으려면 다음이 필요하다.

1. 전체 받기가 끝나 있어야 한다(`kci-fetch --run`의 `"complete": true`). 덜 받았으면 `harvest`가 실패한다.
2. 컨테이너에 `CORPUS_KCI=on`.
3. 컨테이너의 작업 폴더에서 같은 `.work/kci`를 읽을 수 있어야 한다.
4. 새로 등록·수정된 논문을 받으려면 `harvest` 앞에 `kci-fetch --run --since YYYYMMDD` 단계를 더한다. 이 단계는 Airflow의
   자동 재시도(`retries=2`)를 꺼야 한다. `--since`의 실제 동작은 미확인이다.
5. `KCI_API_KEY`는 4번 단계에만 필요하다.
