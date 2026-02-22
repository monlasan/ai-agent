from collections import deque
import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


class ConversationMemory:
    """Rolling short-term conversation memory with optional JSON persistence."""

    def __init__(self, max_messages: int = 10) -> None:
        self._messages: deque[dict[str, str]] = deque(maxlen=max_messages)

    def add(self, role: str, content: str) -> None:
        self._messages.append({"role": role, "content": content})

    def get_context(self) -> list[dict[str, str]]:
        return list(self._messages)

    def clear(self) -> None:
        self._messages.clear()

    def persist(self, path: str = "memory.json") -> None:
        with open(path, "w") as f:
            json.dump(list(self._messages), f, indent=2)
        logger.debug("Memory persisted to %s (%d messages)", path, len(self._messages))

    def load(self, path: str = "memory.json") -> None:
        if not os.path.exists(path):
            return
        with open(path) as f:
            messages: list[dict[str, Any]] = json.load(f)
        for msg in messages:
            self._messages.append(msg)
        logger.debug("Loaded %d messages from %s", len(messages), path)

    def __len__(self) -> int:
        return len(self._messages)
