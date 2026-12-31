"""추천에서 뺄 논문: 원고 자신과 이미 인용한 문헌.

국내 논문이 영어 제목으로만 등록돼 있어도 권, 호, 첫 쪽, 연도가 참고문헌 항목과 같으면 알아본다.
저장된 색인에는 권과 호가 없어, 색인 속 영어 제목 논문은 여전히 놓칠 수 있다.
"""
import re
from difflib import SequenceMatcher

from .records import normalize_title


def _has_doi(doi: str, text: str) -> bool:
    if not doi:
        return False
    if re.search(re.escape(doi) + r"(?![\w/-]|\.\w)", text):
        return True
    return doi not in text and len(doi) >= 15 and doi in re.sub(r"\s+", "", text)  # 줄바꿈으로 갈라진 DOI


def _long(title: str) -> bool:
    """본문의 흔한 어구와 우연히 같아지지 않을 만큼 긴 제목인가. 한글은 글자당 뜻이 많아 짧게 잡는다."""
    return len(title) >= (20 if re.search("[가-힣]", title) else 40)


def _same_place(place, raw: str) -> bool:
    """권, 호, 첫 쪽이 모두 같은 항목에 적혀 있는가."""
    volume, issue, page = (re.escape(str(x)) for x in place)
    return bool(re.search(rf"(?<!\d){volume}\s*(?:권\s*{issue}\s*호|\(\s*{issue}\s*\))", raw)
                and re.search(rf"[,:]\s*{page}\s*[-–~∼]", raw))


class Known:
    def __init__(self, manuscript, title: str = ""):
        pages = manuscript.pages
        first = min(pages)
        fronts = {first} | {n for s in manuscript.sections if s["name"] == "abstract" for n in range(s["start_page"], s["end_page"] + 1)}
        self.first = pages[first].casefold()
        self.front = "".join(normalize_title(pages[n]) for n in sorted(fronts) if n in pages)
        self.text = " ".join(pages[n] for n in sorted(pages)).casefold()
        self.body = "".join(normalize_title(pages[n]) for n in sorted(pages))
        self.references = [(normalize_title(r.text), r.text.casefold()) for r in manuscript.references]
        self.title = normalize_title(title)

    def own(self, record: dict) -> bool:
        title = normalize_title(record["title"])
        return (_has_doi(record.get("doi", ""), self.first) or (_long(title) and title in self.front)
                or bool(self.title and title) and SequenceMatcher(None, title, self.title).ratio() >= 0.9)

    def cited(self, record: dict) -> bool:
        title, year = normalize_title(record["title"]), str(record.get("year") or "")
        if _has_doi(record.get("doi", ""), self.text) or (_long(title) and title in self.body):
            return True
        # 짧은 제목과 부제를 뗀 제목은 연도까지 같은 항목에 있을 때만
        main = normalize_title(re.split(r"\s*[:：]\s*|\s[-–—]\s", record["title"])[0])
        names = [t for t, least in ((title, 6), (main, 8 if re.search("[가-힣]", main) else 20)) if len(t) >= least]
        place = record.get("place")
        for entry, raw in self.references:
            if year and year in raw and (any(t in entry for t in names) or (place and _same_place(place, raw))):
                return True
        authors = record.get("authors") or []
        last = re.split(r"\s+", authors[0])[-1].casefold() if authors else ""
        return bool(last and year) and any(
            last in raw and year in raw and SequenceMatcher(None, title[:60], entry).find_longest_match().size > 25
            for entry, raw in self.references)
