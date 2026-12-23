from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable, Collection, Iterable
from contextlib import AbstractAsyncContextManager, nullcontext

from .interface import CharacterAgent
from .models import IncomingMessage, OutgoingMessage
from .store import Store

Send = Callable[[OutgoingMessage], Awaitable[None]]
# typing(agent_id, channel_id) shows that a character is writing while its reply is generated.
Typing = Callable[[str, str], AbstractAsyncContextManager[object]]

MAX_EXCHANGE_TURNS = 8


class Coordinator:
    def __init__(self, agents: Iterable[CharacterAgent], store: Store, *, seed: int | None = None,
                 return_chance: float = 0.7):
        self.agents = {agent.manifest.agent_id: agent for agent in agents}
        self.store = store
        self.random = random.Random(seed)
        self.return_chance = return_chance

    def authorized_agents(self, message: IncomingMessage) -> list[CharacterAgent]:
        if message.recipient_id:
            agent = self.agents.get(message.recipient_id)
            return [agent] if agent else []
        mentioned = [a for a in self.agents.values() if a.manifest.display_name.lower() in message.content.lower()
                     or a.manifest.arabic_name in message.content]
        return mentioned or list(self.agents.values())

    async def handle(self, message: IncomingMessage, send: Send, *, typing: Typing | None = None) -> None:
        typing = typing or _no_typing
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
        async with typing(chosen.manifest.agent_id, message.channel_id):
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

    def _next_speaker(self, speakers: list[str], members: list[CharacterAgent]) -> CharacterAgent | None:
        """Pick who answers next: never the last speaker, usually someone already talking."""
        others = [a for a in members if a.manifest.agent_id != speakers[-1]]
        if not others:
            return None
        if len(speakers) >= 2 and self.random.random() < self.return_chance:
            previous = self.agents.get(speakers[-2])
            if previous and previous.manifest.agent_id != speakers[-1]:
                return previous
        return self.random.choice(others)

    async def initiate(self, channel_id: str, send: Send, *, turns: int = 2, pause_seconds: float = 0.0,
                       typing: Typing | None = None, cast: Collection[str] | None = None) -> int:
        """Run one short exchange in channel_id and return how many messages were posted.

        turns counts every message, including the opening one, and is capped at
        MAX_EXCHANGE_TURNS. Each reply answers the message right before it.
        cast limits the exchange to these agent ids; None means everyone.
        """
        turns = max(1, min(MAX_EXCHANGE_TURNS, turns))
        typing = typing or _no_typing
        members = [a for a in self.agents.values() if cast is None or a.manifest.agent_id in cast]
        weighted = [(a, max(0.0, a.manifest.initiative)) for a in members]
        if not weighted or sum(weight for _, weight in weighted) <= 0:
            return 0
        agent = self.random.choices([a for a, _ in weighted], weights=[w for _, w in weighted], k=1)[0]
        async with typing(agent.manifest.agent_id, channel_id):
            message = await agent.initiate(channel_id)
        if not message or not message.content.strip():
            return 0
        await send(message)
        previous = IncomingMessage(
            author_id=agent.manifest.agent_id,
            author_name=agent.manifest.display_name,
            content=message.content,
            channel_id=channel_id,
        )
        await self.store.add_message(previous)
        speakers, lines = [agent.manifest.agent_id], {message.content.strip()}
        for turn in range(2, turns + 1):
            respondent = self._next_speaker(speakers, members)
            if respondent is None:
                break
            if pause_seconds > 0:
                await asyncio.sleep(pause_seconds)
            continue_exchange = getattr(respondent, "continue_exchange", None)
            async with typing(respondent.manifest.agent_id, channel_id):
                if continue_exchange is not None:
                    reply = await continue_exchange(previous, final=turn == turns)
                else:
                    reply = await respondent.respond(previous)
            text = reply.content.strip() if reply else ""
            if not text or text in lines:
                break
            reply = OutgoingMessage(respondent.manifest.agent_id, reply.content, channel_id)
            await send(reply)
            heard, previous = previous, IncomingMessage(
                author_id=respondent.manifest.agent_id,
                author_name=respondent.manifest.display_name,
                content=reply.content,
                channel_id=channel_id,
            )
            await self._reflect_between_characters(respondent, heard)
            await self.store.add_message(previous)
            speakers.append(respondent.manifest.agent_id)
            lines.add(text)
        return len(speakers)

    async def _reflect_between_characters(self, respondent: CharacterAgent, heard: IncomingMessage) -> None:
        """Let a character's bond with the one it just answered shift, as it does for people."""
        reflect = getattr(respondent, "reflect_relationship", None)
        if reflect is None:
            return
        delta = await reflect(heard)
        if delta:
            await self.store.update_relationship(respondent.manifest.agent_id, delta)


def _no_typing(_agent_id: str, _channel_id: str) -> AbstractAsyncContextManager[object]:
    return nullcontext()
