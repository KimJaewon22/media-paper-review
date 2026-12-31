"""문헌 코퍼스 CLI: python -m paper_agent.rag.cli {plan|quota|coverage|kci-fetch|kci-purge|run|approve|rollback|benchmark}"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

from ..paths import work_dir
from . import corpus, kci, purge, sources
from .embed import benchmark, embed_text, make_embedder
from .http import OPENALEX_DAILY_CAP, PoliteClient
from .records import PaperRecord


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m paper_agent.rag.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="네트워크 없이 예상 요청 수를 출력")
    commands.add_parser("quota", help="OpenAlex 키 확인과 남은 무료 한도 (1회 호출)")
    cover = commands.add_parser("coverage", help="학술지별·연도별 논문 수와 초록 보유율 (OpenAlex)")
    cover.add_argument("--set", choices=["seed", "kci", "all"], default="seed", dest="journal_set")
    cover.add_argument("--year-from", type=int, default=2015)
    cover.add_argument("--year-to", type=int, default=date.today().year)
    run = commands.add_parser("run", help="수집부터 alias 교체까지")
    run.add_argument("--date", default=date.today().isoformat())
    run.add_argument("--embedder", choices=["hash", "bge-m3"], default="bge-m3")
    run.add_argument("--year-from", type=int, default=2015)
    run.add_argument("--kci", choices=["on", "off"], default="off", help="on: kci-fetch로 받아 둔 것을 넣는다")
    run.add_argument("--until", choices=corpus.STAGES, default="report")
    for sub in (plan, run):
        sub.add_argument("--target", type=int, default=400)
        sub.add_argument("--max-requests", type=int, default=60)
        sub.add_argument("--strategy", choices=["linked", "balanced", "core"], default="linked",
                         help="balanced: 국내외, 인용 많은 논문과 최근 3년 논문을 섞는다. core: 이전 색인에 핵심 국내 학술지를 더한다")
        sub.add_argument("--per-journal", type=int, default=200, help="core에서 학술지당 상한")
        sub.add_argument("--domestic", type=int, default=0, help="balanced에서 국내 학술지 편수")
        sub.add_argument("--carry-from", help="이어받을 이전 실행 날짜. core는 latest도 된다")
    run.add_argument("--daily-cap", type=int, default=OPENALEX_DAILY_CAP, help="이 PC의 오늘 OpenAlex 요청 상한")
    fetch = commands.add_parser("kci-fetch", help="KCI를 받는다. --run이 없으면 계획만 출력")
    fetch.add_argument("--run", action="store_true", help="실제로 요청한다")
    fetch.add_argument("--year-from", type=int, default=2015)
    fetch.add_argument("--daily-cap", type=int, help=f"하루 요청 상한(기본 KCI_DAILY_CAP 또는 {kci.DAILY_CAP})")
    fetch.add_argument("--since", help="YYYYMMDD. 전체 받기가 끝난 뒤, 그 뒤 등록·수정된 논문만(실제 동작 미확인)")
    fetch.add_argument("--until", help="YYYYMMDD. 기본은 어제")
    wipe = commands.add_parser("kci-purge", help="KCI에서 온 것을 지운다. --delete가 없으면 목록만")
    wipe.add_argument("--delete", action="store_true")
    approve = commands.add_parser("approve", help="편수가 크게 바뀐 색인의 교체를 사람이 승인했다는 기록을 남긴다")
    approve.add_argument("--date", required=True)
    approve.add_argument("--by", required=True, help="승인한 사람")
    approve.add_argument("--note", required=True, help="승인한 사람이 한 말")
    back = commands.add_parser("rollback", help="그 날짜의 교체를 되돌려 직전 컬렉션을 다시 쓴다")
    back.add_argument("--date", required=True)
    bench = commands.add_parser("benchmark", help="100편 속도·메모리 측정")
    bench.add_argument("--embedder", choices=["hash", "bge-m3"], default="bge-m3")
    bench.add_argument("--input", type=Path, help="corpus.jsonl (기본: 가장 최근 실행)")
    return parser


def balanced_plan(args) -> dict:
    """네트워크 없이 센다. 이미 받은 응답이 있으면 실제 요청은 이보다 적다."""
    config = corpus.CorpusConfig(carry_from=args.carry_from)
    run_dir = corpus.run_dir_for(getattr(args, "date", date.today().isoformat()))
    carried = len(corpus.carried_works(run_dir, config))
    data, client = sources.load_journals(), PoliteClient()
    plan = sources.balanced_requests(data["catalog"], data["openalex_seed"], corpus.held_abstracts(work_dir()), args.target,
                                     args.domestic, carried)
    return {"target": args.target, "domestic_papers": args.domestic, "carried_papers": carried, **plan,
            "used_today": client.used(), "left_today": client.cap - client.used(), "free_share": client.free_share()}


def core_plan(args) -> dict:
    client = PoliteClient()
    core = sources.load_journals()["core"]
    return {"core_journals": len(core), "per_journal": args.per_journal,
            "total": sources.core_requests(core, corpus.held_abstracts(work_dir())),
            "used_today": client.used(), "free_share": client.free_share()}


def kci_order() -> list[dict]:
    """받는 순서(journals.json의 kci_order). 목록에 없는 학술지는 뒤에 붙인다."""
    journals = corpus.kci_journals()
    order = {name: i for i, name in enumerate(sources.load_journals().get("kci_order", []))}
    return sorted(journals, key=lambda j: order.get(j.get("journal_id"), len(order)))


def openalex_yearly() -> dict[str, dict[int, int]]:
    """coverage 명령이 센 학술지·연도별 편수. KCI 구간을 묶는 데만 쓰는 어림값이다."""
    path = work_dir() / "corpus" / "coverage.json"
    out: dict[str, dict[int, int]] = {}
    for row in json.loads(path.read_text(encoding="utf-8")) if path.exists() else []:
        out.setdefault(row["issn"], {})[int(row["year"])] = row.get("works") or 0
    return out


def kci_fetch(args) -> int:
    journals, yearly = kci_order(), openalex_yearly()
    folder = work_dir() / "kci"
    cap = kci.daily_cap() if args.daily_cap is None else args.daily_cap
    if not args.run:
        print(json.dumps(kci.summary(folder, journals, yearly), ensure_ascii=False, indent=1))
        print("계획만 출력했습니다. 요청하려면 --run을 붙이세요.", file=sys.stderr)
        return 0
    try:
        client = kci.KciClient(folder, cap=cap)
        result = kci.fetch(client, journals, args.year_from, args.since, args.until, yearly,
                           gate=kci.query_name(journals[0]))
    except kci.KciError as exc:
        print(f"중단(다시 실행하기 전에 확인하세요): {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if result["zero_journals"]:
        print(f"확인 필요(이름이 맞는 논문 0편): {', '.join(result['zero_journals'])}", file=sys.stderr)
    if result["stopped"]:
        print(f"중단: {result['stopped']}", file=sys.stderr)
    return 0 if result["complete"] else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "plan" and args.strategy == "core":
        print(json.dumps(core_plan(args), ensure_ascii=False, indent=1))
    elif args.command == "plan" and args.strategy == "balanced":
        print(json.dumps(balanced_plan(args), ensure_ascii=False, indent=1))
    elif args.command == "plan":
        plan_data = sources.estimate_requests(args.target, args.max_requests)
        # 학술지마다 최소 1회. 결과가 100건을 넘으면 쪽만큼 늘어난다.
        plan_data["kci_min_requests"] = len(corpus.kci_journals())
        print(json.dumps(plan_data, indent=1))
    elif args.command == "quota":
        try:
            print(json.dumps(sources.quota(PoliteClient()), indent=1))
        except RuntimeError as exc:
            print(f"중단: {exc}", file=sys.stderr)
            return 1
    elif args.command == "coverage":
        data = sources.load_journals()
        chosen = [] if args.journal_set == "kci" else list(data["openalex_seed"])
        if args.journal_set != "seed":
            chosen += [j for j in data["catalog"] if j["issn"]]
        client = PoliteClient()
        print(f"예상 요청 {2 * len(chosen) + 1}회, 오늘 {client.used()}/{client.cap}", file=sys.stderr)
        try:
            rows = sources.coverage(client, chosen, args.year_from, args.year_to)
            table = sources.coverage_summary(chosen, rows, sources.registered_sources(client, chosen))
        except RuntimeError as exc:  # 받은 응답은 저장되어 있어 다시 부르면 이어진다
            print(f"중단: {exc}", file=sys.stderr)
            return 1
        out = work_dir() / "corpus" / "coverage.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        (out.parent / "coverage_summary.json").write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"path": str(out), "count": len(rows), "journals": len(table)}, ensure_ascii=False))
    elif args.command == "kci-fetch":
        return kci_fetch(args)
    elif args.command == "kci-purge":
        try:
            found = purge.purge(work_dir()) if args.delete else purge.scan(work_dir())
        except purge.PurgeRefused as exc:
            print(f"중단: {exc}", file=sys.stderr)
            return 1
        print(json.dumps({"deleted": args.delete} | found, ensure_ascii=False, indent=1))
    elif args.command == "run":
        config = corpus.CorpusConfig(target=args.target, max_requests=args.max_requests, embedder=args.embedder,
                                     year_from=args.year_from, kci=args.kci, strategy=args.strategy,
                                     domestic=args.domestic, carry_from=args.carry_from,
                                     per_journal=args.per_journal, http_cap=args.daily_cap)
        planned = (core_plan(args)["total"] if args.strategy == "core"
                   else balanced_plan(args)["total"] if args.strategy == "balanced"
                   else sources.estimate_requests(args.target, args.max_requests)["planned_requests"])
        print(f"OpenAlex 예상 요청 {planned}회 (상한 {args.max_requests})", file=sys.stderr)
        try:
            results = corpus.run_pipeline(corpus.run_dir_for(args.date), config, args.until)
        except RuntimeError as exc:
            print(f"중단: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(results, ensure_ascii=False, indent=1))
    elif args.command in ("approve", "rollback"):
        folder = corpus.run_dir_for(args.date)
        try:
            record = (corpus.approve(folder, args.by, args.note, date.today().isoformat()) if args.command == "approve"
                      else corpus.rollback(folder))
        except (corpus.SwapRefused, ValueError) as exc:
            print(f"중단: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(record, ensure_ascii=False, indent=1))
    else:
        path = args.input or max((work_dir() / "corpus").glob("*/corpus.jsonl"), default=None)
        if path is None or not path.exists():
            print("corpus.jsonl이 없습니다. 먼저 `run --until quality_gate`를 실행하세요.", file=sys.stderr)
            return 1
        lines = path.read_text(encoding="utf-8").split("\n")
        texts = [embed_text(PaperRecord(**json.loads(line))) for line in lines if line.strip()]
        print(json.dumps(benchmark(make_embedder(args.embedder), texts), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
