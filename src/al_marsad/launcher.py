from __future__ import annotations

import argparse
import asyncio
import io
import os
import shutil
import sys
import textwrap
from collections.abc import Awaitable
from contextlib import AbstractAsyncContextManager, nullcontext
from functools import partial
from pathlib import Path

from dotenv import load_dotenv

from marsad_core.config import load_world
from marsad_core.conversation import FollowUpWindows
from marsad_core.coordinator import Coordinator
from marsad_core.models import IncomingMessage, OutgoingMessage

from .discord_gateway import DiscordSociety
from .maintenance import backup_loop, day_loop, setup_logging
from .runtime import build_runtime, plan_day


class OfflineConsole:
    """The terminal in place of Discord: talk to the characters, or watch them talk to each other."""

    channel_id = "offline"

    def __init__(self, coordinator: Coordinator, *, exchange_turns: int, sources: list[str]):
        self.coordinator = coordinator
        self.exchange_turns = exchange_turns
        # The [AI] and [script] lines wait here until a conversation is over, so they do not cut into it.
        self.sources = sources
        self.awaiting_words = False

    async def run(self) -> None:
        self.welcome()
        while True:
            try:
                text = (await asyncio.to_thread(input, "You: ")).strip()
            except EOFError:
                return
            command, _, names = text.partition(" ")
            command = command.lower()
            if command == "/quit":
                return
            if command == "/cast":
                self.show_cast()
            elif command == "/watch":
                await self.watch(names)
            elif command.startswith("/"):
                print(f"There is no {command} here. Try /cast, /watch or /quit.\n")
            elif text:
                message = IncomingMessage("observer", "Observer", text, self.channel_id)
                await self.listen(self.coordinator.handle(message, self.show, typing=self.announce))

    def welcome(self) -> None:
        pair = " ".join(list(self.coordinator.agents)[:2])
        commands = {
            "/cast": "see who lives here",
            "/watch": "let them talk to each other",
            f"/watch {pair}": "choose who talks",
            "/quit": "leave",
        }
        width = max(map(len, commands))
        print("\nAl-Marsad offline console. Say something; a name in it picks who answers.")
        for command, meaning in commands.items():
            print(f"  {command:<{width}}  {meaning}")
        print()

    def show_cast(self) -> None:
        cast = [agent.manifest for agent in self.coordinator.agents.values()]
        name_width = max(len(manifest.display_name) for manifest in cast)
        role_width = max(len(manifest.role) for manifest in cast)
        print()
        for manifest in cast:
            # Terminals disagree on how wide Arabic is, so nothing that needs a column comes after it.
            print(f"  {manifest.display_name:<{name_width}}  {manifest.role:<{role_width}}  {manifest.arabic_name}")
        print()

    async def watch(self, names: str) -> None:
        """Run one exchange, between everyone or only between the characters in names."""
        found = {name: self.find(name) for name in names.replace(",", " ").replace("،", " ").split()}
        unknown = [name for name, agent_id in found.items() if agent_id is None]
        cast = set(found.values())
        if unknown:
            print(f"Nobody here is called {' or '.join(unknown)}. Type /cast to see who is.\n")
        elif len(cast) == 1:
            name = self.coordinator.agents[cast.pop()].manifest.display_name
            print(f"Who should {name} talk to? Add at least one more name.\n")
        else:
            await self.listen(self.coordinator.initiate(
                self.channel_id, self.show, turns=self.exchange_turns, typing=self.announce, cast=cast or None))

    def find(self, name: str) -> str | None:
        """Look a character up by English name in any case, or by Arabic name."""
        for agent_id, agent in self.coordinator.agents.items():
            if name.lower() in (agent_id, agent.manifest.display_name.lower(), agent.manifest.arabic_name):
                return agent_id
        return None

    async def listen(self, conversation: Awaitable[object]) -> None:
        """Follow a conversation to its end, then say where its lines came from."""
        await conversation
        if self.awaiting_words:  # the last one had nothing new to say
            print("  ...")
        self.awaiting_words = False
        print()
        for source in dict.fromkeys(self.sources):
            print(source)
        print()
        self.sources.clear()

    def announce(self, agent_id: str, _channel_id: str) -> AbstractAsyncContextManager[None]:
        """Name the speaker before the words are ready; a local model can need half a minute for them."""
        manifest = self.coordinator.agents[agent_id].manifest
        print(f"\n{manifest.display_name} — {manifest.arabic_name}")
        self.awaiting_words = True
        return nullcontext()

    async def show(self, message: OutgoingMessage) -> None:
        width = max(20, min(90, shutil.get_terminal_size().columns - 1))
        for line in message.content.splitlines():
            print(textwrap.fill(line, width, initial_indent="  ", subsequent_indent="  "))
        self.awaiting_words = False


async def offline(config_path: Path) -> None:
    config = load_world(config_path, Path(os.environ["MARSAD_DATABASE"]) if os.getenv("MARSAD_DATABASE") else None)
    sources: list[str] = []
    coordinator, _ = await build_runtime(config, report_provider=True, report=sources.append)
    days = asyncio.create_task(day_loop(partial(plan_day, coordinator), config.timezone))
    try:
        await OfflineConsole(coordinator, exchange_turns=config.bot_exchange_turns, sources=sources).run()
    finally:
        days.cancel()


def prepare_terminal() -> None:
    """Let Arabic through, and show every line as soon as it is printed.

    Git Bash gives Python a cp1252 pipe in place of a terminal. Printing an Arabic name
    there would crash, typed Arabic would arrive garbled, and lines would wait in a buffer.
    """
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper):  # some tools put an object of their own here
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


async def run(config_path: Path, use_offline: bool) -> None:
    prepare_terminal()
    if use_offline:
        await offline(config_path)
        return
    config = load_world(config_path, Path(os.environ["MARSAD_DATABASE"]) if os.getenv("MARSAD_DATABASE") else None)
    setup_logging(config.database.parent / "al_marsad.log")
    coordinator, store = await build_runtime(config, report_provider=True)
    chores = [
        asyncio.create_task(backup_loop(store, config.database.parent / "backups", keep=config.backup_keep)),
        asyncio.create_task(day_loop(partial(plan_day, coordinator), config.timezone)),
    ]
    try:
        await _run_society(coordinator, config)
    finally:
        for chore in chores:
            chore.cancel()


async def _run_society(coordinator, config) -> None:
    await DiscordSociety(
        coordinator,
        tick_seconds=config.tick_seconds,
        initiation_chance=config.initiation_chance,
        follow_ups=FollowUpWindows(seconds=config.follow_up_seconds, max_turns=config.follow_up_turns),
        exchange_turns=config.bot_exchange_turns,
        exchange_pause_seconds=config.bot_exchange_pause_seconds,
        quiet_hours=config.quiet_hours,
        timezone=config.timezone,
    ).run()


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run all Al-Marsad characters")
    parser.add_argument("--config", type=Path, default=Path("config/world.toml"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.config, args.offline))


if __name__ == "__main__":
    main()

