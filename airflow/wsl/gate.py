"""실제 실행 전 확인. 외부 요청 없이 복사본과 모델을 읽는다."""
import os
import shutil
from pathlib import Path

from paper_agent.paths import work_dir
from paper_agent.rag import corpus, sources
from paper_agent.rag.embed import make_embedder, peak_memory_mb
from paper_agent.rag.store import Store

work = work_dir()
assert str(work).startswith(os.environ["HOME"] + "/"), f"원본을 가리킵니다: {work}"
mem = dict(line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
print("MemAvailable GB", round(int(mem["MemAvailable"].split()[0]) / 2**20, 2))
print("WSL disk free GB", round(shutil.disk_usage(work).free / 1e9, 1))
print("C: free GB", round(shutil.disk_usage("/mnt/c").free / 2**30, 1), "(GiB)")
print("2026-12-24 harvest_meta", (work / "corpus/2026-12-24/harvest_meta.json").exists())
with Store(work) as store:
    print("live", store.live(), store.count(store.live()))
vector = make_embedder("bge-m3").encode(["news framing effects"])
print("bge-m3 dim", vector.shape[1], "peak MB", peak_memory_mb())
held = corpus.held_abstracts(work)
print("planned core requests", sources.core_requests(sources.load_journals()["core"], held),
      "journals", len(sources.load_journals()["core"]))
print("OPENALEX key present", bool(sources.env_value("OPENALEX_API_KEY")),
      "| QDRANT_URL set", bool(sources.env_value("QDRANT_URL")))
