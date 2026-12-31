"""공유본을 DOCX로 만든다. 순서와 내용은 PDF와 같은 share.Share를 쓴다."""
import io
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .share import DISCLAIMER, Card, Share

FONT = "맑은 고딕"
# XML 1.0에 넣을 수 없는 글자(제어문자, 짝 없는 대리 코드, U+FFFE/FFFF)
ILLEGAL = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
ACCENT = RGBColor(0x1F, 0x3F, 0x73)
GREY = RGBColor(0x5C, 0x65, 0x77)
COLORS = {"major": "B42318", "minor": "3B5A74", "verify": "5B3E96"}
WIDTHS = (13, 20, 92, 31, 18)  # mm. A4에서 여백을 뺀 폭


def clean(text) -> str:
    return ILLEGAL.sub("", str(text))


def _set_font(style) -> None:
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for theme in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn("w:" + theme), None)  # 테마 글꼴이 있으면 아래 지정이 무시된다
    for slot in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn("w:" + slot), FONT)


def _element(tag: str, **attrs):
    node = OxmlElement(tag)
    for name, value in attrs.items():
        node.set(qn("w:" + name), str(value))
    return node


def _shade(properties, fill: str) -> None:
    properties.append(_element("w:shd", val="clear", color="auto", fill=fill))


def _setup(doc) -> None:
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(18)
    section.top_margin = Mm(18)
    section.bottom_margin, section.footer_distance = Mm(22), Mm(9)  # 본문이 바닥글에 붙지 않게
    for name, size in (("Normal", 10.5), ("Title", 18), ("Heading 1", 14), ("Heading 2", 12), ("List Bullet", 10.5),
                       ("List Number", 10.5), ("Quote", 9.5)):
        style = doc.styles[name]
        _set_font(style)
        style.font.size = Pt(size)
        if name.startswith(("Title", "Heading")):
            style.font.color.rgb = ACCENT
            style.paragraph_format.keep_with_next = True
    for name, size, color in (("Label", 9.5, ACCENT), ("Note", 9, GREY)):
        style = doc.styles.add_style(name, 1)
        style.base_style = doc.styles["Normal"]
        _set_font(style)
        style.font.size, style.font.color.rgb, style.font.bold = Pt(size), color, name == "Label"
        style.paragraph_format.space_after = Pt(2)
        style.paragraph_format.keep_with_next = name == "Label"
    doc.styles["Quote"].font.color.rgb = RGBColor(0x3F, 0x47, 0x56)
    doc.styles["Quote"].font.italic = False
    doc.styles["Normal"].paragraph_format.widow_control = True
    doc.styles["Quote"].paragraph_format.space_after = Pt(3)
    # 끄지 않으면 Word가 한글과 숫자 사이를 벌려 "488 명"처럼 보인다
    normal = doc.styles["Normal"].element.get_or_add_pPr()
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        normal.insert_element_before(_element(tag, val="0"), "w:spacing", "w:ind", "w:jc", "w:outlineLvl")
    core = doc.core_properties
    core.author = core.last_modified_by = core.comments = ""

    footer = section.footer.paragraphs[0]
    footer.style = doc.styles["Note"]
    footer.add_run(DISCLAIMER + "    ")
    for i, code in enumerate(("PAGE", "NUMPAGES")):
        if i:
            footer.add_run(" / ")
        field = _element("w:fldSimple", instr=code)
        run = _element("w:r")
        text = _element("w:t")
        text.text = "1"
        run.append(text)
        field.append(run)
        footer._p.append(field)


def _link(paragraph, anchor: str, text: str) -> None:
    link = _element("w:hyperlink", anchor=anchor)
    run = paragraph.add_run(clean(text))
    run.font.color.rgb, run.font.underline = ACCENT, True
    link.append(run._r)
    paragraph._p.append(link)


def _badge(paragraph, card: Card) -> None:
    run = paragraph.add_run(f" {card.label} ")
    run.font.bold, run.font.size, run.font.color.rgb = True, Pt(9), RGBColor(0xFF, 0xFF, 0xFF)
    _shade(run._r.get_or_add_rPr(), COLORS[card.severity])


def _table(doc, cards: list[Card]) -> None:
    table = doc.add_table(rows=1, cols=5, style="Table Grid")
    table.autofit = False
    borders = _element("w:tblBorders")  # 가로줄만
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        drawn = side in ("top", "bottom", "insideH")
        borders.append(_element("w:" + side, val="single" if drawn else "nil", sz=4, color="B4BCC8"))
    table._tbl.tblPr.insert_element_before(borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")
    for i, head in enumerate(("번호", "등급", "내용", "쪽", "작업량")):
        table.rows[0].cells[i].text = head
        table.rows[0].cells[i].paragraphs[0].runs[0].font.bold = True
    table.rows[0]._tr.get_or_add_trPr().append(_element("w:tblHeader"))
    for c in cards:
        row = table.add_row()
        cells = row.cells
        _link(cells[0].paragraphs[0], c.id, c.id)
        _badge(cells[1].paragraphs[0], c)
        _link(cells[2].paragraphs[0], c.id, c.title)
        cells[3].text = ", ".join(map(str, c.pages))
        cells[4].text = c.effort
    for row in table.rows:
        row._tr.get_or_add_trPr().append(_element("w:cantSplit"))
        for cell, width in zip(row.cells, WIDTHS, strict=True):
            cell.width = Mm(width)
            cell.paragraphs[0].paragraph_format.space_after = 0
    for column, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), WIDTHS, strict=True):
        column.set(qn("w:w"), str(int(width * 56.69)))


