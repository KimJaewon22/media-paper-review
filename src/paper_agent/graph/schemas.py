"""노드별 LLM 출력 형식."""
import re
from typing import Literal

from pydantic import Field, field_validator

from ..schema import Evidence, Finding, Loose, ReviewQuestion, SingleReview


class RQ(Loose):
    id: str
    page: int | None = None
    text: str = ""
    answered_page: int | None = None


class CoreClaim(Loose):
    id: str
    page: int | None = None
    claim: str
    query_en: str = ""
    query_ko: str = ""
    fallback_query: str = ""


class KeyNumber(Loose):
    what: str = ""
    value: str | float | int = ""
    pages: list[int] = Field(default_factory=list)
    mismatch: bool = False


class RiskZone(Loose):
    area: str = ""
    pages: list[int] = Field(default_factory=list)
    why: str = ""
    difficulty: Literal["normal", "hard"] = "normal"


class PaperMap(Loose):
    title: str = ""
    summary: str = ""
    design_types: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    research_questions: list[RQ] = Field(default_factory=list)
    core_claims: list[CoreClaim] = Field(default_factory=list)
    key_numbers: list[KeyNumber] = Field(default_factory=list)
    risk_zones: list[RiskZone] = Field(default_factory=list)


class QuickReview(SingleReview):
    """빠른 검토의 첫 호출. 비교군 A의 출력에 보고서용 항목을 더한다."""
    title: str = ""
    design_types: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)


class SkepticalQuestion(Loose):
    question: str
    status: str = ""
    page: int | None = None
    quote: str = ""


class RoleReview(Loose):
    questions: list[SkepticalQuestion] = Field(default_factory=list)
    findings: list[Finding]


class Verdict(Loose):
    id: str
    status: Literal["supported", "partial", "refuted"]
    severity: Literal["major", "minor", "verify"] = "minor"
    norm_check: Literal["gap", "field_norm", "out_of_scope"] = "gap"
    answer_page: int | None = None
    answer_quote: str | None = ""
    corrected_claim: str | None = ""
    corrected_title: str | None = ""
    limitation: Literal["none", "repeats", "contradicts"] = "none"
    limitation_quote: str | None = ""
    overclaim_page: int | None = None
    overclaim_quote: str | None = ""
    reason: str = ""


class LimitationReview(Loose):
    """저자가 밝힌 한계의 분류. now: 글 수정이나 가진 자료의 재분석, small_data: 작은 추가 자료, new_study: 새 연구."""
    id: str = ""
    quote: str = ""
    kind: Literal["now", "small_data", "new_study"]
    reason: str = ""          # new_study로 둔 이유. 보고서에는 싣지 않고 저장만 한다
    partial: bool = False     # 일부만 보완할 수 있다
    remaining: str = ""       # 보완한 뒤에도 남는 한계
    external_data: str = ""   # 원고 밖에서 필요한 자료의 종류
    basis: list[Evidence] = Field(default_factory=list)
    basis_note: str = ""
    data_confirmed: bool = False
    method: str = ""
    effort: Literal["low", "medium", "high"] = "medium"
    example_text: str = ""


class Verdicts(Loose):
    verdicts: list[Verdict]
    limitations: list[LimitationReview] = Field(default_factory=list)


class EditItem(Loose):
    source_ids: list[str]
    quotes: list[str] = Field(default_factory=list)  # 한 지적을 나눌 때 이 항목의 몫
    priority: int = 99
    severity: Literal["major", "minor", "verify"] = "minor"
    title: str = ""
    claim: str
    why_it_matters: str = ""
    action: str = ""
    example_text: str = ""
    effort: Literal["low", "medium", "high"] = "medium"


class Edited(Loose):
    overall: str
    items: list[EditItem]
    reviewer_questions: list[ReviewQuestion] = Field(default_factory=list)


class AskedQuestion(RQ):
    @field_validator("page", "answered_page", mode="before")
    @classmethod
    def one_page(cls, value):
        """쪽을 목록이나 '7쪽'으로 적은 답도 받는다. 답이 없다는 null은 그대로 둔다."""
        if isinstance(value, list):
            value = value[0] if value else None
        found = re.search(r"\d+", str(value)) if value is not None else None
        return int(found[0]) if found else None


class BaseReview(Loose):
    """통합 검토의 기본 심사. 칸의 순서는 프롬프트와 같다."""
    title: str = ""
    design_types: list[str] = Field(default_factory=list)
    research_questions: list[AskedQuestion] = Field(default_factory=list)
    core_claims: list[CoreClaim] = Field(default_factory=list)
    risk_zones: list[RiskZone] = Field(default_factory=list)
    findings: list[Finding]
    strengths: list[str] = Field(default_factory=list)
    reviewer_questions: list[ReviewQuestion] = Field(default_factory=list)
    not_checked: list[str] = Field(default_factory=list)
    summary: str = ""


class ExpertReview(Loose):
    """빠진 것만. 빈 목록이 정상적인 답이다."""
    findings: list[Finding]


class UnifiedVerdict(Loose):
    """원고의 반대 근거와 이유를 먼저, 판정을 나중에 적는다. 칸의 순서는 프롬프트와 같다."""
    id: str
    answer_page: int | None = None
    answer_quote: str | None = ""
    reason: str = ""
    limitation: Literal["none", "repeats", "contradicts"] = "none"
    limitation_quote: str | None = ""
    overclaim_page: int | None = None
    overclaim_quote: str | None = ""
    norm_check: Literal["gap", "field_norm", "out_of_scope"] = "gap"
    status: Literal["supported", "partial", "refuted"]
    corrected_claim: str | None = ""
    corrected_title: str | None = ""
    severity: Literal["major", "minor", "verify"] = "minor"
    duplicate_of: str | None = ""
    priority: int | None = None


class OverallSentence(Loose):
    text: str
    finding_ids: list[str] = Field(default_factory=list)


class UnifiedVerdicts(Loose):
    verdicts: list[UnifiedVerdict]
    limitations: list[LimitationReview] = Field(default_factory=list)
    overall: list[OverallSentence] = Field(default_factory=list)
