from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from marsad_core.agent import StandardAgent
from marsad_core.config import WorldConfig, load_manifest
from marsad_core.coordinator import Coordinator
from marsad_core.provider import FallbackProvider, OllamaProvider, RuleBasedProvider
from marsad_core.store import Store


async def build_runtime(config: WorldConfig, *, report_provider: bool = False) -> tuple[Coordinator, Store]:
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
        scripted = RuleBasedProvider(agent_id=manifest.agent_id, openers=manifest.depth.openers,
                                     replies=manifest.depth.replies)
        provider = FallbackProvider(ollama, scripted, label=manifest.display_name)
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

