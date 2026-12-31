# media-paper-review

**논문을 투고하기 전에, 고칠 곳과 그 근거가 되는 문장을 함께 보여 줍니다.**

[![ci](https://github.com/KimJaewon22/media-paper-review/actions/workflows/ci.yml/badge.svg)](https://github.com/KimJaewon22/media-paper-review/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-1F3B73)
![LangGraph](https://img.shields.io/badge/LangGraph-1F3B73)
![FastAPI](https://img.shields.io/badge/FastAPI-1F3B73)

![검토 결과 화면. 왼쪽에 지적 목록, 가운데에 지적의 이유와 원고에서 인용한 문장, 오른쪽에 그 문장이 강조된 원고가 보입니다](docs/result-screen.png)

<sub>화면 설명용 가상 원고와 직접 작성한 예시 지적입니다. AI의 실제 검토 결과가 아닙니다.</sub>

미디어·커뮤니케이션 논문을 위한 로컬 웹 도구입니다. PDF를 올리면 고칠 곳을 쪽 번호, 원문 인용, 수정 방법과 함께 우선순위로 정리합니다. 학회 논문을 직접 써 본 경험에서 시작했고, 구현에는 Claude Code를 사용했습니다. 심사 결과를 예측하거나 심사를 대신하지 않습니다.

## 풀려는 문제

LLM에게 논문 심사를 맡기면 세 가지 문제가 자주 생깁니다.

- 원고에 있는 내용을 "없다"고 합니다.
- 분야의 정상적인 관행을 결함으로 봅니다.
- 근거 문장 없이 일반론을 말합니다.

그래서 모든 지적에 원고에서 실제로 찾을 수 있는 인용문을 요구합니다. 인용문이 원고에 있는지는 코드가 확인하고, 별도의 검증 단계가 원고 전문을 보며 지적을 다시 따져 봅니다.

## 핵심 결과: 에이전트를 늘려도 나아지지 않았습니다

공개 논문 3편에 오류 18개를 일부러 넣고, 구성별로 몇 개를 찾는지 비교했습니다.

| 구성 | 찾은 오류(엄격 기준) | API 환산 비용(3편) |
|---|---:|---:|
| 단일 호출 | **9/18** | $1.88 |
| 단일 호출 + 검증 1회 | **9/18** | $2.84 |
| 멀티에이전트 v3, 1차 | 7/18 | $5.53 |
| 멀티에이전트 v3, 2차 | 7/18 | $5.60 |

멀티에이전트는 비용이 약 3배였지만 단일 호출보다 낫다는 근거를 얻지 못했습니다. 이후 화면의 기본값은 **원고 검토 1회와 근거 검증 1회**로 이루어진 빠른 검토로 바꿨습니다([기록](docs/decisions/005-quick-mode-and-limitations.md)).

개발용 논문 3편으로 잰 이전 프롬프트의 결과이며, 지금 버전의 성능은 다시 재지 않았습니다. 오탐률과 사람 평가도 아직 측정하지 않았습니다. 자세한 표와 한계는 [docs/results/dev.md](docs/results/dev.md)에 있습니다.

## 구조

```mermaid
flowchart LR
    A[원고 PDF] --> B[전처리]
    B --> C[그림 읽기<br/>있을 때만]
    C --> D[원고 검토]
    D --> E[근거 검증]
    E --> F[인용문·수치 확인]
    F --> G[보고서]
    H[(문헌 색인<br/>BM25 + BGE-M3)] -. 읽어 볼 만한 문헌 .-> G
    classDef ai fill:#1F3B73,color:#fff,stroke:#1F3B73
    class C,D,E ai
```

파란 단계만 AI가 맡고, 나머지는 코드가 합니다.

| 역할 | 방법 |
|---|---|
| 원고 검토, 근거 검증 | Claude 또는 Codex CLI(구독 로그인, LLM API 키 사용 안 함) |
| 통계 재계산, 참고문헌 대조, 인용문 위치 확인 | 코드 |
| 관련 문헌 검색 | BM25 + BGE-M3 결합 검색, 한국어 형태소 분석(Kiwi) |
| 흐름 관리, 이어서 실행 | LangGraph, SQLite 체크포인트 |
| 화면 | FastAPI, 순수 JavaScript |

## 주요 설계 결정

1. **코드로 되는 일은 코드가 합니다.** 통계 재계산, 참고문헌 대조, 인용문 확인에는 LLM을 쓰지 않습니다.
2. **지적과 검증을 나눕니다.** 검증 단계는 앞 단계의 추론을 보지 못합니다. "원고에 답이 있다"며 지적을 물리치려면 그 답의 인용문이 원고에 실제로 있어야 합니다.
3. **모든 호출이 원고 전문을 봅니다.** 원고를 조각내지 않고 프롬프트 앞에 똑같이 두어 캐시를 재사용합니다([실험](docs/decisions/001-prompt-cache.md)).

## 실패에서 배운 것

- 심사 프롬프트 초안에 개발용 정답과 겹치는 표현이 있었습니다. v3를 처음 실행하기 전에 뺐습니다([기록](docs/decisions/004-prompt-leakage.md)).
- 참고문헌 자동 대조의 오탐이 논문당 10개를 넘어 진짜 누락이 묻혔습니다. 원문을 다시 확인하게 해 0~3개로 줄였습니다.
- 두 검토 방식을 합친 통합 검토를 만들었지만, 실행 전에 정한 기준에 못 미쳐(6/18) 채택하지 않았습니다([기록](docs/decisions/014-unified-review.md)).

나머지 결정과 이유는 [docs/decisions](docs/decisions)에 있습니다.

## 실행

Python 3.12, [uv](https://docs.astral.sh/uv/), 구독으로 로그인한 Claude Code CLI가 필요합니다.

```
uv sync
uv run python -m paper_agent.api.app      # http://127.0.0.1:8765
```

테스트는 LLM 없이 돌아갑니다.

```
uv run pytest
uv run ruff check .
```

관련 문헌 검색까지 쓰려면 `uv sync --group models`로 설치한 뒤 [airflow/README.md](airflow/README.md)의 명령으로 색인을 만듭니다. 색인이 없어도 원고 검토는 됩니다. 단계별 모델은 `src/paper_agent/settings.py`의 `STAGES` 표에서 바꿉니다.

## 한계와 주의

- **원고 본문과 그림이 외부로 전송됩니다**(기본값은 Claude CLI, Anthropic). 화면에서 동의해야 시작합니다. 공동저자의 동의와 학술지의 AI 이용 규정을 먼저 확인하세요.
- 지적이 학술적으로 타당한지 사람이 평가한 적은 없습니다. 분야 관행 표도 전문가 검토 전 초안입니다.
- 관련 문헌은 읽어 볼 만한 후보입니다. 빠뜨린 선행연구를 가려내지는 못합니다.
- Airflow 컨테이너는 실행해 보지 않았습니다. 색인은 CLI로 만들었습니다.

## 출처와 이용 조건

점검에 쓰는 지식 자료의 출처와 조건은 [SOURCES.md](src/paper_agent/checks/knowledge/SOURCES.md)에 있습니다. 글꼴(Pretendard, DejaVu)의 라이선스 파일은 `src/paper_agent/api/static`에 있습니다. 이 저장소의 코드에는 아직 별도의 오픈소스 라이선스를 정하지 않았습니다.
