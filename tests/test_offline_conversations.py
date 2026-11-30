from pathlib import Path
from unittest.mock import AsyncMock

from al_marsad.runtime import build_runtime
from marsad_core.config import load_world
from marsad_core.models import IncomingMessage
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
    for agent_id, agent in coordinator.agents.items():
        await coordinator.handle(
            IncomingMessage("visitor", "Visitor", marker, "observatory", recipient_id=agent_id),
            send,
        )
    replies = [call.args[0].content for call in send.await_args_list]
    assert len(set(replies)) == len(coordinator.agents)
    assert all(marker not in content for content in replies)
