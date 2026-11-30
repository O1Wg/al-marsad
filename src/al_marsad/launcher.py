from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

from marsad_core.config import load_world
from marsad_core.conversation import FollowUpWindows
from marsad_core.models import IncomingMessage, OutgoingMessage

from .discord_gateway import DiscordSociety
from .maintenance import backup_loop, setup_logging
from .runtime import build_runtime


async def offline(config_path: Path) -> None:
    config = load_world(config_path, Path(os.environ["MARSAD_DATABASE"]) if os.getenv("MARSAD_DATABASE") else None)
    coordinator, _ = await build_runtime(config, report_provider=True)

    async def display(message: OutgoingMessage) -> None:
        name = coordinator.agents[message.agent_id].manifest.display_name
        print(f"{name}: {message.content}")

    print("Al-Marsad offline console. Type /quit to leave; prefix a name to address one character.")
    while True:
        text = await asyncio.to_thread(input, "You: ")
        if text.strip() == "/quit":
            return
        await coordinator.handle(IncomingMessage("observer", "Observer", text, "offline"), display)


async def run(config_path: Path, use_offline: bool) -> None:
    config = load_world(config_path, Path(os.environ["MARSAD_DATABASE"]) if os.getenv("MARSAD_DATABASE") else None)
    if use_offline:
        await offline(config_path)
        return
    setup_logging(config.database.parent / "al_marsad.log")
    coordinator, store = await build_runtime(config, report_provider=True)
    backups = asyncio.create_task(
        backup_loop(store, config.database.parent / "backups", keep=config.backup_keep)
    )
    try:
        await _run_society(coordinator, config)
    finally:
        backups.cancel()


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

