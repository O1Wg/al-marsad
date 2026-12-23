from __future__ import annotations

import asyncio
import logging
import random
import re
from collections.abc import Awaitable, Callable, Collection, Iterable, Iterator, Mapping
from contextlib import AbstractAsyncContextManager, contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime

from .interface import AgentManifest, CharacterAgent
from .models import IncomingMessage, OutgoingMessage
from .mood import CUT_SHORT, GOOD_EXCHANGE, TALKED_TO, Mood, describe_mood, eagerness, felt, resting_mood
from .store import Store

log = logging.getLogger("al_marsad")

Send = Callable[[OutgoingMessage], Awaitable[None]]
# typing(agent_id, channel_id) shows that a character is writing while its reply is generated.
Typing = Callable[[str, str], AbstractAsyncContextManager[object]]

MAX_EXCHANGE_TURNS = 8
# Trust in a person grows a little with every answered message. Everything they do in one
# day, kind words included, adds at most MAX_TRUST_PER_DAY, which takes about five messages.
# The layers in a depth file open between trust 0.12 and 0.4: after four to twelve such days.
TRUST_PER_REPLY = 0.007
MAX_TRUST_PER_DAY = 0.035
# Someone with no feelings about the last speaker has a weight of 1 when the next speaker is
# drawn. Full liking or full tension adds this much.
PULL = 4.0
# Characters hear each other all day, so their words move a mood or a bond less than a
# person's do. At full strength every rivalry would be gone within weeks.
BETWEEN_CHARACTERS = 0.25
# What people write before a name when they start a message in Arabic.
GREETINGS = r"(?:مرحبا|أهلا|اهلا|هلا|السلام عليكم|صباح الخير|مساء الخير)"


def _local_time() -> datetime:
    return datetime.now().astimezone()


