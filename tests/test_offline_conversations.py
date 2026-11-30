from pathlib import Path
from unittest.mock import AsyncMock

from al_marsad.runtime import build_runtime
from marsad_core.config import load_world
from marsad_core.models import IncomingMessage, Memory
from marsad_core.provider import OllamaProvider


async def test_offline_characters_do_not_post_prompt_or_quote_input(tmp_path, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "generate", AsyncMock(side_effect=ConnectionError))
    config_path = Path(__file__).resolve().parents[1] / "config" / "world.toml"
    coordinator, _ = await build_runtime(load_world(config_path, tmp_path / "world.db"))
    coordinator.random.seed(1)
    send = AsyncMock()

    await coordinator.initiate("observatory", send)

    opener, reply = (call.args[0] for call in send.await_args_list)
    assert opener.agent_id != reply.agent_id
    assert opener.content.endswith("?")
    assert "low-pressure conversation" not in opener.content
    assert "low-pressure conversation" not in reply.content
    assert opener.content not in reply.content

    marker = "MESSAGE: this exact text should not show up in a reply"
    send.reset_mock()
    for agent_id in coordinator.agents:
        await coordinator.handle(
            IncomingMessage("visitor", "Visitor", marker, "observatory", recipient_id=agent_id),
            send,
        )
    replies = [call.args[0].content for call in send.await_args_list]
    assert len(set(replies)) == len(coordinator.agents)
    assert all(marker not in content for content in replies)


async def test_generated_replies_use_channel_context(tmp_path, monkeypatch, capsys):
    generate = AsyncMock(return_value="I saw it too, from the map room.")
    monkeypatch.setattr(OllamaProvider, "generate", generate)
    monkeypatch.setattr(OllamaProvider, "installed_models", AsyncMock(return_value={"llama3.2:3b"}))
    monkeypatch.setenv("MARSAD_OLLAMA_MODEL", "llama3.2:3b")
    config_path = Path(__file__).resolve().parents[1] / "config" / "world.toml"
    coordinator, store = await build_runtime(load_world(config_path, tmp_path / "world.db"), report_provider=True)
    assert "llama3.2:3b is installed" in capsys.readouterr().out
    await store.add_memory("dalil", Memory("private detail", 0.8), channel_id="dm")
    await store.add_memory("dalil", Memory("the observatory's old telescope", 0.8), channel_id="observatory")
    await store.add_message(IncomingMessage("visitor", "Visitor", "The comet was bright.", "observatory"))
    agent = coordinator.agents["dalil"]
    reply = await agent.respond(IncomingMessage("visitor", "Visitor", "Did you see it?", "observatory"))
    prompt = generate.await_args.kwargs["prompt"]
    assert reply.content == generate.return_value
    assert "The comet was bright." in prompt
    assert "Did you see it?" in prompt
    assert "old telescope" in prompt
    assert "private detail" not in prompt

    await agent.initiate("observatory")
    prompt = generate.await_args.kwargs["prompt"]
    assert "recent_fictional_activities" in prompt
    assert "The comet was bright." in prompt
    assert "private detail" not in prompt
