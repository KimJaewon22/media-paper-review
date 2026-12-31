"""부재 확인: 용어와 한/영 동의어를 부록까지 전 페이지에서 찾아 위치를 돌려준다."""
import re

from ..ingest.sections import detect_sections, page_section_map

SYNONYMS = {
    "코더 간 신뢰도": ["intercoder", "inter-coder", "inter-rater", "interrater", "krippendorff", "cohen's kappa", "kappa",
                 "percent agreement", "코더 간", "코더간", "평정자 간", "일치도", "크리펜도르프", "카파"],
    "연구윤리": ["ethics", "ethical approval", "institutional review board", "irb", "informed consent", "연구윤리",
             "생명윤리", "심의", "동의서", "사전 동의"],
    "표본 크기": ["sample size", "n =", "participants", "respondents", "power analysis", "g*power", "표본", "응답자",
              "참여자", "검정력"],
    "응답률": ["response rate", "completion rate", "attrition", "응답률", "회수율", "탈락"],
    "척도 신뢰도": ["cronbach", "alpha", "omega", "composite reliability", "크론바흐", "신뢰도 계수", "내적 일관성"],
    "사전 등록": ["preregist", "pre-regist", "osf.io", "aspredicted", "사전등록", "사전 등록"],
    "자료 공개": ["data availability", "available upon", "repository", "supplementary material", "자료 공개", "부록"],
    "효과 크기": ["effect size", "cohen's d", "eta", "η", "r2", "r²", "효과크기", "효과 크기", "설명력"],
    "신뢰구간": ["confidence interval", "95% ci", "신뢰구간"],
    "결측 처리": ["missing data", "missing values", "listwise", "imputation", "결측"],
    "동일방법편의": ["common method", "harman", "동일방법", "공통방법"],
    "조작 점검": ["manipulation check", "조작 점검", "조작점검"],
    "한계": ["limitation", "한계", "제한점"],
}


def expand(terms) -> list[str]:
    out = []
    for term in terms:
        low = str(term).casefold().strip()
        if len(low) < 2:
            continue
        group = [low]
        for key, words in SYNONYMS.items():
            if low == key or low in words or any(len(w) > 4 and w in low for w in words) or key in low:
                group += [key, *words]
        out += group
    return list(dict.fromkeys(out))


def find_terms(terms, pages: dict[int, str], per_term: int = 3) -> dict:
    """{'searched': [...], 'hits': [{term, page, snippet, in_references}]}. 참고문헌 쪽의 적중은 표시만 다르게 한다."""
    words = expand(terms)
    sections = page_section_map(detect_sections(pages))
    hits = []
    for word in words:
        pattern = re.compile((r"(?<![a-z0-9])" if re.match(r"[a-z0-9]", word) else "")
                             + r"\s*".join(re.escape(c) for c in word.split()), re.I)
        count = 0
        for n, text in sorted(pages.items()):
            flat = " ".join(text.split())
            m = pattern.search(flat)
            if m and count < per_term:
                count += 1
                hits.append({"term": word, "page": n, "snippet": flat[max(0, m.start() - 60):m.end() + 80],
                             "in_references": sections.get(n) == "references"})
    return {"searched": words, "pages_searched": len(pages), "hits": hits}
