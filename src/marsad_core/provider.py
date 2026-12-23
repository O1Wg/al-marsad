from __future__ import annotations

import asyncio
import json
import math
import os
import random
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .language import ARABIC_ONLY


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


# Without num_ctx Ollama picks the window from the graphics card and from a slider in its
# own app, and a large one can fill the memory of a small computer. 4096 is its default
# below 24 GiB of video memory: https://docs.ollama.com/context-length
DEFAULT_NUM_CTX = 4096
# In a smaller window the longest character descriptions leave no room for the conversation.
MIN_NUM_CTX = 3072
REPLY_TOKENS = 200
# The model's chat template wraps both texts in markers of its own.
TEMPLATE_TOKENS = 50


def _num_ctx() -> int:
    """Read when a provider is built, because .env is loaded after this module is imported."""
    value = os.getenv("MARSAD_OLLAMA_NUM_CTX", "").strip()
    if not value:
        return DEFAULT_NUM_CTX
    if not value.isdecimal():
        raise ValueError(f"MARSAD_OLLAMA_NUM_CTX must be a whole number of tokens, not {value!r}")
    return max(MIN_NUM_CTX, int(value))


def estimate_tokens(text: str) -> int:
    """Guess how many tokens text takes, on the high side.

    Compared with the tokenizer of llama3.2: a token holds 4 or 5 characters of English but
    only about 2 of Arabic, code and links are mostly symbols, and one emoji takes 2 or 3.
    """
    total = 0.0
    for character in text:
        if character > "\uffff":  # emoji
            total += 3
        elif character > "\x7f":  # Arabic and every other script
            total += 0.75
        elif character.isalpha() or character == " ":
            total += 1 / 3
        else:  # digits, punctuation, code
            total += 2 / 3
    return math.ceil(total)


_THOUGHT = re.compile(r"\s*<think(?:ing)?>.*?</think(?:ing)?>\s*", re.DOTALL | re.IGNORECASE)
_THOUGHT_BEFORE = re.compile(r".*</think(?:ing)?>", re.DOTALL | re.IGNORECASE)
_THOUGHT_AFTER = re.compile(r"<think(?:ing)?>.*", re.DOTALL | re.IGNORECASE)


def _without_thoughts(text: str) -> str:
    """Drop what a model wrote to itself between <think> tags, also when one of the tags is missing."""
    text = _THOUGHT.sub(" ", text)
    # Some chat templates write the opening tag themselves, so only the closing one is in the reply.
    text = _THOUGHT_BEFORE.sub("", text)
    return _THOUGHT_AFTER.sub("", text).strip()


# Closing quotation marks and emoji belong to the sentence before them. A comma after them means
# that it goes on: "Really?", she said. Arabic is often written without a space after its question mark.
_SENTENCE_END = re.compile(r"([.!?؟۔…]+)[^\w\s,،;؛:]*(?=\s|$|(?<=؟)\w)")
_TITLES = {"mr", "mrs", "ms", "dr", "st", "prof", "vs", "etc"}


def _ends_a_sentence(before: str, mark: str) -> bool:
    """Tell a full stop from the dot in "Dr.", "e.g.", "د." or the number of a list."""
    words = before.split()
    if not words:
        return False
    if mark != ".":
        return True
    word = words[-1].rsplit(".")[-1].lstrip("\"'“«(*_").lower()
    return word == "i" or not (word in _TITLES or len(word) == 1 or (len(word) == 2 and word.isdecimal()))


def _whole_sentences(text: str) -> str:
    """Cut a reply that ran out of tokens back to its last complete sentence, if it has one."""
    for end in reversed(list(_SENTENCE_END.finditer(text))):
        if _ends_a_sentence(text[:end.start()], end[1]):
            return text[:end.end()]
    return text


def _unquoted(text: str) -> str:
    """Drop the quotation marks around a whole reply; the model copies them from the message it answers."""
    closing = {'"': '"', "“": "”", "«": "»"}.get(text[:1])
    if closing and closing not in text[1:-1]:
        return text[1:].removesuffix(closing).strip()
    return text


def _clean(text: str, *, cut_off: bool) -> str:
    """Turn what the model wrote into what a character says; an empty string means nothing is left.

    The order matters. Thoughts hold sentences and quotation marks of their own, so they go first.
    The quotation marks go last, because the cut can remove the closing one.
    """
    text = _without_thoughts(text)
    if cut_off:
        text = _whole_sentences(text)
    return _unquoted(text)


class TextProvider(Protocol):
    """A provider with a limited window also has fits(); see OllamaProvider."""

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str: ...


