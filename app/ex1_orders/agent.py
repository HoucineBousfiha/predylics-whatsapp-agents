"""The LLM loop: Claude reads the conversation, calls tools, and writes the reply."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.ex1_orders.orders import OrderService, QuoteView
from app.ex1_orders.prompts import build_system_prompt
from app.ex1_orders.tools import TOOLS, ToolBox

logger = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 5


class LLMClient(Protocol):
    """What we need from `anthropic.AsyncAnthropic` (a scripted fake in tests)."""

    messages: Any


@dataclass
class AgentReply:
    text: str
    quote: QuoteView | None = None
    tool_calls: list[str] = field(default_factory=list)


class OrderAgent:
    def __init__(
        self, client: LLMClient, model: str, orders: OrderService, max_tokens: int = 800
    ) -> None:
        self.client = client
        self.model = model
        self.orders = orders
        self.max_tokens = max_tokens

    async def reply(
        self,
        customer: str,
        text: str,
        history: list[dict],
        customer_name: str | None = None,
    ) -> AgentReply:
        toolbox = ToolBox(self.orders, customer)
        system = build_system_prompt(
            list(self.orders.products.values()), self.orders.active_quote(customer), customer_name
        )
        messages: list[dict] = [*history, {"role": "user", "content": text}]

        for _ in range(MAX_TOOL_ROUNDS):
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                tools=TOOLS,
                messages=messages,
            )
            usage = getattr(response, "usage", None)
            if usage is not None:
                logger.info(
                    "llm %s: %s in / %s out tokens",
                    self.model,
                    usage.input_tokens,
                    usage.output_tokens,
                )
            content = [_to_dict(block) for block in response.content]
            content = [block for block in content if block is not None]
            messages.append({"role": "assistant", "content": content})
            tool_uses = [block for block in content if block["type"] == "tool_use"]
            if response.stop_reason != "tool_use" or not tool_uses:
                reply = "\n".join(b["text"] for b in content if b["type"] == "text").strip()
                return AgentReply(reply, toolbox.created_quote, toolbox.calls)
            messages.append(
                {
                    "role": "user",
                    "content": [toolbox.run(b["name"], b["input"], b["id"]) for b in tool_uses],
                }
            )

        logger.warning("agent stopped after %d tool rounds", MAX_TOOL_ROUNDS)
        return AgentReply("", toolbox.created_quote, toolbox.calls)


def _to_dict(block: Any) -> dict | None:
    kind = getattr(block, "type", None)
    if kind == "text":
        return {"type": "text", "text": block.text}
    if kind == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    return None
