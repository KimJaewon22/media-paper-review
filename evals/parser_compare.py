"""PDF 파서 비교. 읽기 순서는 다른 파서들과 겹치는 5어절 묶음의 비율로 본다(정답이 아니라 합의 정도)."""
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from paper_agent.paths import work_dir

FILES = ["fc_reddit.pdf", "fc_frames.pdf", "ko_movie.pdf", "ko_fitness.pdf"]


def pypdf_(p):
    from pypdf import PdfReader
    return "\n".join(x.extract_text() or "" for x in PdfReader(p).pages), None


def pdfplumber_(p):
    import pdfplumber
    with pdfplumber.open(p) as d:
        return "\n".join(x.extract_text() or "" for x in d.pages), sum(len(x.extract_tables()) for x in d.pages)


def pymupdf_(p):
    import pymupdf
    with pymupdf.open(p) as d:
        return "\n".join(x.get_text(sort=False) for x in d), sum(len(x.find_tables().tables) for x in d)


def opendataloader_(p):
    import opendataloader_pdf
    with tempfile.TemporaryDirectory() as t:
        opendataloader_pdf.convert(input_path=[str(p)], output_dir=t, format="markdown")
        text = "\n".join(f.read_text(encoding="utf-8") for f in Path(t).rglob("*.md"))
    return text, len(re.findall(r"^\|[-| :]+\|$", text, re.M))


def shingles(text):
    words = re.findall(r"\w+", re.sub(r"-\s*\n\s*", "", text).casefold())
    return {tuple(words[i:i + 5]) for i in range(len(words) - 4)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows = {}
    for f in FILES:
        path, texts = work_dir() / "papers" / f, {}
        for name, fn in {"pypdf": pypdf_, "pdfplumber": pdfplumber_, "pymupdf": pymupdf_,
                         "opendataloader": opendataloader_}.items():
            t = time.time()
            try:
                text, tables = fn(path)
            except Exception as exc:  # noqa: BLE001
                rows[f"{f}|{name}"] = {"error": f"{type(exc).__name__}: {str(exc)[:80]}"}
                continue
            texts[name] = text
            rows[f"{f}|{name}"] = {"seconds": round(time.time() - t, 1), "chars": len(text), "tables": tables,
                                   "broken": len(re.findall("[\ufffd\ue000-\uf8ff]|\\(cid:\\d+\\)", text)),
                                   "hangul": len(re.findall("[가-힣]", text))}
        sets = {k: shingles(v) for k, v in texts.items()}
        for name, own in sets.items():
            others = [s for k, s in sets.items() if k != name]
            common = {x for x in set().union(*others) if sum(x in s for s in others) >= 2} if len(others) > 1 else set()
            rows[f"{f}|{name}"]["agreement"] = round(len(own & common) / len(common), 3) if common else None
    (work_dir() / "parser_compare.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for k, v in rows.items():
        print(k, v)


if __name__ == "__main__":
    main()
