"""KCI 공식 Open API(articleSearch).

근거: 공식 활용가이드(2025-05-28판, 사용자 확인)와 2026-12-28 실제 요청. 둘이 다른 곳은 docs/decisions/016-kci-collection.md.
요청은 `cli kci-fetch`만 보낸다. 받은 응답은 날짜와 무관한 .work/kci/cache에 두고 다시 요청하지 않는다.
쪽 나눔이 안정적이지 않아(중복과 누락), 기간을 나눠 구간마다 1쪽만 받고 "고유 ID 수 = total"로 확인한다.
"""
import hashlib
import json
import math
import re
import sqlite3
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from xml.parsers import expat

from ..paths import work_dir
from .records import clean
from .sources import env_value

# 공식 상세 페이지의 샘플 URL 생성 스크립트에서 확인
ENDPOINT = "https://open.kci.go.kr/po/openapi/openApiSearch.kci"
MAX_DISPLAY = 100
DAILY_CAP = 100  # 실제 하루 한도는 UNVERIFIED. 환경변수 KCI_DAILY_CAP이나 --daily-cap으로 바꾼다
INTERVAL = 1.1
FILL = 90  # 구간을 묶을 때의 목표 편수. 추정이 어긋날 여유를 둔다
# 가이드의 오류 문구. 다시 보내도 같으므로 전체를 멈춘다.
FATAL = ("등록되지 않은 key", "사용기간이 종료", "등록되지 않은 서비스", "필수 요청 파라미터", "검색 조건이 없습니다")
NO_DATA = "No Data"  # 실제 응답(MetaData/outputData/result/resultMsg)에서 확인
UNVERIFIED = {
    "daily_limit": "UNVERIFIED (가이드에 없음)",
    "usage_period": "UNVERIFIED (만료 오류는 있으나 길이는 가이드에 없음)",
    "attribution_and_storage_terms": "UNVERIFIED (가이드에 없음)",
    "search_without_title": "가이드는 title 필수. 2026-12-28 실제 요청 4회는 title 없이 성공",
    "date_split": "월 단위 dateFrom/dateTo와 sortNm=author의 실제 동작은 UNVERIFIED",
    "incremental_params": "regDateFrom/To, modDateFrom/To는 가이드로만 확인. 실제 요청 없음",
    "error_xml_structure": "No Data만 실제 확인. 다른 오류의 XML 구조는 UNVERIFIED",
}


class KciError(RuntimeError):
    pass


class KciKeyMissing(KciError):
    pass


class KciStopped(KciError):
    """키, 사용기간, 요청 형식 문제. 재시도하지 않는다."""


class KciCapReached(KciError):
    pass


class KciNotFetched(KciError):
    """저장된 응답이 없다. 읽기 전용에서만 난다."""


def require_key(key: str | None = None) -> str:
    key = key or env_value("KCI_API_KEY")
    if not key:
        raise KciKeyMissing("KCI_API_KEY가 없습니다. KCI Open API 인증키를 발급받아 .env에 KCI_API_KEY=... 로 넣으세요.")
    return key


def parse_xml(payload: bytes) -> ET.Element:
    """DTD나 엔티티 선언이 있으면 거부한다."""
    def reject(*_):
        raise KciError("DTD/엔티티가 있는 XML은 읽지 않습니다.")

    checker = expat.ParserCreate()
    checker.StartDoctypeDeclHandler = reject
    checker.EntityDeclHandler = reject
    try:
        checker.Parse(payload, True)
        return ET.fromstring(payload)
    except (expat.ExpatError, ET.ParseError) as exc:
        raise KciError(f"XML을 읽지 못했습니다: {exc}") from None


def _by_lang(record: ET.Element, tag: str, lang: str) -> str:
    for node in record.iter(tag):
        if node.get("lang") == lang:
            return clean("".join(node.itertext()))
    return ""


def _text(record: ET.Element, tag: str) -> str:
    node = next(record.iter(tag), None)
    return "" if node is None else clean("".join(node.itertext()))


