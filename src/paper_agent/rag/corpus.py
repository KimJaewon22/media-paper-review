"""문헌 파이프라인 단계. 각 단계는 (run_dir, 설정)만 받고 결과를 파일로 두며 작은 dict를 돌려준다.

harvest → normalize → quality_gate → embed → upsert_new_collection → shared_index_check → swap_alias → report
LLM은 쓰지 않는다. 산출물에는 시각을 넣지 않아 같은 날짜로 다시 돌려도 같다.
"""
import hashlib
import io
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from ..paths import work_dir
from . import kci, sources
from .embed import Embedder, embed_text, make_embedder, text_hash
from .http import OPENALEX_DAILY_CAP, PoliteClient
from .records import (
    OPENALEX_PREFIX,
    PaperRecord,
    detect_language,
    kci_to_record,
    make_paper_id,
    normalize_title,
    openalex_to_record,
)
from .store import Store

RECALL_K = 10
MAX_DROP = 0.02
MAX_SIZE_CHANGE = 0.2  # 편수가 이보다 크게 늘거나 줄면 사람의 승인 기록이 있어야 교체한다
STAGES = ("harvest", "normalize", "quality_gate", "embed", "upsert_new_collection", "shared_index_check",
          "swap_alias", "report")


class QualityError(RuntimeError):
    pass


class SwapRefused(RuntimeError):
    pass


class EmbedLimit(RuntimeError):
    pass


@dataclass
class CorpusConfig:
    target: int = 400
    max_requests: int = 60
    year_from: int = 2015
    embedder: str | Embedder = "bge-m3"
    prefix: bool = True
    kci: str = "off"  # on이면 `cli kci-fetch`로 받아 둔 것만 읽는다. 여기서는 KCI를 요청하지 않는다
    kci_max_requests: int = 100  # 쓰지 않는다. 예전 실행의 harvest_meta와 같은 params를 내려고 둔다
    http_cap: int = OPENALEX_DAILY_CAP
    http_interval: float = 1.1
    min_papers: int | None = None  # None이면 target의 절반
    min_abstract: int = 100
    max_bad_rate: float = 0.2
    max_dup_rate: float = 0.05
    max_queries: int = 200
    opener: object = None  # 시험용 가짜 urlopen
    max_new_embeddings: int | None = None  # 새로 계산할 벡터가 이보다 많으면 계산 전에 멈춘다
    strategy: str = "linked"  # linked: 인용 많은 해외 시드와 참고문헌, balanced: 국내외와 최근 논문을 섞음, core: 이전 색인에 핵심 국내 학술지를 더함
    per_journal: int = 200  # core에서 핵심 학술지 하나의 상한
    domestic: int = 0  # balanced에서 국내 학술지 편수
    carry_from: str | None = None  # 이어받을 이전 실행 날짜. balanced는 해외만, core는 전부. "latest"는 직전 실행
    embed_chunk: int = 32  # 이만큼 임베딩할 때마다 저장한다
    reuse: bool = True  # 이전 실행에서 본문이 같은 벡터를 가져온다


def run_dir_for(run_date: str, work: Path | None = None) -> Path:
    date.fromisoformat(run_date)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date):
        raise ValueError(f"날짜는 YYYY-MM-DD 형식이어야 합니다: {run_date}")
    return Path(work or work_dir()) / "corpus" / run_date


def _work(run_dir: Path) -> Path:
    return Path(run_dir).parent.parent


