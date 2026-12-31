import json

import pytest

from evals.citation_restore import remove_citation, restored
from evals.dataset import HoldoutLocked, open_dev_file, open_holdout
from evals.faultbench.inject import inject
from evals.faultbench.score import candidates, score
from evals.report import bootstrap


def test_holdout_is_locked(tmp_path):
    with pytest.raises(HoldoutLocked):
        open_holdout()
    for name in ("holdout/fc_reddit.pdf", "mpr_eval_data/a.pdf", "other.pdf", "fc_reddit.pdf"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"%PDF-")
        with pytest.raises(HoldoutLocked):
            open_dev_file(path)


def test_injection_is_deterministic():
    pages = ["RQ1: What do people do?\nThe sample included 120 participants from two cities in Korea. This may increase trust in news."]
    assert inject(pages, seed=3) == inject(pages, seed=3)


def test_score_handles_korean_endings_and_candidates():
    key = {"injections": [{"type": "conclusion_overclaim", "page": 2, "original": "This may increase trust in media among all.",
                           "changed": "This will certainly increase trust in media among all."}]}
    hit = {"claim": "결론이 과장되었다", "evidence_quote": "will certainly increase trust", "pages": [2], "severity": "major"}
    assert score([hit], key)["overall"]["detected"] == 1
    near = {"claim": "문장이 너무 강하다", "evidence_quote": "will certainly increase trust in media", "pages": [2]}
    assert score([near], key)["overall"]["detected"] == 0
    assert candidates([near], key)[0]["quote_overlap"]
    assert not candidates([hit], key)


def test_citation_removal():
    ref = "Smith, J. (2020). Trust in news. Journal, 1, 2."
    pages = ["News matters (Lee, 2019; Smith, 2020). Smith (2020) found more. End.", "References\n" + ref]
    out, key = remove_citation(pages, "Smith", "2020", ref)
    assert out[0] == "News matters (Lee, 2019). End." and "Smith" not in out[1] and key["leftover"] == 0
    assert restored([{"claim": "Smith(2020)를 다루지 않았다"}], key) and not restored([{"claim": "다른 문헌"}], key)


def test_bootstrap_interval():
    low, high = bootstrap([(1, 6), (3, 6), (5, 6)])
    assert low < .5 < high
    assert json.dumps([low, high])
