"""전처리 결과. 모든 항목에 페이지가 붙는다."""
from pydantic import BaseModel, Field


class Item(BaseModel):
    id: str
    page: int
    text: str
    kind: str = ""


class Table(BaseModel):
    id: str
    page: int
    markdown: str


class HiddenText(BaseModel):
    page: int
    reason: str
    count: int
    sample: str = ""


class Manuscript(BaseModel):
    source_hash: str
    parser: str
    pages: dict[int, str]
    sections: list[dict] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    hypotheses: list[Item] = Field(default_factory=list)
    limitations: list[Item] = Field(default_factory=list)
    statistics: list[dict] = Field(default_factory=list)
    reference_issues: list[dict] = Field(default_factory=list)
    coder_issues: list[dict] = Field(default_factory=list)
    references: list[Item] = Field(default_factory=list)
    citations: list[Item] = Field(default_factory=list)
    hidden: list[HiddenText] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def chars(self) -> int:
        return sum(map(len, self.pages.values()))
