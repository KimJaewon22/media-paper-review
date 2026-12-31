"""작업을 하나씩 순서대로 돌린다. 상태는 <work>/runs/<job_id>/job.json에 두어 서버를 다시 켜도 남는다.

원고 본문과 스택은 상태 파일, 화면, 로그에 남기지 않는다.
"""
import logging
import queue
import re
import shutil
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from .. import own_papers
from ..graph.build import run_review
from ..graph.calls import PaperCalls, read_json, write_json
from ..graph.quick import run_quick
from ..graph.unified import run_unified
from ..ingest.build import from_pdf
from ..ingest.model import Manuscript
from ..ingest.pdf import PdfError
from ..llm.auth import AuthError
from ..llm.base import LLMError, UsageLimitError
from ..llm.claude_cli import PaperContext
from ..llm.context import system_text
from ..llm.ledger import CallCapReached, Ledger
from ..settings import CALLS_PER_PAPER, QUICK_CALLS_PER_PAPER, UNIFIED_CALLS_PER_PAPER, providers

logger = logging.getLogger(__name__)

JOB_ID = re.compile(r"[0-9a-f]{32}")
MODES = {
    "unified": ("ingest", "figures", "retrieve", "base", "route", "expert_methods", "expert_theory", "verify", "finalize"),
    "quick": ("ingest", "figures", "single", "verify", "finalize"),  # 화면의 새 작업이 쓰는 방식
    "precise": ("ingest", "analyze", "retrieve", "figures", "review_theory", "review_methods", "review_media", "verify",
                "recheck", "edit", "finalize"),
}
NEW_MODE = "quick"  # 화면이 새 작업에 쓰는 방식. 통합 검토는 측정 기준에 못 미쳐 기본이 아니다(docs/results/unified.md)


def _rank(mode: str, stage: str) -> int:
    """단계의 순번. 나란히 도는 심사 3인과 전문가 2명은 같은 순번이다."""
    if stage == COMPARE:
        return 99
    names = MODES[mode]
    first = next((p for p in ("review_", "expert_") if stage.startswith(p)), None)
    if first:
        return next(i for i, name in enumerate(names) if name.startswith(first))
    return names.index(stage)


COMPARE = "compare"  # 선행연구를 넣은 작업에만 붙는 마지막 단계. 심사 보고서가 저장된 뒤에 돈다
SKIPPABLE = ("recheck", "figures", "expert_methods", "expert_theory")  # 시작하지 않았으면 건너뛴 것
VERDICTS = ("correct", "wrong", "known")
RESUMABLE = ("limit", "failed", "interrupted")
MESSAGES = {
    "all_reviewers_failed": "심사위원이 모두 실패했습니다. PDF를 새로 올려 주세요.",
    "paper_cap": "이 작업에서 쓸 수 있는 호출 횟수를 다 썼습니다. PDF를 새로 올려 주세요.",
    "timeout": "LLM 응답이 시간 안에 오지 않았습니다. 이어서 하기를 눌러 주세요.",
    "truncated": "LLM 답이 길이 제한으로 잘렸습니다.",
    "schema": "LLM 답의 형식이 맞지 않았습니다. 이어서 하기를 눌러 주세요.",
}
# 저장된 상태 때문에 이어서 해도 다시 실패하는 이유
FINAL_REASONS = ("all_reviewers_failed", "paper_cap")


class NotResumable(RuntimeError):
    pass


class ReadingBusy(RuntimeError):
    pass


class NoIndex(RuntimeError):
    pass


def default_backend(ledger: Ledger, mode: str, compare: bool = False):
    from ..llm.router import Router

    return Router(ledger, mode, compare=compare)


def cap_message(exc: CallCapReached) -> str:
    when = datetime.fromtimestamp(exc.reset_at) if exc.reset_at else None
    return (f"오늘 앱에서 쓸 수 있는 LLM 호출 {exc.cap}회를 모두 썼습니다."
            + (f" {when.month}월 {when.day}일 {when:%H:%M}부터 이어서 하기를 누를 수 있습니다." if when else ""))


def limit_message(exc: Exception) -> str:
    return cap_message(exc) if isinstance(exc, CallCapReached) else f"{exc} 한도가 풀리면 이어서 하기를 눌러 주세요."


def blocked(message: str, retry_at: float | None = None) -> dict:
    """비교만 멈춘 결과. 이어서 하기로 비교만 다시 한다."""
    return {"state": "blocked", "message": message, "retry_at": retry_at}