def parse_search(payload: bytes) -> tuple[int, list[dict]]:
    """(total, 논문 목록). No Data는 0건이다. total은 조건에 맞는 전체 건수다."""
    root = parse_xml(payload)
    records = list(root.iter("record"))
    total_text = _text(root, "total")
    message = "" if records else _text(root, "resultMsg") or _text(root, "message")  # inputData는 옮기지 않는다
    if not records and (message or not total_text.isdigit()):
        if message == NO_DATA:
            return 0, []
        kind = KciStopped if any(m in message for m in FATAL) else KciError
        raise kind(f"KCI 오류 응답: {message[:200] or '알 수 없는 구조'}")
    if not total_text.isdigit():
        raise KciError("KCI 응답에 total이 없습니다.")
    items = []
    for record in records:
        info = next(record.iter("articleInfo"), None)
        article_id = "" if info is None else info.get("article-id", "")
        if not article_id:
            continue
        year = _text(record, "pub-year")
        authors = []
        for author in record.iter("author"):
            name = _text(author, "name") or re.sub(r"\s*\(.*\)\s*$", "", clean(author.text))
            if name:
                authors.append(name)
        cited = next(record.iter("citation-count"), None)
        kci_cited = "" if cited is None else (cited.get("kci") or "")
        items.append({
            "article_id": article_id,
            "title": _by_lang(record, "article-title", "original"),
            "title_english": _by_lang(record, "article-title", "english"),
            "abstract": _by_lang(record, "abstract", "original") or _by_lang(record, "abstract", "english"),
            "abstract_english": _by_lang(record, "abstract", "english"),
            "journal": _text(record, "journal-name"),
            "year": int(year) if year.isdigit() else None,
            "month": _text(record, "pub-mon"),
            "volume": _text(record, "volume"), "issue": _text(record, "issue"),
            "authors": authors, "doi": _text(record, "doi"),
            "cited_by_count": int(kci_cited) if kci_cited.isdigit() else 0,
        })
    return int(total_text), items


def daily_cap() -> int:
    return int(env_value("KCI_DAILY_CAP") or DAILY_CAP)


