"""DAG 구조와 Compose 구문. airflow는 설치하지 않고 가짜 airflow.sdk를 끼운다. 컨테이너 미실행."""
import ast
import importlib.util
import sys
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from paper_agent.rag import corpus

ROOT = Path(__file__).resolve().parents[1]
DAG_FILE = ROOT / "airflow" / "dags" / "corpus_refresh.py"


@pytest.fixture
def loaded(monkeypatch):
    seen: dict = {"calls": [], "options": None}

    class Node:
        def __init__(self, name, upstream):
            self.name, self.upstream = name, upstream

    def task(function):
        def call(*args):
            seen["calls"].append(Node(function.__name__, [a.name for a in args]))
            return seen["calls"][-1]
        seen.setdefault("functions", {})[function.__name__] = function
        return call

    def dag(**options):
        seen["options"] = options
        return lambda function: function

    package, sdk = types.ModuleType("airflow"), types.ModuleType("airflow.sdk")
    sdk.dag, sdk.task = dag, task
    sdk.get_current_context = lambda: seen["context"]
    package.sdk = sdk
    monkeypatch.setitem(sys.modules, "airflow", package)
    monkeypatch.setitem(sys.modules, "airflow.sdk", sdk)
    spec = importlib.util.spec_from_file_location("corpus_refresh_under_test", DAG_FILE)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    return seen


def test_task_order_and_options(loaded):
    assert [n.name for n in loaded["calls"]] == list(corpus.STAGES)
    assert [n.upstream for n in loaded["calls"]] == [[]] + [[s] for s in corpus.STAGES[:-1]]
    options = loaded["options"]
    assert options["max_active_runs"] == 1 and options["catchup"] is False and options["schedule"] == "@weekly"
    assert options["default_args"] == {"retries": 2, "retry_delay": timedelta(minutes=5)}


def test_tasks_pass_only_paths_and_counts(loaded, monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path))
    for stage in corpus.STAGES:
        monkeypatch.setattr(corpus, stage, lambda run_dir, config: {"path": str(run_dir), "count": 1})
    run = types.SimpleNamespace(run_after=datetime(2026, 12, 27, tzinfo=UTC))
    loaded["context"] = {"logical_date": None, "dag_run": run}
    value = loaded["functions"]["harvest"]()
    for stage in corpus.STAGES[1:]:
        value = loaded["functions"][stage](value)
        assert set(value) == {"path", "count", "run_dir"} and value["run_dir"].endswith("2026-12-27")


def test_no_llm_in_pipeline():
    files = [DAG_FILE, *(ROOT / "src" / "paper_agent" / "rag").glob("*.py")]
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                assert not any(n == "llm" or ".llm" in n or n.startswith(("llm.", "anthropic", "openai"))
                               for n in names), path


def test_compose():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    services = yaml.safe_load(text)["services"]
    assert "profiles" not in services["qdrant"] and services["qdrant"]["image"] == "qdrant/qdrant:v1.21.0"
    for name, service in services.items():
        assert not service["image"].endswith(":latest") and ":" in service["image"]
        assert all(p.startswith("127.0.0.1:") for p in service.get("ports", [])), name
        if name != "qdrant":
            assert service["profiles"] == ["airflow"], name
    assert "airflow db migrate" in text and "db init" not in text
    for secret in ("DB_PASSWORD", "ADMIN_PASSWORD", "FERNET_KEY", "JWT_SECRET"):
        values = [part.split("}")[0] for part in text.split("${AIRFLOW_" + secret)[1:]]
        assert values and all(v == ":-" for v in values), secret


def test_default_settings_keep_the_current_index_shape(loaded, monkeypatch):
    for name in ("CORPUS_STRATEGY", "CORPUS_CARRY_FROM", "CORPUS_TARGET", "CORPUS_KCI", "CORPUS_PER_JOURNAL",
                 "CORPUS_MAX_REQUESTS"):
        monkeypatch.delenv(name, raising=False)
    settings = loaded["functions"]["harvest"].__globals__["_config"]()
    assert (settings.strategy, settings.carry_from, settings.kci) == ("core", "latest", "off")
    assert settings.target // 2 >= 2500 and settings.max_requests >= 10 * 20


def test_environment_can_turn_off_retries(monkeypatch, request):
    monkeypatch.setenv("CORPUS_RETRIES", "0")
    assert request.getfixturevalue("loaded")["options"]["default_args"]["retries"] == 0


def test_embed_limit_is_read_from_environment(loaded, monkeypatch):
    make = loaded["functions"]["harvest"].__globals__["_config"]
    monkeypatch.delenv("CORPUS_MAX_NEW_EMBEDDINGS", raising=False)
    assert make().max_new_embeddings is None
    monkeypatch.setenv("CORPUS_MAX_NEW_EMBEDDINGS", "1000")
    assert make().max_new_embeddings == 1000