def finished_stages(job: dict) -> dict:
    """보고서가 나온 작업의 단계 상태. 비교는 보고서와 따로 멈출 수 있다."""
    # 이어서 하기로 'pending'이 되었어도 시작한 적이 있으면(times) 건너뛴 것이 아니다
    started = job.get("times", {})
    stages = {k: ("done" if v != "skipped" and (k not in SKIPPABLE or v != "pending" or k in started) else "skipped")
              for k, v in job["stages"].items()}
    if COMPARE in stages:
        stages[COMPARE] = "done" if job["compare"]["state"] == "done" else "failed"
    return stages


def default_retriever():
    try:
        from paper_agent.rag.retriever import load_retriever
    except ImportError:
        return None
    return load_retriever()


def openalex_client(folder: Path):
    """응답에는 검색어가 들어 있으므로 작업 폴더에 두고, 요청 장부만 같이 쓴다."""
    from ..rag.http import PoliteClient

    return PoliteClient(folder=folder / "openalex").share_ledger(PoliteClient())


class Jobs:
    def __init__(self, work: Path, backend_factory=None, retriever_factory=None):
        self.runs = Path(work) / "runs"
        self.runs.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(Path(work) / "ledger.sqlite", scope="app")
        self.backend_factory = backend_factory  # 없으면 STAGES 표대로 보내는 라우터
        self.retriever_factory = retriever_factory or default_retriever
        # Windows는 읽는 중인 파일을 바꿔 쓸 수 없어 읽기와 쓰기를 같은 잠금으로 묶는다.
        self.lock = threading.RLock()
        self.queue: queue.Queue = queue.Queue()
        self.openalex_factory = openalex_client
        self.reading_lock = threading.Lock()
        self.thread = None

    # 파일 -------------------------------------------------------------
    def path(self, job_id: str) -> Path:
        if not JOB_ID.fullmatch(job_id or ""):
            raise KeyError("job")
        return self.runs / job_id

    def get(self, job_id: str) -> dict:
        with self.lock:
            job = read_json(self.path(job_id) / "job.json")
        if job is None:
            raise KeyError("job")
        return job

    def list(self) -> list[dict]:
        out = []
        for folder in self.runs.iterdir():
            try:
                out.append(self.get(folder.name))
            except (KeyError, OSError, ValueError):
                continue
        return sorted(out, key=lambda j: j.get("created", 0), reverse=True)

    def _write(self, job: dict) -> None:
        with self.lock:
            job["updated"] = time.time()
            write_json(self.path(job["id"]) / "job.json", job)

    # 만들기와 재개 -----------------------------------------------------
    def new_folder(self) -> tuple[str, Path]:
        job_id = uuid.uuid4().hex
        folder = self.runs / job_id
        folder.mkdir()
        return job_id, folder

    def discard(self, job_id: str) -> None:
        """업로드에 실패해 job.json이 없는 폴더만 지운다."""
        folder = self.path(job_id)
        if not (folder / "job.json").exists():
            shutil.rmtree(folder, ignore_errors=True)

    def submit(self, job_id: str, filename: str, mode: str = NEW_MODE, prior: "list[str] | None" = None) -> dict:
        """prior는 선행연구의 원래 이름. 파일은 prior/P1.pdf부터 순서대로 이미 저장되어 있어야 한다."""
        job = {"id": job_id, "filename": filename, "created": time.time(), "status": "queued", "mode": mode,
               "providers": providers(mode),  # 동의를 받은 곳. 재개할 때 이보다 넓어지면 막는다
               "stages": dict.fromkeys(MODES[mode], "pending"), "error": "", "resumable": False, "retry_at": None}
        if prior:
            job |= {"providers": providers(mode, compare=True), "stages": job["stages"] | {COMPARE: "pending"},
                    "prior": [{"file": name, "stored": f"prior/P{i}.pdf"} for i, name in enumerate(prior, 1)],
                    "compare": {"state": "pending", "message": ""}}
        self._write(job)
        self._enqueue(job_id)
        return job

    def resume(self, job_id: str) -> dict:
        with self.lock:
            job = self.get(job_id)
            only_compare = job["status"] == "done" and (job.get("compare") or {}).get("state") == "blocked"
            if not (job["status"] in RESUMABLE or only_compare) or not job["resumable"]:
                raise NotResumable(job["status"])
            if only_compare:
                job["compare"] = {"state": "pending", "message": ""}
            job |= {"status": "queued", "error": "", "resumable": False, "retry_at": None}
            job["stages"] = {k: ("pending" if v in ("running", "failed") else v) for k, v in job["stages"].items()}
            self._write(job)
        self._enqueue(job_id)
        return job

    def recover(self) -> None:
        """서버가 꺼지며 끝나지 못한 작업을 '중단'으로 바꾼다. 서버를 시작할 때 한 번 부른다."""
        for job in self.list():
            if job["status"] in ("queued", "running"):
                job.pop("started", None)  # 꺼져 있던 시간은 알 수 없으므로 세지 않는다
                if self._reviewed(job):
                    message = "서버가 꺼져 선행연구 비교가 중단되었습니다. 이어서 하기를 누르면 비교만 다시 합니다."
                    job |= {"status": "done", "resumable": True, "error": "", "retry_at": None,
                            "compare": {"state": "blocked", "message": message}}
                    job["stages"] = finished_stages(job)
                    job["times"] = {k: v for k, v in job.get("times", {}).items() if "end" in v}
                else:
                    job |= {"status": "interrupted", "resumable": True,
                            "error": "서버가 꺼져 작업이 중단되었습니다. 이어서 하기를 눌러 주세요."}
                self._write(job)

    # 실행 -------------------------------------------------------------
    def _enqueue(self, job_id: str) -> None:
        with self.lock:
            self.queue.put(job_id)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, daemon=True, name="paper-agent-jobs")
                self.thread.start()

    def _work(self) -> None:
        while True:
            job_id = self.queue.get()
            try:
                self._run(job_id)
            except Exception as exc:  # noqa: BLE001 - 상태 저장이 실패해도 다음 작업은 돌린다
                logger.error("job %s: %s", job_id, type(exc).__name__)
            finally:
                self.queue.task_done()

    def wait_idle(self) -> None:
        self.queue.join()

    def _progress(self, job_id: str, stage: str) -> None:
        """단계가 시작될 때 불린다. 심사 3인은 다른 스레드에서 오며, 여기서 난 예외는 그래프를 멈추므로 삼킨다."""
        try:
            with self.lock:
                job = self.get(job_id)
                stages, times, now = job["stages"], job.setdefault("times", {}), time.time()
                mode = job.get("mode") or "precise"
                for name, state in stages.items():
                    if _rank(mode, name) < _rank(mode, stage) and state not in ("done", "skipped"):
                        stages[name] = "skipped" if name in SKIPPABLE and state == "pending" and name not in times else "done"
                        if name in times:
                            times[name].setdefault("end", now)
                stages[stage] = "running"
                times[stage] = {"start": now}
                self._write(job)
        except Exception as exc:  # noqa: BLE001
            logger.warning("job %s: progress %s", job_id, type(exc).__name__)

    def _finish(self, job_id: str, status: str, error: str = "", resumable: bool = False,
                retry_at: float | None = None, compare: dict | None = None) -> None:
        """compare는 비교의 결과. 멈췄으면 작업은 done으로 두고 이어서 할 수 있게만 한다."""
        with self.lock:
            job = self.get(job_id)
            now = time.time()
            job |= {"status": status, "error": error, "resumable": resumable, "retry_at": retry_at}
            if compare:
                job |= {"compare": {k: compare[k] for k in ("state", "message")},
                        "resumable": compare["state"] == "blocked", "retry_at": compare.get("retry_at")}
            # 지난 시간은 실제로 돌던 시간만 더한다. 이어서 하기 전에 멈춰 있던 시간은 빼기 위해서다.
            if job.get("started"):
                job["spent"] = job.get("spent", 0) + now - job.pop("started")
            for entry in job.get("times", {}).values():
                entry.setdefault("end", now)
            if status == "done":
                job["stages"] = finished_stages(job)
            else:
                job["stages"] = {k: ("failed" if v == "running" else v) for k, v in job["stages"].items()}
            self._write(job)

    def _retriever(self):
        try:
            return self.retriever_factory()
        except Exception as exc:  # noqa: BLE001 - 문헌 검색 없이도 심사는 한다
            logger.warning("retriever unavailable: %s", type(exc).__name__)
            return None

    def _reviewed(self, job: dict) -> bool:
        """선행연구를 넣은 작업의 심사가 끝났는지. 끝났으면 남은 것은 비교뿐이다."""
        return bool(job.get("prior")) and (self.path(job["id"]) / "report.json").exists()

    def _run(self, job_id: str) -> None:
        with self.lock:
            job = self.get(job_id)
            job |= {"status": "running", "started": time.time()}
            self._write(job)
        if not self._reviewed(job):
            failure = self._review(job)
            if failure and not self._reviewed(job):  # 보고서가 저장된 뒤의 오류로 보고서를 막지 않는다
                self._finish(job_id, *failure)
                return
        self._finish(job_id, "done", compare=self._compare(job) if job.get("prior") else None)

    def _review(self, job: dict) -> tuple | None:
        """심사를 끝까지 돌린다. 멈췄으면 _finish에 넘길 (상태, 이유, 이어서 할 수 있는지, 재개 시각)."""
        job_id = job["id"]
        folder = self.path(job_id)
        try:
            saved = read_json(folder / "manuscript.json")
            if saved is None:
                self._progress(job_id, "ingest")
                manuscript = from_pdf(folder / "paper.pdf")
            else:
                manuscript = Manuscript.model_validate(saved)
            def progress(stage):
                self._progress(job_id, stage)

            mode = job.get("mode") or "precise"
            backend = self.backend_factory() if self.backend_factory else default_backend(self.ledger, mode)
            # 그림 기능 전에 올린 작업은 글만 보내는 데 동의했으므로 그림을 보내지 않는다
            pdf = folder / "paper.pdf" if "figures" in job["stages"] else None
            if mode == "unified":
                run_unified(manuscript, folder, backend, retriever=self._retriever(), progress=progress, pdf=pdf)
            elif mode == "quick":
                run_quick(manuscript, folder, backend, progress=progress, pdf=pdf, retriever=self._retriever)
            else:
                run_review(manuscript, folder, backend, retriever=self._retriever(), progress=progress, pdf=pdf)
        except PdfError as exc:
            return "failed", str(exc)
        except (UsageLimitError, CallCapReached) as exc:
            return "limit", limit_message(exc), True, getattr(exc, "reset_at", None)
        except AuthError as exc:
            return "failed", str(exc), True
        except LLMError as exc:
            logger.warning("job %s: llm %s", job_id, exc.reason.split()[0] if exc.reason else "")
            message = (f"{exc} 설치를 확인해 주세요." if exc.reason == "spawn"
                       else MESSAGES.get(exc.reason, "LLM 호출이 실패했습니다. 이어서 하기를 눌러 주세요."))
            return "failed", message, exc.reason not in FINAL_REASONS
        except Exception as exc:  # noqa: BLE001 - 원고 내용이 섞일 수 있어 종류만 남긴다
            logger.warning("job %s: %s", job_id, type(exc).__name__)
            return "failed", f"실행 중 오류가 났습니다 ({type(exc).__name__}).", True
        return None

    def _compare(self, job: dict) -> dict:
        """원고를 선행연구와 비교해 compare.json에 저장한다. 보고서가 이미 있으므로 어떤 오류도 밖으로 내지 않는다."""
        job_id, mode = job["id"], job.get("mode") or "precise"
        folder = self.path(job_id)
        self._progress(job_id, COMPARE)
        stopped = []  # compare_own은 멈춘 이유를 글로만 돌려주므로 재개 시각을 알 수 있게 예외를 따로 적어 둔다
        try:
            result = read_json(folder / "compare.json")  # 저장한 직후에 서버가 꺼졌던 작업
            if result is None:
                backend = self.backend_factory() if self.backend_factory else default_backend(self.ledger, mode, True)
                manuscript = Manuscript.model_validate(read_json(folder / "manuscript.json"))
                claims = None
                if mode in ("unified", "precise"):  # 원고 분석(통합 검토는 기본 심사)이 찾은 핵심 주장
                    claims = [c["claim"] for c in read_json(folder / "map.json", {}).get("core_claims", [])]
                # 답을 받지 못하고 멈춘 비교는 편당 횟수에서 뺀다. 심사가 상한을 다 썼어도 다시 할 수 있어야 한다.
                # 앱의 하루 장부에는 그대로 남는다.
                write_json(folder / "llm" / "count.json", read_json(folder / "report.json")["llm_calls"])
                cap = {"unified": UNIFIED_CALLS_PER_PAPER, "quick": QUICK_CALLS_PER_PAPER}.get(mode, CALLS_PER_PAPER)
                cap += 1 if "figures" in job["stages"] else 0  # 심사의 상한(그림을 안 읽으면 1회 적다) + 비교 1회
                with PaperContext(system_text(manuscript.pages)) as context:
                    calls = PaperCalls(backend, context, folder, job_id, cap=cap, last_stage=own_papers.STAGE, mode=mode)

                    def ask(task, version):
                        try:
                            return calls.ask(own_papers.STAGE, task, own_papers.Answer, version, repair=False)
                        except Exception as exc:
                            stopped.append(exc)
                            raise

                    result = own_papers.compare_own(
                        manuscript, [folder / p["stored"] for p in job["prior"]], backend, folder, claims=claims,
                        embedder=getattr(self._retriever(), "embedder", None), run=job_id,
                        names=[p["file"] for p in job["prior"]], ask=ask)
                if result["status"] == "blocked":
                    exc = stopped[-1]
                    if isinstance(exc, AuthError):
                        message = str(exc)
                    elif isinstance(exc, (UsageLimitError, CallCapReached)):
                        message = limit_message(exc)
                    else:
                        message = f"{result['message']} 이어서 하기를 누르면 비교만 다시 합니다."
                    return blocked(message, getattr(exc, "reset_at", None))
                with self.lock:
                    write_json(folder / "compare.json", result)
            return {"state": "done", "message": result["message"]}
        except AuthError as exc:
            return blocked(str(exc))
        except Exception as exc:  # noqa: BLE001 - 원고나 선행연구 내용이 섞일 수 있어 종류만 남긴다
            logger.warning("job %s: compare %s", job_id, type(exc).__name__)
            return blocked(f"선행연구 비교 중 오류가 났습니다 ({type(exc).__name__}). 이어서 하기를 누르면 비교만 다시 합니다.")

    # 결과 -------------------------------------------------------------
    def report(self, job_id: str) -> dict | None:
        """심사가 끝났으면 선행연구 비교가 도는 중이어도 보고서를 준다."""
        job = self.get(job_id)
        if job["status"] != "done" and not self._reviewed(job):
            return None
        return read_json(self.path(job_id) / "report.json")

    def compared(self, job_id: str) -> dict | None:
        """선행연구 비교의 상태와 결과. 선행연구를 넣지 않은 작업이면 None."""
        with self.lock:
            job = self.get(job_id)
            if not job.get("prior"):
                return None
            state = job["compare"]
            result = read_json(self.path(job_id) / "compare.json") if state["state"] == "done" else None
        return {"state": state["state"], "message": state["message"], "result": result}

    # 읽어 볼 만한 문헌. LLM을 쓰지 않으며 심사 결과(report.json)는 고치지 않는다 ----------
    def _paper(self, job_id: str) -> tuple[Manuscript, dict]:
        folder = self.path(job_id)
        return Manuscript.model_validate(read_json(folder / "manuscript.json")), read_json(folder / "map.json", {})

    def reading(self, job_id: str) -> dict | None:
        with self.lock:
            return read_json(self.path(job_id) / "reading.json")

    def suggested_terms(self, job_id: str) -> "list[str]":
        from ..rag.terms import suggest

        return suggest(*self._paper(job_id))

    def make_reading(self, job_id: str, terms: "list[str]") -> dict:
        """terms가 비어 있으면 밖으로 아무것도 보내지 않는다. 검색어가 규칙에 어긋나면 BadTerms."""
        from ..rag.live import reading_list
        from ..rag.terms import checked

        manuscript, paper_map = self._paper(job_id)
        sent = checked(terms, manuscript, paper_map) if terms else []
        if not self.reading_lock.acquire(blocking=False):
            raise ReadingBusy
        try:
            retriever = self._retriever()
            if retriever is None:  # 순위를 매길 수 없으면 검색어도 보내지 않는다
                raise NoIndex
            folder = self.path(job_id)
            out = reading_list(manuscript, paper_map, retriever, sent, self.openalex_factory(folder) if sent else None)
            with self.lock:
                write_json(folder / "reading.json", out)
            return out
        finally:
            self.reading_lock.release()

    def feedback(self, job_id: str) -> dict:
        with self.lock:
            return read_json(self.path(job_id) / "feedback.json", {})

    def add_feedback(self, job_id: str, finding_id: str, verdict: str) -> dict:
        with self.lock:
            saved = self.feedback(job_id) | {finding_id: verdict}
            write_json(self.path(job_id) / "feedback.json", saved)
        return saved
