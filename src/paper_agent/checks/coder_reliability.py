"""여러 명이 코딩했다고 밝혔는데 코더 간 신뢰도가 어디에도 없으면 확인 항목을 하나 낸다(v2에서 이식)."""
import re

from .absence import SYNONYMS, find_terms

_NUM = r"(?:two|three|multiple|second)\b(?![-‐-–]\w)"
_CODER = r"(?<![-‐-–])\b(?:coders?|coded|coding)\b"
_PROCEDURE = re.compile(r"independen\w*.{0,55}" + _CODER + r"|" + _NUM + r".{0,55}" + _CODER
                        + r"|\bdouble[- ]cod\w+|독립.{0,20}코딩|복수.{0,15}코더", re.I)


def check_coder_reliability(pages: dict[int, str]) -> list[dict]:
    found = find_terms(["코더 간 신뢰도"], pages)
    if any(not h["in_references"] for h in found["hits"]):
        return []
    for n, text in sorted(pages.items()):
        flat = " ".join(text.split())
        m = _PROCEDURE.search(flat)
        if m:
            return [{"id": "C1", "check": "intercoder_missing", "page": n, "severity": "verify",
                     "quote": flat[max(0, m.start() - 60):m.end() + 100],
                     "searched": SYNONYMS["코더 간 신뢰도"]}]
    return []
