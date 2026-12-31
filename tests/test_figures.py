"""그림 쪽 찾기, 쪽 이미지, 읽은 결과의 코드 검사. LLM은 부르지 않는다."""
import io
import json

import pytest
from PIL import Image
from pydantic import ValidationError
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from paper_agent.graph.figures import (
    FigureReadings,
    check_readings,
    figure_key,
    figures_data,
    figures_task,
    numbers,
)
from paper_agent.ingest.figures import caption_label, find_figures, render_figure_page, render_page
from paper_agent.llm.context import load_prompt

BODY = "This study surveyed respondents about news trust and platform use in detail."


def make_pdf(path, *drawings):
    """쪽마다 본문 몇 줄을 쓰고 그리기 함수를 부른다."""
    c = canvas.Canvas(str(path), pagesize=A4)
    for draw in drawings:
        c.setFont("Helvetica", 10)
        for i in range(6):
            c.drawString(50, 780 - 14 * i, BODY)
        if draw:
            draw(c)
        c.showPage()
    c.save()
    return path


def picture(color="navy"):
    return ImageReader(Image.new("RGB", (300, 200), color))


def text(line, y=400):
    return lambda c: c.drawString(50, y, line)


def image(width=300, height=200, caption="", color="navy"):
    def draw(c):
        c.drawImage(picture(color), 100, 420, width, height)
        if caption:
            c.drawString(100, 400, caption)
    return draw


def table(c, caption="Table 1. Descriptive statistics"):
    c.drawString(50, 640, caption)
    c.grid([50, 150, 250, 350, 450], [500 + 20 * i for i in range(7)])
    for row in range(6):
        for col in range(4):
            c.drawString(55 + 100 * col, 505 + 20 * row, f"{row}.{col}2")


def lines(c):
    """벡터로 그린 꺾은선 두 개."""
    for k in range(2):
        for i in range(20):
            c.line(100 + 15 * i, 450 + 40 * k + 7 * (i % 3), 115 + 15 * i, 450 + 40 * k + 7 * ((i + 1) % 3))
    c.line(100, 420, 100, 600)
    c.line(100, 420, 420, 420)


def boxes(c):
    """상자 셋을 화살표로 이은 연구모형."""
    for i, name in enumerate(("Exposure", "Trust", "Sharing")):
        c.rect(80 + 150 * i, 500, 100, 50)
        c.drawString(90 + 150 * i, 520, name)
    c.line(180, 525, 230, 525)
    c.line(330, 525, 380, 525)


def both(*draws):
    def draw(c):
        for d in draws:
            d(c)
    return draw


@pytest.mark.parametrize("line, label", [
    ("FIGURE 1", "1"), ("Figure 2. Mean differences", "2"), ("Fig. 3: Model", "3"), ("Figure A1 Path model", "A1"),
    ("Figure 2-1. Model", "2-1"), ("그림 1. 연구모형", "1"), ("<그림 2> 연구모형", "2"), ("〈그림 3〉 이용자 유형", "3"),
    ("[그림\x001]\x00‘문화가\x00있는\x00날’\x00영화\x00관람", "1"), ("그림 4 의사결정나무", "4"), ("(그림 5) 연구모형", "5"),
    ("그림 6 가설 검증 결과", "6"), ("Figure 7", "7"), ("[그림 8]의사결정나무", "8"), ("Fig. 9. 연구모형", "9"),
])
def test_captions_are_recognised(line, label):
    assert caption_label(line) == label


