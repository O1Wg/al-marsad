"""A character's mood: two numbers that events nudge a little and time settles again.

Nothing runs in the background. A mood is saved with the moment it was left at, and
reading it works out how far it has drifted back to the resting point since then.
"""

from __future__ import annotations

from dataclasses import dataclass

from .interface import AgentManifest
from .models import RelationshipDelta

# After this long a mood is halfway back to the character's resting point.
HALF_LIFE_SECONDS = 6 * 3600
# However tired a character is, it keeps this share of its usual chance to open a conversation.
MIN_EAGERNESS = 0.25


@dataclass(frozen=True, slots=True)
class Mood:
    """Both numbers run from -1 to 1: pleasure from low to happy, energy from worn out to lively."""

    pleasure: float = 0.0
    energy: float = 0.0

    def nudged(self, change: Mood) -> Mood:
        return Mood(_limit(self.pleasure + change.pleasure), _limit(self.energy + change.energy))

    def settled(self, rest: Mood, seconds: float) -> Mood:
        """The same mood after this much time, on its way back to rest."""
        # A clock that was set back must not push a mood further away.
        left = 0.5 ** (max(0.0, seconds) / HALF_LIFE_SECONDS)
        return Mood(rest.pleasure + (self.pleasure - rest.pleasure) * left,
                    rest.energy + (self.energy - rest.energy) * left)


# Characters talk to each other all day and people come by now and then. The common events
# are the small ones, or everybody would be cheerful, or worn out, from morning to night.
TALKED_TO = Mood(0.02, 0.02)
GOOD_EXCHANGE = Mood(0.01, -0.015)
CUT_SHORT = Mood(-0.08, -0.015)

# About the character alone: a low mood is nobody's fault, and nobody has to do anything about it.
# An ordinary mood says nothing that could drown out the character's own voice.
_WORDS = {
    (1, 1): "cheerful and full of energy",
    (1, 0): "in good spirits",
    (1, -1): "content and pleasantly tired",
    (0, 1): "livelier than usual",
    (0, 0): "the same as most days",
    (0, -1): "a little tired",
    (-1, 1): "restless, but it will pass",
    (-1, 0): "a little low, but it will pass",
    (-1, -1): "quiet and worn out, but it will pass",
}


def resting_mood(manifest: AgentManifest) -> Mood:
    """Where a character settles when nothing happens: warm ones happier, eager ones livelier.

    The weights are small enough that nobody is tired or low for good. Character shows
    in how little it takes to cheer someone up or to wear them out.
    """
    traits = dict(getattr(manifest, "baseline_traits", ()))
    warmth, openness, assertiveness = (
        traits.get(name, 0.5) - 0.5 for name in ("warmth", "openness", "assertiveness"))
    initiative = getattr(manifest, "initiative", 0.5) - 0.5
    return Mood(_limit(0.3 * warmth + 0.08 * openness), _limit(0.3 * initiative + 0.08 * assertiveness))


def felt(delta: RelationshipDelta, share: float = 1.0) -> Mood:
    """How a kind or hurtful message nudges the mood of the character who heard it."""
    kindness = share * max(-0.15, min(0.15, 2 * (delta.affinity - delta.tension)))
    return Mood(kindness, 0.4 * kindness)


def eagerness(mood: Mood) -> float:
    """How much a character feels like opening a conversation: 1 is usual, less when tired."""
    return max(MIN_EAGERNESS, 1.0 + mood.energy)


def describe_mood(mood: Mood) -> str:
    """Turn a mood into a few plain words for the prompt."""
    return _WORDS[_level(mood.pleasure), _level(mood.energy)]


def _level(value: float) -> int:
    return 1 if value >= 0.2 else -1 if value <= -0.2 else 0


def _limit(value: float) -> float:
    return max(-1.0, min(1.0, value))