class KciClient:
    def __init__(self, folder: Path, key: str | None = None, interval: float = INTERVAL, cap: int | None = None,
                 opener=urllib.request.urlopen, offline: bool = False):
        """folder/cache에 응답을 둔다. 날짜별 시도 장부는 folder와 상관없이 .work/kci/requests.sqlite 하나다."""
        self.offline = offline
        self.key = None if offline else require_key(key)
        self.folder, self.interval, self.opener = Path(folder), interval, opener
        self.cache = self.folder / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.cap = daily_cap() if cap is None else cap
        self.ledger = work_dir() / "kci" / "requests.sqlite"
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.sent = 0

    def _db(self):
        db = sqlite3.connect(self.ledger, timeout=60, isolation_level=None)
        db.execute("CREATE TABLE IF NOT EXISTS requests(day TEXT, at REAL)")
        return closing(db)

    def used_today(self) -> int:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM requests WHERE day=?", (date.today().isoformat(),)).fetchone()[0]

    def _reserve(self) -> None:
        """보내기 전에 적는다. 실패한 요청도 한도를 쓴 것으로 센다."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            day = date.today().isoformat()
            if db.execute("SELECT COUNT(*) FROM requests WHERE day=?", (day,)).fetchone()[0] >= self.cap:
                db.execute("ROLLBACK")
                raise KciCapReached(f"KCI 하루 상한 {self.cap}회에 도달했습니다. 다음 날 같은 명령을 다시 실행하면 이어받습니다.")
            last = db.execute("SELECT MAX(at) FROM requests").fetchone()[0] or 0
            at = max(time.time(), last + self.interval)
            db.execute("INSERT INTO requests VALUES(?,?)", (day, at))
            db.execute("COMMIT")
        time.sleep(max(0.0, at - time.time()))

    def search(self, retry: bool = False, **params) -> tuple[int, list[dict]]:
        """retry는 같은 조건을 한 번 더 받는다. 응답을 따로 저장하므로 다시 실행해도 또 보내지 않는다."""
        params = {"apiCode": "articleSearch", **params}
        query = urllib.parse.urlencode(sorted(params.items()))
        cached = self.cache / f"kci_{hashlib.sha256(query.encode()).hexdigest()[:32]}{'.retry' if retry else ''}.xml"
        if cached.exists():
            return parse_search(cached.read_bytes())
        if self.offline:
            raise KciNotFetched("KCI를 아직 다 받지 않았습니다. `cli kci-fetch --run`을 먼저 끝내세요.")
        self._reserve()
        self.sent += 1
        url = f"{ENDPOINT}?{urllib.parse.urlencode({'key': self.key})}&{query}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "paper-agent-research-prototype/0.3"})
            with self.opener(request, timeout=40) as response:
                payload = response.read()
        except OSError as exc:
            # 예외 원문에는 키가 든 주소가 섞일 수 있어 종류만 남긴다.
            raise KciError(f"KCI 조회 실패: {type(exc).__name__}") from None
        for secret in (self.key, urllib.parse.quote_plus(self.key)):
            payload = payload.replace(secret.encode(), b"***")
        result = parse_search(payload)  # 오류 응답은 저장하지 않는다
        temp = cached.with_suffix(".tmp")
        temp.write_bytes(payload)
        temp.replace(cached)
        return result


def query_name(journal: dict) -> str:
    """KCI에 조회할 이름. 다른 것만 journals.json의 kci_name에 적는다.

    응답에서 더 받아들일 이름은 kci_accept 목록에 적는다. 저장된 응답을 다시 거를 뿐 다시 요청하지 않는다.
    """
    return journal.get("kci_name") or journal["name"]


def _accepted(journal: dict) -> set[str]:
    return {n.replace(" ", "") for n in (journal["name"], query_name(journal), *journal.get("kci_accept", []))}


def _cached(folder: Path) -> list[tuple[dict, int, list[dict]]]:
    """(요청 조건, total, 논문). 등록·수정분 응답이 뒤에 오게 정렬한다. 읽지 못하는 파일은 없다고 보지 않고 멈춘다."""
    out = []
    for path in sorted((Path(folder) / "cache").glob("kci_*.xml")):
        payload = path.read_bytes()
        echo = parse_xml(payload).find("inputData")
        ask = {} if echo is None else {e.tag: (e.text or "") for e in echo}
        if path.name.endswith(".retry.xml"):
            ask["_retry"] = "1"
        out.append((ask, *parse_search(payload)))
    return sorted(out, key=lambda row: row[0].get("regDateTo") or row[0].get("modDateTo") or "")


def pool(folder: Path, journals: list[dict]) -> tuple[dict[str, dict], Counter]:
    """받아 둔 모든 응답을 article_id로 합친 것 가운데 카탈로그 학술지의 논문, 그리고 버린 이름별 편수."""
    names = {n: j for j in journals for n in _accepted(j)}
    found, dropped = {}, {}
    for _, _, items in _cached(folder):
        for item in items:
            journal = names.get(item["journal"].replace(" ", ""))
            if journal:
                found[item["article_id"]] = {**item, "issn": journal["issn"]}
            else:
                dropped[item["article_id"]] = item["journal"]
    return found, Counter(dropped.values())


def _own(found: dict[str, dict], journal: dict) -> int:
    names = _accepted(journal)
    return sum(i["journal"].replace(" ", "") in names for i in found.values())


def _full_range(name: str, year_from: int, year_to: int) -> dict:
    return {"journal": name, "dateFrom": f"{year_from}01", "dateTo": f"{year_to}12", "displayCount": MAX_DISPLAY}


def _paged_before(rows: list, journal: dict, params: dict) -> tuple[int, list[dict]] | None:
    """예전 방식(전체 기간을 쪽으로 넘김)으로 모든 쪽을 받아 둔 학술지면 (total, record 전부)."""
    pages = {}
    for ask, total, items in rows:
        if all(ask.get(key) == str(value) for key, value in params.items()) and not ask.get("sortNm") and not ask.get("_retry") \
                and not ask.get("title") and not ask.get("regDateFrom") and not ask.get("modDateFrom"):
            pages[int(ask.get("page") or 0)] = (total, items)
    if 1 not in pages or pages[1][0] <= MAX_DISPLAY or not all(
            n in pages for n in range(1, math.ceil(pages[1][0] / MAX_DISPLAY) + 1)):
        return None
    return pages[1][0], [i for n in sorted(pages) for i in pages[n][1]]


def _paged_complete(rows: list, journal: dict, params: dict) -> int | None:
    """예전에 받은 쪽에서 이 학술지 논문에 중복이 없으면 그 조회의 total."""
    paged = _paged_before(rows, journal, params)
    if not paged:
        return None
    own = [i["article_id"] for i in paged[1] if i["journal"].replace(" ", "") in _accepted(journal)]
    return paged[0] if len(own) == len(set(own)) else None


def _month(year: int, month: int) -> str:
    return f"{year}{month:02d}"


def plan_intervals(yearly: dict[int, float], year_from: int, year_to: int) -> list[list[str]]:
    """연도별 추정 편수로 겹침도 빈틈도 없는 구간을 만든다. 여러 해를 FILL까지 묶고, 넘는 해는 달로 나눈다."""
    out, start, held = [], None, 0.0
    for year in range(year_from, year_to + 1):
        count = yearly.get(year, 0.0)
        if start is not None and held + count > FILL:
            out.append([_month(start, 1), _month(year - 1, 12)])
            start, held = None, 0.0
        if count > FILL:
            parts = min(12, math.ceil(count / FILL))
            edges = [round(12 * i / parts) for i in range(parts + 1)]
            out += [[_month(year, a + 1), _month(year, b)] for a, b in zip(edges[:-1], edges[1:], strict=True)]
            continue
        start, held = year if start is None else start, held + count
    if start is not None:
        out.append([_month(start, 1), _month(year_to, 12)])
    return out


def split(first: str, last: str) -> list[list[str]]:
    """넘친 구간을 둘로. 여러 해면 해의 경계에서, 한 해면 달의 가운데에서."""
    y1, m1, y2, m2 = int(first[:4]), int(first[4:]), int(last[:4]), int(last[4:])
    if y1 != y2:
        middle = (y1 + y2) // 2
        return [[first, _month(middle, 12)], [_month(middle + 1, 1), last]]
    middle = (m1 + m2) // 2
    return [[first, _month(y1, middle)], [_month(y1, middle + 1), last]]


def _ids(items: list[dict]) -> set[str]:
    return {i["article_id"] for i in items}


def _outside(items, first: str, last: str) -> list[dict]:
    return [i for i in items
            if i["year"] and i["month"].isdigit() and not first <= _month(i["year"], int(i["month"])) <= last]


def _outside_reason(first: str, last: str, outside: list[dict]) -> str:
    return f"{first}~{last}: 발행연월이 구간 밖인 논문 {len(outside)}편(기간 조건이 듣지 않는다)"


def _interval(client: KciClient, params: dict, first: str, last: str) -> list[dict]:
    """구간 하나를 받는다. 100건을 넘으면 더 나눈다. 잎 구간의 결과 목록을 돌려준다."""
    ask = {**params, "dateFrom": first, "dateTo": last}
    total, items = client.search(**ask, page=1)
    if total > MAX_DISPLAY and _outside(items, first, last):  # 나눠도 줄지 않으므로 더 나누지 않는다
        return [{"first": first, "last": last, "total": total, "ids": _ids(items),
                 "reason": _outside_reason(first, last, _outside(items, first, last))}]
    if total > MAX_DISPLAY and first != last:
        return [leaf for part in split(first, last) for leaf in _interval(client, params, *part)]
    seen = {}
    for retry in (False, True):
        if total > MAX_DISPLAY:  # 한 달이 100건을 넘을 때만 저자순으로 쪽을 넘긴다
            total, items = client.search(retry=retry, sortNm="author", **ask, page=1)
            for page in range(2, math.ceil(total / MAX_DISPLAY) + 1):
                items = items + client.search(retry=retry, sortNm="author", **ask, page=page)[1]
        elif retry:
            total, items = client.search(retry=True, **ask, page=1)
            if total > MAX_DISPLAY and first != last:
                return [leaf for part in split(first, last) for leaf in _interval(client, params, *part)]
        seen |= {i["article_id"]: i for i in items}
        if len(seen) == total:
            break
    outside = _outside(seen.values(), first, last)
    reason = ""
    if len(seen) != total:
        reason = f"{first}~{last}: 고유 ID {len(seen)} / total {total}"
    elif outside:
        reason = _outside_reason(first, last, outside)
    return [{"first": first, "last": last, "total": total, "ids": set(seen), "reason": reason}]


def _collect(client: KciClient, params: dict, intervals: list[list[str]], total: int) -> str:
    """구간을 모두 받고 검사한다. 통과하면 빈 문자열, 아니면 이유."""
    leaves = [leaf for part in intervals for leaf in _interval(client, params, *part)]
    reasons = [leaf["reason"] for leaf in leaves if leaf["reason"]]
    got: set[str] = set()
    overlap = 0
    for leaf in leaves:
        overlap += len(got & leaf["ids"])
        got |= leaf["ids"]
    if overlap:
        reasons.append(f"두 구간에 나온 논문 {overlap}편")
    subtotal = sum(leaf["total"] for leaf in leaves)
    if subtotal != total:  # 그사이에 늘었을 수 있어 전체를 한 번만 다시 센다
        total, _ = client.search(retry=True, **params, page=1)
    if subtotal != total:
        missing = [i for ask, _, items in _cached(client.folder) for i in items
                   if ask.get("journal") == params["journal"] and i["article_id"] not in got]
        blank = len({i["article_id"] for i in missing if not i["month"].isdigit()})
        reasons.append(f"구간 total의 합 {subtotal} != 전체 total {total} "
                       f"(받아 둔 것 중 구간에 없는 논문 {len(_ids(missing))}편, 그중 발행월이 빈 것 {blank}편)")
    return "; ".join(reasons)


def _estimate_years(rows: list, journal: dict, params: dict, total: int, yearly: dict) -> dict[int, float]:
    """연도별 편수. 모든 쪽을 받아 둔 곳은 그 record(이름이 다른 것 포함)로, 아니면 OpenAlex 분포를 total에 맞춘다."""
    paged = _paged_before(rows, journal, params)
    if paged:
        return dict(Counter(i["year"] for i in paged[1] if i["year"]))
    start, end = int(params["dateFrom"][:4]), int(params["dateTo"][:4])
    weights = {y: n for y, n in (yearly.get(journal["issn"]) or {}).items() if start <= y <= end}
    if not sum(weights.values()):
        weights = {y: 1 for y in range(start, end + 1)}
    return {y: total * n / sum(weights.values()) for y, n in weights.items()}


def _state_path(folder: Path) -> Path:
    return Path(folder) / "state.json"


def load_state(folder: Path) -> dict:
    path = _state_path(folder)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save_state(folder: Path, state: dict) -> None:
    temp = _state_path(folder).with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(_state_path(folder))


def _open_state(folder: Path, year_from: int) -> dict:
    state = load_state(folder)
    if state.get("version") != 2:  # 예전 상태에서는 범위만 이어받는다
        base = state.get("base") or {"year_from": year_from, "year_to": date.today().year}
        state = {"version": 2, "year_from": base["year_from"], "year_to": base["year_to"], "journals": {},
                 "updates": [], "pending": None}
    if state["year_from"] != year_from:
        raise KciError("처음 받을 때와 시작 연도가 다릅니다. 같은 값으로 실행하거나 `cli kci-purge`로 지우고 새로 받으세요.")
    return state


def _journal(client: KciClient, journal: dict, journals: list[dict], state: dict, yearly: dict) -> None:
    """학술지 하나를 받고 state에 done 또는 incomplete를 적는다."""
    name = query_name(journal)
    entry = state["journals"].setdefault(name, {})
    params = _full_range(name, state["year_from"], state["year_to"])
    rows = _cached(client.folder)
    earlier = None if "intervals" in entry else _paged_complete(rows, journal, params)
    if earlier:
        entry.update(status="done", reason="받아 둔 쪽에서 이 학술지 논문에 중복이 없음", total=earlier)
        return
    total, _ = client.search(**params, page=1)
    entry["total"] = total
    # 나눠 받기를 시작한 뒤에는 쓰지 않는다. 구간 검사에 실패한 곳이 다시 실행할 때 완료가 되면 안 된다
    if "intervals" not in entry and _own(pool(client.folder, journals)[0], journal) == total:
        entry.update(status="done", reason="모아 둔 이 학술지 논문 수가 total과 같음")
        return
    if "intervals" not in entry:  # 계획을 먼저 저장한다. 다시 계산하면 경계가 바뀌어 받은 구간을 또 요청한다
        entry["intervals"] = ([[params["dateFrom"], params["dateTo"]]] if total <= MAX_DISPLAY else plan_intervals(
            _estimate_years(_cached(client.folder), journal, params, total, yearly),
            state["year_from"], state["year_to"]))
        _save_state(client.folder, state)
    reason = _collect(client, params, entry["intervals"], total)
    entry.update(status="incomplete" if reason else "done", reason=reason)


def _update(client: KciClient, journals: list[dict], state: dict) -> None:
    """등록·수정분. 조건을 고정한 채 같은 방식(100건을 넘으면 발행기간을 나눔)으로 받는다."""
    pending = state["pending"]
    done = pending.setdefault("done", [])
    pending.setdefault("incomplete", {})
    for journal in journals:
        for kind in ("reg", "mod"):
            key = f"{kind}:{query_name(journal)}"
            if key in done:
                continue
            params = _full_range(query_name(journal), state["year_from"], pending["year_to"])
            params |= {f"{kind}DateFrom": pending["since"], f"{kind}DateTo": pending["until"]}
            total, _ = client.search(**params, page=1)
            reason = "" if not total else _collect(client, params, [[params["dateFrom"], params["dateTo"]]], total)
            if reason:
                pending["incomplete"][key] = reason
            else:
                done.append(key)
                pending["incomplete"].pop(key, None)
            _save_state(client.folder, state)
    if not pending["incomplete"]:
        state["updates"].append({k: pending[k] for k in ("since", "until", "year_to")})
        state["pending"] = None


def summary(folder: Path, journals: list[dict], yearly: dict | None = None) -> dict:
    """요청 없이 지금 상태를 센다. 남은 요청은 어림값이고, 넘친 구간의 추가 분할과 재시도는 빠져 있다."""
    state, yearly = load_state(folder), yearly or {}
    entries = state.get("journals", {})
    cache = (Path(folder) / "cache").exists()
    rows = _cached(folder) if cache else []
    found, dropped = pool(folder, journals) if cache else ({}, Counter())
    base = state.get("base") or state
    year_from, year_to = base.get("year_from", 2015), base.get("year_to", date.today().year)
    status, known, guessed = {}, 0, 0
    for journal in journals:
        name = query_name(journal)
        entry, params = entries.get(name, {}), _full_range(name, year_from, year_to)
        status[name] = entry.get("status") or (
            "done" if "intervals" not in entry and _paged_complete(rows, journal, params) else "pending")
        if status[name] != "pending":
            continue
        first = [total for ask, total, _ in rows if ask.get("page") == "1" and not ask.get("sortNm")
                 and all(ask.get(key) == str(value) for key, value in params.items())]
        if first:  # 전체 조회는 받아 뒀으니 남은 것은 구간
            if first[0] > MAX_DISPLAY:
                planned = entry.get("intervals") or plan_intervals(
                    _estimate_years(rows, journal, params, first[0], yearly), year_from, year_to)
                got = {(ask.get("dateFrom"), ask.get("dateTo")) for ask, _, _ in rows if ask.get("journal") == name}
                known += sum((a, b) not in got or (a, b) == (params["dateFrom"], params["dateTo"]) for a, b in planned)
        else:
            works = sum(yearly.get(journal["issn"], {}).values())
            guessed += 1 + (len(plan_intervals(yearly[journal["issn"]], year_from, year_to)) if works > MAX_DISPLAY else 0)
    return {"done": sum(v == "done" for v in status.values()),
            "incomplete": {n: entries[n]["reason"] for n, v in status.items() if v == "incomplete"},
            "pending": sum(v == "pending" for v in status.values()),
            # 조회했는데 이름이 맞는 논문이 없는 곳. KCI 표기가 다를 수 있어 사람이 본다
            "zero_journals": [query_name(j) for j in journals
                              if status[query_name(j)] != "pending" and not _own(found, j)],
            "papers": len(found), "papers_by_journal": {query_name(j): _own(found, j) for j in journals if _own(found, j)},
            "dropped_names": dict(dropped), "remaining_requests_estimate": {"total_known": known, "from_openalex": guessed}}


def fetch(client: KciClient, journals: list[dict], year_from: int = 2015, since: str | None = None,
          until: str | None = None, yearly: dict | None = None, gate: str | None = None) -> dict:
    """journals 순서대로 받는다. gate 학술지가 모든 검사를 통과해야 다음으로 간다. since는 전체 받기가 끝난 뒤의 갱신이다.

    상한에 닿으면 상태를 남기고 멈춘 이유를 stopped에 적는다. 그 밖의 KCI 오류는 그대로 올린다(재시도하지 않는다).
    """
    state = _open_state(client.folder, year_from)
    stopped = ""
    complete = all(state["journals"].get(query_name(j), {}).get("status") == "done" for j in journals)
    if since:
        if not complete:
            raise KciError("전체 받기가 끝나야 등록·수정분을 받을 수 있습니다.")
        if not state["pending"]:
            state["pending"] = {"since": since, "until": until or f"{date.today() - timedelta(days=1):%Y%m%d}",
                                "year_to": date.today().year}
    _save_state(client.folder, state)
    try:
        for journal in journals:
            name = query_name(journal)
            if state["journals"].get(name, {}).get("status") != "done":
                _journal(client, journal, journals, state, yearly or {})
                _save_state(client.folder, state)
            entry = state["journals"][name]
            empty = name == gate and not _own(pool(client.folder, journals)[0], journal)
            if name == gate and (entry["status"] != "done" or empty):
                why = entry["reason"] if entry["status"] != "done" else "이름이 맞는 논문이 0편입니다"
                stopped = f"첫 학술지 {name}이 검사를 통과하지 못해 멈췄습니다: {why}"
                break
        if state["pending"] and not stopped:
            _update(client, journals, state)
    except KciCapReached as exc:
        stopped = str(exc)
    _save_state(client.folder, state)
    result = summary(client.folder, journals, yearly)
    complete = result["done"] == len(journals) and not state["pending"]
    return result | {"complete": complete, "stopped": stopped, "requests": client.sent, "used_today": client.used_today()}


def fetched(folder: Path, journals: list[dict]) -> list[dict]:
    """모든 학술지가 검사를 통과했을 때 받아 둔 논문. 요청하지 않는다."""
    entries = load_state(folder).get("journals", {})
    if not journals or any(entries.get(query_name(j), {}).get("status") != "done" for j in journals):
        raise KciNotFetched("KCI를 아직 다 받지 않았습니다. `cli kci-fetch --run`을 먼저 끝내세요.")
    found, _ = pool(folder, journals)
    return [found[i] for i in sorted(found)]