def _embedder(config: CorpusConfig) -> Embedder:
    return make_embedder(config.embedder) if isinstance(config.embedder, str) else config.embedder


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def _write_json(path: Path, value) -> None:
    _write(path, (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8"))


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_jsonl(path: Path, rows: list) -> None:
    _write(path, "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8"))


def _read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _records(path: Path) -> list[PaperRecord]:
    return [PaperRecord(**row) for row in _read_jsonl(path)]


def _result(path: Path, count: int, **extra) -> dict:
    return {"path": str(path), "count": count, **extra}


def _openalex_client(run_dir: Path, config: CorpusConfig) -> PoliteClient:
    """응답은 날짜별 run_dir/raw에 두고, 요청 장부는 모든 날짜가 같이 쓴다."""
    options = {"cap": config.http_cap, "interval": config.http_interval}
    if config.opener:
        options["opener"] = config.opener
    ledger = PoliteClient(folder=_work(run_dir) / "http_cache", **options)
    return PoliteClient(folder=run_dir / "raw", **options).share_ledger(ledger)


def held_abstracts(work: Path) -> dict[str, int]:
    """coverage 명령이 센 학술지별 초록 보유 편수. 아직 세지 않았으면 빈 dict."""
    path = Path(work) / "corpus" / "coverage_summary.json"
    return {r["issn"]: r["with_abstract"] for r in _read_json(path)} if path.exists() else {}


def carried_works(run_dir: Path, config: CorpusConfig) -> list[dict]:
    """이어받을 이전 실행의 해외 논문. 새 요청 없이 저장된 응답을 쓴다."""
    if not config.carry_from:
        return []
    rows = _read_jsonl(run_dir_for(config.carry_from, _work(run_dir)) / "harvest.jsonl")
    return [r["work"] for r in rows if r["source"] == "openalex" and r.get("region", "foreign") == "foreign"]


def carry_date(run_dir: Path, config: CorpusConfig) -> str | None:
    if config.carry_from != "latest":
        return config.carry_from
    done = [p.parent.name for p in (_work(run_dir) / "corpus").glob("*/harvest_meta.json")]
    return max((d for d in done if d < Path(run_dir).name), default=None)


def carried_rows(run_dir: Path, date_: str | None) -> list[tuple[str, dict]]:
    """이전 실행의 논문 전부를 (국내외, 논문)으로."""
    if not date_:
        return []
    rows = _read_jsonl(run_dir_for(date_, _work(run_dir)) / "harvest.jsonl")
    return [(r.get("region", "foreign"), r["work"]) for r in rows if r["source"] == "openalex"]


def kci_journals() -> list[dict]:
    return [j for j in sources.load_journals()["catalog"] if j["kci"] and j["issn"]]


def harvest(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    run_date = run_dir.name
    out, meta_path = run_dir / "harvest.jsonl", run_dir / "harvest_meta.json"
    if config.kci not in ("on", "off"):
        raise ValueError(f"kci 값은 on, off 중 하나입니다: {config.kci}")
    use_kci = config.kci == "on"
    # OpenAlex를 부르기 전에 읽는다. 덜 받았으면 여기서 멈춘다.
    kci_items = kci.fetched(_work(run_dir) / "kci", kci_journals()) if use_kci else []
    params = {"target": config.target, "max_requests": config.max_requests, "year_from": config.year_from,
              "kci": use_kci, "kci_max_requests": config.kci_max_requests}
    if config.strategy == "balanced":  # 예전 실행의 기록과 견줄 수 있게 새 항목은 이 방식에서만 적는다
        params |= {"strategy": config.strategy, "domestic": config.domestic, "carry_from": config.carry_from}
    elif config.strategy == "core":
        params |= {"strategy": config.strategy, "per_journal": config.per_journal,
                   "carry_from": carry_date(run_dir, config)}
    if use_kci:  # 새로 받은 것이 있으면 다시 만든다
        params["kci_data"] = hashlib.sha256(json.dumps(kci_items, sort_keys=True).encode()).hexdigest()
    if out.exists() and meta_path.exists() and _read_json(meta_path)["params"] == params:
        return _result(out, len(_read_jsonl(out)))
    journals = sources.load_journals()
    if config.strategy == "balanced":
        works = sources.harvest_balanced(
            _openalex_client(run_dir, config), journals["catalog"], journals["openalex_seed"], held_abstracts(_work(run_dir)),
            run_date, config.year_from, config.target, config.domestic, config.max_requests, carried_works(run_dir, config))
        rows = [{"source": "openalex", "region": region, "work": w} for region, w in works]
    elif config.strategy == "core":
        previous = carry_date(run_dir, config)
        works = sources.harvest_core(
            _openalex_client(run_dir, config), journals["core"], held_abstracts(_work(run_dir)), run_date,
            config.year_from, config.per_journal, config.max_requests, carried_rows(run_dir, previous), previous or "")
        rows = [{"source": "openalex", "region": region, "work": w} for region, w in works]
    else:
        works = sources.harvest_openalex(
            _openalex_client(run_dir, config), [j["issn"] for j in journals["openalex_seed"]], run_date,
            config.year_from, config.target, config.max_requests)
        rows = [{"source": "openalex", "work": w} for w in works]
    rows += [{"source": "kci", "work": item} for item in kci_items]
    kci_status = "done" if use_kci else "skipped: off"
    meta_path.unlink(missing_ok=True)
    _write_jsonl(out, rows)
    _write_json(meta_path, {"params": params, "kci": kci_status})  # 마지막에 써서 완료를 표시한다
    return _result(out, len(rows))


def _fill(winner: PaperRecord, other: PaperRecord) -> None:
    """우선 레코드의 빈 칸을 채운다."""
    if not winner.abstract and other.abstract:
        winner.abstract, winner.license = other.abstract, other.license
    winner.abstract_english = winner.abstract_english or other.abstract_english
    for name in ("title", "year", "journal", "issn", "authors", "doi", "language"):
        if getattr(winner, name) in ("", None, [], "unknown"):
            setattr(winner, name, getattr(other, name))
    winner.references = sorted(set(winner.references) | set(other.references))
    winner.cited_by_count = max(winner.cited_by_count, other.cited_by_count)


def merge_records(entries: list[tuple[PaperRecord, list[str]]]) -> tuple[list[PaperRecord], dict[str, str]]:
    """DOI, 없으면 제목·연도로 합친다. KCI가 우선. (레코드, OpenAlex ID → paper_id)를 돌려준다.

    entries의 두 번째 값은 추가로 비교할 제목(KCI 영문 제목)이다. DOI가 서로 다르면 합치지 않는다.
    """
    ordered = sorted(entries, key=lambda e: (e[0].source != "kci", not e[0].doi, e[0].source_id))
    merged: list[PaperRecord] = []
    by_doi: dict[str, int] = {}
    by_title: dict[tuple, list[int]] = {}
    openalex_ids: dict[str, int] = {}
    for record, alternates in ordered:
        keys = [(t, record.year) for t in (normalize_title(x) for x in [record.title, *alternates]) if t]
        index = by_doi.get(record.doi) if record.doi else None
        if index is None:
            found = list(dict.fromkeys(
                i for k in keys for i in by_title.get(k, [])
                if not (record.doi and merged[i].doi)
                and not (record.source == merged[i].source == "kci")))  # KCI끼리는 ID가 다르면 다른 논문
            # 같은 제목의 KCI 논문이 여럿이면 어느 것인지 알 수 없어 합치지 않는다
            if sum(merged[i].source == "kci" for i in found) < 2:
                index = next(iter(found), None)
        if index is None:
            index = len(merged)
            merged.append(record.model_copy(deep=True))
        else:
            _fill(merged[index], record)
        if merged[index].doi:
            by_doi[merged[index].doi] = index
        for key in keys:
            if index not in by_title.setdefault(key, []):
                by_title[key].append(index)
        if record.source == "openalex":
            openalex_ids[record.source_id] = index
    for item in merged:
        if item.doi:
            item.paper_id = make_paper_id(item.doi, item.title, item.year)
    return merged, {work_id: merged[i].paper_id for work_id, i in openalex_ids.items()}


def normalize(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    entries = []
    for row in _read_jsonl(run_dir / "harvest.jsonl"):
        if row["source"] == "kci":
            english = row["work"].get("title_english")
            entries.append((kci_to_record(row["work"], run_dir.name), [english] if english else []))
        else:
            entries.append((openalex_to_record(row["work"], run_dir.name), []))
    records, id_map = merge_records(entries)
    if config.strategy == "core":  # 국문 제목에 영어 초록인 논문을 한국어로 세지 않는다. 임베딩하는 글은 그대로다
        for record in records:
            record.language = detect_language(record.abstract)
    unique: dict[str, PaperRecord] = {}
    for record in records:
        other = unique.get(record.paper_id)
        if other and record.source == other.source == "kci" and record.source_id != other.source_id:
            record.paper_id = f"{record.paper_id}:{record.source_id}"  # 같은 제목·권호의 다른 KCI 논문
        if record.paper_id in unique:
            _fill(unique[record.paper_id], record)
        else:
            unique[record.paper_id] = record
    for record in unique.values():
        # 코퍼스 안의 참고문헌은 paper_id로 바꿔야 병합 뒤에도 정답으로 남는다.
        refs = {id_map.get(r.removeprefix(OPENALEX_PREFIX), r) if r.startswith(OPENALEX_PREFIX) else r
                for r in record.references}
        record.references = sorted(refs - {record.paper_id})
    out = run_dir / "normalized.jsonl"
    _write_jsonl(out, [unique[i].row() for i in sorted(unique)])
    _write_json(run_dir / "normalize_stats.json",
                {"input": len(entries), "output": len(unique), "merged": len(entries) - len(unique)})
    return _result(out, len(unique))


def quality_gate(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    records = _records(run_dir / "normalized.jsonl")
    empty_title = sum(not r.title for r in records)
    short = sum(len(r.abstract) < config.min_abstract for r in records)
    good = [r for r in records if r.title and len(r.abstract) >= config.min_abstract]
    titles = Counter((normalize_title(r.title), r.year) for r in good)
    duplicates = sum(n - 1 for n in titles.values())
    minimum = config.min_papers if config.min_papers is not None else config.target // 2
    bad_rate = (len(records) - len(good)) / len(records) if records else 1.0
    dup_rate = duplicates / len(good) if good else 0.0
    failures = []
    if len(good) < max(1, minimum):
        failures.append(f"편수 {len(good)} < 최소 {max(1, minimum)}")
    if bad_rate > config.max_bad_rate:
        failures.append(f"빈 제목·짧은 초록 비율 {bad_rate:.2f} > {config.max_bad_rate}")
    if dup_rate > config.max_dup_rate:
        failures.append(f"중복률 {dup_rate:.2f} > {config.max_dup_rate}")
    _write_json(run_dir / "quality.json", {
        "input": len(records), "kept": len(good), "empty_title": empty_title, "short_abstract": short,
        "duplicate_rate": round(dup_rate, 4), "failures": failures})
    out = run_dir / "corpus.jsonl"
    if failures:
        out.unlink(missing_ok=True)
        raise QualityError("품질 검사 실패: " + "; ".join(failures))
    _write_jsonl(out, [r.row() for r in good])
    return _result(out, len(good))


def _saved_vectors(run_dir: Path, model: str, prefix: bool) -> dict[tuple, np.ndarray]:
    """{(paper_id, 본문 해시): 벡터}. 모델이나 접두어가 다르면 쓰지 않는다."""
    out, side = run_dir / f"vectors_{model}.npy", run_dir / f"vectors_{model}.json"
    if not (out.exists() and side.exists()):
        return {}
    meta, old = _read_json(side), np.load(out, allow_pickle=False)
    if meta["model"] != model or meta["prefix"] != prefix or len(old) != len(meta["ids"]):
        return {}
    return dict(zip(zip(meta["ids"], meta["hashes"], strict=True), old, strict=True))


def embed(run_dir: Path, config: CorpusConfig) -> dict:
    """같은 모델·접두어·본문 해시의 벡터가 이미 있으면(Colab 반입 포함) 다시 계산하지 않는다."""
    run_dir = Path(run_dir)
    embedder = _embedder(config)
    records = _records(run_dir / "corpus.jsonl")
    texts = [embed_text(r, config.prefix) for r in records]
    keys = [(r.paper_id, text_hash(t)) for r, t in zip(records, texts, strict=True)]
    out, side = run_dir / f"vectors_{embedder.name}.npy", run_dir / f"vectors_{embedder.name}.json"
    parts = run_dir / f"parts_{embedder.name}{'' if config.prefix else '_plain'}"
    cached = _saved_vectors(run_dir, embedder.name, config.prefix)
    for part in sorted(parts.glob("*.npz")):  # 지난번에 끊긴 데까지
        with np.load(part, allow_pickle=False) as saved:
            cached |= dict(zip(zip(saved["ids"].tolist(), saved["hashes"].tolist(), strict=True), saved["vectors"], strict=True))
    if config.reuse and any(k not in cached for k in keys):
        for other in sorted(run_dir.parent.iterdir()):
            if other != run_dir and re.fullmatch(r"\d{4}-\d{2}-\d{2}", other.name):
                cached = _saved_vectors(other, embedder.name, config.prefix) | cached
    # 길이가 비슷한 글끼리 묶어야 채움 토큰이 적어 빠르다
    missing = sorted((i for i, key in enumerate(keys) if key not in cached), key=lambda i: (len(texts[i]), i))
    if config.max_new_embeddings is not None and len(missing) > config.max_new_embeddings:
        raise EmbedLimit(f"새로 임베딩할 논문 {len(missing)}편 > 상한 {config.max_new_embeddings}편. 계산하지 않았습니다.")
    for start in range(0, len(missing), config.embed_chunk):
        chunk = missing[start:start + config.embed_chunk]
        found = np.asarray(embedder.encode([texts[i] for i in chunk]), dtype=np.float32)
        cached |= dict(zip([keys[i] for i in chunk], found, strict=True))
        buffer = io.BytesIO()
        np.savez(buffer, ids=np.array([keys[i][0] for i in chunk]), hashes=np.array([keys[i][1] for i in chunk]), vectors=found)
        parts.mkdir(exist_ok=True)
        _write(parts / f"{keys[chunk[0]][1]}.npz", buffer.getvalue())
    vectors = np.stack([cached[k] for k in keys]).astype(np.float32)
    buffer = io.BytesIO()
    np.save(buffer, vectors, allow_pickle=False)
    side.unlink(missing_ok=True)
    _write(out, buffer.getvalue())
    _write_json(side, {"model": embedder.name, "prefix": config.prefix, "dim": int(vectors.shape[1]),
                       "ids": [k[0] for k in keys], "hashes": [k[1] for k in keys]})
    for part in parts.glob("*.npz"):  # 합친 파일을 다 쓴 뒤에만 조각을 지운다
        part.unlink()
    if parts.exists():
        parts.rmdir()
    return _result(out, len(vectors), computed=len(missing))


def _kept_collections(work: Path) -> set[str]:
    """한 번이라도 서비스한 컬렉션. 되돌릴 수 있게 지우거나 덮어쓰지 않는다."""
    records = [_read_json(p) for p in (Path(work) / "corpus").glob("*/swap.json")]
    return {r[k] for r in records for k in ("previous", "current") if r.get(k)}


def upsert_new_collection(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    embedder = _embedder(config)
    records = _records(run_dir / "corpus.jsonl")
    vectors = np.load(run_dir / f"vectors_{embedder.name}.npy", allow_pickle=False)
    digest = hashlib.sha256((run_dir / "corpus.jsonl").read_bytes())
    digest.update(embedder.name.encode() + vectors.tobytes())
    fingerprint = digest.hexdigest()
    out = run_dir / "upsert.json"
    previous = _read_json(out) if out.exists() else {}
    with Store(_work(run_dir)) as store:
        if (previous.get("fingerprint") == fingerprint and store.exists(previous["collection"])
                and store.count(previous["collection"]) == len(records)):
            return _result(out, len(records))
        name = f"corpus_{run_dir.name}"
        if name in _kept_collections(_work(run_dir)) | {store.live()}:  # 서비스했던 것은 건드리지 않고 새 이름을 쓴다
            name = f"{name}_{fingerprint[:8]}"
        out.unlink(missing_ok=True)
        if not (store.live() == name and store.count(name) == len(records)):
            store.recreate(name, int(vectors.shape[1]))
            store.upsert(name, records, vectors, extra={"embedder": embedder.name})
    _write_json(out, {"collection": name, "fingerprint": fingerprint, "count": len(records),
                      "embedder": embedder.name})
    return _result(out, len(records))


class _Memo:
    """같은 글을 다시 임베딩하지 않는다. 색인 점검은 같은 질의를 여러 번 쓴다."""

    def __init__(self, inner: Embedder):
        self.inner, self.name, self.seen = inner, inner.name, {}

    def encode(self, texts: list[str]) -> np.ndarray:
        new = sorted({t for t in texts if t not in self.seen}, key=lambda t: (len(t), t))
        if new:
            self.seen |= dict(zip(new, self.inner.encode(new), strict=True))
        return np.stack([self.seen[t] for t in texts])


def _gold_queries(rows: list[dict], allowed: set[str], limit: int) -> list[tuple[str, str, set[str]]]:
    """(paper_id, 초록, 정답). 정답은 allowed 안의 참고문헌 3개 이상, 자신 제외."""
    queries = []
    for row in rows:
        gold = (set(row["references"]) & allowed) - {row["paper_id"]}
        if row["paper_id"] in allowed and len(gold) >= 3:
            queries.append((row["paper_id"], row["abstract"], gold))
    queries.sort(key=lambda q: hashlib.sha1(q[0].encode()).hexdigest())  # 상한이 있을 때의 결정적 표본
    return queries[:limit]


def _recall(store: Store, collection: str, embedder: Embedder, queries, only: set[str] | None = None) -> float | None:
    if not queries:
        return None
    vectors = embedder.encode([q[1] for q in queries])
    scores = []
    for (paper_id, _, gold), vector in zip(queries, vectors, strict=True):
        hits = store.dense_search(vector, RECALL_K, exclude=[paper_id], collection=collection, only=only)
        scores.append(len(gold & {h["paper_id"] for h in hits}) / len(gold))
    return round(sum(scores) / len(scores), 6)


def shared_index_check(run_dir: Path, config: CorpusConfig) -> dict:
    """공통 논문의 색인이 망가졌는지만 본다. 후보를 두 컬렉션에 다 있는 논문으로 맞춰 비교한다.

    새로 들어온 논문의 벡터나 검색 품질은 검사하지 못한다. 후보 전체로 잰 값(all_candidates_recall)도 함께 적고,
    그 값이 떨어졌거나 편수가 크게 바뀌었으면 swap_alias가 사람의 승인 기록을 요구한다(docs/decisions/007).
    예전 방식의 기록(regression.json)은 고치지 않는다.
    """
    run_dir = Path(run_dir)
    embedder = _Memo(_embedder(config))
    upsert = _read_json(run_dir / "upsert.json")
    name = upsert["collection"]
    baseline_path, out = run_dir / "baseline.json", run_dir / "shared_index_check.json"
    with Store(_work(run_dir)) as store:
        live = store.live()
        # 비교 대상은 이 내용을 처음 점검할 때 한 번만 정한다. 나중에 다시 돌려도 같은 것과 비교한다.
        saved = _read_json(baseline_path) if baseline_path.exists() else {}
        if saved.get("fingerprint") != upsert["fingerprint"]:
            saved = {"collection": live if live != name else None, "fingerprint": upsert["fingerprint"]}
            _write_json(baseline_path, saved)
        baseline = saved["collection"]
        rows = store.payloads(name)
        ids = {r["paper_id"] for r in rows}
        own = _gold_queries(rows, ids, config.max_queries)
        result = {"collection": name, "fingerprint": upsert["fingerprint"], "baseline": baseline, "k": RECALL_K,
                  "scope": "공통 논문의 색인이 망가졌는지만 보는 검사. 새 논문의 벡터와 검색 품질은 검사하지 않는다.",
                  "queries": len(own), "recall": _recall(store, name, embedder, own), "papers": len(rows),
                  "baseline_papers": None, "shared_papers": 0, "compared_queries": 0, "shared_recall": None,
                  "baseline_recall": None, "all_candidates_recall": None, "passed": True, "reason": "기존 컬렉션 없음"}
        if baseline and baseline != name:
            old_rows = store.payloads(baseline)
            shared = ids & {r["paper_id"] for r in old_rows}
            queries = _gold_queries(rows, shared, config.max_queries)
            result.update(baseline_papers=len(old_rows), shared_papers=len(shared), compared_queries=len(queries))
            if not queries:
                result.update(passed=False, reason="두 컬렉션에 공통인 정답 질의가 없어 비교할 수 없음")
            else:
                old_name = old_rows[0]["embedder"]
                old_embedder = embedder if old_name == embedder.name else make_embedder(old_name)
                new_recall = _recall(store, name, embedder, queries, only=shared)
                old_recall = _recall(store, baseline, old_embedder, queries, only=shared)
                passed = old_recall - new_recall <= MAX_DROP + 1e-9
                result.update(shared_recall=new_recall, baseline_recall=old_recall, passed=passed,
                              all_candidates_recall=_recall(store, name, embedder, queries),
                              reason="통과" if passed else f"공통 논문만 놓고도 Recall@{RECALL_K}이 {MAX_DROP}보다 크게 하락")
    _write_json(out, result)
    return _result(out, result["queries"], passed=result["passed"])


def approval_reasons(check: dict, live_count: int | None) -> list[str]:
    """사람의 승인이 있어야 하는 이유. 없으면 빈 목록."""
    reasons = []
    if live_count and abs(check["papers"] - live_count) > MAX_SIZE_CHANGE * live_count:
        reasons.append(f"편수가 {live_count}편에서 {check['papers']}편으로 크게 바뀜")
    before, after = check["baseline_recall"], check["all_candidates_recall"]
    if before is not None and after is not None and before - after > MAX_DROP + 1e-9:
        reasons.append(f"후보 전체로 재면 Recall@{RECALL_K}이 {before}에서 {after}로 하락")
    return reasons


def _checked(run_dir: Path) -> dict:
    """지금 컬렉션의 점검 결과. 다른 내용의 것이거나 실패했으면 멈춘다."""
    upsert, check = _read_json(run_dir / "upsert.json"), _read_json(run_dir / "shared_index_check.json")
    if check["fingerprint"] != upsert["fingerprint"] or check["collection"] != upsert["collection"]:
        raise SwapRefused("색인 점검 결과가 현재 컬렉션의 것이 아닙니다. alias를 바꾸지 않았습니다.")
    if not check["passed"]:
        raise SwapRefused(f"공통 논문 색인 점검 실패({check['reason']}). 승인으로 넘길 수 없습니다. alias를 바꾸지 않았습니다.")
    return check


def approve(run_dir: Path, approver: str, note: str, today: str) -> dict:
    """사람의 교체 승인을 남긴다. 파이프라인은 부르지 않는다. 내용이나 비교 대상이 바뀌면 다시 승인해야 한다."""
    run_dir = Path(run_dir)
    if not approver.strip() or not note.strip():
        raise ValueError("승인한 사람과 승인 내용을 적어야 합니다.")
    check = _checked(run_dir)
    with Store(_work(run_dir)) as store:
        live = store.live()
        reasons = approval_reasons(check, store.count(live) if live else None)
    record = {"collection": check["collection"], "fingerprint": check["fingerprint"], "replaces": live, "reasons": reasons,
              "approver": approver.strip(), "note": note.strip(), "date": today}
    _write_json(run_dir / "approval.json", record)
    return record


def swap_alias(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    check = _checked(run_dir)
    name, fingerprint = check["collection"], check["fingerprint"]
    out, approval_path = run_dir / "swap.json", run_dir / "approval.json"
    with Store(_work(run_dir)) as store:
        live = store.live()
        done = _read_json(out) if out.exists() else {}
        match = re.match(r"corpus_(\d{4}-\d{2}-\d{2})", live or "")
        newer = bool(match) and match.group(1) > run_dir.name
        # 이미 끝난 교체를 다시 돌리면 기록과 alias를 그대로 둔다.
        if done.get("fingerprint") == fingerprint and (live == done["current"] == name or newer):
            return _result(out, int(done["current"] == name))
        if newer:  # 과거 날짜 백필이 최신 코퍼스를 덮지 않는다
            _write_json(out, {"previous": live, "current": live, "skipped": "older run_date", "fingerprint": fingerprint})
            return _result(out, 0)
        reasons = approval_reasons(check, store.count(live) if live and live != name else None)
        approval = _read_json(approval_path) if approval_path.exists() else {}
        if reasons and (approval.get("fingerprint"), approval.get("replaces")) != (fingerprint, live):
            raise SwapRefused(f"사람의 승인 기록이 필요합니다({'; '.join(reasons)}). alias를 바꾸지 않았습니다. "
                              "결과를 읽은 뒤 `cli approve`로 남기세요.")
        store.swap(name)
    record = {"previous": live, "current": name, "fingerprint": fingerprint}
    _write_json(out, record | ({"approved_because": reasons} if reasons else {}))
    return _result(out, 1)


def rollback(run_dir: Path) -> dict:
    """이 날짜의 교체를 되돌려 직전 컬렉션을 다시 쓴다. 컬렉션은 지우지 않는다."""
    run_dir = Path(run_dir)
    done = _read_json(run_dir / "swap.json")
    with Store(_work(run_dir)) as store:
        live, previous = store.live(), done["previous"]
        if live != done["current"] or not previous or previous == live or not store.exists(previous):
            raise SwapRefused(f"되돌릴 수 없습니다. 지금 서비스 중: {live}, 직전: {previous}")
        store.swap(previous)
        return {"current": previous, "papers": store.count(previous), "replaced": live}


def report(run_dir: Path, config: CorpusConfig) -> dict:
    run_dir = Path(run_dir)
    records = _records(run_dir / "corpus.jsonl")
    out = run_dir / "report.json"
    region = {sources.short_openalex_id(r["work"]["id"]): r["region"] for r in _read_jsonl(run_dir / "harvest.jsonl")
              if r["source"] == "openalex" and "region" in r}
    extra = {}
    if region:
        extra["by_region"] = dict(Counter(region.get(r.source_id, r.source) for r in records))
        extra["language_by_region"] = {k: dict(Counter(r.language for r in records if region.get(r.source_id, r.source) == k))
                                       for k in extra["by_region"]}
    _write_json(out, {
        **extra,
        "run_date": run_dir.name, "papers": len(records),
        "by_source": dict(Counter(r.source for r in records)),
        "by_language": dict(Counter(r.language for r in records)),
        "by_year": dict(Counter(str(r.year) for r in records)),
        "kci": _read_json(run_dir / "harvest_meta.json")["kci"],
        "quality": _read_json(run_dir / "quality.json"),
        "shared_index_check": _read_json(run_dir / "shared_index_check.json"),
        "alias": _read_json(run_dir / "swap.json"),
    })
    return _result(out, len(records))


def run_pipeline(run_dir: Path, config: CorpusConfig, until: str = "report") -> dict:
    results = {}
    for stage in STAGES[: STAGES.index(until) + 1]:
        results[stage] = globals()[stage](run_dir, config)
    return results
