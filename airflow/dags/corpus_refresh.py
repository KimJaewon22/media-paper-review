"""문헌 코퍼스 갱신 DAG (Airflow 3 TaskFlow). 로직은 paper_agent.rag.corpus에 있고 여기서는 감싸기만 한다.

태스크 사이에는 경로와 건수만 넘긴다. LLM은 쓰지 않는다.
"""
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, get_current_context, task

from paper_agent.rag import corpus


def _config() -> corpus.CorpusConfig:
    """기본값은 지금 색인과 같은 구성이다. 직전 실행의 논문을 모두 이어받고 핵심 국내 학술지만 다시 받는다."""
    return corpus.CorpusConfig(
        strategy=os.environ.get("CORPUS_STRATEGY", "core"),
        per_journal=int(os.environ.get("CORPUS_PER_JOURNAL", "200")),
        carry_from=os.environ.get("CORPUS_CARRY_FROM", "latest"),
        target=int(os.environ.get("CORPUS_TARGET", "5000")),  # 품질 검사는 이 값의 절반보다 적으면 실패한다
        max_requests=int(os.environ.get("CORPUS_MAX_REQUESTS", "200")),  # 편수를 모르는 학술지는 10회로 잡는다
        embedder=os.environ.get("CORPUS_EMBEDDER", "bge-m3"),
        kci=os.environ.get("CORPUS_KCI", "off"),
        max_new_embeddings=int(os.environ["CORPUS_MAX_NEW_EMBEDDINGS"]) if os.environ.get("CORPUS_MAX_NEW_EMBEDDINGS") else None,
    )


def _step(name: str, previous: dict) -> dict:
    result = getattr(corpus, name)(Path(previous["run_dir"]), _config())
    return {**result, "run_dir": previous["run_dir"]}


@dag(
    dag_id="corpus_refresh",
    schedule="@weekly",
    start_date=datetime(2026, 12, 27, tzinfo=UTC),
    catchup=False,  # 밀린 주를 한꺼번에 돌리지 않는다
    max_active_runs=1,
    # 429에서 다시 시도하면 안 되는 수동 실행은 CORPUS_RETRIES=0
    default_args={"retries": int(os.environ.get("CORPUS_RETRIES", "2")), "retry_delay": timedelta(minutes=5)},
    tags=["corpus"],
)
def corpus_refresh():
    @task
    def harvest() -> dict:
        context = get_current_context()
        # Airflow 3의 수동 실행은 logical_date가 없을 수 있다.
        when = context.get("logical_date") or context["dag_run"].run_after
        run_dir = corpus.run_dir_for(when.date().isoformat())
        return {**corpus.harvest(run_dir, _config()), "run_dir": str(run_dir)}

    @task
    def normalize(previous: dict) -> dict:
        return _step("normalize", previous)

    @task
    def quality_gate(previous: dict) -> dict:
        return _step("quality_gate", previous)

    @task
    def embed(previous: dict) -> dict:
        return _step("embed", previous)

    @task
    def upsert_new_collection(previous: dict) -> dict:
        return _step("upsert_new_collection", previous)

    @task
    def shared_index_check(previous: dict) -> dict:
        return _step("shared_index_check", previous)

    @task
    def swap_alias(previous: dict) -> dict:
        return _step("swap_alias", previous)

    @task
    def report(previous: dict) -> dict:
        return _step("report", previous)

    report(swap_alias(shared_index_check(upsert_new_collection(embed(quality_gate(normalize(harvest())))))))


corpus_refresh()
