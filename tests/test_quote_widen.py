import pytest

from paper_agent.checks.quotes import quote_on_page, widen_quote

PAGE = ("그 결과 1인당 관람료가 관객 수에 유의하게 영향을 미치는 변수는 없었다.\n"
        "The effect was statis-\ntically significant (β = 0.25, p < .05) for 1,234 respondents.\n")


@pytest.mark.parametrize(("quote", "expected"), [
    ("인당 관람료가 관객 수에 유의하게", "1인당 관람료가 관객 수에 유의하게"),
    ("치는 변수는 없었다.", "미치는 변수는 없었다."),
    ("1인당 관람료가 관객 수에 유의", "1인당 관람료가 관객 수에 유의하게"),
    ("tically significant (β = 0.25", "statistically significant (β = 0.25"),
    ("The effect was statis", "The effect was statistically"),
    ("significant (β = 0.2", "significant (β = 0.25,"),
    ("25, p < .05) for 1,2", "0.25, p < .05) for 1,234"),
    ("“인당   관람료가 관객 수에”", "“1인당   관람료가 관객 수에”"),
    ("EFFECT WAS STATISTICALLY SIGNIFIC", "EFFECT WAS STATISTICALLY SIGNIFICant"),
])
def test_widens_to_word_boundary(quote, expected):
    result = widen_quote(quote, PAGE)
    assert result == expected and quote_on_page(result, PAGE, minimum=1)


@pytest.mark.parametrize("quote", [
    "1인당 관람료가 관객 수에 유의하게",  # 이미 경계
    "영향을 미치는 변수는 없었다",  # 마침표는 낱말이 아니다
    "원고에 없는 문장입니다 정말로",
    "인당 관람료가... 미치는 변",
    "인당 관람료가…미치는 변",
    "",
])
def test_left_unchanged(quote):
    assert widen_quote(quote, PAGE) == quote


def test_index_mapping_survives_nfkc_and_decomposed_hangul():
    import unicodedata

    page = "ﬁnal ½ 값: " + unicodedata.normalize("NFD", "관람료 총액이") + " 크게 늘었다"
    result = widen_quote("람료 총액이 크게 늘", page)
    assert unicodedata.normalize("NFC", result) == "관람료 총액이 크게 늘었다"


def test_does_not_cross_newline_or_exceed_cap():
    assert widen_quote("second line starts he", "first\nsecond line starts here\nnext") == "second line starts here"
    long = "x" * 50 + "abcdefghijklmnop end"
    assert widen_quote("abcdefghijklmnop end", long) == "abcdefghijklmnop end"


def test_ambiguous_occurrences_are_left_alone():
    page = "평균 관람료가 상승하였다 그리고 총관람료가 상승하였다"
    assert widen_quote("람료가 상승하였다", page) == "람료가 상승하였다"


@pytest.mark.parametrize(("page", "quote", "expected"), [
    ("계수 β = -0.25, p < .05 였다", "0.25, p < .05 였다", "-0.25, p < .05 였다"),
    ("계수 β = −3 이고 유의하였다", "3 이고 유의하였다", "−3 이고 유의하였다"),
    ("they didn't significant change", "t significant change", "didn't significant change"),
    ("the people’s trust declined", "s trust declined", "people’s trust declined"),
    ("높은 ‘관람료’가 문제였다", "가 문제였다", "가 문제였다"),
])
def test_signs_and_apostrophes(page, quote, expected):
    assert widen_quote(quote, page) == expected
