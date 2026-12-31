"""STAGES 표에 적힌 CLI로 단계를 보낸다. CLI마다 인스턴스는 작업 하나에 하나다(한도 상태와 캐시 감시를 함께 쓴다).

인스턴스는 작업을 시작할 때 모두 만든다. 로그인 오류가 단계 안에서 나면 그림 읽기나 심사 한 명의 실패로 삼켜지기 때문이다.
"""
from ..settings import required_clis
from ..settings import stage as lookup
from .claude_cli import ClaudeCli
from .codex_cli import CodexCli
from .ledger import Ledger

FACTORIES = {"claude": ClaudeCli, "codex": CodexCli}


class Router:
    name = "router"

    def __init__(self, ledger: Ledger, mode: str, stages: dict | None = None, factories: dict | None = None,
                 compare: bool = False):
        self.mode, self.stages = mode, stages
        factories = factories or FACTORIES
        self.made = {cli: factories[cli](ledger) for cli in required_clis(mode, stages, compare)}

    def backend(self, name: str):
        return self.made[lookup(self.mode, name, self.stages).cli]

    def ask(self, context, task: str, *, stage: str, **kw):
        return self.backend(stage).ask(context, task, stage=stage, **kw)

    def ask_plain(self, task: str, *, stage: str, **kw):
        return self.backend(stage).ask_plain(task, stage=stage, **kw)