class Coordinator:
    def __init__(self, agents: Iterable[CharacterAgent], store: Store, *, seed: int | None = None,
                 return_chance: float = 0.7, clock: Callable[[], datetime] = _local_time):
        """clock returns the current time with its time zone; moods and daily limits follow it."""
        self.agents = {agent.manifest.agent_id: agent for agent in agents}
        self.store = store
        self.random = random.Random(seed)
        self.return_chance = return_chance
        self.clock = clock
        self._resting = {agent_id: resting_mood(agent.manifest) for agent_id, agent in self.agents.items()}
        self._bonds_lock = asyncio.Lock()
        self._bonds_written = False
        for agent_id, agent in self.agents.items():
            sources = getattr(agent, "context_sources", None)
            if sources is not None:
                sources.append(self._mood_source(agent_id))

    def authorized_agents(self, message: IncomingMessage) -> list[CharacterAgent]:
        if message.recipient_id:
            agent = self.agents.get(message.recipient_id)
            return [agent] if agent else []
        called = [a for a in self.agents.values() if _calls(message.content, a.manifest)]
        return called or list(self.agents.values())

    async def handle(self, message: IncomingMessage, send: Send, *, typing: Typing | None = None) -> None:
        typing = typing or _no_typing
        await self._write_first_bonds()
        await self.store.add_message(message)
        candidates = self.authorized_agents(message)
        if not candidates:
            return
        chosen = candidates[0] if len(candidates) == 1 else self.random.choice(candidates)
        memory, delta = await asyncio.gather(chosen.select_memory(message), chosen.reflect_relationship(message))
        if memory:
            await self.store.add_memory(chosen.manifest.agent_id, memory, channel_id=message.channel_id)
        if delta:
            # Trust is lost at once, but gained only within the daily limit below.
            await self.store.update_relationship(chosen.manifest.agent_id,
                                                 replace(delta, trust=min(0.0, delta.trust)))
            await self.store.evolve_trait(chosen.manifest.agent_id, "warmth", delta.affinity / 5)
        await self._nudge(chosen, felt(delta) if delta else TALKED_TO)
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
            trust = delta.trust if delta else 0.0
            if trust >= 0:
                await self._build_trust(chosen, message.author_id, TRUST_PER_REPLY + trust)

    def _next_speaker(self, speakers: list[str], members: list[CharacterAgent],
                      feelings: Mapping[str, Mapping[str, float]]) -> CharacterAgent | None:
        """Pick who answers next: never the last speaker, usually someone already talking.

        feelings holds what each character feels about the last speaker. Strong liking or
        tension makes an answer likelier, and those without either still get their turn.
        """
        others = [a for a in members if a.manifest.agent_id != speakers[-1]]
        if not others:
            return None
        if len(speakers) >= 2 and self.random.random() < self.return_chance:
            previous = self.agents.get(speakers[-2])
            if previous and previous.manifest.agent_id != speakers[-1]:
                return previous
        weights = [_pull(feelings.get(a.manifest.agent_id, {})) for a in others]
        return self.random.choices(others, weights=weights, k=1)[0]

    async def initiate(self, channel_id: str, send: Send, *, turns: int = 2, pause_seconds: float = 0.0,
                       typing: Typing | None = None, cast: Collection[str] | None = None) -> int:
        """Run one short exchange in channel_id and return how many messages were posted.

        turns counts every message, including the opening one, and is capped at
        MAX_EXCHANGE_TURNS. Each reply answers the message right before it.
        cast limits the exchange to these agent ids; None means everyone.
        """
        turns = max(1, min(MAX_EXCHANGE_TURNS, turns))
        typing = typing or _no_typing
        await self._write_first_bonds()
        members = [a for a in self.agents.values() if cast is None or a.manifest.agent_id in cast]
        moods = await self._moods(a.manifest.agent_id for a in members)
        weighted = [(a, max(0.0, a.manifest.initiative) * eagerness(moods[a.manifest.agent_id])) for a in members]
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
            respondent = self._next_speaker(speakers, members, await self._feelings_toward(speakers[-1]))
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
        if turns > 1 and len(members) > 1:
            ending = GOOD_EXCHANGE if len(speakers) == turns else CUT_SHORT
            for agent_id in dict.fromkeys(speakers):
                await self._nudge(self.agents[agent_id], ending)
        return len(speakers)

    async def _reflect_between_characters(self, respondent: CharacterAgent, heard: IncomingMessage) -> None:
        """Let a character's bond with the one it just answered shift, as it does for people."""
        reflect = getattr(respondent, "reflect_relationship", None)
        if reflect is None:
            return
        delta = await reflect(heard)
        if delta:
            await self.store.update_relationship(respondent.manifest.agent_id, replace(
                delta, affinity=BETWEEN_CHARACTERS * delta.affinity, trust=BETWEEN_CHARACTERS * delta.trust,
                tension=BETWEEN_CHARACTERS * delta.tension))
            await self._nudge(respondent, felt(delta, BETWEEN_CHARACTERS))

    async def _write_first_bonds(self) -> None:
        """Give everyone their first-day feelings before anyone speaks.

        A relationship that already exists, from this run or an earlier one, is left alone.
        """
        async with self._bonds_lock:  # several people may write at the same moment
            if self._bonds_written:
                return
            with _optional("write first-day bonds"):
                for agent_id, agent in self.agents.items():
                    bonds = getattr(getattr(agent.manifest, "depth", None), "bonds", ())
                    if bonds:
                        await self.store.initialize_bonds(agent_id, bonds)
                self._bonds_written = True

    async def _feelings_toward(self, target_id: str) -> Mapping[str, Mapping[str, float]]:
        with _optional("read feelings"):
            return await self.store.feelings_toward(target_id)
        return {}

    async def _build_trust(self, agent: CharacterAgent, person_id: str, amount: float) -> None:
        with _optional("build trust"):
            await self.store.gain_trust(agent.manifest.agent_id, person_id, amount,
                                        day=self.clock().date().isoformat(), daily_limit=MAX_TRUST_PER_DAY)

    async def _nudge(self, agent: CharacterAgent, change: Mood) -> None:
        with _optional("update a mood"):
            agent_id = agent.manifest.agent_id
            await self.store.nudge_mood(agent_id, change, self._resting[agent_id], self.clock())

    async def _moods(self, agent_ids: Iterable[str]) -> dict[str, Mood]:
        """How these characters feel right now, or at rest when their moods cannot be read."""
        resting = {agent_id: self._resting[agent_id] for agent_id in agent_ids}
        with _optional("read moods"):
            return await self.store.moods(resting, self.clock())
        return resting

    def _mood_source(self, agent_id: str) -> Callable[[str, str | None], Awaitable[dict]]:
        async def mood_source(_channel_id: str, _other_id: str | None) -> dict:
            return {"your_mood": describe_mood((await self._moods([agent_id]))[agent_id])}
        return mood_source


@contextmanager
def _optional(what: str) -> Iterator[None]:
    """Moods and feelings are extras: when one fails, log it and let the conversation go on."""
    try:
        yield
    except Exception:
        log.exception("Could not %s", what)


def _calls(text: str, manifest: AgentManifest) -> bool:
    """True when text speaks to this character by name.

    Most of the Arabic names are everyday words: ghareeb means strange and nader means rare.
    An Arabic name therefore counts only where people put the name of whoever they are
    talking to: at the start, after a greeting, or after "يا".
    """
    if re.search(rf"\b{re.escape(manifest.display_name)}\b", text, re.IGNORECASE):
        return True
    name = re.escape(manifest.arabic_name)
    return re.search(rf"(?:^\W*(?:{GREETINGS}\W+)?|\bيا\s*){name}\b", text) is not None


def _pull(feelings: Mapping[str, float]) -> float:
    """How much someone with these feelings wants to answer. Never below 1, so nobody is shut out."""
    return 1.0 + PULL * max(0.0, feelings.get("affinity", 0.0), feelings.get("tension", 0.0))


def _no_typing(_agent_id: str, _channel_id: str) -> AbstractAsyncContextManager[object]:
    return nullcontext()
