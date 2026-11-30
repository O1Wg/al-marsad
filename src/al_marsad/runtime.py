from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from marsad_core.agent import StandardAgent
from marsad_core.config import WorldConfig, load_manifest
from marsad_core.coordinator import Coordinator
from marsad_core.provider import FallbackProvider, OllamaProvider, RuleBasedProvider
from marsad_core.store import Store


async def build_runtime(config: WorldConfig) -> tuple[Coordinator, Store]:
    store = Store(config.database)
    await store.initialize()
    ollama = OllamaProvider(
        os.getenv("MARSAD_OLLAMA_URL", "http://127.0.0.1:11434"),
        os.getenv("MARSAD_OLLAMA_MODEL", "llama3.2:3b"),
    )
    agents = []
    for root in config.agent_roots:
        manifest = load_manifest(root)
        provider = FallbackProvider(ollama, RuleBasedProvider(agent_id=manifest.agent_id))
        agents.append(StandardAgent(manifest, provider, store, context_limit=config.max_context_messages,
                                    memory_limit=config.max_memories))
    now = datetime.now(ZoneInfo(config.timezone))
    for agent in agents:
        await store.initialize_traits(agent.manifest.agent_id, agent.manifest.baseline_traits)
        interest = agent.manifest.interests[now.toordinal() % len(agent.manifest.interests)]
        start = now.replace(hour=9 + now.toordinal() % 8, minute=0, second=0, microsecond=0)
        await store.ensure_daily_activity(
            agent.manifest.agent_id,
            f"Spending part of the day on {interest}",
            start.isoformat(),
            (start + timedelta(hours=2)).isoformat(),
        )
    return Coordinator(agents, store), store

