import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

import al_marsad.discord_gateway as gateway
from al_marsad.discord_gateway import BotBinding, DiscordSociety
from al_marsad.runtime import build_runtime
from marsad_core.config import load_world
from marsad_core.coordinator import MAX_EXCHANGE_TURNS, Coordinator
from marsad_core.models import OutgoingMessage, RelationshipDelta
from marsad_core.provider import OllamaProvider
from marsad_core.store import Store

CONFIG = Path(__file__).resolve().parents[1] / "config" / "world.toml"


class FakeAgent:
    """A character whose lines name who they answered, so tests can follow the thread."""

    def __init__(self, agent_id, *, script=None):
        self.manifest = SimpleNamespace(agent_id=agent_id, display_name=agent_id.title(), initiative=0.5)
        self.script = script
        self.calls = []

    async def initiate(self, channel_id):
        return OutgoingMessage(self.manifest.agent_id, f"{self.manifest.agent_id} opens", channel_id)

    async def continue_exchange(self, message, *, final=False):
        self.calls.append((message.author_id, message.content, final))
        text = self.script.pop(0) if self.script else f"{self.manifest.agent_id} answers {message.content!r}"
        return OutgoingMessage(self.manifest.agent_id, text, message.channel_id)


async def run_exchange(tmp_path, agents, turns, seed=3):
    store = Store(tmp_path / "x.db")
    await store.initialize()
    coordinator = Coordinator(agents, store, seed=seed)
    send = AsyncMock()
    posted = await coordinator.initiate("observatory", send, turns=turns)
    return posted, [call.args[0] for call in send.await_args_list], store


async def test_each_reply_answers_the_previous_line_and_speakers_alternate(tmp_path):
    agents = [FakeAgent(name) for name in ("dalil", "takwin", "layan", "burhan")]
    posted, sent, store = await run_exchange(tmp_path, agents, turns=5)
    assert posted == len(sent) == 5
    for before, after in zip(sent, sent[1:]):
        assert before.agent_id != after.agent_id
        assert after.content == f"{after.agent_id} answers {before.content!r}"
    finals = [final for agent in agents for (_, _, final) in agent.calls]
    assert finals.count(True) == 1
    assert all(m.channel_id == "observatory" for m in sent)
    history = await store.visible_history("ghareeb", "observatory", 10)
    assert [row["content"] for row in history] == [m.content for m in sent]


async def test_turns_are_capped(tmp_path):
    agents = [FakeAgent("dalil"), FakeAgent("layan")]
    posted, _, _ = await run_exchange(tmp_path, agents, turns=50)
    assert posted == MAX_EXCHANGE_TURNS
    posted, _, _ = await run_exchange(tmp_path, agents, turns=2)
    assert posted == 2


async def test_exchange_stops_on_empty_or_repeated_lines(tmp_path):
    agents = [FakeAgent("dalil", script=["same line", "same line"]),
              FakeAgent("layan", script=["same line", "same line"])]
    posted, sent, _ = await run_exchange(tmp_path, agents, turns=6)
    assert posted == 2 and sent[-1].content == "same line"
    agents = [FakeAgent("dalil", script=["", ""]), FakeAgent("layan", script=["", ""])]
    posted, _, _ = await run_exchange(tmp_path, agents, turns=6)
    assert posted == 1


async def test_offline_exchange_stays_in_character_without_leaking_prompts(tmp_path, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "generate", AsyncMock(side_effect=ConnectionError))
    coordinator, _ = await build_runtime(load_world(CONFIG, tmp_path / "world.db"))
    for seed in range(5):
        coordinator.random.seed(seed)
        send = AsyncMock()
        posted = await coordinator.initiate("observatory", send, turns=4)
        sent = [call.args[0] for call in send.await_args_list]
        assert posted == len(sent) >= 2
        assert all(a.agent_id != b.agent_id for a, b in zip(sent, sent[1:]))
        assert len({m.content for m in sent}) == len(sent)
        assert not any("latest_message" in m.content or "Conversation data" in m.content for m in sent)