@dataclass(slots=True)
class OllamaProvider:
    base_url: str = "http://127.0.0.1:11434"
    default_model: str = "llama3.2:3b"
    timeout: float = 45.0
    num_ctx: int = field(default_factory=_num_ctx)

    def fits(self, *, system: str, prompt: str) -> bool:
        """Tell whether both texts and a full reply stay inside the window.

        Ollama does not complain when they do not. It silently cuts out part of the prompt.
        """
        used = estimate_tokens(system) + estimate_tokens(prompt) + TEMPLATE_TOKENS + REPLY_TOKENS
        return used <= self.num_ctx

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        return await asyncio.to_thread(self._generate_sync, system, prompt, model)

    async def installed_models(self) -> set[str]:
        return await asyncio.to_thread(self._installed_models_sync)

    def _installed_models_sync(self) -> set[str]:
        with urllib.request.urlopen(f"{self.base_url.rstrip('/')}/api/tags", timeout=3) as response:
            return {entry["name"] for entry in json.load(response)["models"]}

    def _options(self, system: str) -> dict[str, int]:
        # When a prompt is too long after all, Ollama cuts right behind the first num_keep tokens.
        # That is 4 unless told otherwise, which would cost the character its description and rules.
        keep = min(estimate_tokens(system) + TEMPLATE_TOKENS, self.num_ctx // 2)
        return {"num_ctx": self.num_ctx, "num_keep": keep, "num_predict": REPLY_TOKENS}

    def _generate_sync(self, system: str, prompt: str, model: str) -> str:
        # Thinking would use up the tokens of the reply. A model that cannot think accepts
        # false, and one that cannot stop thinks as little as it can:
        # https://docs.ollama.com/capabilities/thinking
        body = {"model": model or self.default_model, "system": system, "prompt": prompt,
                "stream": False, "think": False, "options": self._options(system)}
        try:
            answer = self._post(body)
        except urllib.error.HTTPError as error:
            if error.code != 400:
                raise
            # Ollama answers 400 when it does not accept a field, so ask again without this one.
            error.close()
            del body["think"]
            answer = self._post(body)
        result = answer["response"]
        if not isinstance(result, str):
            return ""
        return _clean(result, cut_off=answer.get("done_reason") == "length")

    def _post(self, body: dict) -> dict:
        request = urllib.request.Request(f"{self.base_url.rstrip('/')}/api/generate",
                                         data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read())


class RuleBasedProvider:
    """Offline provider that remains functional and deterministic under a seeded RNG."""

    def __init__(self, seed: int | None = None, *, agent_id: str = "",
                 openers: Sequence[str] = (), replies: Sequence[str] = (),
                 openers_ar: Sequence[str] = (), replies_ar: Sequence[str] = ()):
        self.random = random.Random(seed)
        default_openers, default_replies = _OFFLINE_DIALOGUE.get(agent_id, _DEFAULT_DIALOGUE)
        self.openers = tuple(openers) or default_openers
        self.replies = tuple(replies) or default_replies
        # A character without Arabic lines answers Arabic with an English one.
        self.openers_ar = tuple(openers_ar) or self.openers
        self.replies_ar = tuple(replies_ar) or self.replies
        self._last = ""

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        is_opener = prompt == START_CONVERSATION_PROMPT or prompt.startswith(START_CONVERSATION_PROMPT + "\n")
        if prompt.endswith(ARABIC_ONLY):
            lines = self.openers_ar if is_opener else self.replies_ar
        else:
            lines = self.openers if is_opener else self.replies
        fresh = [line for line in lines if line != self._last] or list(lines)
        self._last = self.random.choice(fresh)
        return self._last


def _failure_reason(error: Exception) -> str:
    if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
        return "Ollama timed out"
    if isinstance(error, OSError):
        return "Ollama is unreachable"
    return "Ollama sent an unreadable response"


class FallbackProvider:
    """Use the primary provider, fall back to scripted lines, and say which one answered.

    Every reply prints one terminal line, [AI] for a generated reply or [script]
    with the reason for a scripted one, so each Discord message can be traced.
    """

    def __init__(self, primary: TextProvider, fallback: TextProvider, *, label: str = "",
                 report: Callable[[str], None] = print):
        self.primary, self.fallback = primary, fallback
        self.label = label
        self.report = report

    def fits(self, *, system: str, prompt: str) -> bool:
        """Scripted lines do not depend on the prompt, so only the primary provider sets a limit."""
        fits = getattr(self.primary, "fits", None)
        return fits is None or fits(system=system, prompt=prompt)

    async def generate(self, *, system: str, prompt: str, model: str = "") -> str:
        reason = "Ollama returned an empty reply"
        try:
            text = await self.primary.generate(system=system, prompt=prompt, model=model)
        except (OSError, ValueError, KeyError, TypeError) as error:
            text, reason = "", _failure_reason(error)
        if text:
            if self.label:
                used = model or getattr(self.primary, "default_model", "") or "Ollama"
                self.report(f"[AI] {self.label}: generated with {used}")
            return text
        if self.label:
            self.report(f"[script] {self.label}: scripted line because {reason}")
        return await self.fallback.generate(system=system, prompt=prompt, model=model)

