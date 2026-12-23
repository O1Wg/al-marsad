"""A character's depth file: inner life, voice, bonds, long story and scripted lines.

characters/FORMAT.md explains every field. The file is optional: a character
without one still works and simply has an empty Depth.
"""

from __future__ import annotations

import tomllib
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from .language import is_arabic

DEPTH_FILE = "depth.toml"
INNER = ("want", "need", "fear", "belief", "contradiction")
REACTIONS = ("praise", "disagreement", "silence", "sadness")
# Small local models lose the thread in long prompts, so every text stays short.
MAX_TEXT = 220
MAX_LAYER_TEXT = 320


@dataclass(frozen=True, slots=True)
class Layer:
    """Something the character shares only once trust reaches this level."""

    trust: float
    text: str


@dataclass(frozen=True, slots=True)
class Bond:
    """How the character feels about another one on the first day."""

    target_id: str
    affinity: float
    trust: float
    tension: float
    note: str


@dataclass(frozen=True, slots=True)
class Story:
    """A long personal project that moves forward one stage at a time."""

    title: str
    stages: tuple[str, ...]
    days_per_stage: int = 3


@dataclass(frozen=True, slots=True)
class Depth:
    want: str = ""
    need: str = ""
    fear: str = ""
    belief: str = ""
    contradiction: str = ""
    values: tuple[str, ...] = ()
    habits: tuple[str, ...] = ()
    says: tuple[str, ...] = ()  # how it sounds, for whoever writes its lines; the model never sees these
    avoids: tuple[str, ...] = ()
    reactions: tuple[tuple[str, str], ...] = ()
    layers: tuple[Layer, ...] = ()
    bonds: tuple[Bond, ...] = ()
    story: Story | None = None
    openers: tuple[str, ...] = ()
    replies: tuple[str, ...] = ()
    openers_ar: tuple[str, ...] = ()
    replies_ar: tuple[str, ...] = ()
    symbol: str = ""


def load_depth(*folders: Path) -> Depth:
    """Read the first depth file found in folders; an empty Depth when there is none."""
    for folder in folders:
        path = folder / DEPTH_FILE
        if path.is_file():
            return parse_depth(tomllib.loads(path.read_text(encoding="utf-8")))
    return Depth()


def parse_depth(data: dict) -> Depth:
    inner, voice, lines = (data.get(name, {}) for name in ("inner", "voice", "lines"))
    story = data.get("story")
    return Depth(
        **{name: str(inner.get(name, "")).strip() for name in INNER},
        values=_texts(inner, "values"),
        habits=_texts(voice, "habits"),
        says=_texts(voice, "says"),
        avoids=_texts(voice, "avoids"),
        reactions=tuple((str(name), str(text).strip()) for name, text in data.get("reactions", {}).items()),
        layers=tuple(Layer(float(item["trust"]), str(item["text"]).strip()) for item in data.get("layers", [])),
        bonds=tuple(
            Bond(str(item["with"]), float(item.get("affinity", 0)), float(item.get("trust", 0)),
                 float(item.get("tension", 0)), str(item.get("note", "")).strip())
            for item in data.get("bonds", [])
        ),
        story=Story(str(story["title"]).strip(), _texts(story, "stages"),
                    int(story.get("days_per_stage", 3))) if story else None,
        openers=_texts(lines, "openers"),
        replies=_texts(lines, "replies"),
        openers_ar=_texts(lines, "openers_ar"),
        replies_ar=_texts(lines, "replies_ar"),
        symbol=str(data.get("symbol", "")).strip(),
    )


def _texts(table: dict, name: str) -> tuple[str, ...]:
    return tuple(str(item).strip() for item in table.get(name, []))


def depth_problems(depth: Depth, agent_id: str, cast: Collection[str]) -> list[str]:
    """List everything that breaks characters/FORMAT.md, in plain words. Empty means it is fine."""
    problems = [f"inner.{name} is empty" for name in INNER if not getattr(depth, name)]

    def expect(condition: bool, problem: str) -> None:
        if not condition:
            problems.append(problem)

    reactions = dict(depth.reactions)
    expect(set(reactions) == set(REACTIONS), f"reactions must be exactly {', '.join(REACTIONS)}")
    for name, low, high in (("values", 2, 4), ("habits", 2, 4), ("says", 4, 6), ("avoids", 2, 4),
                            ("openers", 4, 8), ("replies", 4, 8)):
        expect(low <= len(getattr(depth, name)) <= high, f"{name} needs {low} to {high} entries")
    texts = [getattr(depth, name) for name in INNER] + list(reactions.values())
    arabic = depth.openers_ar + depth.replies_ar
    if arabic:  # optional, but whoever answers in Arabic needs both kinds
        for name in ("openers_ar", "replies_ar"):
            expect(4 <= len(getattr(depth, name)) <= 8, f"{name} needs 4 to 8 entries")
    expect(all(is_arabic(line) for line in arabic), "openers_ar and replies_ar must be written in Arabic")
    for name in ("values", "habits", "says", "avoids", "openers", "replies", "openers_ar", "replies_ar"):
        texts += getattr(depth, name)
    texts += [bond.note for bond in depth.bonds]

    trusts = [layer.trust for layer in depth.layers]
    expect(3 <= len(trusts) <= 4, "layers needs 3 or 4 entries")
    expect(bool(trusts) and trusts[0] == 0.0, "the first layer must have trust = 0.0")
    expect(all(a < b for a, b in zip(trusts, trusts[1:])), "layer trust levels must rise")
    expect(all(trust <= 0.4 for trust in trusts), "layer trust must be at most 0.4, or nobody will ever reach it")
    expect(all(0 < len(layer.text) <= MAX_LAYER_TEXT for layer in depth.layers),
           f"each layer needs 1 to {MAX_LAYER_TEXT} characters")

    targets = [bond.target_id for bond in depth.bonds]
    expect(3 <= len(targets) <= 6, "bonds needs 3 to 6 entries")
    expect(len(set(targets)) == len(targets), "each bond must name a different character")
    expect(agent_id not in targets, "a character cannot have a bond with itself")
    expect(set(targets) <= set(cast), f"unknown characters in bonds: {sorted(set(targets) - set(cast))}")
    expect(all(-0.4 <= value <= 0.4 for bond in depth.bonds
               for value in (bond.affinity, bond.trust, bond.tension)), "bond values must stay within -0.4 and 0.4")
    expect(all(bond.note for bond in depth.bonds), "every bond needs a note")

    if depth.story is None:
        problems.append("story is missing")
    else:
        expect(bool(depth.story.title), "story.title is empty")
        expect(5 <= len(depth.story.stages) <= 8, "story.stages needs 5 to 8 entries")
        expect(depth.story.days_per_stage >= 1, "story.days_per_stage must be at least 1")
        texts += depth.story.stages

    openers, replies = depth.openers + depth.openers_ar, depth.replies + depth.replies_ar
    expect(all(line.endswith(("?", "؟")) for line in openers), "every opener must end with a question mark")
    expect(not any(line.endswith(("?", "؟")) for line in replies), "replies must not end with a question")
    lines = openers + replies
    expect(len(set(lines)) == len(lines), "scripted lines must not repeat")
    problems += [f"longer than {MAX_TEXT} characters: {text[:50]}..." for text in texts if len(text) > MAX_TEXT]
    expect(1 <= len(depth.symbol) <= 6 and depth.symbol.isascii(), "symbol needs 1 to 6 ASCII characters")
    return problems
