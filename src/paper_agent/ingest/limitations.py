"""저자가 스스로 밝힌 한계를 한계점 절과 결론·논의에서 뽑는다.

쪽을 이어 붙여 문장을 읽는다. 머리글, 쪽 번호, 각주는 먼저 뺀다. 데이터 공개, 윤리, 연구비 같은 뒷부분이 시작되면 끝낸다.
"""
import re

from .model import Item
from .sections import _heading_section, line_key, running_lines

_ECON = r"한계(?=\s*(?:지불|효용|비용|대체|수입|수익|생산|이윤|편익|효과|소비|세율|확률|성향|가치|기여|변화))"
_KO_HEADING = (r"(?:.{2,12}(?:및|와|과)\s*)?(?:본\s*)?(?:연구의?\s*)?(?:의의\s*(?:및|와|과)\s*)?(?:한계점?|제한점)"
               r"(?:\s*(?:및|와|과)\s*.{2,14})?")
HEADING = re.compile(rf"^\s*(?:[\dⅠ-Ⅻ.IVX]+[.)]?\s*)?(?:(?:strengths and |study |research )?limitations?(?: and .{{3,40}})?|"
                     rf"limitations of the (?:present |current )?study|{_KO_HEADING})\s*:?$", re.I)
CUE = re.compile(r"\blimitations?\b|\blimited (?:to|by|in)\b|should be interpreted with caution|cannot (?:infer|establish|draw)|"
                 r"not (?:be )?generali[sz]|future (?:research|studies) (?:should|could|may|might)|"
                 r"한계|제한점|일반화하기|주의가 필요|후속\s*연구|향후\s*연구", re.I)
# 뒷부분의 제목. "Funding: This work ..."처럼 제목 뒤에 바로 본문이 오기도 한다.
BACK_MATTER = re.compile(
    r"^\W{0,2}(?:data (?:availability|sharing|accessibility)(?: statement)?|availability of data.{0,20}|ethics(?: statement| approval.{0,40})?|"
    r"ethical (?:approval|considerations?|statement)|institutional review board statement|informed consent(?: statement)?|"
    r"(?:authors?['’]?s?['’]? )?contributions?|author(?:ship)? contributions?(?: statement)?|credit author.{0,30}|funding(?: statement| information)?|"
    r"financial (?:support|disclosure)|(?:declaration of |statement of )?(?:conflicts?|competing|conflicting) (?:of )?interests?(?: statement)?|"
    r"disclosure statement|acknowledge?ments?|publisher['’]s note|supplementary (?:materials?|information|data)|notes? on contributors?|"
    r"generative ai statement|references|bibliography|"
    r"(?:데이터|자료)\s*(?:공개|가용성|이용).{0,10}|연구\s*윤리.{0,10}|윤리\s*(?:심의|승인|선언|성명).{0,10}|저자\s*(?:기여|역할).{0,10}|"
    r"연구비.{0,12}|재정\s*지원.{0,8}|이해\s*(?:상충|관계|충돌).{0,14}|(?:감사의\s*글|사사)|참고\s*문헌)\W{0,2}(?:$|(?<=:).*$)", re.I)
# 한계 절 안에서는 절 이름만 있는 줄이어야 다음 절로 본다. 본문이 줄바꿈되어 'results' 같은 낱말만 남기도 한다.
_NEXT_SECTION = re.compile(r"(?:conclusions?|discussion|implications?|(?:theoretical|practical) implications|appendix.{0,20}|"
                           r"결\s*론|요약\s*및\s*결론|결론\s*및\s*(?:제언|논의|함의)|논\s*의|제\s*언|함\s*의|시사점|부\s*록)", re.I)
_NUMBERED = re.compile(r"^\s*(?:[ⅠⅡⅢⅣⅤⅥⅦⅧIVX]{1,4}[.)]?|\d{1,2}(?:\.\d{1,2})*[.)]?)\s+")
_ABBREVIATION = re.compile(r"(?:\b(?:[A-Z]\.[A-Z]|et al|e\.g|i\.e|vs|cf|Fig|No|Dr|St|pp?)|\(p)\.$")
SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z가-힣\"“‘(])")
# "다음과 같은 한계점을 가진다" 뒤에 첫째, 둘째가 이어지면 단어 '한계'가 없는 문장도 한계다.
_ENUM_INTRO = re.compile(r"(?:한계|제한점|후속\s*연구|향후\s*연구).{0,60}(?:다음과\s*같|있)|다음과\s*같은\s*(?:한계|제한점)|"
                         r"\b(?:several|some|following|two|three|four|number of)\s+(?:\w+\s+)?limitations\b", re.I)
_FIRST = re.compile(r"^(?:첫째|첫\s*번째|우선|먼저|first(?:ly)?\b)", re.I)
_WRAP_UP = re.compile(r"^(?:종합하면|결론적으로|요약하면|이러한\s*한계(?:점)?에도|이상의\s*한계(?:점)?에도|그럼에도\s*불구하고|altogether\b|"
                      r"in (?:conclusion|sum|summary)\b|to conclude\b|overall,|despite (?:these|this|its|the) (?:\w+ )?limitations?\b|"
                      r"notwithstanding (?:these|this)\b)", re.I)


