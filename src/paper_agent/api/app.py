"""로컬 화면과 API. `python -m paper_agent.api.app`은 127.0.0.1에서만 연다.

업로드는 multipart가 아니라 PDF 원본을 본문으로 받는다. 읽으면서 크기를 재고,
원고가 작업 폴더 밖(시스템 임시 폴더)에 남지 않게 하기 위해서다.
"""
import logging
import re
import socket
import sys
from contextlib import ExitStack
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote

import pypdfium2 as pdfium
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..ingest.figures import PDFIUM_LOCK, render_page
from ..ingest.pdf import MAX_BYTES, MAX_PAGES
from ..llm.status import CliStatus
from ..own_papers import MAX_PAPERS
from ..paths import work_dir
from ..rag.terms import MAX_TERMS, BadTerms
from ..report import share_pdf
from ..report.docx_export import to_docx
from ..report.highlights import find_highlights
from ..report.render import must_fix
from ..report.share import build as build_share
from ..report.share import file_stem, steps
from ..report.share_html import render as render_share
from ..schema import short_title
from ..settings import providers as providers_of
from ..settings import required_clis, validate_stages
from .jobs import Jobs, NoIndex, NotResumable, ReadingBusy

logger = logging.getLogger(__name__)

HOST, PORT = "127.0.0.1", 8765
STATIC = Path(__file__).parent / "static"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
class Feedback(BaseModel):
    finding_id: str
    verdict: Literal["correct", "wrong", "known"]


class Reading(BaseModel):
    """live가 거짓이면 저장된 색인만 쓰고 밖으로 아무것도 보내지 않는다."""
    live: bool = False
    consent: bool = False
    terms: list[str] = Field(default_factory=list, max_length=20)


def clean_name(raw: str, default: str) -> str:
    """헤더로 온 파일 이름. 경로와 보이지 않는 글자를 뺀다."""
    name = re.split(r"[\\/]", unquote(raw))[-1]
    return "".join(c for c in name if c.isprintable())[:120] or default


def is_pdf(path: Path) -> bool:
    with path.open("rb") as f:
        return b"%PDF-" in f.read(1024)


async def receive(request: Request, parts: "list[tuple[Path, int]]") -> None:
    """이어 붙여 온 본문을 정해진 크기대로 나눠 쓴다. 합계가 다르면 거부한다."""
    wrong = HTTPException(400, "올린 파일의 크기가 맞지 않습니다. 파일을 다시 골라 주세요.")
    with ExitStack() as files:  # 거부할 때 폴더를 지울 수 있게 여기서 모두 닫는다
        left = [[files.enter_context(path.open("wb")), size] for path, size in parts]
        async for chunk in request.stream():
            while chunk:
                if not left:
                    raise wrong
                out, size = left[0]
                out.write(chunk[:size])
                left[0][1] -= len(chunk[:size])
                chunk = chunk[size:]
                if left[0][1] == 0:
                    left.pop(0)
        if left:
            raise wrong


def count_pages(path: Path) -> int:
    """화면이 마지막 쪽에서 멈추게 하는 쪽 수. 셀 수 없으면 0."""
    try:
        with PDFIUM_LOCK:
            document = pdfium.PdfDocument(path)
            try:
                return len(document)
            finally:
                document.close()
    except Exception:  # noqa: BLE001 - PDF가 없거나 깨져도 보고서는 보여 준다
        return 0


