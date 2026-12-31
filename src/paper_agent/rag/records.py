"""문헌 레코드, 언어 판별, 식별자, 원본 응답 → PaperRecord 변환."""
import hashlib
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

OPENALEX_PREFIX = "openalex:"
_HANGUL = re.compile(r"[가-힣ᄀ-ᇿㄱ-ㆎ]")


class PaperRecord(BaseModel):
    paper_id: str
    title: str = ""
    abstract: str = ""
    abstract_english: str = ""  # KCI의 영문 초록. 임베딩과 색인에는 넣지 않는다
    year: int | None = None
    journal: str = ""
    issn: str = ""
    authors: list[str] = Field(default_factory=list)
    doi: str = ""
    language: str = "unknown"
    source: Literal["openalex", "kci"]
    source_id: str
    license: str
    collected_at: str
    references: list[str] = Field(default_factory=list)
    cited_by_count: int = 0

    def row(self) -> dict:
        """파일에 쓰는 형태. 빈 영문 초록은 빼서 예전 실행의 파일 지문이 바뀌지 않게 한다."""
        data = self.model_dump()
        if not data["abstract_english"]:
            del data["abstract_english"]
        return data


def detect_language(text: str) -> str:
    """제목+초록의 글자 중 한글 비율로 판별한다. OpenAlex의 language 값은 쓰지 않는다."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "unknown"
    if len(_HANGUL.findall("".join(letters))) / len(letters) >= 0.2:
        return "ko"
    latin = sum(1 for c in letters if c.isascii())
    return "en" if latin / len(letters) >= 0.8 else "other"


def clean(text: str | None) -> str:
    return " ".join((text or "").split())


def normalize_doi(doi: str | None) -> str:
    text = clean(doi).lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", text)


def normalize_title(title: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", title or "").casefold() if c.isalnum())


def make_paper_id(doi: str, title: str, year: int | None, volume: str = "", issue: str = "",
                  fallback: str = "") -> str:
    if doi:
        return f"doi:{normalize_doi(doi)}"
    key = "|".join([normalize_title(title) or fallback, str(year or ""), volume or "", issue or ""])
    return "hash:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def restore_abstract(inverted: dict[str, list[int]] | None) -> str:
    """OpenAlex abstract_inverted_index를 원래 순서의 문장으로 되돌린다."""
    if not inverted:
        return ""
    words = sorted((position, word) for word, positions in inverted.items() for position in positions)
    return clean(" ".join(word for _, word in words))


def short_openalex_id(value: str) -> str:
    return value.rstrip("/").rsplit("/", 1)[-1]


def openalex_to_record(work: dict, run_date: str) -> PaperRecord:
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    biblio = work.get("biblio") or {}
    work_id = short_openalex_id(work["id"])
    title = clean(work.get("title") or work.get("display_name"))
    abstract = restore_abstract(work.get("abstract_inverted_index"))
    doi = normalize_doi(work.get("doi"))
    year = work.get("publication_year")
    authors = [clean((a.get("author") or {}).get("display_name")) for a in work.get("authorships") or []]
    return PaperRecord(
        paper_id=make_paper_id(doi, title, year, biblio.get("volume") or "", biblio.get("issue") or "", work_id),
        title=title, abstract=abstract, year=year, journal=clean(source.get("display_name")),
        issn=source.get("issn_l") or "", authors=[a for a in authors if a], doi=doi,
        language=detect_language(f"{title} {abstract}"), source="openalex", source_id=work_id,
        # 논문 자체의 라이선스. 표시가 없으면 재사용 허용으로 보지 않는다.
        license=location.get("license") or "unspecified", collected_at=run_date,
        references=sorted({OPENALEX_PREFIX + short_openalex_id(r) for r in work.get("referenced_works") or []}),
        cited_by_count=work.get("cited_by_count") or 0,
    )


def kci_to_record(item: dict, run_date: str) -> PaperRecord:
    """kci.parse_search가 만든 dict를 변환한다. 참고문헌은 응답 의미가 확인되지 않아 받지 않는다."""
    title, abstract = clean(item.get("title")), clean(item.get("abstract"))
    doi, year = normalize_doi(item.get("doi")), item.get("year")
    return PaperRecord(
        paper_id=make_paper_id(doi, title, year, item.get("volume", ""), item.get("issue", ""), item["article_id"]),
        title=title, abstract=abstract, abstract_english=clean(item.get("abstract_english")), year=year,
        journal=clean(item.get("journal")),
        issn=item.get("issn", ""), authors=item.get("authors", []), doi=doi,
        language=detect_language(f"{title} {abstract}"), source="kci", source_id=item["article_id"],
        license="UNVERIFIED", collected_at=run_date, cited_by_count=item.get("cited_by_count", 0),
    )
