import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from al_marsad.discord_gateway import BotBinding, DiscordSociety
from marsad_core.coordinator import Coordinator
from marsad_core.models import IncomingMessage, OutgoingMessage
from marsad_core.provider import FallbackProvider, RuleBasedProvider
from marsad_core.store import Store


# ---------------- which provider produced each reply ----------------

class FakeOllama:
    default_model = "llama3.2:3b"

    def __init__(self, result):
        self.result = result

    async def generate(self, *, system, prompt, model=""):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


async def generate_with(result, model=""):
    lines = []
    provider = FallbackProvider(FakeOllama(result), RuleBasedProvider(1, agent_id="dalil"),
                                label="Dalil", report=lines.append)
    text = await provider.generate(system="s", prompt="p", model=model)
    return text, lines


async def test_every_generated_reply_is_tagged_ai():
    text, lines = await generate_with("From the map room.")
    assert text == "From the map room."
    assert lines == ["[AI] Dalil: generated with llama3.2:3b"]
    _, lines = await generate_with("Again.", model="qwen2.5:7b")
    assert lines == ["[AI] Dalil: generated with qwen2.5:7b"]


async def test_every_scripted_reply_is_tagged_with_the_reason():
    cases = {
        "": "Ollama returned an empty reply",
        ConnectionRefusedError(): "Ollama is unreachable",
        urllib.error.URLError(TimeoutError()): "Ollama timed out",
        TimeoutError(): "Ollama timed out",
        KeyError("response"): "Ollama sent an unreadable response",
    }
    for result, reason in cases.items():
        text, lines = await generate_with(result)
        assert text and "Conversation data" not in text
        assert lines == [f"[script] Dalil: scripted line because {reason}"]


async def test_repeated_fallbacks_are_reported_each_time():
    lines = []
    provider = FallbackProvider(FakeOllama(ConnectionRefusedError()), RuleBasedProvider(1, agent_id="dalil"),
                                label="Dalil", report=lines.append)
    for _ in range(3):
        await provider.generate(system="s", prompt="p")
    assert len(lines) == 3 and all(line.startswith("[script] Dalil") for line in lines)


# ---------------- typing indicator and Discord replies ----------------

class FakeTyping:
    def __init__(self, channel, fail):
        self.channel, self.fail = channel, fail

    async def __aenter__(self):
        if self.fail:
            raise discord.HTTPException(SimpleNamespace(status=403, reason="Forbidden"), "no typing")
        self.channel.events.append("typing on")

    async def __aexit__(self, *_):
        self.channel.events.append("typing off")


class FakeChannel:
    def __init__(self, channel_id=10, typing_fails=False):
        self.id = channel_id
        self.events = []
        self.sent = []
        self.typing_fails = typing_fails

    def typing(self):
        return FakeTyping(self, self.typing_fails)

    async def send(self, content, **kwargs):
        self.events.append(f"send {content}")
        self.sent.append((content, kwargs))


def society_with(channel, coordinator):
    society = DiscordSociety(SimpleNamespace(agents={}))  # no real bot tokens
    society.coordinator = coordinator
    user = SimpleNamespace(id=101, bot=True, display_name="Dalil")
    client = SimpleNamespace(user=user, get_channel=lambda _id: channel)
    society.bindings["dalil"] = BotBinding("dalil", client, "unused")
    society.bot_user_ids[101] = "dalil"
    return society, user


def mention(channel, bot_user):
    human = SimpleNamespace(id=1, bot=False, display_name="Ahmed")
    return SimpleNamespace(id=4242, author=human, content="hi", clean_content="hi", channel=channel,
                           guild=SimpleNamespace(id=900), mentions=[bot_user], role_mentions=[],
                           mention_everyone=False, reference=None)


class SlowAgent:
    """Stands in for a character whose reply takes a while to generate."""

    def __init__(self, channel):
        self.channel = channel
        self.manifest = SimpleNamespace(agent_id="dalil", display_name="Dalil", initiative=0.5)

    async def select_memory(self, _message):
        return None

    async def reflect_relationship(self, _message):
        return None

    async def respond(self, message):
        self.channel.events.append("generating")
        return OutgoingMessage("dalil", "Hello there.", message.channel_id, message.message_id)

    async def initiate(self, channel_id):
        self.channel.events.append("generating")
        return OutgoingMessage("dalil", "Anyone up?", channel_id)


async def make_coordinator(tmp_path, channel):
    store = Store(tmp_path / "t.db")
    await store.initialize()
    return Coordinator([SlowAgent(channel)], store, seed=1)


async def test_typing_shows_while_generating_and_reply_points_at_the_message(tmp_path):
    channel = FakeChannel()
    society, bot_user = society_with(channel, await make_coordinator(tmp_path, channel))
    await society.on_discord_message(society.bindings["dalil"], mention(channel, bot_user))
    assert channel.events == ["typing on", "generating", "typing off", "send Hello there."]
    (_, kwargs), = channel.sent
    assert kwargs["reference"].message_id == 4242
    assert kwargs["reference"].fail_if_not_exists is False
    assert not kwargs["allowed_mentions"].users


async def test_reply_still_arrives_when_typing_is_not_allowed(tmp_path):
    channel = FakeChannel(typing_fails=True)
    society, bot_user = society_with(channel, await make_coordinator(tmp_path, channel))
    await society.on_discord_message(society.bindings["dalil"], mention(channel, bot_user))
    assert channel.events == ["generating", "send Hello there."]


async def test_scheduled_posts_show_typing_and_are_not_replies(tmp_path):
    channel = FakeChannel(777)
    coordinator = await make_coordinator(tmp_path, channel)
    society, _ = society_with(channel, coordinator)
    assert await coordinator.initiate("777", society.send, turns=1, typing=society.typing) == 1
    assert channel.events == ["typing on", "generating", "typing off", "send Anyone up?"]
    assert channel.sent[0][1]["reference"] is None


async def test_coordinator_works_without_a_typing_hook(tmp_path):
    channel = FakeChannel()
    coordinator = await make_coordinator(tmp_path, channel)
    send = AsyncMock()
    await coordinator.handle(IncomingMessage("human", "Human", "hi", "dm", recipient_id="dalil"), send)
    send.assert_awaited_once()
