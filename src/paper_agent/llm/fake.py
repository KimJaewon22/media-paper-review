"""테스트용 백엔드. 단계별로 정해 둔 답을 돌려주고 받은 과제를 기록한다."""
import json
import threading

from .base import LLMError, Reply


class FakeBackend:
    name = "fake"

    def __init__(self, answers: dict):
        self.answers, self.calls, self.lock = answers, [], threading.Lock()

    def ask(self, context, task, *, stage, effort, run="", prompt_version="", model="", images=()) -> Reply:
        return self._answer(stage, task, effort, [page for page, _ in images])

    def ask_plain(self, task, *, stage, effort="low", model="", run="", prompt_version="") -> Reply:
        return self._answer(stage, task, effort)

    def _answer(self, stage, task, effort, images=()) -> Reply:
        with self.lock:
            self.calls.append({"stage": stage, "task": task, "effort": effort}
                              | ({"images": list(images)} if images else {}))
            answer = self.answers[stage]
            if isinstance(answer, list):
                answer = answer.pop(0)
        if callable(answer):
            answer = answer(task)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise LLMError("fake failure")
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return Reply(text, {"input": 1, "read": 0, "output": 1}, "end_turn", "fake")
