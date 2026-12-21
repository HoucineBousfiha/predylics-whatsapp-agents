"""A scripted stand-in for `anthropic.AsyncAnthropic`: free, fast, deterministic."""

import copy
import itertools
from types import SimpleNamespace

_ids = itertools.count(1)
_USAGE = SimpleNamespace(input_tokens=0, output_tokens=0)


def text(value: str) -> SimpleNamespace:
    return SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=value)], usage=_USAGE
    )


def tool(name: str, **arguments) -> SimpleNamespace:
    block = SimpleNamespace(type="tool_use", id=f"toolu_{next(_ids)}", name=name, input=arguments)
    return SimpleNamespace(stop_reason="tool_use", content=[block], usage=_USAGE)


class FakeLLM:
    def __init__(self, *script: SimpleNamespace) -> None:
        self.script = list(script)
        self.calls: list[dict] = []
        self.messages = self  # so that `client.messages.create(...)` works

    async def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        if not self.script:
            raise AssertionError("the LLM was called more often than scripted")
        return self.script.pop(0)

    def tool_results(self, call_index: int) -> list[dict]:
        """tool_result blocks the agent sent back in a given call."""
        return self.calls[call_index]["messages"][-1]["content"]
