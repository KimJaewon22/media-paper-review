"""evals/run_unified.py의 예행연습. 진짜 ClaudeCli에 가짜 실행기를 끼워 장부까지 센다. LLM을 부르지 않는다."""
import json
import re
from types import SimpleNamespace

import pytest

from evals import run_unified as script
from paper_agent.llm import auth
from paper_agent.llm.claude_cli import ClaudeCli
from paper_agent.llm.ledger import Ledger

PAPERS = [{"id": f"p{i}", "file": f"p{i}.pdf", "seed": 1} for i in (1, 2, 3)]
LINES = ["The study asks how readers respond to labels on shared stories.", "We estimated a mediation model on survey answers from readers.",
         "The mediation effect was positive in the full model we report."]


def finding(page, claim):
    return {"claim": claim, "severity": "minor", "evidence": [{"page": page, "quote": LINES[page - 1]}], "fix": {"action": "고친다"}}


class Runner:
    """과제 글로 단계를 알아보고 단계마다 정해 둔 답을 준다. 기본 심사는 부를 때마다 답이 다르다."""

    def __init__(self):
        self.stages, self.bad_base, self.tasks = [], False, []

    def __call__(self, args, input, **kw):
        task = input.decode("utf-8")
        self.tasks.append(task)
        if "전문가다. 기본 심사가 이미 끝났고" in task:
            stage, answer = "expert", {"findings": [finding(2, "전문가가 찾은 문제")]}
        elif "저자의 대리인" in task:
            ids = re.findall(r'"id": "([BMT]\d+)"', task)
            stage, answer = "verify", {"verdicts": [{"id": i, "status": "supported", "reason": "r"} for i in ids],
                                       "overall": [{"text": "총평.", "finding_ids": ["B1"]}]}
        elif task.startswith("아래 JSON을 고쳐라"):
            stage, answer = "repair", self.review(9)
        else:
            stage, answer = "base", self.review(self.stages.count("base"))
        self.stages.append(stage)
        text = "{not json}" if stage == "base" and self.bad_base else json.dumps(answer, ensure_ascii=False)
        body = {"result": text, "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}
        return SimpleNamespace(returncode=0, stdout=json.dumps(body, ensure_ascii=False).encode("utf-8"), stderr=b"")

    @staticmethod
    def review(n):
        return {"title": "T", "summary": "S", "findings": [finding(1, f"기본 심사 {n}")], "design_types": ["survey"],
                "risk_zones": [{"area": "methods", "difficulty": "hard"}]}


class Lit:
    def for_manuscript(self, m, title=""):
        return {"status": "ok", "scope": "1편", "claims": {"manuscript": []}}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path / "work"))
    monkeypatch.setattr(auth, "reject_api_keys", lambda: None)
    monkeypatch.setattr(script, "dev_papers", lambda: PAPERS)
    for p in PAPERS:
        case = tmp_path / "work" / "cases" / p["id"]
        case.mkdir(parents=True)
        (case / "pages.json").write_text(json.dumps([f"{p['id']}\n{x}" for x in LINES]), encoding="utf-8")
        (case / "answer_key.json").write_text(json.dumps({"injections": [
            {"type": "conclusion_overclaim", "page": 3, "original": "may help", "changed": "will certainly help"}]}), encoding="utf-8")
    path = tmp_path / "ledger.sqlite"
    Ledger(path).record_external(135)
    runner = Runner()

    def go(*args, run=True):
        script.main([*args, "--ledger", str(path), *(["--run"] if run else [])],
                    lambda ledger: ClaudeCli(ledger, runner=runner, check_auth=False), Lit)
    return SimpleNamespace(go=go, runner=runner, path=path, work=tmp_path / "work", total=lambda: Ledger(path).total())