def create_app(work: Path | None = None, backend_factory=None, retriever_factory=None,
               max_bytes: int = MAX_BYTES, cli_status: CliStatus | None = None,
               browser=share_pdf.find_browser) -> FastAPI:
    validate_stages()
    status = cli_status or CliStatus()
    jobs = Jobs(work or work_dir(), backend_factory, retriever_factory)
    jobs.recover()
    for left in jobs.runs.glob(f"*/{share_pdf.TEMP_PREFIX}*"):  # 만들다 꺼진 공유본의 임시 파일
        share_pdf.remove(left)
    app = FastAPI(title="paper-agent", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jobs = jobs

    @app.middleware("http")
    async def guard(request: Request, call_next):
        response = None
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            same = f"{request.url.scheme}://{request.headers.get('host')}"
            if request.headers.get("x-paper-agent") != "1" or (origin is not None and origin != same):
                response = JSONResponse({"detail": "허용하지 않는 요청입니다."}, 403)
        response = response or await call_next(request)
        response.headers.update(HEADERS)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    def job_or_404(job_id: str) -> dict:
        try:
            return jobs.get(job_id)
        except KeyError:
            raise HTTPException(404, "작업을 찾지 못했습니다.") from None

    def report_or_409(job_id: str) -> dict:
        job_or_404(job_id)
        report = jobs.report(job_id)
        if report is None:
            raise HTTPException(409, "아직 보고서가 없습니다.")
        return report

    def require_cli(mode: str, compare: bool = False) -> None:
        """검토에 쓰는 CLI가 연결되어 있지 않으면 원고를 받기 전에 막는다."""
        rows = status.get()
        blocked = [f"{rows[n]['label']} CLI: {rows[n]['state']}" for n in required_clis(mode, compare=compare)
                   if not rows[n]["ok"]]
        if blocked:
            raise HTTPException(409, "검토를 시작할 수 없습니다. " + ", ".join(blocked)
                                + ". 첫 화면의 연결 상태를 확인하고 '다시 확인'을 눌러 주세요.")

    def backends_view(rows: dict) -> dict:
        modes = ("unified", "quick", "precise")
        return {"backends": list(rows.values()), "required": {m: list(required_clis(m)) for m in modes},
                "providers": {m: providers_of(m) for m in modes},
                "required_compare": {m: list(required_clis(m, compare=True)) for m in modes},
                "providers_compare": {m: providers_of(m, compare=True) for m in modes}}

    @app.get("/api/backends")
    def backends():
        return backends_view(status.get())

    @app.post("/api/backends/refresh")
    def refresh_backends():
        return backends_view(status.get(refresh=True))

    def pdf_or_404(job_id: str) -> Path:
        job_or_404(job_id)
        path = jobs.path(job_id) / "paper.pdf"
        if not path.is_file():
            raise HTTPException(404, "PDF가 없습니다.")
        return path

    @app.post("/api/jobs", status_code=201)
    async def upload(request: Request, consent: str = "", mode: Literal["unified", "quick", "precise"] = "quick",
                     providers: str = "", prior: int = 0, prior_consent: str = ""):
        """prior가 있으면 본문은 원고 뒤에 선행연구 PDF를 순서대로 이어 붙인 것이고, 크기는 X-Sizes에 적혀 있다."""
        if consent != "true":
            raise HTTPException(400, "원고를 외부 LLM으로 보내는 데 동의해야 합니다.")
        if prior > MAX_PAPERS:
            raise HTTPException(400, f"선행연구는 최대 {MAX_PAPERS}편입니다.")
        if prior < 0:
            raise HTTPException(400, "선행연구 편수가 맞지 않습니다.")
        if prior and prior_consent != "true":
            raise HTTPException(400, "선행연구 본문도 외부로 전송된다는 데 동의해야 합니다.")
        targets = providers_of(mode, compare=bool(prior))
        # 화면이 동의를 받은 곳과 지금 표대로 보낼 곳이 같아야 한다. 값이 없으면 Claude(Anthropic)만 동의한 것으로 본다.
        if sorted(p for p in providers.split(",") if p) != targets and (providers or targets != ["Anthropic"]):
            raise HTTPException(409, "원고를 보내는 곳이 바뀌었습니다. 새로고침한 뒤 " + ", ".join(targets)
                                + "(으)로 보내는 데 다시 동의해 주세요.")
        too_big = HTTPException(413, f"파일이 {max_bytes // 1_000_000}MB를 넘습니다.")
        length = request.headers.get("content-length", "")
        if prior:
            return await upload_with_prior(request, mode, prior, length, too_big)
        await run_in_threadpool(require_cli, mode)
        if length.isdigit() and int(length) > max_bytes:
            raise too_big
        name = clean_name(request.headers.get("x-filename", ""), "manuscript.pdf")
        job_id, folder = jobs.new_folder()
        part = folder / "paper.part"
        try:
            size = 0
            with part.open("wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > max_bytes:
                        raise too_big
                    out.write(chunk)
            if not is_pdf(part):
                raise HTTPException(400, "PDF 파일이 아닙니다.")
            part.replace(folder / "paper.pdf")
            return jobs.submit(job_id, name, mode)
        finally:
            jobs.discard(job_id)

    async def upload_with_prior(request: Request, mode: str, prior: int, length: str, too_big: HTTPException) -> dict:
        """원고와 선행연구를 함께 받는다. 헤더로 알 수 있는 것은 본문을 읽기 전에 모두 검사한다."""
        sizes = [s.strip() for s in request.headers.get("x-sizes", "").split(",")]
        names = request.headers.get("x-prior-names", "").split(",")
        if len(sizes) != prior + 1 or len(names) != prior:
            raise HTTPException(400, "선행연구 편수와 파일 목록이 맞지 않습니다. 파일을 다시 골라 주세요.")
        if not all(re.fullmatch(r"[0-9]{1,15}", s) and int(s) for s in sizes):
            raise HTTPException(400, "빈 파일이 있거나 파일 크기를 알 수 없습니다. 파일을 다시 골라 주세요.")
        sizes = [int(s) for s in sizes]
        if max(sizes) > max_bytes:
            raise too_big
        if length.isdigit() and int(length) > sum(sizes):
            raise HTTPException(400, "올린 파일의 크기가 맞지 않습니다. 파일을 다시 골라 주세요.")
        name = clean_name(request.headers.get("x-filename", ""), "manuscript.pdf")
        names = [clean_name(n, f"선행연구 {i}.pdf") for i, n in enumerate(names, 1)]
        await run_in_threadpool(require_cli, mode, True)
        job_id, folder = jobs.new_folder()
        try:
            (folder / "prior").mkdir()
            paths = [folder / "paper.pdf", *(folder / "prior" / f"P{i}.pdf" for i in range(1, prior + 1))]
            await receive(request, list(zip(paths, sizes, strict=True)))
            for i, path in enumerate(paths):
                if not is_pdf(path):
                    raise HTTPException(400, f"{i}번째 선행연구가 PDF 파일이 아닙니다." if i else "PDF 파일이 아닙니다.")
            for i, path in enumerate(paths[1:], 1):  # 쪽을 셀 수 없는 파일은 비교할 때 못 읽은 파일로 알린다
                if await run_in_threadpool(count_pages, path) > MAX_PAGES:
                    raise HTTPException(400, f"{i}번째 선행연구가 {MAX_PAGES}쪽을 넘습니다.")
            return jobs.submit(job_id, name, mode, names)
        finally:
            jobs.discard(job_id)

    @app.get("/api/usage")
    def usage():
        ledger = jobs.ledger
        return {"used": ledger.total(), "cap": ledger.cap, "remaining": ledger.remaining(), "reset_at": ledger.reset_at}

    @app.get("/api/jobs")
    def list_jobs():
        return jobs.list()

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        return job_or_404(job_id)

    @app.post("/api/jobs/{job_id}/resume")
    def resume(job_id: str):
        job = job_or_404(job_id)
        mode = job.get("mode") or "precise"
        compare = bool(job.get("prior"))
        if not set(providers_of(mode, compare=compare)) <= set(job.get("providers") or ["Anthropic"]):
            raise HTTPException(409, "이 원고를 올릴 때 동의한 곳과 다른 곳으로 보내게 됩니다. PDF를 다시 올려 동의해 주세요.")
        require_cli(mode, compare)
        try:
            return jobs.resume(job_id)
        except NotResumable:
            raise HTTPException(409, "이어서 할 수 있는 상태가 아닙니다.") from None

    @app.get("/api/jobs/{job_id}/report")
    def get_report(job_id: str):
        report = report_or_409(job_id)
        for f in report["findings"]:
            f["title"] = short_title(f)  # 제목이 없던 때의 보고서
        return {"report": report, "must_fix": must_fix(report["findings"]), "feedback": jobs.feedback(job_id),
                "reading": jobs.reading(job_id), "compare": jobs.compared(job_id),
                "pages": count_pages(jobs.path(job_id) / "paper.pdf"),
                "pdf": browser() is not None,
                # 화면도 공유본과 같은 규칙으로 번호를 나눈다. 저장된 보고서는 바꾸지 않는다.
                "fix_steps": {f["id"]: dict(zip(("intro", "steps"), steps((f.get("fix") or {}).get("action", "")),
                                                strict=True)) for f in report["findings"]}}

    @app.get("/api/jobs/{job_id}/reading/terms")
    def reading_terms(job_id: str):
        """보내기 전에 보여 줄 검색어. 네트워크를 쓰지 않는다."""
        report_or_409(job_id)
        return {"terms": jobs.suggested_terms(job_id), "max": MAX_TERMS}

    @app.post("/api/jobs/{job_id}/reading")
    def make_reading(job_id: str, body: Reading):
        report_or_409(job_id)
        if body.live and not body.consent:
            raise HTTPException(400, "검색어를 OpenAlex로 보내는 데 동의해야 합니다.")
        if body.live and not any(t.strip() for t in body.terms):
            raise HTTPException(400, "보낼 검색어를 1개 이상 적어 주세요.")
        try:
            return jobs.make_reading(job_id, body.terms if body.live else [])
        except BadTerms as exc:
            raise HTTPException(400, str(exc)) from None
        except ReadingBusy:
            raise HTTPException(409, "다른 문헌 검색이 진행 중입니다. 끝난 뒤 다시 눌러 주세요.") from None
        except NoIndex:
            raise HTTPException(503, "저장된 색인이나 임베딩 모델을 쓸 수 없어 문헌을 찾지 못했습니다. 검색어는 보내지 않았습니다.") from None

    @app.get("/api/jobs/{job_id}/pdf")
    def get_pdf(job_id: str):
        return FileResponse(pdf_or_404(job_id), media_type="application/pdf", filename="manuscript.pdf",
                            content_disposition_type="inline")

    def compare_for_share(job_id: str) -> dict | None:
        compared = jobs.compared(job_id)
        if compared and compared["state"] != "done":  # 멈췄거나 아직 도는 중
            return {"status": "blocked", "message": compared["message"]}
        return compared and compared["result"]

    def shared(job_id: str, brief: bool, keep_wrong: bool):
        """공유본의 내용과 파일 이름. 날짜는 검토를 맡긴 날이다."""
        report = report_or_409(job_id)
        created = job_or_404(job_id).get("created")
        day = datetime.fromtimestamp(created).date() if created else date.today()
        wrong = set() if keep_wrong else {k for k, v in jobs.feedback(job_id).items() if v == "wrong"}
        share = build_share(report, day=day, brief=brief, wrong=wrong, reading=jobs.reading(job_id),
                            compare=compare_for_share(job_id))
        return share, file_stem(share.title, day)

    def attachment(body: bytes, media: str, stem: str, ext: str) -> Response:
        return Response(body, media_type=media, headers={
            "Content-Disposition": f"attachment; filename=\"report.{ext}\"; filename*=UTF-8''{quote(f'{stem}.{ext}', safe='')}"})

    @app.get("/api/jobs/{job_id}/docx")
    def get_docx(job_id: str, brief: bool = False, keep_wrong: bool = False):
        share, stem = shared(job_id, brief, keep_wrong)
        return attachment(to_docx(share), DOCX_TYPE, stem, "docx")

    @app.post("/api/jobs/{job_id}/share/pdf")
    def share_as_pdf(job_id: str, brief: bool = False, keep_wrong: bool = False, manuscript: bool = False):
        share, stem = shared(job_id, brief, keep_wrong)
        found = browser()
        if found is None:
            raise HTTPException(503, "이 PC에서 Edge나 Chrome을 찾지 못했습니다. 인쇄용 화면에서 'PDF로 저장'을 해 주세요.")
        source = pdf_or_404(job_id) if manuscript else None
        try:
            count, rects = 0, []
            if source:
                count = share_pdf.page_count(source)
                quotes = [(p, q) for c in share.cards for p, q in c.evidence]
                if not brief:  # '간단히'에는 비교가 실리지 않는다
                    quotes += [(item["manuscript"]["page"], item["manuscript"]["quote"])
                               for paper in (compare_for_share(job_id) or {}).get("papers", []) for item in paper["items"]]
                # 같은 문장을 여러 번 칠하면 형광이 짙어진다
                evidence = [{"page": p, "quote": q} for p, q in dict.fromkeys(quotes)]
                rects = find_highlights(source, evidence)
            html = render_share(share, inline=True, manuscript_pages=count)
            body = share_pdf.finish(share_pdf.print_pdf(html, jobs.path(job_id), found), stem, source, rects)
        except Exception as exc:  # noqa: BLE001 - 원고 내용이 섞일 수 있어 종류만 남긴다
            logger.warning("job %s: share pdf %s", job_id, type(exc).__name__)
            raise HTTPException(500, "PDF를 만들지 못했습니다." + (
                " '원고 함께 넣기'를 끄고 다시 해 보거나, DOCX를 내려받아 주세요." if manuscript else
                " 다시 눌러 보거나 DOCX를 내려받아 주세요.")) from None
        return attachment(body, "application/pdf", stem, "pdf")

    @app.get("/api/jobs/{job_id}/share/print")
    def share_print(job_id: str, brief: bool = False, keep_wrong: bool = False):
        """브라우저가 없는 PC에서 'PDF로 저장'하는 화면. 원고는 붙이지 않는다."""
        share, _ = shared(job_id, brief, keep_wrong)
        return Response(render_share(share, inline=False), media_type="text/html; charset=utf-8")

    @app.get("/api/jobs/{job_id}/page/{number}")
    def get_page(job_id: str, number: int):
        path = pdf_or_404(job_id)
        try:
            return Response(render_page(path, number), media_type="image/png")
        except IndexError:
            raise HTTPException(404, "없는 쪽입니다.") from None
        except Exception:  # noqa: BLE001 - 깨진 PDF의 예외 종류가 다양하다
            raise HTTPException(422, "이 쪽을 그릴 수 없습니다.") from None

    def finding_or_404(report: dict, finding_id: str) -> dict:
        finding = next((f for f in report["findings"] if f["id"] == finding_id), None)
        if finding is None:
            raise HTTPException(404, "지적을 찾지 못했습니다.")
        return finding

    @app.get("/api/jobs/{job_id}/highlights/{finding_id}")
    def highlights(job_id: str, finding_id: str):
        finding = finding_or_404(report_or_409(job_id), finding_id)
        path = pdf_or_404(job_id)
        try:
            return {"rects": find_highlights(path, finding["evidence"])}
        except Exception:  # noqa: BLE001 - 강조를 못 해도 화면은 쪽을 보여 준다
            return {"rects": []}

    @app.post("/api/jobs/{job_id}/feedback")
    def feedback(job_id: str, body: Feedback):
        finding_or_404(report_or_409(job_id), body.finding_id)
        return jobs.add_feedback(job_id, body.finding_id, body.verdict)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main() -> None:
    import uvicorn

    sys.stdout.reconfigure(encoding="utf-8")
    # 이미 켜진 서버가 있으면 그 작업을 '중단'으로 바꾸기 전에 멈춘다.
    with socket.socket() as probe:
        if probe.connect_ex((HOST, PORT)) == 0:
            sys.exit(f"{HOST}:{PORT}에 이미 열린 서버가 있습니다.")
    print(f"http://{HOST}:{PORT}")
    uvicorn.run(create_app(), host=HOST, port=PORT, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