def is_limitation_sentence(text: str) -> bool:
    return bool(CUE.search(re.sub(_ECON, "", text)))


def _drop_footnotes(lines: list[str]) -> list[str]:
    """쪽 아래쪽에서 '4) …'로 시작하고 같은 쪽 본문에 그 번호가 붙어 있으면 각주로 보고 거기부터 버린다."""
    for i in range(len(lines) // 2, len(lines)):
        m = re.match(r"\s*(\d{1,2}\))\s*\S", lines[i]) or re.match(r"\s*(\d{1,2})\s+https?://", lines[i])
        if m and re.search(rf"[^\s\d(]{re.escape(m[1])}", "\n".join(lines[:i])):
            return lines[:i]
    return lines


def _body_lines(pages: dict[int, str]) -> list[tuple[int, str]]:
    running = running_lines(pages)
    out = []
    for n in sorted(pages):
        lines = [x for x in pages[n].splitlines() if x.strip()]
        lines = [x for i, x in enumerate(lines) if line_key(x) not in running
                 and not (re.fullmatch(r"[\s\-–—]*\d{1,4}[\s\-–—]*", x) and (i < 3 or i >= len(lines) - 2))]
        out += [(n, x) for x in _drop_footnotes(lines)]
    return out


class _Joiner:
    """줄을 문장으로 잇는다. 줄 끝 빈칸을 남기는 PDF면 빈칸이 없는 한글 줄바꿈은 낱말 중간으로 본다."""

    def __init__(self, lines):
        ends = [x for _, x in lines if re.search(r"[가-힣]\s*$", x)]
        self.marks_spaces = bool(ends) and sum(x[-1].isspace() for x in ends) >= len(ends) * 0.1

    def join(self, block: list[tuple[int, str]]) -> tuple[str, list[int]]:
        text, owner, spaced = "", [], True
        for n, raw in block:
            piece = " ".join(raw.split())
            glue = " " if text else ""
            if self.marks_spaces and re.search(r"[가-힣]$", text) and re.match(r"[가-힣]", piece) and not spaced:
                glue = ""
            elif re.search(r"[a-z]-$", text) and re.match(r"[a-z]", piece):
                text, owner, glue = text[:-1], owner[:-1], ""
            text += glue + piece
            owner += [n] * (len(text) - len(owner))
            spaced = raw[-1:].isspace()
        return text, owner


def _sentences(text: str) -> list[tuple[int, str]]:
    """(시작 위치, 문장). U.S. 같은 줄임말 뒤에서는 나누지 않는다."""
    out, start = [], 0
    for m in SPLIT.finditer(text):
        if _ABBREVIATION.search(text[start:m.start()]):
            continue
        out.append((start, text[start:m.start()]))
        start = m.end()
    out.append((start, text[start:]))
    return [(i, s.strip()) for i, s in out if s.strip()]


def extract_limitations(pages: dict[int, str], limit: int = 25) -> list[Item]:
    lines = _body_lines(pages)
    joiner, total = _Joiner(lines), max(pages, default=0)
    out: list[Item] = []
    seen: set[str] = set()
    block: list[tuple[int, str]] = []
    section, in_limits = "", False

    def add(page, sentence, kind):
        key = sentence.casefold()
        if len(sentence) >= 18 and key not in seen and len(out) < limit:
            seen.add(key)
            out.append(Item(id=f"L{len(out) + 1}", page=page, text=sentence[:500], kind=kind))

    def flush():
        text, owner = joiner.join(block)
        block.clear()
        listed, announced = in_limits, False
        for start, sentence in _sentences(text):
            page = owner[start]
            if _WRAP_UP.match(sentence):
                listed = announced = False
                continue
            cue = is_limitation_sentence(sentence)
            late = section in ("discussion", "conclusion") or page > total * 0.55
            intro = (cue and bool(_ENUM_INTRO.search(sentence))) and (in_limits or late)
            if announced and _FIRST.match(sentence):
                listed = True
            if intro and not _FIRST.match(sentence) and not listed or intro and in_limits and len(sentence) < 60:
                announced = True  # 한계가 있다고 알리기만 하는 문장. 바로 뒤에 목록이 없으면 아래에서 단서로 넣는다
                following = text[start + len(sentence):].lstrip()
                if not in_limits and not _FIRST.match(following):
                    add(page, sentence, "discussion")
                continue
            announced = False
            if listed:
                add(page, sentence, "limitations")
            elif late and cue:
                add(page, sentence, "discussion")

    for n, raw in lines:
        line = _NUMBERED.sub("", raw.strip())
        if BACK_MATTER.match(line):
            flush()
            if re.match(r"\W*(?:references|bibliography|참고\s*문헌)", line, re.I) or n > total * 0.4:
                return out
            section, in_limits = "back", False
            continue
        if HEADING.match(raw.strip()) and not re.search(_ECON, raw):
            flush()
            in_limits = True
            continue
        if in_limits:
            head = "conclusion" if _NEXT_SECTION.fullmatch(line.strip(" :[]")) else ""
        else:
            head = _heading_section(raw) if len(raw.strip()) <= 60 and not raw.strip().endswith((".", "?", "!")) else ""
        if head:
            flush()
            section, in_limits = head, False
            if head == "references":
                return out
            continue
        if section != "back":
            block.append((n, raw))
    flush()
    return out
