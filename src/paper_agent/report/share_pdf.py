"""PC에 있는 Edge나 Chrome으로 HTML을 PDF로 만들고, 고르면 원고를 뒤에 붙인다.

임시 파일은 받은 작업 폴더 안에만 만들고 지운다. 원본 PDF는 읽기만 한다.
"""
import io
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject

logger = logging.getLogger(__name__)

TEMP_PREFIX = "share-tmp-"
TIMEOUT = 120
_LOCK = threading.Lock()
A4 = (595.28, 841.89)
MARGIN, BOTTOM, HEADER = 28.35, 39.7, 30.0  # share.css의 @page ms와 틀 머리글
_WINDOWS = (("PROGRAMFILES(X86)", r"Microsoft\Edge\Application\msedge.exe"), ("PROGRAMFILES", r"Microsoft\Edge\Application\msedge.exe"),
            ("PROGRAMFILES", r"Google\Chrome\Application\chrome.exe"), ("PROGRAMFILES(X86)", r"Google\Chrome\Application\chrome.exe"),
            ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"))


class PdfFailed(RuntimeError):
    pass


def find_browser() -> str | None:
    candidates = [os.path.join(os.environ[k], tail) for k, tail in _WINDOWS if os.environ.get(k)]
    candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                   "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    candidates += [p for p in map(shutil.which, ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser")) if p]
    return next((c for c in candidates if os.path.isfile(c)), None)


def remove(folder: Path) -> None:
    """Windows는 브라우저가 끝난 직후에 파일을 잠깐 쥐고 있어 몇 번 다시 지운다."""
    for _ in range(20):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.25)
    logger.warning("temporary share folder could not be removed")


def print_pdf(html: str, work: Path, browser: str, runner=subprocess.run) -> bytes:
    with _LOCK:
        temp = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=work))
        try:
            source, target = temp / "share.html", temp / "share.pdf"
            source.write_text(html, encoding="utf-8")
            env = os.environ | {"TEMP": str(temp), "TMP": str(temp)}
            if len(str(temp)) < 60:  # 리눅스의 Chrome은 TMPDIR 안에 소켓을 만드는데 경로가 길면 시작하지 못한다
                env["TMPDIR"] = str(temp)
            args = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                    "--disable-extensions", "--disable-background-networking", "--disable-sync", "--disable-component-update",
                    # 스크립트는 HTML의 CSP(default-src 'none')가 막는다. scriptEnabled=false를 주면 Edge 159는 PDF를 만들지 않는다
                    "--host-resolver-rules=MAP * ~NOTFOUND",
                    f"--user-data-dir={temp / 'profile'}", "--no-pdf-header-footer", "--generate-pdf-document-outline",
                    f"--print-to-pdf={target}", source.resolve().as_uri()]
            try:
                runner(args, capture_output=True, timeout=TIMEOUT, check=False, env=env)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise PdfFailed(type(exc).__name__) from exc
            if not target.is_file() or target.stat().st_size == 0:
                raise PdfFailed("no output")
            return target.read_bytes()
        finally:
            remove(temp)


def _box(page) -> tuple[float, float, float, float]:
    crop, media = page.cropbox, page.mediabox
    return (max(float(crop.left), float(media.left)), max(float(crop.bottom), float(media.bottom)),
            min(float(crop.right), float(media.right)), min(float(crop.top), float(media.top)))


def _numbers(values) -> ArrayObject:
    return ArrayObject([FloatObject(round(v, 4)) for v in values])


def _place(writer: PdfWriter, frame, source, rects: list[dict]) -> None:
    """원고 한 쪽을 틀 안에 줄여 넣고 인용문 자리에 형광을 칠한다. 원고의 링크와 주석은 옮기지 않는다."""
    if source.rotation:
        source.transfer_rotation_to_content()
    left, bottom, right, top = _box(source)
    width, height = right - left, top - bottom
    area_w, area_h = A4[0] - 2 * MARGIN, A4[1] - MARGIN - HEADER - BOTTOM
    scale = min(area_w / width, area_h / height)
    x = MARGIN + (area_w - width * scale) / 2
    y = A4[1] - MARGIN - HEADER - height * scale

    form = DecodedStreamObject()
    contents = source.get_contents()
    form.set_data(contents.get_data() if contents is not None else b"")
    resources = source.get("/Resources")
    form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                 NameObject("/BBox"): _numbers((left, bottom, right, top)),
                 NameObject("/Resources"): resources.get_object().clone(writer) if resources is not None else DictionaryObject()})

    draw = [f"q {scale:.6f} 0 0 {scale:.6f} {x - left * scale:.4f} {y - bottom * scale:.4f} cm /Ms Do Q",
            f"q 0.7 G 0.6 w {x:.2f} {y:.2f} {width * scale:.2f} {height * scale:.2f} re S Q", "q /Hl gs 1 0.85 0.15 rg"]
    for r in rects:
        draw.append(f"{x + r['x'] * width * scale:.2f} {y + (1 - r['y'] - r['h']) * height * scale:.2f} "
                    f"{r['w'] * width * scale:.2f} {r['h'] * height * scale:.2f} re f")
    draw.append("Q")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(draw).encode("ascii"))

    overlay = PageObject.create_blank_page(writer, A4[0], A4[1])
    state = DictionaryObject({NameObject("/ca"): FloatObject(0.45), NameObject("/BM"): NameObject("/Multiply")})
    overlay[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/Ms"): writer._add_object(form)}),
        NameObject("/ExtGState"): DictionaryObject({NameObject("/Hl"): state})})
    overlay[NameObject("/Contents")] = writer._add_object(stream)
    frame.merge_page(overlay)


def page_count(path: Path) -> int:
    reader = PdfReader(path)
    if reader.is_encrypted:
        reader.decrypt("")
    return len(reader.pages)


def finish(data: bytes, title: str, manuscript: Path | None = None, rects: list[dict] = ()) -> bytes:
    """브라우저가 만든 문서 정보(버전, 시각)를 지우고, manuscript가 있으면 마지막 틀들에 원고를 얹는다."""
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter(clone_from=reader)
    if manuscript is not None:
        source = PdfReader(manuscript)
        if source.is_encrypted:
            source.decrypt("")
        source = PdfWriter(clone_from=source)  # 회전을 내용에 옮기는 작업은 사본에서 한다
        count = len(source.pages)
        first = len(writer.pages) - count
        where = {name.lstrip("/"): reader.get_destination_page_number(d) for name, d in reader.named_destinations.items()}
        # 틀이 원고 쪽 수와 어긋나면 원고가 엉뚱한 자리에 얹히므로 만들지 않는다
        if first < 1 or any(where[f"ms-{n}"] != first + n - 1 for n in range(1, count + 1) if f"ms-{n}" in where):
            raise PdfFailed("frame mismatch")
        for n, page in enumerate(source.pages, 1):
            _place(writer, writer.pages[first + n - 1], page, [r for r in rects if r["page"] == n])
        writer.add_outline_item("원고", first)
    writer.metadata = None
    writer.add_metadata({"/Title": title})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
