"""인용문이 그 페이지에 실제로 있는지 본다. PDF 줄바꿈, 하이픈, 따옴표 모양 차이만 무시한다."""
import re
import unicodedata


def squash(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"[\s\0\u00ad\u200b-\u200f\ufeff\-‐-―\"'“”‘’`´]+", "", text)


def quote_on_page(quote: str, page_text: str, minimum: int = 12) -> bool:
    """말줄임표로 나눈 인용은 조각이 모두 있어야 한다."""
    haystack = squash(page_text)
    parts = [squash(p) for p in re.split(r"\.{3,}|…|\[\.\.\.\]", quote or "")]
    parts = [p for p in parts if p]
    return bool(parts) and sum(map(len, parts)) >= minimum and all(p in haystack for p in parts)


def locate_quote(quote: str, pages: dict[int, str], stated: int | None = None) -> int | None:
    """적힌 쪽을 먼저 보고, 없으면 유일하게 일치하는 쪽을 돌려준다. 쪽을 넘는 인용은 앞쪽으로 본다."""
    if stated in pages and quote_on_page(quote, pages[stated]):
        return stated
    hits = [n for n, t in pages.items() if quote_on_page(quote, t)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        for n in sorted(pages):
            if n + 1 in pages and quote_on_page(quote, pages[n] + pages[n + 1]):
                return n
    return None


_MAX_WIDEN = 30  # 한쪽에서 늘리는 글자 수 상한
_ELLIPSIS = re.compile(r"\.{3,}|…|\[\.\.\.\]")
_QUOTE_MARKS = "\"'“”‘’`´"


def _indexed(text: str) -> tuple[str, list[tuple[int, int]]]:
    """squash한 문자열과, 그 글자마다의 원문 구간. NFKC가 여러 글자를 합치는 경우(결합 문자, 자모)는 묶어서 본다."""
    starts = [i for i, c in enumerate(text)
              if i == 0 or not (unicodedata.combining(c) or "\u1160" <= c <= "\u11ff")]
    chars, spans = [], []
    for a, b in zip(starts, [*starts[1:], len(text)], strict=True):
        for c in squash(text[a:b]):
            chars.append(c)
            spans.append((a, b))
    return "".join(chars), spans


def _mid_word(text: str, i: int) -> bool:
    """i 앞뒤가 한 낱말이면 참. 숫자 안의 소수점, 쉼표와 줄 끝 하이픈도 낱말 안으로 본다."""
    if not 0 < i < len(text):
        return False
    left, right = text[i - 1], text[i]
    word = lambda c: c.isalnum() or c == "%" or unicodedata.combining(c)  # noqa: E731
    if word(left) and word(right):
        return True
    if left in ".," and right.isdigit():
        return i > 1 and text[i - 2].isdigit()
    if right in ".," and left.isdigit():
        return i + 1 < len(text) and text[i + 1].isdigit()
    if left in "-−" and right.isdigit() and (i < 2 or not text[i - 2].isalnum()):
        return True  # 음수 부호를 떼고 인용한 경우
    latin = lambda c: c.isascii() and c.isalpha()  # noqa: E731
    if right in "'’" and latin(left) and i + 1 < len(text) and latin(text[i + 1]):
        return True
    if left in "'’" and latin(right) and i > 1 and latin(text[i - 2]):
        return True
    if right in "-\u00ad‐":
        return word(left) and i + 1 < len(text) and (word(text[i + 1]) or text[i + 1] in "\r\n")
    if left in "-\u00ad‐":
        return word(right) and i > 1 and word(text[i - 2])
    return bool(re.search(r"\w[-\u00ad‐]\r?\n\Z", text[:i])) and word(right)


def _boundary(text: str, i: int, step: int) -> int:
    """낱말 중간인 i를 빈칸까지 옮긴다. 줄 끝 하이픈은 건너 이어 읽는다. 상한을 넘으면 그대로 둔다."""
    j = i
    while abs(j - i) <= _MAX_WIDEN:
        if step < 0:
            broken = re.search(r"(?<=\w)[-\u00ad‐]\r?\n\Z", text[:j])
            if broken:
                j = broken.start()
            elif j == 0 or text[j - 1].isspace():
                return j
            else:
                j -= 1
        else:
            broken = re.compile(r"[-\u00ad‐]\r?\n(?=\w)").match(text, j)
            if broken:
                j = broken.end()
            elif j == len(text) or text[j].isspace():
                return j
            else:
                j += 1
    return i


def widen_quote(quote: str, page_text: str) -> str:
    """낱말 중간에서 잘린 인용을 원문의 낱말 경계까지 넓힌다. 못 찾거나 위치에 따라 결과가 다르면 그대로 둔다."""
    if not quote or not page_text or _ELLIPSIS.search(quote):
        return quote
    needle = squash(quote)
    haystack, spans = _indexed(page_text)
    if not needle or haystack != squash(page_text):
        return quote
    found, at = set(), haystack.find(needle)
    while at >= 0:
        start, end = spans[at][0], spans[at + len(needle) - 1][1]
        head = page_text[_boundary(page_text, start, -1):start] if _mid_word(page_text, start) else ""
        tail = page_text[end:_boundary(page_text, end, 1)] if _mid_word(page_text, end) else ""
        found.add(tuple(re.sub(r"[-\u00ad‐]\r?\n", "", part) for part in (head, tail)))
        at = haystack.find(needle, at + 1)
    if len(found) != 1:
        return quote
    head, tail = found.pop()
    if not head and not tail:
        return quote
    core = quote.strip()
    inner = core.strip(_QUOTE_MARKS)  # 늘린 부분은 따옴표 안쪽에 넣는다
    lead = core[:len(core) - len(core.lstrip(_QUOTE_MARKS))]
    widened = lead + head + inner + tail + core[len(lead) + len(inner):]
    return widened if squash(widened) in haystack else quote
