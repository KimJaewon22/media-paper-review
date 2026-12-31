"""글꼴의 ToUnicode 표가 빈칸을 U+0000으로 적은 PDF(국내 학술지에서 실제로 나온다)."""
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, StreamObject
from reportlab.pdfgen import canvas

from paper_agent.api.app import find_highlights
from paper_agent.checks.quotes import locate_quote
from paper_agent.ingest.pdf import read_pdf

QUOTE = "We surveyed 312 adults about their trust in news and platform use."
CMAP = b"""/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def
1 begincodespacerange <00> <FF> endcodespacerange
1 beginbfchar <20> <0000> endbfchar
1 beginbfrange <21> <7E> <0021> endbfrange
endcmap end end"""


def nul_pdf(path):
    c = canvas.Canvas(str(path), pagesize=(600, 800))
    c.setFont("Helvetica", 10)
    for i, line in enumerate(["A Study", QUOTE] + ["The analysis considered demographic controls in detail."] * 12):
        c.drawString(60, 700 - i * 16, line)
    c.save()
    writer = PdfWriter(clone_from=PdfReader(path))
    stream = StreamObject()
    stream.set_data(CMAP)
    ref = writer._add_object(stream)
    for font in writer.pages[0]["/Resources"]["/Font"].values():
        font.get_object()[NameObject("/ToUnicode")] = ref
    writer.write(path)
    return path


def test_nul_becomes_space_and_quotes_still_match(tmp_path):
    path = nul_pdf(tmp_path / "nul.pdf")
    assert "\0" in PdfReader(path).pages[0].extract_text()
    pages, _, _, _ = read_pdf(path)
    assert "\0" not in pages[1] and QUOTE in pages[1]
    assert locate_quote(QUOTE, pages, 1) == 1
    rects = find_highlights(path, [{"page": 1, "quote": QUOTE}])
    assert len(rects) == 1 and rects[0]["page"] == 1


def test_quote_copied_with_nul_still_matches():
    assert locate_quote("trust\0in\0news and platform", {1: QUOTE}, 1) == 1
