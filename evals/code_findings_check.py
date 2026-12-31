"""코드 후보 지적의 검출 수를 공개 논문의 원본과 주입본으로 잰다. LLM을 부르지 않는다.

uv run python -m evals.code_findings_check <공개 논문 PDF 폴더> [--figtest <저장된 그림 시험 runs 폴더>]
"""

import argparse
import json
import re
from pathlib import Path

from paper_agent.graph import code_findings as cf
from paper_agent.graph.figure_stage import grounded
from paper_agent.graph.finalize import clean_evidence
from paper_agent.ingest.build import from_pages, from_pdf
from paper_agent.ingest.model import Manuscript
from paper_agent.schema import Finding


def passed(m, figs=None, kept=()):
    out = []
    for f in cf.build(m, figs, list(kept)):
        ev = clean_evidence(f, m.pages)
        if ev or (f.figure_evidence and grounded(f, figs)):
            f.evidence = ev
            out.append(f)
    return out


def count(findings):
    refs = sum(len(f.evidence) for f in findings if f.category == "references")
    return refs, sum(f.category == "statistics" for f in findings)


ap = argparse.ArgumentParser()
ap.add_argument("papers", type=Path)
ap.add_argument("--figtest", type=Path)
args = ap.parse_args()
# 홀드아웃을 열지 않도록 개발 목록과 파서 시험에 적힌 공개 논문만 읽는다
PUBLIC = ("fc_emirati", "fc_frames", "fc_illusion", "fc_reddit", "ko_fitness", "ko_movie")
M = {n: from_pdf(args.papers / f"{n}.pdf") for n in PUBLIC if (args.papers / f"{n}.pdf").is_file()}
print("== originals (refs, stats)")
for k, m in M.items():
    f = passed(m)
    print(k, count(f), [x.claim[:200] for x in f])

print("== inject: delete reference author (detected/injected)")
for k, m in M.items():
    ref_pages = sorted({r.page for r in m.references})
    body = " ".join(t for p, t in m.pages.items() if p < ref_pages[0])
    base = {r["evidence"] for r in m.reference_issues}
    pool = []
    for r in m.references:
        name = re.split(r"[,(\s․·]", r.text)[0]
        year = re.search(r"(?:19|20)\d\d", r.text)
        if (
            year
            and len(name) > 1
            and re.search(re.escape(name) + r"[^()]{0,40}\(?" + year[0], body)
            and name not in [n for n, _ in pool]
        ):
            pool.append((name, year[0]))
    pick = pool[:: max(1, len(pool) // 5)][:5]
    hit = 0
    for name, year in pick:
        pages = {p: (t.replace(name, "Qqz") if p in ref_pages else t) for p, t in m.pages.items()}
        f = passed(from_pages(pages))
        hit += any(name in x.claim and year in x.claim for x in f)
    print(k, f"{hit}/{len(pick)}")

print("== inject: p value (detected/injected), extra flags")
for k, m in M.items():
    n = hit = 0
    for row in m.statistics:
        text = m.pages[row["page"]]
        quote, p = cf._statistic_quote(row, text)
        if not quote:
            print(k, "no quote", row["statistic"])
            continue
        wrong = "p = 0.01" if float(row["recomputed_p"]) > 0.05 else "p = 0.40"
        pages = dict(m.pages)
        pages[row["page"]] = text.replace(quote, quote[: -len(p)] + wrong)
        f = passed(from_pages(pages))
        n += 1
        hit += any(row["statistic"] in x.title for x in f)
    if n:
        print(k, f"{hit}/{n}")

print("== dev cases (answer_key) and dedup against saved single-call findings")
for d in ("dev_reddit", "dev_emirati", "dev_frames"):
    pages = json.loads(Path(f".work/cases/{d}/pages.json").read_text(encoding="utf-8"))
    key = json.loads(Path(f".work/cases/{d}/answer_key.json").read_text(encoding="utf-8"))["injections"]
    m = from_pages(pages)
    raw = json.loads(Path(f".work/results/A/{d}/review.json").read_text(encoding="utf-8"))
    kept = []
    for i, x in enumerate(raw.get("findings", [])):
        x = dict(x)
        x.setdefault("id", f"A{i}")
        kept.append(Finding.model_validate(x))
    before, after = passed(m), passed(m, kept=kept)
    print(d, "single findings", len(kept), "candidates", count(before), "after dedup", count(after))
    for x in key:
        if x["type"] in ("missing_reference", "numeric_mismatch"):
            print("   key", x["type"], x["page"], x["original"][:90], "=>", x["changed"][:90])
    for x in before:
        print("   cand", x.claim[:200])

print("== figures (saved public test reads)")
for name in ("control", "mismatch", "reddit") if args.figtest else ():
    run = args.figtest / name
    figs = json.loads((run / "figures.json").read_text(encoding="utf-8"))
    man = json.loads((run / "manuscript.json").read_text(encoding="utf-8"))
    m = Manuscript.model_validate(man)
    cand = json.loads((run / "candidates.json").read_text(encoding="utf-8"))
    kept = [Finding.model_validate(x) for x in cand]
    total = cf.figure_findings(figs)
    print(
        name,
        "confirmed",
        len(total),
        "passed",
        len([f for f in passed(m, figs) if f.id.startswith("G")]),
        "after dedup",
        len([f for f in passed(m, figs, kept) if f.id.startswith("G")]),
        [f.claim[:150] for f in total],
    )
