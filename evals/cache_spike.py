"""캐시 공유 실험(최대 12회 호출). `--run`이 없으면 계획만 출력한다. 끝난 호출은 다시 부르지 않는다."""
import argparse
import json
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pypdf import PdfReader

from paper_agent.llm.claude_cli import CacheGuard, ClaudeCli, PaperContext
from paper_agent.llm.context import render_pages, system_text
from paper_agent.paths import work_dir

from .pinned import PAPER_MODEL

TRICKY = "한글 왕복 漢字 β=.35, p≤.05 🙂 “따옴표”"
ROLES = {"theory": "이론과 선행연구", "methods": "방법과 통계", "media": "미디어 맥락과 기여"}
TASK = "너의 담당은 {role}이다. 이 원고에서 담당 범위의 가장 중요한 약점 하나를 60자 안팎의 한 문장으로 쓴다."
OUT = work_dir() / "cache_spike.json"


def save(rows, name, reply, **meta):
    rows[name] = {**reply.usage, "seconds": round(reply.seconds, 1), "stop": reply.stop_reason,
                  "model": reply.model, "chars": len(reply.text), **meta}
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, rows[name], flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    print("예상 호출: 한글 1, v2 방식 2, 1안 4, 스키마 1, 2안 3, 5분 뒤 1 = 12회")
    if not args.run:
        return
    pages = [p.extract_text() or "" for p in PdfReader(args.pdf).pages]
    rows = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    # 실험이므로 캐시가 빗나가도 멈추지 않는다. 비교군마다 앞부분을 다르게 해 서로의 캐시를 읽지 못하게 한다.
    cli = ClaudeCli(guard=CacheGuard(floor=0.0))
    if "echo" not in rows:
        r = cli.ask_plain("다음 줄을 한 글자도 바꾸지 말고 그대로 출력한다.\n" + TRICKY, stage="echo", run="spike/echo")
        save(rows, "echo", r, exact=r.text.strip() == TRICKY)

    nonce = secrets.token_hex(8)
    for i, role in enumerate(("theory", "methods")):
        if f"a{i + 1}" not in rows:
            with PaperContext("-") as folder:
                prompt = (f"System instructions:\n담당: {ROLES[role]} [{nonce}]\n\nUser request:\n"
                          + render_pages(pages) + "\n" + TASK.format(role=ROLES[role]))
                save(rows, f"a{i + 1}", cli.call(["--model", PAPER_MODEL, "--effort", "medium", "--no-session-persistence"],
                                                 prompt, folder.dir, "v2style", PAPER_MODEL, "medium", "spike/a"))

    with PaperContext(system_text(pages, secrets.token_hex(8))) as ctx:
        def ask(name, role, effort, extra=()):
            save(rows, name, cli.ask(ctx, TASK.format(role=role), stage="option1", effort=effort, run="spike/" + name,
                                     extra_args=extra), effort=effort)

        ask("b0", "원고 전체 요약", "medium")
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda x: ask(*x), [("b1", ROLES["theory"], "medium"), ("b2", ROLES["methods"], "high"),
                                              ("b3", ROLES["media"], "medium")]))
        schema = {"type": "object", "properties": {"weakness": {"type": "string"}}, "required": ["weakness"]}
        ask("c1", ROLES["methods"], "medium", ("--json-schema", json.dumps(schema)))
        last = time.time()

        with PaperContext(system_text(pages, secrets.token_hex(8))) as two:
            base = ["--model", PAPER_MODEL, "--effort", "medium", "--system-prompt-file"]
            first = cli.call([*base, str(two.file)], "이 원고의 연구 설계가 결론을 뒷받침하는지 따져 보고 세 문장으로 답한다.",
                             two.dir, "option2", PAPER_MODEL, "medium", "spike/d0")
            save(rows, "d0", first)
            for i, role in enumerate(("theory", "methods")):
                r = cli.call([*base, str(two.file), "--resume", first.session_id, "--fork-session"],
                             TASK.format(role=ROLES[role]), two.dir, "option2", PAPER_MODEL, "medium", f"spike/d{i + 1}")
                save(rows, f"d{i + 1}", r)
        time.sleep(max(0, 330 - (time.time() - last)))
        rows["idle_seconds"] = round(time.time() - last)
        ask("e1", ROLES["theory"], "medium")


if __name__ == "__main__":
    main()