def test_all_arms_reuse_saved_answers(lab, capsys):
    lab.go("--arm", "a", run=False)
    assert "예상 호출 3회" in capsys.readouterr().out and lab.runner.stages == []
    for arm, stage in (("a", "base"), ("b", "expert"), ("c", "base")):
        lab.runner.stages = []
        lab.go("--arm", arm)
        assert lab.runner.stages == [stage] * 3
    lab.runner.stages = []
    lab.go("--arm", "d", "--with-expert")
    assert lab.runner.stages == ["verify"] * 3 and lab.total() == 135 + 12
    out = capsys.readouterr().out
    assert "| **a** | 합계 3편 | 3 | **0** | 0 | 3 | | 3 |" in out and "| **d** | 합계 3편 | 3 | **0** | 0 | 6 | | 9 |" in out
    assert "| **b** | 합계 3편 | 3 | **0** | 0 | 6 | | 6 |" in out and "| **c** | 합계 3편 | 3 | **0** | 0 | 6 | | 6 |" in out
    # 끝난 비교군은 다시 부르지 않는다
    lab.go("--arm", "a")
    lab.go("--arm", "d", "--with-expert")
    assert lab.total() == 147
    report = json.loads((lab.work / "results" / "U_d" / "p1" / "report.json").read_text(encoding="utf-8"))
    assert report["routing"][0]["expert"] == "methods" and report["llm_calls"] == 1
    assert not (lab.work / "ledger.sqlite").exists()  # 새 장부를 만들지 않는다
    with pytest.raises(SystemExit, match="다른 구성"):
        (lab.work / "results" / "U_d" / "p1" / "observations.json").unlink()
        lab.go("--arm", "d")


def test_one_expert_can_be_left_off(lab):
    for arm in ("a", "b"):
        lab.go("--arm", arm)
    lab.go("--arm", "d", "--with-expert", "theory")  # 갈림길은 방법을 골랐지만 켜지 않았다
    assert lab.runner.stages[-3:] == ["verify"] * 3 and lab.total() == 144
    assert json.loads((lab.work / "results" / "U_d" / "p1" / "report.json").read_text(encoding="utf-8"))["routing"] == []


def test_without_expert_the_router_is_off(lab):
    lab.go("--arm", "a")
    lab.go("--arm", "d")
    assert lab.runner.stages == ["base"] * 3 + ["verify"] * 3 and lab.total() == 141


@pytest.mark.parametrize("arm, lost, flag", [("b", "base", []), ("d", "base", []), ("d", "expert_methods", ["--with-expert"])])
def test_a_missing_saved_answer_aborts_instead_of_calling(lab, arm, lost, flag):
    lab.go("--arm", "a")
    if flag:
        lab.go("--arm", "b")
    before = lab.total()
    for path in (lab.work / "results").glob(f"U_*/p1/llm/{lost}-*.json"):
        path.unlink()
    with pytest.raises(SystemExit, match="저장된 답"):
        lab.go("--arm", arm, *flag)
    assert lab.total() == before and not (lab.work / "results" / f"U_{arm}" / "p1" / "observations.json").exists()


def test_ledger_rules(lab, tmp_path):
    with pytest.raises(SystemExit, match="장부가 없습니다"):
        script.main(["--ledger", str(tmp_path / "none.sqlite")])
    assert not (tmp_path / "none.sqlite").exists()
    Ledger(tmp_path / "new.sqlite").record_external(3)
    with pytest.raises(SystemExit, match="원래 폴더의 장부가 아닙니다"):
        script.main(["--arm", "a", "--run", "--ledger", str(tmp_path / "new.sqlite")])
    with pytest.raises(SystemExit, match="먼저 끝내야"):
        lab.go("--arm", "b")
    Ledger(lab.path).record_external(13)  # 148회
    with pytest.raises(SystemExit, match="넘습니다"):
        lab.go("--arm", "a")
    assert lab.total() == 148 and lab.runner.stages == []


def test_repairs_stop_at_150_and_resume_reuses_the_answer(lab):
    Ledger(lab.path).record_external(12)  # 147회. 수리까지 하면 3편을 다 못 한다
    lab.runner.bad_base = True
    with pytest.raises(SystemExit, match="상한 150회"):
        lab.go("--arm", "a")
    assert lab.total() == 150 and lab.runner.stages == ["base", "repair", "base"]
    assert (lab.work / "results" / "U_a" / "p1" / "observations.json").exists()
    assert list((lab.work / "results" / "U_a" / "p2" / "llm").glob("base-*.raw.json"))
