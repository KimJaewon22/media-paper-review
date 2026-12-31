"""논문 한 편의 LLM 호출: 결과 저장과 재사용, 편당 상한, 형식 수리 1회."""
import hashlib
import json
import os
import threading
from dataclasses import asdict
from pathlib import Path

from ..llm.base import LLMError, Reply, UsageLimitError, parse_or_repair
from ..llm.ledger import CallCapReached
from ..settings import CALLS_PER_PAPER, UNIFIED_REPAIRS
from ..settings import stage as lookup


class PaperCapReached(LLMError):
    def __init__(self, cap):
        super().__init__(f"논문당 호출 상한 {cap}회에 도달했습니다.", "paper_cap")


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{threading.get_ident()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, path)


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


class PaperCalls:
    """백엔드를 감싸 모든 호출(수리 포함)을 센다. 실패한 호출도 센다."""

    def __init__(self, backend, context, run_dir: Path, run: str, cap: int = CALLS_PER_PAPER,
                 last_stage: str = "edit", mode: str = "precise", stages: dict | None = None):
        self.mode, self.stages = mode, stages
        self.backend, self.context, self.dir, self.run, self.cap = backend, context, Path(run_dir) / "llm", run, cap
        self.last_stage = last_stage
        self.lock = threading.Lock()
        self.dir.mkdir(parents=True, exist_ok=True)

    @property
    def used(self) -> int:
        return read_json(self.dir / "count.json", 0)

    def _spend(self, stage: str = ""):
        with self.lock:
            if self.used >= self.cap:
                raise PaperCapReached(self.cap)
            write_json(self.dir / "count.json", self.used + 1)

    def _refund(self, stage: str = ""):
        with self.lock:
            write_json(self.dir / "count.json", self.used - 1)

    def _may_repair(self, stage: str) -> bool:
        """마지막 한 번을 수리에 쓰면 마지막 단계를 못 한다. 남은 호출이 있을 때만 고친다."""
        with self.lock:  # Windows에서는 읽는 중인 파일을 다른 스레드가 바꾸지 못해 그쪽 단계가 실패한다
            return self.used < self.cap - 1 or stage == self.last_stage

    def spec(self, stage: str):
        return lookup(self.mode, stage, self.stages)

    def ask_plain(self, task, *, stage, **kw):
        """형식 수리. 모델과 강도는 표의 repair 줄이다."""
        row = self.spec(stage)
        self._spend(stage)
        reply = self.backend.ask_plain(task, stage=stage, model=row.model, effort=row.effort, **kw)
        self._note(stage, row.cli, reply.model or row.model, row.effort)
        return reply

    def _note(self, stage, cli, model, effort):
        """실제로 답을 받은 모델을 적어 둔다. 재개 전에 표를 바꿔도 보고서가 맞게."""
        with self.lock:
            used = read_json(self.dir / "models.json", {})
            used[stage] = {"cli": cli, "model": model, "effort": effort}
            write_json(self.dir / "models.json", used)

    def models(self) -> list[dict]:
        return [{"stage": k, **v} for k, v in read_json(self.dir / "models.json", {}).items()]

    def ask(self, stage: str, task: str, schema, prompt_version: str = "", hard: bool = False, images=(),
            repair: bool = True):
        """같은 원고, 과제, CLI, 모델, 강도면 저장된 결과를 돌려준다."""
        row = self.spec(stage)
        effort = (row.hard or row.effort) if hard else row.effort
        # claude는 모델 이름만 넣는다. 처음 값일 때 예전에 저장한 결과의 키와 같아지게 하기 위해서다.
        name = row.model if row.cli == "claude" else f"{row.cli}/{row.model or 'default'}"
        key = hashlib.sha256("\0".join((self.context.hash, stage, task, effort, name)).encode()).hexdigest()[:20]
        saved = read_json(self.dir / f"{stage}-{key}.json")
        if saved is not None:
            return schema.model_validate(saved)
        reply = self._reply(stage, key, task, row, effort, prompt_version, images)
        value = self._parse(stage, key, reply, schema, repair)
        write_json(self.dir / f"{stage}-{key}.json", value.model_dump())
        self._note(stage, row.cli, reply.model or row.model, effort)
        return value

    def _reply(self, stage, key, task, row, effort, prompt_version, images) -> Reply:
        self._spend(stage)
        try:
            return self.backend.ask(self.context, task, stage=stage, effort=effort, run=self.run,
                                    prompt_version=prompt_version, model=row.model,
                                    **({"images": images} if images else {}))
        except (UsageLimitError, CallCapReached):
            # 구독 한도로 답을 받지 못한 시도는 편당 상한에서 뺀다(전체 장부에는 남는다). 재개할 때 편집까지 가기 위해서다.
            self._refund(stage)
            raise

    def _parse(self, stage, key, reply, schema, repair):
        return parse_or_repair(self, reply, schema, run=self.run, allow_repair=repair and self._may_repair(stage))[0]


class UnifiedCalls(PaperCalls):
    """통합 검토의 상한. 형식 수리는 따로 세고, 마지막 단계(검증)의 호출 1회와 수리 1회는 다른 단계가 쓰지 못한다."""

    def __init__(self, *args, repairs: int = UNIFIED_REPAIRS, **kw):
        super().__init__(*args, **kw)
        self.repair_cap, self.verifying = repairs, False

    @property
    def repairs(self) -> int:
        return read_json(self.dir / "repairs.json", 0)

    def _spend(self, stage: str = ""):
        with self.lock:
            total, repairs = self.used, self.repairs
            if stage == "repair":
                free = repairs < self.repair_cap - (0 if self.verifying else 1)
            elif stage == self.last_stage:
                free = True  # 실패한 뒤 다시 부를 때는 남은 수리 몫까지 쓴다
            else:
                free = total - repairs < self.cap - self.repair_cap - 1
            if not free or total >= self.cap:
                raise PaperCapReached(self.cap)
            write_json(self.dir / "count.json", total + 1)
            if stage == "repair":
                write_json(self.dir / "repairs.json", repairs + 1)

    def _refund(self, stage: str = ""):
        with self.lock:
            write_json(self.dir / "count.json", self.used - 1)
            if stage == "repair":
                write_json(self.dir / "repairs.json", self.repairs - 1)

    def _may_repair(self, stage: str) -> bool:
        """한도는 _spend가 막는다. 검증은 전문가가 모두 끝난 뒤에 혼자 돌아 표시 하나면 된다."""
        self.verifying = stage == self.last_stage
        with self.lock:
            return self.repairs < self.repair_cap - (0 if self.verifying else 1) and self.used < self.cap

    def ask_plain(self, task, *, stage, **kw):
        try:
            return super().ask_plain(task, stage=stage, **kw)
        except (UsageLimitError, CallCapReached):
            self._refund(stage)
            raise

    def _reply(self, stage, key, *args) -> Reply:
        """수리하다 한도에 걸린 답은 저장해 두었다가 이어서 고친다."""
        held = read_json(self.dir / f"{stage}-{key}.raw.json")
        return Reply(**held) if held else super()._reply(stage, key, *args)

    def _parse(self, stage, key, reply, schema, repair):
        raw = self.dir / f"{stage}-{key}.raw.json"
        try:
            value = super()._parse(stage, key, reply, schema, repair)
        except (UsageLimitError, CallCapReached):
            write_json(raw, asdict(reply))
            raise
        except LLMError:
            raw.unlink(missing_ok=True)  # 고치지 못한 답을 되풀이해 쓰지 않는다
            raise
        raw.unlink(missing_ok=True)
        return value
