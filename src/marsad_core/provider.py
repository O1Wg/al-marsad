from __future__ import annotations

import asyncio
import json
import random
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class TextProvider(Protocol):
    async def generate(self, *, system: str, prompt: str, model: str = "") -> str: ...


@dataclass(slots=True)
class OllamaProvider:
    base_url: str = "http://127.0.0.1:11434"
    default_model: str = "llama3.2:3b"
    timeout: float = 45.0

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        return await asyncio.to_thread(self._generate_sync, system, prompt, model)

    def _generate_sync(self, system: str, prompt: str, model: str) -> str:
        body = json.dumps({"model": model or self.default_model, "system": system,
                           "prompt": prompt, "stream": False}).encode()
        request = urllib.request.Request(f"{self.base_url.rstrip('/')}/api/generate", data=body,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return str(json.loads(response.read())["response"]).strip()


class RuleBasedProvider:
    """Offline provider that remains functional and deterministic under a seeded RNG."""

    def __init__(self, seed: int | None = None):
        self.random = random.Random(seed)

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        last = prompt.rsplit("MESSAGE:", 1)[-1].strip().splitlines()[0][:180]
        starters = ("I noticed something in that.", "Let me sit with that for a moment.",
                    "That raises an interesting question.", "I see it a little differently.")
        return f"{self.random.choice(starters)} {last}".strip()


class FallbackProvider:
    def __init__(self, primary: TextProvider, fallback: TextProvider):
        self.primary, self.fallback = primary, fallback

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        try:
            text = await self.primary.generate(system=system, prompt=prompt, model=model)
            return text or await self.fallback.generate(system=system, prompt=prompt, model=model)
        except (OSError, TimeoutError, ValueError, KeyError, urllib.error.URLError):
            return await self.fallback.generate(system=system, prompt=prompt, model=model)

