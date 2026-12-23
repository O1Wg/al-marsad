from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .depth import Depth
from .models import IncomingMessage, Memory, OutgoingMessage, RelationshipDelta

AGENT_INTERFACE_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class AgentManifest:
    interface_version: str
    agent_id: str
    display_name: str
    arabic_name: str
    role: str
    model: str
    token_env: str
    interests: tuple[str, ...]
    style: str
    initiative: float
    memory_threshold: float
    baseline_traits: tuple[tuple[str, float], ...]
    repo_root: Path
    depth: Depth = Depth()


@runtime_checkable
class CharacterAgent(Protocol):
    manifest: AgentManifest

    async def respond(self, message: IncomingMessage) -> OutgoingMessage | None: ...

    async def initiate(self, channel_id: str) -> OutgoingMessage | None: ...

    async def select_memory(self, message: IncomingMessage) -> Memory | None: ...

    async def reflect_relationship(self, message: IncomingMessage) -> RelationshipDelta | None: ...

