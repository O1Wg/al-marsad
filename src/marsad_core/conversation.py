"""Short-lived conversation state shared by Discord gateways.

A follow-up window lets one character keep talking with one person in one
server channel without another @mention. Windows expire quickly and allow
only a few unmentioned turns, so characters do not answer unrelated chatter
or keep a conversation going on their own.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(slots=True)
class FollowUpWindow:
    agent_id: str
    expires_at: float
    turns_left: int


class FollowUpWindows:
    def __init__(self, *, seconds: float = 90.0, max_turns: int = 3,
                 clock: Callable[[], float] = time.monotonic):
        self.seconds = max(0.0, seconds)
        self.max_turns = max(0, max_turns)
        self.clock = clock
        self._windows: dict[tuple[str, str], FollowUpWindow] = {}

    @property
    def enabled(self) -> bool:
        return self.seconds > 0 and self.max_turns > 0

    def open(self, channel_id: str, user_id: str, agent_id: str) -> None:
        """Start a fresh window after a person explicitly addresses a character."""
        if self.enabled:
            self._windows[(channel_id, user_id)] = FollowUpWindow(
                agent_id, self.clock() + self.seconds, self.max_turns
            )

    def touch(self, channel_id: str, user_id: str, agent_id: str) -> None:
        """Restart the expiry timer after the character has actually replied."""
        window = self._windows.get((channel_id, user_id))
        if window and window.agent_id == agent_id:
            window.expires_at = self.clock() + self.seconds

    def holder(self, channel_id: str, user_id: str) -> str | None:
        window = self._windows.get((channel_id, user_id))
        if window is None:
            return None
        if window.turns_left <= 0 or self.clock() >= window.expires_at:
            del self._windows[(channel_id, user_id)]
            return None
        return window.agent_id

    def claim(self, channel_id: str, user_id: str, agent_id: str) -> bool:
        """Use one follow-up turn if this character holds the open window.

        There is no await in here, so only one bot client can claim a message.
        """
        if self.holder(channel_id, user_id) != agent_id:
            return False
        window = self._windows[(channel_id, user_id)]
        window.turns_left -= 1
        return True

    def close(self, channel_id: str, user_id: str) -> None:
        self._windows.pop((channel_id, user_id), None)
