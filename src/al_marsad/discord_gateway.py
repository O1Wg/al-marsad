from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from marsad_core.conversation import FollowUpWindows
from marsad_core.coordinator import Coordinator
from marsad_core.models import IncomingMessage, OutgoingMessage

from .maintenance import in_quiet_hours

log = logging.getLogger("al_marsad")

ONLINE_SYMBOLS = {
    "dalil": "[+N+]",
    "takwin": "[<*>]",
    "ghareeb": "[>--]",
    "layan": "[<3]",
    "burhan": "[(?)]",
}


@dataclass(slots=True)
class BotBinding:
    agent_id: str
    client: discord.Client
    token: str


class DiscordSociety:
    def __init__(self, coordinator: Coordinator, *, tick_seconds: int = 60,
                 initiation_chance: float = 0.08, follow_ups: FollowUpWindows | None = None,
                 exchange_turns: int = 4, exchange_pause_seconds: float = 4.0,
                 quiet_hours: tuple[int, int] | None = None, timezone: str = "UTC"):
        self.coordinator = coordinator
        self.quiet_hours = quiet_hours
        self.timezone = ZoneInfo(timezone)
        self.tick_seconds = max(10, tick_seconds)
        self.initiation_chance = max(0.0, min(1.0, initiation_chance))
        self.social_channel_id = os.getenv("MARSAD_SOCIAL_CHANNEL_ID")
        self.follow_ups = follow_ups or FollowUpWindows()
        self.exchange_turns = exchange_turns
        self.exchange_pause_seconds = max(0.0, exchange_pause_seconds)
        self.bindings: dict[str, BotBinding] = {}
        self.bot_user_ids: dict[int, str] = {}
        for agent in coordinator.agents.values():
            manifest = agent.manifest
            token = os.getenv(manifest.token_env)
            if not token:
                continue
            intents = discord.Intents.default()
            intents.message_content = True
            client = discord.Client(intents=intents)
            binding = BotBinding(manifest.agent_id, client, token)
            self.bindings[manifest.agent_id] = binding
            self._register(binding)

    def _register(self, binding: BotBinding) -> None:
        @binding.client.event
        async def on_ready() -> None:
            if binding.client.user:
                self.bot_user_ids[binding.client.user.id] = binding.agent_id
                print(f"{self._symbol(binding.agent_id)} {binding.agent_id} online as {binding.client.user}")

        @binding.client.event
        async def on_message(message: discord.Message) -> None:
            await self.on_discord_message(binding, message)

    def _symbol(self, agent_id: str) -> str:
        depth = getattr(self.coordinator.agents[agent_id].manifest, "depth", None)
        return (depth.symbol if depth else "") or ONLINE_SYMBOLS.get(agent_id, "[+]")

    def _addresses_no_one(self, message: discord.Message, bot_user: discord.abc.User) -> bool:
        """True when a server message has no mentions and is not a reply to someone else."""
        if message.mentions or message.role_mentions or message.mention_everyone:
            return False
        reference = getattr(message, "reference", None)
        replied_to = getattr(reference, "resolved", None) if reference else None
        author = getattr(replied_to, "author", None)
        return author is None or author.id == bot_user.id

    async def on_discord_message(self, binding: BotBinding, message: discord.Message) -> None:
        bot_user = binding.client.user
        # Characters never answer bot messages here. Character-to-character talk runs
        # only through the coordinator's capped exchange in the social channel.
        if not bot_user or message.author.bot:
            return
        agent_id = binding.agent_id
        direct = message.guild is None
        mentioned = bot_user in message.mentions
        channel_id = str(message.channel.id)
        user_id = str(message.author.id)
        tracks_follow_ups = not direct
        if not direct and not mentioned:
            if not tracks_follow_ups or not self._addresses_no_one(message, bot_user):
                return
            if not self.follow_ups.claim(channel_id, user_id, agent_id):
                return
            print(f"[~] {agent_id}: answering a follow-up from {message.author.display_name} "
                  "without a mention")
        elif tracks_follow_ups:
            other_bots = [user for user in message.mentions
                          if user.id in self.bot_user_ids and user.id != bot_user.id]
            if other_bots:
                self.follow_ups.close(channel_id, user_id)
            else:
                self.follow_ups.open(channel_id, user_id, agent_id)
        incoming = IncomingMessage(
            author_id=user_id,
            author_name=message.author.display_name,
            content=message.clean_content,
            channel_id=channel_id,
            guild_id=str(message.guild.id) if message.guild else None,
            recipient_id=agent_id,
            message_id=str(message.id),
        )

        async def send(outgoing: OutgoingMessage) -> None:
            await self.send(outgoing)
            if tracks_follow_ups:
                self.follow_ups.touch(channel_id, user_id, outgoing.agent_id)

        try:
            await self.coordinator.handle(
                incoming, send, typing=lambda _agent_id, _channel_id: self._typing_in(message.channel)
            )
        except Exception:  # one bad message must not take a character offline
            log.exception("%s failed to answer a message", agent_id)

    def _channel_for(self, agent_id: str, channel_id: str):
        sender = self.bindings.get(agent_id)
        return sender.client.get_channel(int(channel_id)) if sender else None

    @asynccontextmanager
    async def _typing_in(self, channel) -> AsyncIterator[None]:
        """Show "is typing..." while a reply is generated; never let it block the reply."""
        indicator = channel.typing() if channel is not None and hasattr(channel, "typing") else None
        try:
            if indicator is not None:
                await indicator.__aenter__()
        except (discord.HTTPException, OSError):
            indicator = None
        try:
            yield
        finally:
            if indicator is not None:
                with suppress(discord.HTTPException, OSError):
                    await indicator.__aexit__(None, None, None)

    def typing(self, agent_id: str, channel_id: str):
        return self._typing_in(self._channel_for(agent_id, channel_id))

    async def send(self, outgoing: OutgoingMessage) -> None:
        channel = self._channel_for(outgoing.agent_id, outgoing.channel_id)
        if not channel or not hasattr(channel, "send"):
            return
        reference = None
        if outgoing.reply_to_id:
            # Post as a Discord reply; if the original was deleted, post normally.
            reference = discord.MessageReference(message_id=int(outgoing.reply_to_id),
                                                 channel_id=int(outgoing.channel_id),
                                                 fail_if_not_exists=False)
        await channel.send(outgoing.content, reference=reference,
                           allowed_mentions=discord.AllowedMentions.none())

    def _social_cast(self) -> set[str]:
        """Characters who are online and may write in the social channel right now.

        Everyone else must stay out of an exchange: their lines would be remembered
        and answered without ever appearing in Discord.
        """
        cast = set()
        for agent_id, binding in self.bindings.items():
            if binding.client.is_closed() or not binding.client.is_ready():
                continue
            channel = self._channel_for(agent_id, self.social_channel_id)
            guild = getattr(channel, "guild", None)
            allowed = channel.permissions_for(guild.me) if guild else None
            if channel is not None and (allowed is None or (allowed.view_channel and allowed.send_messages)):
                cast.add(agent_id)
        return cast

    async def _autonomous_loop(self) -> None:
        if not self.social_channel_id:
            return
        # Runs while anyone is online, so one rejected token does not silence the others.
        while any(not binding.client.is_closed() for binding in self.bindings.values()):
            await asyncio.sleep(self.tick_seconds)
            if in_quiet_hours(datetime.now(self.timezone), self.quiet_hours):
                continue
            try:
                cast = self._social_cast()
                if not cast or self.coordinator.random.random() >= self.initiation_chance:
                    continue
                posted = await self.coordinator.initiate(
                    self.social_channel_id, self.send,
                    turns=self.exchange_turns, pause_seconds=self.exchange_pause_seconds,
                    typing=self.typing, cast=cast,
                )
            except Exception:  # keep the loop alive after a failed exchange
                log.exception("Social channel exchange failed")
                continue
            if posted:
                print(f"[~] Social channel exchange finished after {posted} messages")

    async def _start_bot(self, binding: BotBinding) -> None:
        try:
            async with binding.client:
                await binding.client.start(binding.token)
        except discord.LoginFailure:
            token_env = self.coordinator.agents[binding.agent_id].manifest.token_env
            print(f"[!] {binding.agent_id}: Discord rejected the bot token. "
                  f"Update {token_env} and restart.", file=sys.stderr)
        except discord.PrivilegedIntentsRequired:
            print(f"[!] {binding.agent_id}: Enable Message Content Intent in the "
                  "Discord Developer Portal and restart.", file=sys.stderr)
        except Exception:  # one character's trouble must not take the others offline
            log.exception("%s went offline", binding.agent_id)

    async def run(self) -> None:
        if not self.bindings:
            raise RuntimeError("No Discord tokens configured; use --offline or set character token variables")
        absent = [agent.manifest.display_name for agent in self.coordinator.agents.values()
                  if agent.manifest.agent_id not in self.bindings]
        if absent:
            print(f"[ ] Not on Discord yet, no token in .env: {', '.join(absent)}")
        society_task = asyncio.create_task(self._autonomous_loop())
        bot_tasks = [asyncio.create_task(self._start_bot(binding)) for binding in self.bindings.values()]
        try:
            await asyncio.gather(*bot_tasks)
        finally:
            society_task.cancel()
            for task in bot_tasks:
                task.cancel()
            await asyncio.gather(*bot_tasks, return_exceptions=True)
            with suppress(asyncio.CancelledError):
                await society_task

