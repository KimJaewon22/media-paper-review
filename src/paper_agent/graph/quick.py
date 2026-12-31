"""빠른 검토: 전문을 한 번 읽어 지적을 내고, 한 번 더 읽어 검증한다. LLM 2회(그림이 있으면 3회, 형식 수리가 있으면 1회 더).

보고서 형식과 결정적 점검은 정밀 검토와 같은 코드를 쓴다. 평가의 비교군 A 프롬프트(single.md)는 바꾸지 않고 덧붙이기만 한다.
"""
from pathlib import Path

from ..checks.norms import DESIGNS
from ..ingest.model import Manuscript
from ..llm.claude_cli import PaperContext
from ..llm.context import load_prompt, system_text
from ..schema import Finding
from ..settings import QUICK_CALLS_PER_PAPER
from . import code_findings
from .build import Reviewer, data_block, fill
from .calls import PaperCalls, read_json, write_json
from .schemas import QuickReview

RELATED_MAX = 5
RELATED_NOTICE = "읽어 볼 만한 후보이며, 빠진 문헌이라는 판정이 아닙니다."


class QuickReviewer(Reviewer):
    mode = "quick"

    def single(self) -> None:
        self.progress("single")
        task = load_prompt("single") + fill("quick_extra", DESIGNS=", ".join(DESIGNS))
        data = self._figure_data()
        if data:
            task += self._guide(data) + f"\n<data>\n{data_block(data)}\n</data>"
        out = self.calls.ask("single", task, QuickReview, self.version)
        kept, removed = [], []
        for i, f in enumerate(out.findings, 1):
            f.id, f.literature = f"A{i}", []
            self._ground(f)
            if f.evidence or f.figure_evidence:
                kept.append(f.model_dump())
            else:
                removed.append({"id": f.id, "claim": f.claim, "reason": "인용문을 원고에서 찾지 못함"})
        for f in code_findings.build(self.m, self.load("figures"), [Finding.model_validate(x) for x in kept]):
            self._ground(f)
            if f.evidence or f.figure_evidence:
                kept.append(f.model_dump())
        self.save("map", {"title": out.title, "summary": out.summary, "strengths": out.strengths,
                          "design_types": [d for d in out.design_types if d in DESIGNS]})
        self.save("literature", {"status": "disabled", "claims": {}})
        self.save("candidates", kept)
        self.save("removed_quotes", removed)
        self.save("edited", {"overall": out.summary, "items": [],
                             "reviewer_questions": [q.model_dump() for q in out.reviewer_questions]})
        self.save("quick_notes", out.not_checked)

    def related(self, retriever) -> None:
        """색인에서 가까운 문헌을 찾는다. LLM을 쓰지 않고 심사에도 넘기지 않는다. 실패해도 보고서는 만든다."""
        out = {"notice": RELATED_NOTICE, "scope": "", "message": "", "items": []}
        try:
            found = retriever()
            if found is None:
                out["message"] = "문헌 색인이나 검색 모델이 없어 관련 문헌을 찾지 못했습니다."
            else:
                hits = found.for_manuscript(self.m, (self.load("map") or {}).get("title") or "")
                out |= {"scope": hits.get("scope", ""), "items": hits["claims"]["manuscript"][:RELATED_MAX]}
        except Exception as exc:  # noqa: BLE001 - 검토는 끝났으므로 검색 때문에 버리지 않는다
            out["message"] = f"관련 문헌 검색에 실패했습니다({type(exc).__name__})."
        self.save("related", out)

    def extra_report(self) -> dict:
        related = self.load("related")
        return {} if related is None else {"related_literature": related}

    def literature_note(self) -> str:
        return "심사에는 문헌을 쓰지 않아 선행연구 누락은 판정하지 않았습니다."

    def extra_unchecked(self) -> list[str]:
        notes = list(self.load("quick_notes", []))
        if self.survivors()[1]:
            notes.append("총평은 검증 전에 쓴 글이라 검증에서 뺀 지적이 섞여 있을 수 있습니다.")
        return notes


def run_quick(manuscript: Manuscript, run_dir: Path, backend, *, run: str = "", progress=None,
              stages: dict | None = None, pdf: Path | None = None, retriever=None) -> dict:
    """같은 run_dir로 다시 부르면 끝난 호출은 저장된 답을 쓴다. retriever는 검증 뒤에 부를 `() -> Retriever | None`."""
    run_dir = Path(run_dir)
    done = read_json(run_dir / "report.json")
    if done is not None:
        return done
    write_json(run_dir / "manuscript.json", manuscript.model_dump())
    with PaperContext(system_text(manuscript.pages)) as context:
        cap = QUICK_CALLS_PER_PAPER if pdf else QUICK_CALLS_PER_PAPER - 1
        calls = PaperCalls(backend, context, run_dir, run or run_dir.name, cap=cap, last_stage="verify",
                           mode="quick", stages=stages)
        reviewer = QuickReviewer(manuscript, run_dir, calls, progress=progress, pdf=pdf)
        reviewer.figures({})
        reviewer.single()
        reviewer.verify({})
        if retriever:
            reviewer.related(retriever)
        reviewer.finalize({"reviewers": {}})
    return read_json(run_dir / "report.json")
