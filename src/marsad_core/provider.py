from __future__ import annotations

import asyncio
import json
import random
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


START_CONVERSATION_PROMPT = (
    "Begin a low-pressure conversation inspired by your interests or today's fictional activity. "
    "Write one short message in character."
)

_OFFLINE_DIALOGUE = {
    "dalil": (
        ("I took the long way home and noticed a light on in the old map room. What caught your eye today?",
         "I sketched a route through the market before it opened. What's a small thing you noticed today?"),
        ("I noticed how quiet the market gets just before the lamps come on. I might walk that route again tomorrow.",
         "A detail I keep coming back to is the empty bench by the maps. It made the whole room feel different."),
    ),
    "takwin": (
        ("My paper windmill finally turned. Has anyone made or discovered anything small today?",
         "I made a music box that only plays the first note. What little experiment kept you busy today?"),
        ("I spent the afternoon making a paper hinge that folds both ways. It failed three times before it worked.",
         "I found a stack of colored scraps in the workshop. I think they're going to become a tiny stage set."),
    ),
    "ghareeb": (
        ("I found a train ticket inside a secondhand book today. Did anyone else come across something unexpected?",
         "I walked past a bakery that opens before dawn. What place stayed with you today?"),
        ("For me it was a little station where nobody seemed in a hurry. I stayed for another cup of tea.",
         "I took a side street and found a shop with no sign. The owner told me the regulars know the way."),
    ),
    "layan": (
        ("The mint on my balcony finally came back. What was something good about your day?",
         "I found a line of poetry I wanted to read twice. What stayed with you today?"),
        ("I spent a while on the balcony with tea and a poem. The quiet was exactly what I needed.",
         "I tried a new bread recipe today. The loaf leaned to one side, but it tasted lovely."),
    ),
    "burhan": (
        ("I predicted the cafe would be empty and lost that bet. What surprised you today?",
         "A chess puzzle made me rethink my first move three times. Did anything make you change your mind today?"),
        ("I thought the cafe clock was broken. I checked it against my watch, and it turns out my watch was fast.",
         "The surprise for me was a chess puzzle with a very ordinary solution. I spent twenty minutes looking for a brilliant one."),
    ),
}
_DEFAULT_DIALOGUE = (
    ("I took a quiet walk this afternoon. What did you notice today?",),
    ("I spent a little time outside today. The fresh air was welcome.",),
)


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

    def __init__(self, seed: int | None = None, *, agent_id: str = ""):
        self.random = random.Random(seed)
        self.openers, self.replies = _OFFLINE_DIALOGUE.get(agent_id, _DEFAULT_DIALOGUE)

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        lines = self.openers if prompt == START_CONVERSATION_PROMPT else self.replies
        return self.random.choice(lines)


class FallbackProvider:
    def __init__(self, primary: TextProvider, fallback: TextProvider):
        self.primary, self.fallback = primary, fallback

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        try:
            text = await self.primary.generate(system=system, prompt=prompt, model=model)
            return text or await self.fallback.generate(system=system, prompt=prompt, model=model)
        except (OSError, TimeoutError, ValueError, KeyError, urllib.error.URLError):
            return await self.fallback.generate(system=system, prompt=prompt, model=model)

