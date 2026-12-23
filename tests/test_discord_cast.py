"""A bigger cast on Discord: some characters have no bot yet, and some bots may be down."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import al_marsad.discord_gateway as gateway
from al_marsad.discord_gateway import BotBinding, DiscordSociety
from marsad_core.depth import Depth


class FakeClient:
    def __init__(self, *, ready=True, closed=False, channel="open"):
        self.ready, self.closed = ready, closed
        allowed = SimpleNamespace(view_channel=True, send_messages=channel == "open")
        self.channel = None if channel is None else SimpleNamespace(
            guild=SimpleNamespace(me="bot"), permissions_for=lambda _member: allowed)

    def is_ready(self):
        return self.ready

    def is_closed(self):
        return self.closed

    def get_channel(self, _channel_id):
        return self.channel


def make_society(monkeypatch, clients, agents=()):
    monkeypatch.setenv("MARSAD_SOCIAL_CHANNEL_ID", "777")
    coordinator = SimpleNamespace(
        agents={manifest.agent_id: SimpleNamespace(manifest=manifest) for manifest in agents},
        random=SimpleNamespace(random=lambda: 0.0), initiate=AsyncMock(return_value=2))
    society = DiscordSociety(coordinator)
    for agent_id, client in clients.items():
        society.bindings[agent_id] = BotBinding(agent_id, client, "unused")
    return society


def manifest(agent_id, symbol=""):
    return SimpleNamespace(agent_id=agent_id, display_name=agent_id.title(),
                           token_env=f"{agent_id.upper()}_DISCORD_TOKEN", depth=Depth(symbol=symbol))


async def test_only_characters_who_can_post_join_an_exchange(monkeypatch):
    clients = {
        "dalil": FakeClient(), "layan": FakeClient(),
        "burhan": FakeClient(closed=True), "takwin": FakeClient(ready=False),
        "nader": FakeClient(channel=None), "hissa": FakeClient(channel="read only"),
    }
    society = make_society(monkeypatch, clients)

    async def talk_then_shut_down(*_args, **_kwargs):
        for client in clients.values():
            client.closed = True
        return 2

    async def no_wait(_seconds):
        return None
    society.coordinator.initiate.side_effect = talk_then_shut_down
    monkeypatch.setattr(gateway.asyncio, "sleep", no_wait)
    # Burhan's bot is closed from the start, as after a rejected token; the others still talk.
    await asyncio.wait_for(society._autonomous_loop(), 1)
    society.coordinator.initiate.assert_awaited_once()
    assert society.coordinator.initiate.await_args.kwargs["cast"] == {"dalil", "layan"}


async def test_startup_names_characters_without_a_bot_and_survives_a_crash(monkeypatch, capsys):
    class CrashingClient(FakeClient):
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_details):
            self.closed = True

        async def start(self, _token):
            raise OSError("no network")

    society = make_society(monkeypatch, {"dalil": CrashingClient()}, [manifest("dalil"), manifest("nader")])
    await asyncio.wait_for(society.run(), 1)
    out = capsys.readouterr().out
    assert "no token in .env: Nader" in out and "Dalil" not in out


async def test_online_symbol_comes_from_the_depth_file(monkeypatch):
    society = make_society(monkeypatch, {}, [manifest("nader", "[:P]"), manifest("dalil"), manifest("someone")])
    assert society._symbol("nader") == "[:P]"
    assert society._symbol("dalil") == "[+N+]"
    assert society._symbol("someone") == "[+]"
