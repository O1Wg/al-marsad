from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable, Iterable

from .interface import CharacterAgent
from .models import IncomingMessage, OutgoingMessage
from .store import Store

Send = Callable[[OutgoingMessage], Awaitable[None]]


class Coordinator:
    def __init__(self, agents: Iterable[CharacterAgent], store: Store, *, seed: int | None = None):
        self.agents = {agent.manifest.agent_id: agent for agent in agents}
        self.store = store
        self.random = random.Random(seed)

    def authorized_agents(self, message: IncomingMessage) -> list[CharacterAgent]:
        if message.recipient_id:
            agent = self.agents.get(message.recipient_id)
            return [agent] if agent else []
        mentioned = [a for a in self.agents.values() if a.manifest.display_name.lower() in message.content.lower()
                     or a.manifest.arabic_name in message.content]
        return mentioned or list(self.agents.values())

    async def handle(self, message: IncomingMessage, send: Send) -> None:
        await self.store.add_message(message)
        candidates = self.authorized_agents(message)
        if not candidates:
            return
        chosen = candidates[0] if len(candidates) == 1 else self.random.choice(candidates)
        memory, delta = await asyncio.gather(chosen.select_memory(message), chosen.reflect_relationship(message))
        if memory:
            await self.store.add_memory(chosen.manifest.agent_id, memory, channel_id=message.channel_id)
        if delta:
            await self.store.update_relationship(chosen.manifest.agent_id, delta)
            await self.store.evolve_trait(chosen.manifest.agent_id, "warmth", delta.affinity / 5)
        response = await chosen.respond(message)
        if response:
            await send(response)
            await self.store.add_message(IncomingMessage(
                author_id=chosen.manifest.agent_id,
                author_name=chosen.manifest.display_name,
                content=response.content,
                channel_id=response.channel_id,
                recipient_id=message.author_id if message.recipient_id else None,
            ))

    async def initiate(self, channel_id: str, send: Send) -> None:
        weighted = [(a, max(0.0, a.manifest.initiative)) for a in self.agents.values()]
        if not weighted or sum(weight for _, weight in weighted) <= 0:
            return
        agent = self.random.choices([a for a, _ in weighted], weights=[w for _, w in weighted], k=1)[0]
        message = await agent.initiate(channel_id)
        if message:
            await send(message)
            incoming = IncomingMessage(
                author_id=agent.manifest.agent_id,
                author_name=agent.manifest.display_name,
                content=message.content,
                channel_id=channel_id,
            )
            await self.store.add_message(incoming)
            others = [candidate for candidate in self.agents.values()
                      if candidate.manifest.agent_id != agent.manifest.agent_id]
            if others:
                respondent = self.random.choice(others)
                reply = await respondent.respond(incoming)
                if reply:
                    await send(reply)
                    await self.store.add_message(IncomingMessage(
                        author_id=respondent.manifest.agent_id,
                        author_name=respondent.manifest.display_name,
                        content=reply.content,
                        channel_id=channel_id,
                    ))

