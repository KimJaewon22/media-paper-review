"""실시간 문헌 검색에 보낼 짧은 검색어. LLM과 네트워크를 쓰지 않는다.

밖으로 나가는 것은 여기서 만들고 사용자가 확인한 검색어뿐이다. 원고 문장은 보내지 않는다.
"""
import re
import unicodedata

from .records import normalize_title

MAX_TERMS, MAX_WORDS, MAX_CHARS = 5, 5, 60
HANGUL = re.compile("[가-힣]")
# 이 말에서 어구를 끊는다
_BREAK = re.compile(
    r"[→⟶,;:()\[\]{}<>\"'‘’“”｢｣「」『』/|.!?\n·․・]|\s[-–—]\s|\b(?:a|an|the|and|or|of|in|on|for|to|by|with|from|at|as|via|among|between|"
    r"versus|vs|than|through|during|after|before|toward|towards|under|over|into|about|how|what|why|whether|when|is|are|was|were|"
    r"be|can|do|does|if|i|me|we|us|you|it|they|them|who|which|not|its|our|their|this|that|these|those|using|based)\b"
    r"|(?<![가-힣])(?:및|와|과|또는|대한|관한|대해|통한|통해|따른|따라|위한|이용한|활용한|중심으로|대상으로|의한|미치는|더)(?![가-힣])", re.I)
# 앞뒤에 붙어 있으면 떼는, 연구 글에 흔한 말
_GENERIC = set("""study studies analysis analyses analyzing effect effects impact impacts influence role increase increased
increases decrease decreased higher lower positive negative association relationship evidence research paper approach exploring
examining investigating investigation understanding case new results findings reactions
연구 분석 효과 영향 영향력 관계 증가 감소 높음 낮음 차이 탐색 고찰 사례 결과 변화 요인 방안""".split())
_KEYWORDS = re.compile(r"(?im)^\s*\[?\s*(?:key\s?words?|주제어|핵심어|키워드|주요어|중심어)\s*\]?\s*[:：]?\s*")
_KEYWORDS_END = re.compile(
    r"(?m)^\s*(?:https?:|투고|접수|논문|OPEN ACCESS|EDITED BY|CORRESPONDENCE|Received|\d*\.?\s*Introduction|PURPOSE|Abstract|ABSTRACT|"
    r"[^\n]*(?:@|_|University|Professor|Department|Author|대학교|교수|저자)|서\s*론|[ⅠI1]\s*[.．])|\bIntroduction\b")
# 저자나 소속이 섞인 어구. 원고가 누구 것인지 드러나므로 검색어로 쓰지 않는다
_IDENTITY = re.compile(r"[@_]|\b(?:university|professor|department|institute|author|corresponding|college)\b|대학교|대학원|교수|저자|학과", re.I)
_KOREAN_TAIL = re.compile("(?:하고|하여|하는|되는|하며|에서|으로|[을를은는된한고며])$")
_ABSTRACT = re.compile(r"(?i)\[?\s*(?:국문\s*초록|국문\s*요약|초\s*록|abstract)\s*\]?")
_SENTENCE = re.compile(r"[.?!。]\s*$|(?:[된한인는이]다|니다|이며|하며|했고)\s*$")


class BadTerms(ValueError):
    """화면에 그대로 보여 줄 수 있는 이유를 담는다."""


def _sentence(text: str) -> bool:
    """문장부호나 서술형 어미로 끝나는가. 받침이 ㅆ, ㅄ, ㄶ인 글자 뒤의 '다'(했다, 없다, 않다)도 어미로 본다."""
    text = text.strip()
    if _SENTENCE.search(text):
        return True
    return len(text) > 1 and text[-1] == "다" and "가" <= text[-2] <= "힣" and (ord(text[-2]) - ord("가")) % 28 in (6, 18, 20)


def keywords(m) -> list[str]:
    """저자가 적은 주제어. 국문과 영문이 따로 있으면 둘 다."""
    out = []
    for number in sorted(m.pages):
        for found in _KEYWORDS.finditer(m.pages[number]):
            block = m.pages[number][found.end():found.end() + 300]
            end = _KEYWORDS_END.search(block, 1)
            block = block[:end.start()] if end else block
            parts = [" ".join(p.split()).strip(" .") for p in re.split(r"[,;·․・/]", block)]
            if len(parts) < 2:
                continue
            if len(parts[-1]) > 40 or not end:  # 마지막 항목에는 뒤 문단이 붙어 올 수 있다
                parts[-1] = block[block.rfind(parts[-1].split()[0]) if parts[-1] else 0:].split("\n")[0].strip(" .")
            out += [p for p in parts if 2 <= len(p) <= 40]
    return list(dict.fromkeys(out))


def abstract(m) -> str:
    """초록. PC 안에서 순위를 매길 때만 쓰고 밖으로 보내지 않는다. 제목 표시가 없으면 첫 쪽 앞부분."""
    first = m.pages[min(m.pages)]
    start = _ABSTRACT.search(first)
    text = first[start.end():] if start else first
    end = _KEYWORDS.search(text)
    return " ".join((text[:end.start()] if end else text).split())[:2000]


