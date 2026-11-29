from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum


class Visibility(StrEnum):
    PUBLIC = "public"
    DIRECT = "direct"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class IncomingMessage:
    author_id: str
    author_name: str
    content: str
    channel_id: str
    guild_id: str | None = None
    recipient_id: str | None = None
    message_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def visibility(self) -> Visibility:
        return Visibility.DIRECT if self.recipient_id else Visibility.PUBLIC


@dataclass(frozen=True, slots=True)
class OutgoingMessage:
    agent_id: str
    content: str
    channel_id: str
    reply_to_id: str | None = None


@dataclass(frozen=True, slots=True)
class Memory:
    summary: str
    importance: float
    subject_id: str | None = None


@dataclass(frozen=True, slots=True)
class RelationshipDelta:
    target_id: str
    affinity: float = 0.0
    trust: float = 0.0
    tension: float = 0.0

