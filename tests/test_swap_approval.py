"""편수가 크게 바뀐 교체는 사람의 승인 기록이 있어야 하고, 교체한 뒤에도 되돌릴 수 있다. 네트워크 없이 돈다."""
import json

import pytest
from test_corpus import Degraded, config, isolated, live  # noqa: F401 - isolated는 자동으로 쓰는 고정 장치다

from paper_agent.rag import cli, corpus
from paper_agent.rag.store import Store

OLD, NEW = "2026-12-22", "2026-12-29"


def read(day, name):
    return json.loads((corpus.run_dir_for(day) / name).read_text("utf-8"))


@pytest.fixture
def grown():
    """24편을 서비스하는 중에 40편짜리를 만들어 점검까지 마친 상태."""
    corpus.run_pipeline(corpus.run_dir_for(OLD), config(target=24))
    folder = corpus.run_dir_for(NEW)
    corpus.run_pipeline(folder, config(), until="shared_index_check")
    return folder


def approve():
    return cli.main(["approve", "--date", NEW, "--by", "사용자", "--note", "비교 예시를 보고 승인"])


def test_growth_needs_an_approval_and_the_old_collection_stays(grown, tmp_path, capsys):
    check = read(NEW, "shared_index_check.json")
    assert check["passed"] and check["shared_recall"] == check["baseline_recall"] and "공통 논문" in check["scope"]
    assert (check["baseline_papers"], check["papers"]) == (24, 40)
    with pytest.raises(corpus.SwapRefused, match="승인"):
        corpus.swap_alias(grown, config())
    assert live(tmp_path) == f"corpus_{OLD}"
    assert approve() == 0
    corpus.swap_alias(grown, config())
    assert live(tmp_path) == f"corpus_{NEW}" and "24편에서 40편" in read(NEW, "swap.json")["approved_because"][0]
    assert cli.main(["rollback", "--date", NEW]) == 0 and live(tmp_path) == f"corpus_{OLD}"
    assert cli.main(["rollback", "--date", NEW]) == 1  # 두 번 되돌리지 않는다
    corpus.swap_alias(grown, config())  # 같은 내용이면 승인 기록이 그대로 유효하다
    assert live(tmp_path) == f"corpus_{NEW}"


def test_approval_of_other_content_does_not_count(grown, tmp_path):
    assert approve() == 0
    saved = read(NEW, "approval.json")
    for change in ({"fingerprint": "다른 내용"}, {"replaces": "corpus_다른것"}):
        (grown / "approval.json").write_text(json.dumps(saved | change), "utf-8")
        with pytest.raises(corpus.SwapRefused, match="승인"):
            corpus.swap_alias(grown, config())
    assert live(tmp_path) == f"corpus_{OLD}"


def test_a_damaged_index_cannot_be_approved(tmp_path):
    corpus.run_pipeline(corpus.run_dir_for(OLD), config(target=24))
    corpus.run_pipeline(corpus.run_dir_for(NEW), config(embedder=Degraded()), until="shared_index_check")
    assert approve() == 1 and not (corpus.run_dir_for(NEW) / "approval.json").exists()
    assert live(tmp_path) == f"corpus_{OLD}"


def test_approval_needs_a_person_and_words(grown):
    assert cli.main(["approve", "--date", NEW, "--by", " ", "--note", "좋음"]) == 1


def test_the_replaced_collection_is_never_rebuilt(grown, tmp_path):
    approve()
    corpus.swap_alias(grown, config())
    corpus.run_pipeline(corpus.run_dir_for(OLD), config(target=24, prefix=False), until="upsert_new_collection")
    with Store(tmp_path) as store:
        assert store.count(f"corpus_{OLD}") == 24 and store.live() == f"corpus_{NEW}"
    assert read(OLD, "upsert.json")["collection"] != f"corpus_{OLD}"


def test_old_regression_record_is_left_alone(grown):
    (grown / "regression.json").write_text("옛 기록", "utf-8")
    corpus.shared_index_check(grown, config())
    assert (grown / "regression.json").read_text("utf-8") == "옛 기록"