@pytest.mark.parametrize("line", [
    "[그림 1]의 의사결정나무모형 마지막 노드인 3, 7, 8", "는 [그림 1]과 같다.", "그림 1의 결과를 보면", "그림 1은 연구모형이다",
    "그림 1에서 보듯이", "그림 1에서도 확인되듯", "[그림 1]에서의 차이는", "그림 1과의 차이", "그림 1과 같이", "그림 1이다.",
    "〈Fig. 1〉에 제시하였다.", "Figure 2는 결과를", "Fig. 1에서 보듯이", "〈그림 2〉에 제시하였다.", "그림 1과 그림 2를 비교하면", "그림 1, 그림 2 참조",
    "Figure 1), the second cognitive appraisal follows.", "(Figure 1). Each post and comment", "Figure 1 shows the model",
    "Figure 2, Table 3", "as shown in Figure 1.", "Table 1. Results", "그림 1. 연구모형 ........ 12", "configure 1",
])
def test_mentions_are_not_captions(line):
    assert caption_label(line) == ""


def test_mention_broken_across_lines_is_not_a_caption():
    assert caption_label("Figure 1. The next sentence starts here.", "The model is shown in") == ""
    assert caption_label("Figure 1. The model", "sharing was lower.") == "1"


def test_mention_and_plain_pages_are_skipped(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", None, text("Figure 1 shows the model."), text("as in (Figure 1). Each post"))
    found = find_figures(path)
    assert (found.pages, found.dropped, found.caption_only, found.failed) == ([], [], [], [])


def test_image_with_and_without_caption(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", image(caption="Figure 1. Mean trust"), None, image())
    first, second = find_figures(path).pages
    assert (first.page, first.labels, first.signals) == (1, ["1"], ["caption", "image"])
    assert (second.page, second.labels, second.signals) == (3, [], ["image"])


def test_logo_is_not_a_figure(tmp_path):
    def vector_logo(c):
        for i in range(60):  # 로고 글자를 곡선으로 그린 경우
            c.circle(60 + 2 * i, 810, 3, stroke=0, fill=1)
    path = make_pdf(tmp_path / "a.pdf", both(image(40, 40), vector_logo), image(40, 40))
    assert find_figures(path).numbers == []


def test_banner_repeated_on_every_page_is_not_a_figure(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", *[image()] * 4)
    assert find_figures(path).numbers == []


def test_different_figures_at_the_same_spot_are_all_kept(tmp_path):
    colors = ("navy", "red", "green", "orange")
    path = make_pdf(tmp_path / "a.pdf", *[image(caption=f"Figure {i}. Result", color=c) for i, c in enumerate(colors, 1)])
    assert find_figures(path).numbers == [1, 2, 3, 4]


def test_table_only_page_is_skipped_but_figure_beside_table_is_kept(tmp_path):
    def below(c):
        c.drawImage(picture(), 100, 200, 300, 200)
        c.drawString(100, 180, "Figure 1. Mean trust")
    path = make_pdf(tmp_path / "a.pdf", table, both(table, below))
    assert find_figures(path).numbers == [2]


def test_shaded_table_is_not_a_figure(tmp_path):
    def shaded(c):
        for row in range(8):
            for col in range(5):
                c.setFillGray(0.9 if row % 2 else 0.8)
                c.rect(50 + 90 * col, 450 + 20 * row, 90, 20, stroke=0, fill=1)
                c.setFillGray(0)
                c.drawString(55 + 90 * col, 455 + 20 * row, f"{row}.{col}")
    assert find_figures(make_pdf(tmp_path / "a.pdf", shaded)).numbers == []


def test_vector_figures(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", lines, both(boxes, text("Figure 1. Research model", 470)))
    first, second = find_figures(path).pages
    assert (first.page, first.signals) == (1, ["vector"])
    assert (second.page, second.signals) == (2, ["caption", "vector"])


def test_booktabs_table_beside_caption_mention_is_not_a_figure(tmp_path):
    def booktabs(c):
        for y in (600, 580, 500):
            c.line(50, y, 540, y)
        for i in range(5):
            c.drawString(60, 565 - 14 * i, f"row {i}   3.4{i}   0.8{i}")
    assert find_figures(make_pdf(tmp_path / "a.pdf", both(booktabs, text("Figure 1 shows the model.")))).numbers == []


def test_uncaptioned_bar_chart(tmp_path):
    def bars(c):
        c.line(90, 420, 90, 600)
        for i in range(24):
            c.rect(95 + 14 * i, 420, 10, 40 + 5 * (i * 7 % 20), fill=1)
    assert find_figures(make_pdf(tmp_path / "a.pdf", bars)).pages[0].signals == ["vector"]


def test_caption_without_any_drawing_is_reported_apart(tmp_path):
    found = find_figures(make_pdf(tmp_path / "a.pdf", text("Figure 1. Mean trust by group")))
    assert found.numbers == [] and found.caption_only == [1]


def test_caption_in_right_column_is_found(tmp_path):
    def columns(c):
        c.drawString(50, 400, "respondents reported lower trust overall")
        c.drawString(320, 400, "Figure 1. Mean trust")
        c.drawImage(picture(), 320, 420, 200, 100)
    assert find_figures(make_pdf(tmp_path / "a.pdf", columns)).pages[0].labels == ["1"]


def test_cap_keeps_captioned_pages_first(tmp_path):
    # 캡션 없는 그림이 앞에 셋, 캡션 있는 그림이 뒤에 다섯. 같은 그림의 되풀이로 보이지 않게 크기를 달리한다.
    plain = [image(200 + 10 * i, 200) for i in range(3)]
    captioned = [image(300 + 10 * i, 200, f"Figure {i + 1}. Result") for i in range(5)]
    found = find_figures(make_pdf(tmp_path / "a.pdf", *plain, *captioned))
    assert found.numbers == [3, 4, 5, 6, 7, 8]
    assert [p.page for p in found.dropped] == [1, 2]


def test_render_whole_page(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", image())
    plain, large = (Image.open(io.BytesIO(f(path, 1))) for f in (render_page, render_figure_page))
    assert plain.format == large.format == "PNG"
    assert abs(plain.height - A4[1] * 1.6) < 2 and plain.height < large.height <= 2151
    with pytest.raises(IndexError):
        render_page(path, 2)
    with pytest.raises(IndexError):
        render_page(path, 0)


def test_render_shrinks_to_byte_cap(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", image())
    full = render_page(path, 1)
    assert len(render_page(path, 1, max_bytes=len(full) // 2)) <= len(full) // 2


# 읽은 결과의 검사 ----------------------------------------------------------
PAGES = {1: "Trust was higher in the treatment group (M = 3.42) than in the control group.",
         2: "The share of daily users increased steadily over the three waves of the survey."}


def reading(page=1, figure="Figure 1", values=(("treatment", "4.10", "exact"),), **issue):
    row = {"figure": figure, "page": page, "values": [dict(zip(("label", "value", "precision"), v, strict=True)) for v in values]}
    if issue:
        row["inconsistencies"] = [{"figure_value": "4.10", "precision": "exact", "page": 1,
                                   "quote": "treatment group (M = 3.42)"} | issue]
    return row


def check(*figures, sent=(1, 2), **extra):
    return check_readings(FigureReadings.model_validate({"figures": figures} | extra), list(sent), PAGES)


def test_exact_mismatch_is_confirmed_and_page_corrected():
    out = check(reading(page=1, against="text", explanation="다름"))
    assert out.figures[0].figure == "1" and out.needs_check == []
    assert out.figures[0].inconsistencies[0].page == 1
    wrong_page = reading(explanation="다름")
    wrong_page["inconsistencies"][0]["page"] = 2
    assert check(wrong_page).figures[0].inconsistencies[0].page == 1


@pytest.mark.parametrize("values, issue", [
    ((("treatment", "약 4.10", "estimated"),), {"precision": "estimated"}),   # 눈대중
    ((("treatment", "약 4.10", "estimated"),), {"precision": "exact"}),       # 값 목록과 다르게 정확하다고 함
    ((("treatment", "4.10", "대략"),), {"precision": "exact"}),               # 모르는 표시는 눈대중으로 본다
    ((("treatment", "4.10", "exact"),), {"quote": "this sentence is not in the paper"}),
    ((("treatment", "3.42", "exact"),), {"figure_value": "3.420"}),           # 실은 같은 값
])
def test_unproven_mismatch_is_only_a_doubt(values, issue):
    out = check(reading(values=values, **issue))
    assert out.figures[0].inconsistencies == [] and len(out.needs_check) == 1


def test_direction_mismatch_does_not_need_numbers():
    out = check(reading(page=2, values=(), figure_value="선이 내려감", precision="estimated",
                        quote="daily users increased steadily"))
    assert out.figures[0].inconsistencies[0].page == 2


def test_eyeballed_number_hidden_in_explanation_is_a_doubt():
    issue = {"figure_value": "처치 집단의 막대가 더 낮음", "precision": "estimated"}
    out = check(reading(values=(), explanation="그림은 약 2.1인데 본문은 3.42다", **issue))
    assert out.figures[0].inconsistencies == [] and len(out.needs_check) == 1
    out = check(reading(values=(), explanation="그림 1과 1쪽의 순서가 반대다. 본문은 3.42다", **issue))
    assert len(out.figures[0].inconsistencies) == 1


def test_panels_written_apart_are_merged():
    out = check(reading(values=(("(a) n", "10", "exact"),)), reading(values=(("(b) n", "20", "exact"),)))
    assert [v.value for v in out.figures[0].values] == ["10", "20"] and len(out.figures) == 1


def test_only_sent_pages_survive():
    out = check(reading(page=1), reading(page=9), sent=(1, 2, 3), pages_without_figure=[3, 7])
    assert [r.page for r in out.figures] == [1]
    assert (out.rejected_pages, out.pages_without_figure, out.unread_pages) == ([9], [3], [2])


def test_printed_page_number_is_mapped_back_by_caption(tmp_path):
    found = find_figures(make_pdf(tmp_path / "a.pdf", None, image(caption="Figure 1. Mean trust")))
    readings = FigureReadings.model_validate({"figures": [reading(page=176)]})
    assert check_readings(readings, found.numbers, PAGES, found).figures[0].page == 2
    assert readings.figures[0].page == 176  # 입력은 그대로
    assert figures_task(found) == [{"page": 2, "caption_numbers": ["1"]}]


def test_figures_key_is_required_and_values_are_tolerant():
    with pytest.raises(ValidationError):
        FigureReadings.model_validate({})
    parsed = FigureReadings.model_validate({"figures": [{"figure": 1, "page": 1, "values": [{"label": "n", "value": 396}]}]})
    assert parsed.figures[0].figure == "1" and parsed.figures[0].values[0].value == "396"


def test_number_and_label_forms():
    assert numbers(".05* 및 2.90, −.74, 1,086") == numbers("0.05 2.9 -0.74 1086")
    assert {figure_key(x) for x in ("그림 1", "[그림 1]", "FIGURE 1.", "Fig. 1", 1)} == {"1"}


def test_data_for_reviewers(tmp_path):
    found = find_figures(make_pdf(tmp_path / "a.pdf", image(caption="Figure 1. A"), image(310, 200, "Figure 2. B"),
                                  text("Figure 3. C")), limit=1)
    checked = check(reading(page=1, precision="estimated"), sent=(1,))
    data = figures_data(checked, found)
    assert data["not_seen"] == [2, 3] and data["readings"][0]["page"] == 1
    assert data["needs_check"][0]["quote_page"] == 1
    assert "rules" not in json.dumps(data, ensure_ascii=False)
    failed = figures_data(None, found)
    assert failed["readings"] == [] and failed["not_seen"] == [1, 2, 3]


def test_prompt_example_matches_schema():
    prompt = load_prompt("figures")
    assert "{{DATA}}" in prompt
    example = json.loads(prompt[prompt.index('{"figures"'):])
    assert FigureReadings.model_validate(example).figures[0].page == 1
