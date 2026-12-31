"""지적과 보고서의 형식. 단일 호출(A)과 v3(C)가 같은 형식을 쓴다."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CATEGORIES = ("theory", "literature", "design", "sampling", "measurement", "statistics", "reliability", "ethics",
              "results_consistency", "overclaim", "research_question", "references", "context", "contribution",
              "reporting", "other")


class Loose(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class Evidence(Loose):
    page: int
    quote: str = ""


class LitLink(Loose):
    paper_id: str
    relation: str = ""


class FigureEvidence(Loose):
    """그림에서 읽은 근거. 원문 인용(Evidence)과 따로 둔다. precision은 코드가 읽기 결과로 정한다."""
    figure: str = ""
    page: int = 0
    reading: str = ""
    precision: Literal["exact", "estimated"] = "estimated"

    @field_validator("figure", "reading", mode="before")
    @classmethod
    def as_text(cls, value):
        return "" if value is None else str(value)

    @field_validator("page", mode="before")
    @classmethod
    def as_page(cls, value):
        text = str(value)
        return int(text) if text.isdigit() else 0

    @field_validator("precision", mode="before")
    @classmethod
    def doubtful_is_estimated(cls, value):
        return "exact" if value == "exact" else "estimated"


class Verification(Loose):
    status: Literal["supported", "partial", "refuted", "unverified"] = "unverified"
    reason: str = ""


class Fix(Loose):
    action: str = ""
    example_text: str = ""
    example_note: str = ""  # 예시 속 수치의 출처 안내. 코드가 채운다
    effort: Literal["low", "medium", "high"] = "medium"


class Finding(Loose):
    id: str = ""
    category: str = "other"
    severity: Literal["major", "minor", "verify"] = "minor"
    title: str = ""
    claim: str
    why_it_matters: str = ""
    evidence: list[Evidence] = Field(default_factory=list)
    figure_evidence: list[FigureEvidence] = Field(default_factory=list)
    literature: list[LitLink] = Field(default_factory=list)
    absence_terms: list[str] = Field(default_factory=list)
    norm_check: Literal["gap", "field_norm", "out_of_scope"] = "gap"
    author_acknowledged: bool = False
    contradicts_limitation: bool = False  # 코드가 한계 문장과 단정 문장을 모두 확인했을 때만 참
    verification: Verification = Field(default_factory=Verification)
    fix: Fix = Field(default_factory=Fix)
    confidence: Literal["low", "medium", "high"] = "medium"

    @field_validator("category")
    @classmethod
    def known_category(cls, value):
        return value if value in CATEGORIES else "other"

    @field_validator("figure_evidence", mode="before")
    @classmethod
    def objects_only(cls, value):
        return [v for v in value if isinstance(v, (dict, FigureEvidence))] if isinstance(value, list) else []


def short_title(finding: dict) -> str:
    """40자 안팎의 제목. LLM이 주지 않았거나 너무 길면 본문의 첫 문장을 자른다."""
    title = " ".join((finding.get("title") or "").split())
    if 0 < len(title) <= 60:
        return title
    first = re.split(r"(?<=[.?!])\s", " ".join((finding.get("claim") or "").split()))[0].rstrip(".")
    return first if len(first) <= 45 else first[:41].rsplit(" ", 1)[0].rstrip(" ,") + "…"


class ReviewQuestion(Loose):
    question: str
    answer_hint: str = ""


class SingleReview(Loose):
    """비교군 A의 출력."""
    summary: str
    findings: list[Finding]
    reviewer_questions: list[ReviewQuestion] = Field(default_factory=list)
    not_checked: list[str] = Field(default_factory=list)


def to_observation(f: Finding) -> dict:
    """채점기가 읽는 v2 형식."""
    return {"severity": f.severity, "claim": f.claim, "impact": f.why_it_matters, "action": f.fix.action,
            "evidence_quote": " / ".join(e.quote for e in f.evidence), "pages": sorted({e.page for e in f.evidence}),
            "id": f.id, "category": f.category}
