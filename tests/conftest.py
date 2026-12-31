"""단위 테스트는 설치된 CLI를 부르지 않는다. 로그인 상태는 "연결됨"으로 고정한다."""
import pytest

from paper_agent.llm import status


@pytest.fixture(autouse=True)
def no_real_cli(monkeypatch):
    monkeypatch.setattr(status, "find_cli", lambda name: name)
    monkeypatch.setattr(status, "cli_auth", lambda name: (True, ""))
    monkeypatch.setattr(status, "cli_version", lambda name: "test")
    monkeypatch.setattr(status, "reject_api_keys", lambda: None)