def _numbered(doc, rows: list[str]) -> None:
    """목록마다 새 번호를 만들어 1부터 다시 센다."""
    numbering = doc.part.numbering_part.element
    style_num = doc.styles["List Number"].element.pPr.numPr.numId.val
    abstract = numbering.num_having_numId(style_num).abstractNumId.val
    num = numbering.add_num(abstract)
    num.add_lvlOverride(ilvl=0).add_startOverride(1)
    for text in rows:
        paragraph = doc.add_paragraph(clean(text), style="List Number")
        props = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        props.get_or_add_ilvl().val = 0
        props.get_or_add_numId().val = num.numId
    if len(rows) > 1:  # 마지막 한 줄만 다음 쪽으로 넘어가지 않게
        doc.paragraphs[-2].paragraph_format.keep_with_next = True


def _quote(doc, cite: str, text: str) -> None:
    paragraph = doc.add_paragraph(style="Quote")
    run = paragraph.add_run(clean(cite) + "  ")
    run.font.bold, run.font.color.rgb = True, ACCENT
    paragraph.add_run(clean(text))


def _card(doc, c: Card, mark: int) -> None:
    heading = doc.add_paragraph(style="Heading 2")
    heading._p.append(_element("w:bookmarkStart", id=mark, name=c.id))
    heading.add_run(clean(f"{c.id}. {c.title}"))
    heading._p.append(_element("w:bookmarkEnd", id=mark))
    meta = doc.add_paragraph(style="Note")
    meta.paragraph_format.keep_with_next = True
    _badge(meta, c)
    where = f"{', '.join(map(str, c.pages))}쪽 · " if c.pages else ""
    meta.add_run(f"  {where}작업량 {c.effort}")
    if c.claim:
        doc.add_paragraph(clean(c.claim))
    if c.why:
        doc.add_paragraph("왜 중요한가", style="Label")
        doc.add_paragraph(clean(c.why))
    if c.intro or c.steps:
        doc.add_paragraph("고치는 방법", style="Label")
        if c.intro:
            doc.add_paragraph(clean(c.intro))
        if c.steps:
            _numbered(doc, c.steps)
    if c.example:
        for text, style in (("이렇게 고칠 수 있습니다", "Label"), (c.example, "Normal")):
            paragraph = doc.add_paragraph(clean(text), style=style)
            _shade(paragraph._p.get_or_add_pPr(), "E6ECF6")
            paragraph.paragraph_format.keep_together = True
    if c.note:
        doc.add_paragraph(clean("예시의 수치: " + c.note), style="Note")
    if c.evidence or c.figures:
        doc.add_paragraph("원고의 근거", style="Label")
        for cite, text in [(f"{n}쪽", q) for n, q in c.evidence] + [(cite, t) for _, cite, t in c.figures]:
            _quote(doc, cite, text)
        if len(c.evidence) + len(c.figures) > 1:
            doc.paragraphs[-2].paragraph_format.keep_with_next = True
    for text in c.extra:
        doc.add_paragraph(clean(text), style="Note")


def to_docx(share: Share) -> bytes:
    doc = Document()
    _setup(doc)
    day = share.day
    doc.add_paragraph(f"원고 사전 점검 보고서 · {day.year}. {day.month}. {day.day}.", style="Note")
    doc.add_paragraph(clean(share.title), style="Title")
    doc.core_properties.title = clean(share.title)[:250]
    for text in share.warnings:
        paragraph = doc.add_paragraph(clean("주의: " + text))
        _shade(paragraph._p.get_or_add_pPr(), "FFF8E5")
    doc.add_paragraph("한눈에 보기", style="Heading 1")
    _shade(doc.add_paragraph(clean(share.overall))._p.get_or_add_pPr(), "EEF2F9")
    doc.add_paragraph(clean(share.counts()), style="Heading 1")
    if share.cards:
        _table(doc, share.cards)
    else:
        doc.add_paragraph("실을 지적이 없습니다.")
    for text in share.excluded:
        doc.add_paragraph(clean(text), style="Note")
    if share.strengths:
        doc.add_paragraph("강점", style="Heading 1")
        for text in share.strengths:
            doc.add_paragraph(clean(text), style="List Bullet")

    mark, first = 0, True
    for heading, group in (("투고 전 꼭 고칠 것", share.top), ("나머지 지적", share.rest)):
        if not group:
            continue
        paragraph = doc.add_paragraph(heading, style="Heading 1")
        if first:
            paragraph.paragraph_format.page_break_before, first = True, False
        for c in group:
            _card(doc, c, mark := mark + 1)

    named = {"h2": "Heading 1", "h3": "Heading 2", "quote": "Quote", "bullet": "List Bullet", "link": "List Bullet",
             "p": "Normal", "warn": "Normal", "label": "Label", "item": "Normal"}
    for kind, text, *rest in share.appendix:
        if kind == "cite":  # 원고를 붙이지 않으므로 링크는 없다
            _quote(doc, text, rest[0])
            continue
        line = clean(text) + (" " + clean(rest[0]) if kind == "link" else "")
        paragraph = doc.add_paragraph(("주의: " if kind == "warn" else "") + line, style=named[kind])
        if kind == "item":  # 설명만 쪽 끝에 남지 않게
            paragraph.paragraph_format.keep_with_next = True
    doc.add_paragraph("확인하지 못한 것", style="Heading 1")
    for text in share.not_checked:
        doc.add_paragraph(clean(text), style="List Bullet")
    if not share.not_checked:
        doc.add_paragraph("따로 적을 것이 없습니다.")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
