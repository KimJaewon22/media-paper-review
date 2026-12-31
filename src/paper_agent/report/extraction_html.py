"""추출 결과를 사람이 확인하는 HTML. 원고 본문이 들어 있으므로 .work에만 쓴다."""
import html
import json

from ..ingest.model import Manuscript


def render(m: Manuscript, title: str) -> str:
    e = html.escape

    def table(rows, columns):
        if not rows:
            return "<p>없음</p>"
        head = "".join(f"<th>{e(c)}</th>" for c in columns)
        body = "".join("<tr>" + "".join(f"<td>{e(str(r.get(c, '')))[:400]}</td>" for c in columns) + "</tr>" for r in rows)
        return f"<table><tr>{head}</tr>{body}</table>"

    dump = [("가설·연구문제", [i.model_dump() for i in m.hypotheses], ["id", "page", "text"]),
            ("저자가 밝힌 한계", [i.model_dump() for i in m.limitations], ["id", "page", "kind", "text"]),
            ("통계 재계산 불일치", m.statistics, ["id", "page", "statistic", "reported_p", "recomputed_p", "check"]),
            ("참고문헌 점검", m.reference_issues, ["id", "page", "kind", "evidence"]),
            ("코더 간 신뢰도", m.coder_issues, ["id", "page", "quote"]),
            ("참고문헌", [i.model_dump() for i in m.references], ["id", "page", "text"]),
            ("본문 인용", [i.model_dump() for i in m.citations], ["id", "page", "text"]),
            ("숨은 글자", [h.model_dump() for h in m.hidden], ["page", "reason", "count", "sample"])]
    parts = [f"<h2>{e(name)} ({len(rows)})</h2>{table(rows, cols)}" for name, rows, cols in dump]
    parts.append("<h2>표</h2>" + "".join(f"<h3>{t.id} · {t.page}쪽</h3><pre>{e(t.markdown)}</pre>" for t in m.tables))
    parts.append("<h2>본문</h2>" + "".join(f"<h3>{n}쪽</h3><pre>{e(t)}</pre>" for n, t in m.pages.items()))
    return (f"<!doctype html><html lang=ko><meta charset=utf-8><title>{e(title)}</title><style>body{{font:15px/1.6 sans-serif;"
            "max-width:1000px;margin:2rem auto;padding:0 1rem}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;"
            "padding:.3rem;text-align:left;vertical-align:top}pre{white-space:pre-wrap;background:#f6f6f6;padding:1rem}</style>"
            f"<h1>{e(title)}</h1><p>파서 {e(m.parser)}, {len(m.pages)}쪽, {m.chars:,}자. 경고: {e(json.dumps(m.warnings, ensure_ascii=False))}</p>"
            + "".join(parts))
