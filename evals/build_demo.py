"""이미 만든 report.json으로 공개 데모(docs/demo)의 정적 HTML을 만든다. LLM과 네트워크를 쓰지 않는다.

    uv run python -m evals.build_demo --paper <run 이름> <DOI> <라이선스> <제목> <출처 URL> <저자>   (반복 가능)

넣는 것은 인용문과 지적뿐이다. 원고 전문, PDF, 쪽 이미지는 읽지도 넣지도 않는다.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

from paper_agent.paths import ROOT, work_dir
from paper_agent.report.render import to_html

DISCLAIMER = "AI가 만든 분석이며 저자나 학술지의 의견이 아닙니다. 틀린 지적이 있을 수 있습니다."
LICENSES = {"CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def build(papers: list[list[str]], work: Path, out: Path) -> list[Path]:
    """papers: [run 이름, DOI, 라이선스, 제목, 출처 URL, 저자]. 입력을 모두 확인한 뒤에 쓴다."""
    loaded = []
    for name, doi, license_, title, url, authors in papers:
        if not NAME.fullmatch(name) or name.lower() == "index":
            raise ValueError(f"쓸 수 없는 이름: {name}")
        if not url.startswith(("https://", "http://")):
            raise ValueError("출처 URL은 http(s)여야 합니다.")
        if not (doi.strip() and title.strip() and authors.strip()):
            raise ValueError("DOI, 제목, 저자가 모두 있어야 합니다.")
        if license_ not in LICENSES:
            raise ValueError(f"재사용을 확인한 라이선스만 씁니다: {', '.join(LICENSES)}")
        report = json.loads((Path(work) / "runs" / name / "report.json").read_text(encoding="utf-8"))
        loaded.append((name, doi, license_, title, url, authors, report | {"title": title}))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    written, rows = [], []
    for name, doi, license_, title, url, authors, report in loaded:
        notice = (("warn", DISCLAIMER), ("p", f"원 논문: {authors}. {title}"), ("p", f"DOI: {doi} / 라이선스: {license_}"),
                  ("link", "출처: " + url, url), ("link", f"라이선스: {license_}", LICENSES[license_]),
                  ("p", "아래 인용문은 원 논문의 일부를 발췌한 것이고, 나머지는 이 도구가 쓴 분석입니다."))
        path = out / f"{name}.html"
        path.write_text(to_html(report, notice=notice), encoding="utf-8")
        written.append(path)
        rows.append(f'<li><a href="{html.escape(name)}.html">{html.escape(title)}</a> '
                    f"({html.escape(license_)}, DOI {html.escape(doi)})</li>")
    index = out / "index.html"
    index.write_text(
        '<!doctype html>\n<html lang="ko">\n<head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>검토 결과 예시</title></head>\n'
        f"<body><main><h1>검토 결과 예시</h1><p>{DISCLAIMER}</p>\n<ul>\n" + "\n".join(rows)
        + "\n</ul></main></body></html>\n", encoding="utf-8")
    return [*written, index]


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", nargs=6, action="append", required=True,
                        metavar=("NAME", "DOI", "LICENSE", "TITLE", "URL", "AUTHORS"))
    args = parser.parse_args(argv)
    for path in build(args.paper, work_dir(), ROOT / "docs" / "demo"):
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
