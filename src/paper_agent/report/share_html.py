"""공유본의 HTML. 모든 글은 이스케이프하고 스크립트와 외부 요청이 없다."""
import base64
import re
from html import escape
from pathlib import Path

from .share import DISCLAIMER, Card, Share, file_stem

STATIC = Path(__file__).parents[1] / "api" / "static"
CSP = "default-src 'none'; style-src 'unsafe-inline'; font-src data:"
_QUOTE_PAGE = re.compile(r"^(\d+)쪽")
PRINT_HELP = "Ctrl+P(맥은 ⌘P)를 누르고 'PDF로 저장'을 고르세요. 설정에서 '머리글과 바닥글'은 꺼 주세요."


def inline_css() -> str:
    css = (STATIC / "share.css").read_text(encoding="utf-8")
    return re.sub(r'url\("([^"]+)"\)', lambda m: "url(data:font/woff2;base64,"
                  + base64.b64encode((STATIC / m[1]).read_bytes()).decode("ascii") + ")", css)


def render(share: Share, *, inline: bool, manuscript_pages: int = 0) -> str:
    """manuscript_pages가 있으면 쪽 번호가 뒤에 붙일 원고 쪽(#ms-n)으로 이어지고, 원고를 얹을 빈 틀을 쪽마다 만든다."""
    def page(number, text: str | None = None) -> str:
        label = escape(text or f"{number}쪽")
        linked = isinstance(number, int) and 1 <= number <= manuscript_pages
        return f'<a href="#ms-{number}">{label}</a>' if linked else label

    def pages(card: Card) -> str:
        return ", ".join(page(n, str(n)) for n in card.pages)

    def card(c: Card) -> str:
        where = f"{pages(c)}쪽 · " if c.pages else ""
        out = [f'<article class="f {c.severity}"><header id="{c.id}"><b class="s {c.severity}">{c.label}</b>'
               f'<span class="meta">{c.id} · {where}작업량 {c.effort}</span><a class="up" href="#list">목록으로 ↑</a>'
               f"<h3>{c.id}. {escape(c.title)}</h3></header>"]
        if c.claim:
            out.append(f"<p>{escape(c.claim)}</p>")
        if c.why:
            out.append(f'<p class="label">왜 중요한가</p><p>{escape(c.why)}</p>')
        if c.intro or c.steps:
            out.append('<p class="label">고치는 방법</p>')
            if c.intro:
                out.append(f"<p>{escape(c.intro)}</p>")
            if c.steps:
                out.append("<ol>" + "".join(f"<li>{escape(s)}</li>" for s in c.steps) + "</ol>")
        if c.example:
            out.append(f'<div class="ex"><p class="label">이렇게 고칠 수 있습니다</p><p>{escape(c.example)}</p></div>')
        if c.note:
            out.append(f'<p class="meta">예시의 수치: {escape(c.note)}</p>')
        if c.evidence or c.figures:
            rows = [f'<li><span class="cite">{page(n)}</span>{escape(q)}</li>' for n, q in c.evidence]
            rows += [f'<li><span class="cite">{page(n, cite)}</span>{escape(text)}</li>' for n, cite, text in c.figures]
            out.append('<div class="q"><p class="label">원고의 근거</p><ul>' + "".join(rows) + "</ul></div>")
        out += [f'<p class="meta">{escape(t)}</p>' for t in c.extra]
        return "".join(out) + "</article>"

    def bullets(rows: list[str]) -> str:
        return "<ul>" + "".join(f"<li>{escape(r)}</li>" for r in rows) + "</ul>"

    body = []
    if not inline:
        body.append(f'<p class="warn screen">{PRINT_HELP}</p>')
    body.append(f'<div class="top"><p class="meta">원고 사전 점검 보고서 · {share.day.year}. {share.day.month}. {share.day.day}.</p>'
                f"<h1>{escape(share.title)}</h1></div>")
    if not inline:  # 여백 바닥글을 그리지 않는 브라우저에서도 문서에 남게
        body.append(f'<p class="warn">{DISCLAIMER}</p>')
    body += [f'<p class="warn">{escape(w)}</p>' for w in share.warnings]
    body.append(f'<div class="sum"><h2>한눈에 보기</h2><p>{escape(share.overall)}</p></div>')

    body.append(f'<section id="list"><h2>{escape(share.counts())}</h2>')
    if share.cards:
        body.append('<table><thead><tr><th>번호</th><th>등급</th><th>내용</th><th>쪽</th><th>작업량</th></tr></thead><tbody>')
        body += [f'<tr><td class="c-id"><a href="#{c.id}">{c.id}</a></td>'
                 f'<td class="c-sev"><b class="s {c.severity}">{c.label}</b></td>'
                 f'<td><a href="#{c.id}">{escape(c.title)}</a></td><td class="c-pages">{pages(c)}</td>'
                 f'<td class="c-effort">{c.effort}</td></tr>' for c in share.cards]
        body.append("</tbody></table>")
    else:
        body.append("<p>실을 지적이 없습니다.</p>")
    body += [f'<p class="meta">{escape(t)}</p>' for t in share.excluded]
    body.append("</section>")
    if share.strengths:
        body.append(f"<section><h2>강점</h2>{bullets(share.strengths)}</section>")

    first = True
    for heading, group in (("투고 전 꼭 고칠 것", share.top), ("나머지 지적", share.rest)):
        if group:
            body.append(f'<h2{" class=new" if first else ""}>{heading}</h2>' + "".join(map(card, group)))
            first = False

    listed = False
    body.append('<div class="more">')
    for kind, text, *rest in share.appendix:
        bullet = kind in ("bullet", "link")
        if bullet != listed:
            body.append("<ul>" if bullet else "</ul>")
            listed = bullet
        safe = escape(str(text))
        if kind == "link" and rest[0].startswith("https://"):
            body.append(f'<li><a href="{escape(rest[0])}">{safe}</a></li>')
        elif bullet:
            body.append(f"<li>{safe}</li>")
        elif kind == "quote":
            found = _QUOTE_PAGE.match(str(text))
            if found:
                safe = page(int(found[1]), found[0]) + escape(str(text)[found.end():])
            body.append(f"<blockquote>{safe}</blockquote>")
        elif kind == "cite":
            quote, number = rest
            body.append(f'<blockquote><span class="cite">{page(number, str(text))}</span>{escape(str(quote))}</blockquote>')
        elif kind in ("label", "item"):
            body.append(f'<p class="{kind}">{safe}</p>')
        elif kind == "warn":
            body.append(f'<p class="warn">{safe}</p>')
        else:
            body.append(f"<{kind}>{safe}</{kind}>")
    body.append(("</ul>" if listed else "") + "</div>")

    body.append("<section><h2>확인하지 못한 것</h2>"
                + (bullets(share.not_checked) if share.not_checked else "<p>따로 적을 것이 없습니다.</p>") + "</section>")
    body += [f'<div class="ms" id="ms-{n}">원고 {n} / {manuscript_pages}쪽<a href="#list">보고서로 돌아가기 ↑</a></div>'
             for n in range(1, manuscript_pages + 1)]

    head = (f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n<style>{inline_css()}</style>' if inline
            else '<link rel="stylesheet" href="/static/share.css">')
    return ('<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{escape(file_stem(share.title, share.day))}</title>\n{head}\n</head>\n<body>\n"
            + "\n".join(body) + "\n</body>\n</html>\n")
