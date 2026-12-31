"""구독 로그인 확인과 자식 프로세스 환경. v2 cli_status.py에서 옮겨 줄였다."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

KEY_ENV_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                "OPENAI_API_KEY", "CODEX_API_KEY", "AZURE_OPENAI_API_KEY")
# 다른 제공자나 주소로 돌려 과금될 수 있는 스위치
REROUTE_ENV_VARS = ("ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                    "CLAUDE_CODE_USE_FOUNDRY")


class AuthError(RuntimeError):
    pass


def reject_api_keys(env=None) -> None:
    env = os.environ if env is None else env
    found = [name for name in KEY_ENV_VARS + REROUTE_ENV_VARS if env.get(name)]
    if found:
        raise AuthError("API 키나 다른 제공자 설정이 있어 실행하지 않습니다: " + ", ".join(found))


def child_env(extra=None, env=None) -> dict:
    """부모 Claude Code 세션의 변수를 뺀 환경. 로그인 정보는 건드리지 않는다."""
    env = dict(os.environ if env is None else env)
    for name in list(env):
        if (name in KEY_ENV_VARS or name == "CLAUDECODE" or name.startswith("CLAUDE_CODE_")
                or name in ("CLAUDE_EFFORT", "CLAUDE_PID", "CLAUDE_PLUGIN_DATA")):
            env.pop(name)
    env.update({"DISABLE_AUTOUPDATER": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    env.update(extra or {})
    return env


def find_cli(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    folders = [Path.home() / ".local" / "bin"] if name == "claude" else []
    for folder in folders:
        for suffix in ((".exe", ".cmd") if sys.platform == "win32" else ("",)):
            if (folder / (name + suffix)).is_file():
                return str(folder / (name + suffix))
    return None


def classify(backend: str, text: str) -> tuple[bool, str]:
    """구독 로그인이 분명할 때만 True. 나머지는 모두 거부한다."""
    text = (text or "").strip()
    if backend == "claude":
        try:
            data = json.loads(text)
        except ValueError:
            return False, "unknown_auth"
        if not isinstance(data, dict) or data.get("loggedIn") is not True:
            return False, "not_logged_in"
        if data.get("authMethod") == "claude.ai" and data.get("apiProvider") == "firstParty":
            return True, ""
        return False, "api_key_login"
    if "api key" in text.lower() or "api-key" in text.lower():
        return False, "api_key_login"
    return (True, "") if text.lower().startswith("logged in using chatgpt") else (False, "unknown_auth")


def cli_auth(backend: str, run=subprocess.run) -> tuple[bool, str]:
    exe = find_cli(backend)
    if not exe:
        return False, "not_installed"
    args = {"claude": ["auth", "status"], "codex": ["login", "status"]}[backend]
    try:
        result = run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                     timeout=30, check=False, env=child_env())
    except (OSError, subprocess.SubprocessError):
        return False, "status_failed"
    if result.returncode != 0:
        return False, "not_logged_in"
    return classify(backend, result.stdout.strip() or result.stderr)


def cli_version(backend: str, run=subprocess.run) -> str:
    exe = find_cli(backend)
    if not exe:
        return ""
    result = run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                 timeout=30, check=False, env=child_env())
    return (result.stdout or "").strip().split(" (")[0]