def phrases(text: str) -> list[str]:
    """어구 목록. 앞뒤의 흔한 말을 떼고, 한 낱말짜리 영어는 너무 넓어 버린다."""
    out = []
    for piece in _BREAK.split(unicodedata.normalize("NFKC", text or "")):
        words = re.sub(r"[^\w\s-]", " ", piece).split()
        while words and words[0].casefold() in _GENERIC:
            words.pop(0)
        while words and words[-1].casefold() in _GENERIC:
            words.pop()
        korean = bool(HANGUL.search("".join(words)))
        words = words[:MAX_WORDS] if korean else words[-4:]  # 영어는 끝에 핵심 명사가 온다
        phrase = " ".join(words)
        if (len(phrase) >= 4 if korean else len(words) >= 2) and not phrase.replace(" ", "").isdigit():
            out.append(phrase)
    return list(dict.fromkeys(out))


def _overlaps(a: str, b: str) -> bool:
    x, y = set(a.casefold().split()), set(b.casefold().split())
    return len(x & y) * 2 >= min(len(x), len(y)) + 1 or x == y


def suggest(m, paper_map: dict) -> list[str]:
    """제목, 초록, 주제어, 저장된 분석에서 고른 검색어 5개 이하. 출처를 번갈아 뽑고 겹치는 것은 뺀다."""
    claims = paper_map.get("core_claims") or []

    def topic(query: str) -> list[str]:  # 화살표 앞이 원인이나 대상, 곧 주제다
        return sorted(phrases((query or "").split("→")[0]), key=lambda p: -len(p.split()))[:1]

    keys = [p for k in keywords(m) for p in phrases(k)[:1]]
    body = abstract(m).casefold()
    title = phrases(paper_map.get("title", ""))
    # 초록에 거듭 나온 말. 영어는 소문자뿐인 것만 써서 사람, 기관, 지역 이름을 피한다
    repeated = [p for p in phrases(abstract(m)) if body.count(p.casefold()) >= 2 and not re.search(r"\d|[A-Z]", p)
                and not _KOREAN_TAIL.search(p)]
    pools = [[t for c in claims for t in topic(c.get("fallback_query"))],
             [k for k in keys if HANGUL.search(k)],
             [k for k in keys if not HANGUL.search(k)],
             title, [t for c in claims for t in topic(c.get("query_ko")) if any(HANGUL.search(k) for k in title)], repeated]
    chosen: list[str] = []
    while any(pools) and len(chosen) < MAX_TERMS:
        for pool in pools:
            while pool:
                term = clean_term(pool.pop(0))
                if term and not problem(term, m, paper_map) and not any(_overlaps(term, c) for c in chosen):
                    chosen.append(term)
                    break
            if len(chosen) == MAX_TERMS:
                break
    return chosen


def clean_term(term: str) -> str:
    """글자, 숫자, 붙임표만 남긴다. 쉼표나 |는 OpenAlex의 다른 조건으로 읽힌다. AND, OR, NOT도 소문자로 바꾼다."""
    text = re.sub(r"[^\w\s-]|_", " ", unicodedata.normalize("NFKC", term or ""))
    words = [w.strip("-") for w in text.split()]
    return " ".join(w.casefold() if w in ("AND", "OR", "NOT") else w for w in words if w)


def problem(term: str, m, paper_map: dict) -> str:
    """보내면 안 되는 이유. 괜찮으면 빈 글."""
    if len(term.split()) > MAX_WORDS or len(term) > MAX_CHARS:
        return f"검색어는 {MAX_WORDS}낱말, {MAX_CHARS}자 이하여야 합니다."
    if len(normalize_title(term)) < 2:
        return "검색어가 너무 짧습니다."
    if _sentence(term):
        return "문장이 아니라 짧은 검색어를 적어 주세요."
    if _IDENTITY.search(term):
        return "저자나 소속으로 보이는 말은 보낼 수 없습니다."
    if normalize_title(term) == normalize_title(paper_map.get("title", "")):
        return "원고 제목을 그대로 보낼 수 없습니다."
    return ""


def checked(terms: list[str], m, paper_map: dict) -> list[str]:
    """사용자가 확인한 검색어. 화면에서 고친 것도 서버에서 다시 본다. 문제가 있으면 BadTerms."""
    raw = [t for t in terms if t and t.strip()]
    if any(_sentence(t) for t in raw):
        raise BadTerms("문장이 아니라 짧은 검색어를 적어 주세요.")
    out = list(dict.fromkeys(filter(None, map(clean_term, raw))))
    if not 1 <= len(out) <= MAX_TERMS:
        raise BadTerms(f"검색어를 1개 이상 {MAX_TERMS}개 이하로 적어 주세요.")
    for term in out:
        reason = problem(term, m, paper_map)
        if reason:
            raise BadTerms(reason)
    return out
