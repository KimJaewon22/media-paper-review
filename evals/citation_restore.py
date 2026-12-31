"""문헌 복원 시험 틀: 특정 인용을 본문과 참고문헌에서 지우고 정답을 기록한다. LLM 0회."""
import re


def remove_citation(pages: list[str], author: str, year: str, reference: str) -> tuple[list[str], dict]:
    """괄호 인용에서는 해당 항목만, 서술형 인용이 든 문장은 문장째 지운다. 참고문헌은 항목 전체를 지운다."""
    key = {"author": author, "year": year, "reference": reference[:300], "removed": []}
    out = []
    name = re.escape(author)
    for n, text in enumerate(pages, 1):
        # PDF 줄바꿈이 끼어도 찾도록 공백을 느슨하게 맞춘다
        flexible = r"\s*".join(re.escape(w) for w in reference.split())
        text, refs = re.subn(flexible, "", text)
        if refs:
            key["removed"].append({"page": n, "kind": "reference"})

        def strip_group(m, page=n):
            items = [i.strip() for i in m.group(1).split(";")]
            kept = [i for i in items if not (re.search(rf"\b{name}\b", i) and year in i)]
            if len(kept) == len(items):
                return m.group(0)
            key["removed"].append({"page": page, "kind": "parenthetical"})
            return f"({'; '.join(kept)})" if kept else ""

        text = re.sub(r"\(([^()]{4,400})\)", strip_group, text)
        narrative = rf"[^.!?\n]*\b{name}\b[^.!?()]{{0,40}}\(\s*{year}[a-z]?\s*\)[^.!?]*[.!?]"
        text, hits = re.subn(narrative, "", text)
        key["removed"] += [{"page": n, "kind": "narrative"}] * hits
        out.append(text)
    key["leftover"] = sum(len(re.findall(rf"\b{name}\b[^.]{{0,40}}{year}", t)) for t in out)
    return out, key


def restored(findings: list[dict], key: dict, paper_id: str = "") -> bool:
    """누락 지적에 정답 문헌 ID나 저자·연도가 나오면 복원으로 본다."""
    for f in findings:
        if paper_id and any(x.get("paper_id") == paper_id for x in f.get("literature", [])):
            return True
        text = " ".join(str(f.get(k, "")) for k in ("claim", "why_it_matters")) + str(f.get("fix", ""))
        if key["author"].casefold() in text.casefold() and key["year"] in text:
            return True
    return False
