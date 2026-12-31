"""화면에 보여 줄 CLI 로그인 상태. LLM을 부르지 않는다.

계정, 토큰, CLI 원문 출력은 담지 않는다. 설치 여부, 구독 로그인 여부, 버전, 이유 코드만 낸다.
"""
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .auth import AuthError, cli_auth, cli_version, find_cli, reject_api_keys

LABELS = {"claude": "Claude", "codex": "Codex"}
# 설치된 CLI의 --help로 확인한 명령(claude 2.1.357, codex-cli 0.179.0). 앱은 실행하지 않고 보여 주기만 한다.
LOGIN_COMMANDS = {"claude": "claude auth login", "codex": "codex login"}
TTL = 60.0
STATES = {"": "연결됨", "not_logged_in": "로그인 필요", "not_installed": "설치 필요",
          "api_key_login": "API 키 로그인이라 사용 안 함", "api_key_env": "API 키 설정이 있어 사용 안 함"}


def state_text(row: dict) -> str:
    return STATES[""] if row["ok"] else STATES.get(row["reason"], "확인 실패")


def check_one(name: str) -> dict:
    out = {"name": name, "label": LABELS[name], "installed": find_cli(name) is not None, "ok": False,
           "version": "", "reason": "not_installed", "login": LOGIN_COMMANDS[name]}
    if not out["installed"]:
        return out
    try:
        reject_api_keys()
    except AuthError:
        return out | {"reason": "api_key_env"}
    try:
        out["ok"], out["reason"] = cli_auth(name)
    except Exception:  # noqa: BLE001 - 상태 확인 실패는 "확인 실패"로 보여 준다
        return out | {"reason": "status_failed"}
    try:
        out["version"] = cli_version(name)
    except (OSError, subprocess.SubprocessError):
        pass
    return out


class CliStatus:
    """결과를 잠깐 저장해 둔다. 느린 CLI를 화면 요청마다 다시 부르지 않는다."""

    def __init__(self, check=check_one, ttl: float = TTL, now=time.monotonic):
        self.check, self.ttl, self.now = check, ttl, now
        self.lock = threading.Lock()
        self.saved: dict | None = None
        self.at = 0.0

    def get(self, refresh: bool = False) -> dict:
        with self.lock:
            if refresh or self.saved is None or self.now() - self.at >= self.ttl:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.saved = {row["name"]: row | {"state": state_text(row)} for row in pool.map(self.check, LABELS)}
                self.at = self.now()
            return self.saved
