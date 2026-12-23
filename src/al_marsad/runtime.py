from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from marsad_core.agent import StandardAgent
from marsad_core.config import WorldConfig, load_manifest
from marsad_core.coordinator import Coordinator
from marsad_core.provider import FallbackProvider, OllamaProvider, RuleBasedProvider
from marsad_core.store import Store
from marsad_core.story import plan_activity

log = logging.getLogger("al_marsad")

# A story counts its days from the first one, so planning reads every recorded day.
ALL_DAYS = 100_000


async def build_runtime(config: WorldConfig, *, report_provider: bool = False,
                        report: Callable[[str], None] = print) -> tuple[Coordinator, Store]:
    """Load the characters and plan their day. report gets the [AI] or [script] line behind each reply."""
    store = Store(config.database)
    await store.initialize()
    ollama = OllamaProvider(
        os.getenv("MARSAD_OLLAMA_URL", "http://127.0.0.1:11434"),
        os.getenv("MARSAD_OLLAMA_MODEL", "llama3.2:3b"),
    )
    agents = []
    models = set()
    for root in config.agent_roots:
        manifest = load_manifest(root, config.root / "characters")
        models.add(manifest.model or ollama.default_model)
        depth = manifest.depth
        scripted = RuleBasedProvider(agent_id=manifest.agent_id, openers=depth.openers, replies=depth.replies,
                                     openers_ar=depth.openers_ar, replies_ar=depth.replies_ar)
        provider = FallbackProvider(ollama, scripted, label=manifest.display_name, report=report)
        agents.append(StandardAgent(manifest, provider, store, context_limit=config.max_context_messages,
                                    memory_limit=config.max_memories))
    if report_provider:
        try:
            installed = await ollama.installed_models()
        except (OSError, ValueError, KeyError, TypeError):
            print("[AI] Ollama unavailable. Start Ollama to enable generated replies; scripted fallback is available.")
        else:
            for model in sorted(models):
                if model in installed or f"{model}:latest" in installed:
                    print(f"[AI] Ollama is reachable and {model} is installed.")
                else:
                    print(f"[AI] Model {model} is missing. Run: ollama pull {model}")
    for agent in agents:
        await store.initialize_traits(agent.manifest.agent_id, agent.manifest.baseline_traits)
    coordinator = Coordinator(agents, store, clock=lambda: datetime.now(ZoneInfo(config.timezone)))
    await plan_day(coordinator, datetime.now(ZoneInfo(config.timezone)))
    return coordinator, store


async def plan_day(coordinator: Coordinator, now: datetime) -> None:
    """Give every character something to do on the day of now.

    A day that is already recorded stays as it is, so planning the same day again is harmless.
    """
    start = now.replace(hour=9 + now.toordinal() % 8, minute=0, second=0, microsecond=0)
    for agent_id, agent in coordinator.agents.items():
        try:
            earlier = await coordinator.store.activities(agent_id, limit=ALL_DAYS)
            await coordinator.store.ensure_daily_activity(
                agent_id,
                plan_activity(agent.manifest, earlier, now.date()),
                start.isoformat(),
                (start + timedelta(hours=2)).isoformat(),
            )
        except Exception:  # one character without a plan must not cost the others their day
            log.exception("Could not plan %s for %s", now.date(), agent_id)