async def test_generated_reply_sees_the_previous_character_line(tmp_path, monkeypatch):
    lines = iter(["The dome light flickered at dusk.", "Flickered how, steadily or at random?",
                  "At random, which is why I doubt the wiring."])
    generate = AsyncMock(side_effect=lambda **_: next(lines))
    monkeypatch.setattr(OllamaProvider, "generate", generate)
    coordinator, _ = await build_runtime(load_world(CONFIG, tmp_path / "world.db"))
    send = AsyncMock()
    assert await coordinator.initiate("observatory", send, turns=3) == 3
    prompts = [call.kwargs["prompt"] for call in generate.await_args_list]
    assert "The dome light flickered at dusk." in prompts[1].split("latest_message", 2)[-1]
    assert "Flickered how" in prompts[2]
    assert "last message of the exchange" in prompts[2]
    assert "last message of the exchange" not in prompts[1]


class FakeClient:
    def __init__(self):
        self.closed = False
        self.channel = SimpleNamespace(sent=[])

        async def channel_send(content, **kwargs):
            self.channel.sent.append((content, kwargs))
        self.channel.send = channel_send

    def is_closed(self):
        return self.closed

    def is_ready(self):
        return True

    def get_channel(self, channel_id):
        return self.channel


async def test_autonomous_exchanges_use_only_the_social_channel(monkeypatch):
    coordinator = SimpleNamespace(agents={}, random=SimpleNamespace(random=lambda: 0.0),
                                  initiate=AsyncMock(return_value=4))
    monkeypatch.delenv("MARSAD_SOCIAL_CHANNEL_ID", raising=False)
    society = DiscordSociety(coordinator, exchange_turns=5, exchange_pause_seconds=2)
    client = FakeClient()
    society.bindings["dalil"] = BotBinding("dalil", client, "unused")
    await asyncio.wait_for(society._autonomous_loop(), 1)
    coordinator.initiate.assert_not_awaited()

    monkeypatch.setenv("MARSAD_SOCIAL_CHANNEL_ID", "777")
    society = DiscordSociety(coordinator, exchange_turns=5, exchange_pause_seconds=2)
    society.bindings["dalil"] = BotBinding("dalil", client, "unused")

    async def exchange_then_shut_down(*_args, **_kwargs):
        client.closed = True
        return 4

    async def no_wait(_seconds):
        return None
    coordinator.initiate.side_effect = exchange_then_shut_down
    monkeypatch.setattr(gateway.asyncio, "sleep", no_wait)
    await asyncio.wait_for(society._autonomous_loop(), 1)
    coordinator.initiate.assert_awaited_once()
    args, kwargs = coordinator.initiate.await_args
    assert args[0] == "777"
    assert kwargs["turns"] == 5 and kwargs["pause_seconds"] == 2
    assert kwargs["typing"] == society.typing


async def test_posts_never_ping_anyone():
    society = DiscordSociety(SimpleNamespace(agents={}))
    client = FakeClient()
    society.bindings["dalil"] = BotBinding("dalil", client, "unused")
    await society.send(OutgoingMessage("dalil", "hello <@102>", "777"))
    (_, kwargs), = client.channel.sent
    mentions = kwargs["allowed_mentions"]
    assert isinstance(mentions, discord.AllowedMentions)
    assert not mentions.users and not mentions.roles and not mentions.everyone


async def test_characters_react_to_the_line_they_heard_not_their_own(tmp_path):
    class Listener(FakeAgent):
        async def reflect_relationship(self, message):
            return RelationshipDelta(message.author_id, affinity=0.02)

    _, _, store = await run_exchange(tmp_path, [Listener("dalil"), Listener("layan")], turns=4)
    assert set(await store.relationships("dalil")) == {"layan"}
    assert set(await store.relationships("layan")) == {"dalil"}


async def test_exchange_can_be_limited_to_a_cast(tmp_path):
    store = Store(tmp_path / "x.db")
    await store.initialize()
    agents = [FakeAgent(name) for name in ("dalil", "takwin", "layan", "burhan")]
    for seed in range(6):
        send = AsyncMock()
        await Coordinator(agents, store, seed=seed).initiate("observatory", send, turns=6, cast={"layan", "burhan"})
        assert {call.args[0].agent_id for call in send.await_args_list} == {"layan", "burhan"}
