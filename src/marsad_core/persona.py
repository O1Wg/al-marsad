"""Turn a character's depth file into a short block for the system prompt.

The local model is small. It follows short concrete lines, gives the last ones the
most weight, and sooner or later repeats whatever it was given. So the block stays
compact and leaves out everything that must not be said: layers this listener has not
earned yet, need, which the character does not know about itself, and says, because
llama3.2:3b opened almost every answer with one of those lines, even when told not to.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from .depth import Depth, Layer


def unlocked_layers(depth: Depth, trust: float, *, direct: bool = False) -> tuple[Layer, ...]:
    """Return the layers this much trust opens. The last one is only for direct messages."""
    shareable = depth.layers if direct else depth.layers[:-1]
    return tuple(layer for layer in shareable if layer.trust <= trust)


def persona_block(depth: Depth, layers: Sequence[Layer] = ()) -> str:
    """Describe the character, or return an empty string when there is nothing to describe."""
    inner = (("Wants", depth.want), ("Fears", depth.fear), ("Believes", depth.belief),
             ("Contradiction", depth.contradiction), ("Values", ", ".join(depth.values)))
    sections = (
        ("INNER LIFE (show it, never explain it):", _labelled(inner)),
        ("VOICE:", _bullets(depth.habits)),
        ("REACTIONS:", _labelled((name.capitalize(), text) for name, text in depth.reactions)),
        # Layers differ from person to person, so they come late: Ollama reuses its work on
        # everything before the first difference, and reading a prompt is slow without a GPU.
        ("PAST (usually leave it out; let a piece slip when the moment fits, never announce it):",
         _bullets(layer.text for layer in layers)),
        ("NEVER:", _bullets(depth.avoids)),
    )
    return "".join(f"{line}\n" for title, items in sections if items for line in (title, *items))


def _labelled(pairs: Iterable[tuple[str, str]]) -> list[str]:
    return [f"{label}: {text}" for label, text in pairs if text]


def _bullets(texts: Iterable[str]) -> list[str]:
    return [f"- {text}" for text in texts]
