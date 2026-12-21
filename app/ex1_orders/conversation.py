"""Conversation memory: the last messages of each customer, replayed to the LLM."""

from __future__ import annotations

from sqlalchemy import select

from app.common.db import Database
from app.ex1_orders.models import ConversationMessage


class ConversationStore:
    def __init__(self, db: Database, max_messages: int = 20) -> None:
        self.db = db
        self.max_messages = max_messages

    def history(self, customer: str) -> list[dict]:
        """Oldest first, always starting with a user message (the API requires it)."""
        with self.db.session() as session:
            rows = session.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.customer == customer)
                .order_by(ConversationMessage.id.desc())
                .limit(self.max_messages)
            ).all()
        messages = [{"role": r.role, "content": r.content} for r in reversed(rows)]
        while messages and messages[0]["role"] != "user":
            messages.pop(0)
        return messages

    def append(self, customer: str, user_text: str, reply: str) -> None:
        with self.db.session() as session, session.begin():
            session.add(ConversationMessage(customer=customer, role="user", content=user_text))
            session.add(ConversationMessage(customer=customer, role="assistant", content=reply))
