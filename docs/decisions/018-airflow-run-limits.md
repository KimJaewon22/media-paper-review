# 018. 수동 실행의 한도를 환경변수로 정한다 (2026-12-31)

## 문제
첫 실제 Airflow 실행에 필요한 두 가지를 DAG가 지키지 못했다.
- `retries=2`가 고정이라 429에도 5분 뒤 다시 시도하고, 다시 만든 태스크는 요청 상한을 처음부터 센다.
- 새로 임베딩할 논문이 많아도 그대로 계산한다(CPU에서 몇 시간이 걸릴 수 있다).

## 결정
- `CorpusConfig.max_new_embeddings`(환경변수 `CORPUS_MAX_NEW_EMBEDDINGS`): 새로 계산할 벡터 수가 넘으면
  모델을 올리기 전에 `EmbedLimit`로 멈춘다. 저장해 둔 벡터는 세지 않는다. 기본은 상한 없음.
- DAG의 `retries`는 `CORPUS_RETRIES`로 덮을 수 있다. 기본 2.

## 버린 안
- Airflow cluster policy(`airflow_local_settings.py`)로 밖에서 덮기: 저장소 코드는 그대로지만, 설정 폴더가 빠지면
  조용히 한도 없이 돈다.

## 남은 것
상한은 `embed`에서 검사하므로 `harvest`의 요청은 이미 나간 뒤다. 1,000은 이번 실행의 값이며 적정값은 미측정이다.
