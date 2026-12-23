"""One page about how a character is living, for the /about command of the offline console.

Everything a page can show is a field of Page, and none of them holds a secret: closed parts
of the past are only counted, and people other than the reader are left out. Gathering reads
the database and never writes to it.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from marsad_core.agent import describe_relationship
from marsad_core.coordinator import Coordinator
from marsad_core.interface import AgentManifest
from marsad_core.mood import describe_mood, resting_mood
from marsad_core.persona import unlocked_layers
from marsad_core.store import Store
from marsad_core.story import stage_reached

from .runtime import ALL_DAYS

MAX_OTHERS = 5
NOTHING_TODAY = "Nothing is planned for today yet"


@dataclass(frozen=True, slots=True)
class Page:
    name: str
    arabic_name: str
    role: str
    mood: str
    today: str
    story: str
    about_you: str
    about_others: tuple[tuple[str, str], ...]  # name and feeling, strongest first
    past_known: int
    past_total: int


async def gather_page(coordinator: Coordinator, agent_id: str, visitor_id: str) -> Page:
    """Collect what visitor_id may see about this character."""
    manifest, store, now = coordinator.agents[agent_id].manifest, coordinator.store, coordinator.clock()
    # First-day feelings reach the database with the first message. Until then they are read
    # from the depth file, and as in the database, a relationship that exists goes first.
    feelings = {bond.target_id: {"affinity": bond.affinity, "trust": bond.trust, "tension": bond.tension}
                for bond in manifest.depth.bonds}
    feelings |= await store.relationships(agent_id)
    yours = feelings.get(visitor_id, {})
    others = sorted((other for other in feelings if other in coordinator.agents and other != agent_id),
                    key=lambda other: _strength(feelings[other]), reverse=True)
    mood = (await store.moods({agent_id: resting_mood(manifest)}, now))[agent_id]
    return Page(
        name=manifest.display_name,
        arabic_name=manifest.arabic_name,
        role=manifest.role,
        mood=describe_mood(mood),
        today=await today_of(coordinator, agent_id),
        story=_describe_story(manifest, await store.activities(agent_id, limit=ALL_DAYS)),
        about_you=re.sub(r"\bthem\b", "you", describe_relationship(yours)),
        about_others=tuple((coordinator.agents[other].manifest.display_name, describe_relationship(feelings[other]))
                           for other in others[:MAX_OTHERS]),
        # The console is a shared channel, so the last layer stays closed here, as it does in a reply.
        past_known=len(unlocked_layers(manifest.depth, yours.get("trust", 0.0))),
        past_total=len(manifest.depth.layers),
    )


async def today_of(coordinator: Coordinator, agent_id: str) -> str:
    """What the character does today. An older day never stands in for one that was not planned."""
    day = coordinator.clock().date().isoformat()
    return await asyncio.to_thread(_activity_on, coordinator.store, agent_id, day) or NOTHING_TODAY


def page_lines(page: Page) -> list[str]:
    """Write the page as plain lines, each starting with its indent and none of them wrapped yet."""
    # Terminals disagree on how wide Arabic is, so the Arabic name ends its line.
    lines = [f"{page.name}, {page.role} — {page.arabic_name}",
             f"  Mood: {page.mood}",
             f"  Today: {page.today}"]
    if page.story:
        lines.append(f"  Long story: {page.story}")
    lines.append(f"  About you: {page.about_you}")
    if page.about_others:
        lines.append("  About the others:")
        lines += [f"    {name}: {feeling}" for name, feeling in page.about_others]
    if page.past_total:
        lines.append(f"  You know {page.past_known} of {page.past_total} things about {page.name}'s past.")
    return lines


def _describe_story(manifest: AgentManifest, activities: list[str]) -> str:
    story = manifest.depth.story
    if story is None:
        return ""
    stage, stages = stage_reached(story, activities), len(story.stages)
    progress = "not begun yet" if stage == 0 else "finished" if stage > stages else f"stage {stage} of {stages}"
    return f'"{story.title}", {progress}'


def _strength(values: dict[str, float]) -> tuple[float, float]:
    """The strongest single feeling decides, because that is what describe_relationship puts into words."""
    felt = [abs(values["affinity"]), abs(values["trust"]), max(0.0, values["tension"])]
    return max(felt), sum(felt)


def _activity_on(store: Store, agent_id: str, day: str) -> str | None:
    # Store.activities returns no dates, so it cannot tell today from the last day that was planned.
    with closing(sqlite3.connect(store.path)) as db:
        row = db.execute("SELECT description FROM activities WHERE agent_id=? AND substr(starts_at,1,10)=?",
                         (agent_id, day)).fetchone()
    return row[0] if row else None
