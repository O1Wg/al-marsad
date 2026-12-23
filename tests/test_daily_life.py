"""Days that change, stories that move forward, and a console to watch it all without Discord."""

import asyncio
import io
import re
import sqlite3
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from al_marsad import launcher, maintenance, runtime
from al_marsad.maintenance import day_loop
from al_marsad.runtime import build_runtime, plan_day
from marsad_core.config import load_manifest, load_world
from marsad_core.coordinator import Coordinator
from marsad_core.depth import Depth, Story
from marsad_core.provider import OllamaProvider
from marsad_core.store import Store
from marsad_core.story import days_into, plan_activity

CONFIG = Path(__file__).resolve().parents[1] / "config" / "world.toml"
RIYADH = ZoneInfo("Asia/Riyadh")
FIRST_DAY = datetime(2026, 3, 1, 10, tzinfo=RIYADH)

INTERESTS = ("chess", "maps", "coffee")
CHESS, MAPS, COFFEE = (f"Spending part of the day on {interest}" for interest in INTERESTS)
GARDEN = Story("The roof garden", ("Carrying soil upstairs", "Planting mint", "Waiting for rain"), days_per_stage=3)
SOIL, MINT, RAIN = GARDEN.stages
LOOK_BACK = 'Looking back on "The roof garden" now that it is finished: waiting for rain'


def character(agent_id="dalil", story=GARDEN):
    return SimpleNamespace(agent_id=agent_id, display_name=agent_id.title(), initiative=0.5,
                           interests=INTERESTS, depth=Depth(story=story))


async def open_society(tmp_path, *manifests):
    """Open the same database again on every call, as a restart does."""
    store = Store(tmp_path / "days.db")
    await store.initialize()
    return Coordinator([SimpleNamespace(manifest=manifest) for manifest in manifests or [character()]], store)


async def live(coordinator, *days):
    """Run Al-Marsad on these days, counted from FIRST_DAY, and return all of Dalil's days in order."""
    for day in days:
        await plan_day(coordinator, FIRST_DAY + timedelta(days=day))
    return (await coordinator.store.activities("dalil", limit=1000))[::-1]


def imagine(manifest, count):
    """The first days of a character, worked out without a database."""
    earlier = []
    for day in range(count):
        earlier.insert(0, plan_activity(manifest, earlier, (FIRST_DAY + timedelta(days=day)).date()))
    return earlier[::-1]


# ---------------- days and stories ----------------

async def test_a_story_moves_through_its_stages_and_then_ends(tmp_path):
    assert await live(await open_society(tmp_path), *range(23)) == [
        SOIL, SOIL, SOIL,
        CHESS, MINT, MINT,
        RAIN, MAPS, RAIN,
        COFFEE, CHESS, MAPS, COFFEE, CHESS, MAPS, LOOK_BACK,
        COFFEE, CHESS, MAPS, COFFEE, CHESS, MAPS, LOOK_BACK,
    ]


async def test_a_story_waits_while_al_marsad_is_off(tmp_path):
    lived = []
    for days in ((0,), (1, 1), (40,), (41, 90)):  # every group is a new start, once twice on one day
        lived = await live(await open_society(tmp_path), *days)
    assert lived == [SOIL, SOIL, SOIL, CHESS, MINT]


async def test_days_from_before_stories_existed_do_not_count(tmp_path):
    old = await live(await open_society(tmp_path, character(story=None)), *range(10))
    assert old[-3:] == [CHESS, MAPS, COFFEE]
    # The update arrives during the tenth day, which already has its activity.
    lived = await live(await open_society(tmp_path), *range(9, 14))
    assert lived == old + [SOIL, SOIL, SOIL, CHESS]


async def test_a_character_without_a_story_still_follows_the_calendar(tmp_path):
    lived = await live(await open_society(tmp_path, character(story=None)), *range(7))
    dates = [FIRST_DAY + timedelta(days=day) for day in range(7)]
    assert lived == [f"Spending part of the day on {INTERESTS[day.toordinal() % 3]}" for day in dates]


def test_stages_of_a_single_day_are_never_skipped():
    week = Story("One week", tuple(f"Doing part {part}" for part in range(1, 7)), days_per_stage=1)
    assert imagine(character(story=week), 6) == list(week.stages)


def test_editing_an_old_stage_does_not_send_the_story_back():
    earlier = imagine(character(), 7)[::-1]
    edited = replace(GARDEN, stages=("Hauling soil up the stairs", MINT, RAIN))
    assert earlier[0] == RAIN
    assert days_into(edited, earlier) // GARDEN.days_per_stage == 2


def test_every_story_in_the_cast_is_told_in_full_and_in_order():
    config = load_world(CONFIG)
    manifests = [load_manifest(root, config.root / "characters") for root in config.agent_roots]
    stories = [manifest for manifest in manifests if manifest.depth.story]
    assert stories
    for manifest in stories:
        story = manifest.depth.story
        length = len(story.stages) * story.days_per_stage
        lived = imagine(manifest, length + 28)
        told = [activity for activity in lived if activity in story.stages]
        assert set(told) == set(story.stages)
        assert told == sorted(told, key=story.stages.index)  # never a step back
        assert len(told) >= 0.7 * length
        afterwards = lived[length:]
        assert not set(afterwards) & set(story.stages)
        assert sum(activity.startswith("Looking back on") for activity in afterwards) == 4


async def test_starting_al_marsad_plans_the_first_day_for_everyone(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "datetime", SimpleNamespace(now=FIRST_DAY.astimezone))
    coordinator, store = await build_runtime(load_world(CONFIG, tmp_path / "world.db"))
    for agent_id, agent in coordinator.agents.items():
        [activity] = await store.activities(agent_id)
        assert activity == plan_activity(agent.manifest, [], FIRST_DAY.date())
    # Moods and the daily limit on trust follow the same clock, not the computer's own time zone.
    assert coordinator.clock().tzinfo == ZoneInfo(load_world(CONFIG).timezone)


# ---------------- midnight ----------------

class FakeTime:
    """Nights pass as fast as asyncio.sleep is called, until the last moment has come."""

    def __init__(self, monkeypatch, *, start, end):
        self.now, self.end = start, end
        monkeypatch.setattr(maintenance.asyncio, "sleep", self.sleep)

    def clock(self, zone):
        return self.now.astimezone(zone)

    async def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)
        if self.now >= self.end:
            raise asyncio.CancelledError


async def test_every_midnight_brings_a_new_day_and_a_failed_one_stops_nothing(tmp_path, monkeypatch, caplog):
    coordinator = await open_society(tmp_path)
    time = FakeTime(monkeypatch, start=datetime(2026, 3, 1, 22, 30, tzinfo=RIYADH),
                    end=datetime(2026, 3, 5, tzinfo=RIYADH))
    ensure_daily_activity = coordinator.store.ensure_daily_activity

    async def broken_on_the_third(agent_id, description, starts_at, ends_at):
        if starts_at.startswith("2026-03-03"):
            raise sqlite3.OperationalError("database is locked")
        await ensure_daily_activity(agent_id, description, starts_at, ends_at)

    monkeypatch.setattr(coordinator.store, "ensure_daily_activity", broken_on_the_third)
    await plan_day(coordinator, time.clock(RIYADH))
    with pytest.raises(asyncio.CancelledError):
        await day_loop(lambda now: plan_day(coordinator, now), "Asia/Riyadh", clock=time.clock)
    with sqlite3.connect(coordinator.store.path) as db:
        days = db.execute("SELECT substr(starts_at, 1, 10), description FROM activities ORDER BY id").fetchall()
    assert days == [("2026-03-01", SOIL), ("2026-03-02", SOIL), ("2026-03-04", SOIL)]
    assert "Could not plan 2026-03-03 for dalil" in caplog.text


async def test_the_loop_follows_local_midnight_and_repeats_a_failed_day(monkeypatch, caplog):
    # 20:30 in London is 23:30 in Riyadh, so the next day begins there first.
    time = FakeTime(monkeypatch, start=datetime(2026, 3, 1, 20, 30, tzinfo=ZoneInfo("Europe/London")),
                    end=datetime(2026, 3, 2, 2, 30, tzinfo=RIYADH))
    tried = []

    async def plan(now):
        tried.append(f"{now:%d %H:%M:%S}")
        if len(tried) == 1:
            raise sqlite3.OperationalError("database is locked")

    with pytest.raises(asyncio.CancelledError):
        await day_loop(plan, "Asia/Riyadh", clock=time.clock)
    assert tried == ["02 00:00:01", "02 01:00:01", "02 02:00:01"]
    assert caplog.text.count("Could not plan 2026-03-02") == 1


async def test_one_character_without_a_plan_does_not_cost_the_others_their_day(tmp_path, caplog):
    lost = character("ghareeb")
    lost.interests, lost.depth = (), Depth()
    coordinator = await open_society(tmp_path, lost, character("dalil"))
    assert await live(coordinator, 0) == [SOIL]
    assert await coordinator.store.activities("ghareeb") == []
    assert "Could not plan 2026-03-01 for ghareeb" in caplog.text


@pytest.mark.parametrize("use_offline", [False, True], ids=["discord", "offline"])
async def test_new_days_arrive_for_as_long_as_al_marsad_runs(tmp_path, monkeypatch, use_offline):
    monkeypatch.setenv("MARSAD_DATABASE", str(tmp_path / "world.db"))
    monkeypatch.setattr(OllamaProvider, "installed_models", AsyncMock(side_effect=ConnectionError))
    monkeypatch.setattr(launcher, "setup_logging", lambda _path: None)
    stopped = []

    async def next_day_at_once(plan, timezone):
        try:
            await plan(datetime(2099, 1, 1, tzinfo=ZoneInfo(timezone)))
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            stopped.append(timezone)
            raise

    async def stay_until_tomorrow(host, *_config):
        store = getattr(host, "coordinator", host).store
        while len(await store.activities("dalil")) < 2:
            await asyncio.sleep(0)

    monkeypatch.setattr(launcher, "day_loop", next_day_at_once)
    monkeypatch.setattr(launcher, "_run_society", stay_until_tomorrow)
    monkeypatch.setattr(launcher.OfflineConsole, "run", stay_until_tomorrow)
    await asyncio.wait_for(launcher.run(CONFIG, use_offline), 20)
    await asyncio.sleep(0)
    assert stopped == ["Asia/Riyadh"]


# ---------------- watching without Discord ----------------

@pytest.fixture
def console(tmp_path, monkeypatch):
    """Type lines into the offline console and get the screen back.

    The terminal is a cp1252 pipe, as Git Bash on Windows gives to Python.
    """
    monkeypatch.setattr(OllamaProvider, "generate", AsyncMock(side_effect=ConnectionError))
    monkeypatch.setattr(OllamaProvider, "installed_models", AsyncMock(side_effect=ConnectionError))
    monkeypatch.setenv("MARSAD_DATABASE", str(tmp_path / "world.db"))

    async def use(*typed):
        screen = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
        monkeypatch.setattr(sys, "stdout", screen)
        keyboard = io.BytesIO("".join(f"{line}\n" for line in typed).encode("utf-8"))
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(keyboard, encoding="cp1252"))
        await launcher.run(CONFIG, use_offline=True)
        return screen.buffer.getvalue().decode("utf-8")
    return use


def speakers(screen):
    return re.findall(r"^(\w+) — \S+$", screen, re.MULTILINE)


async def test_welcome_and_cast_introduce_everyone(console):
    screen = await console("/cast", "/quit", "/cast")
    welcome, cast = screen.split("You: ")[:2]
    assert "/cast" in welcome and "/watch" in welcome and "/quit" in welcome
    config = load_world(CONFIG)
    manifests = [load_manifest(root) for root in config.agent_roots]
    rows = [re.split(r"\s{2,}", line.strip()) for line in cast.strip().splitlines()]
    assert rows == [[manifest.display_name, manifest.role, manifest.arabic_name] for manifest in manifests]
    assert screen.count("You: ") == 2  # /quit left before the third line


async def test_watch_shows_one_exchange_and_can_choose_who_talks(console, monkeypatch):
    initiate, asked = Coordinator.initiate, []

    async def spy(self, *args, **kwargs):
        asked.append((kwargs["turns"], kwargs["cast"]))
        return await initiate(self, *args, **kwargs)

    monkeypatch.setattr(Coordinator, "initiate", spy)
    turns = load_world(CONFIG).bot_exchange_turns
    _, everyone, chosen, _ = (await console("/watch", "/watch ليان, BURHAN")).split("You: ")
    assert asked == [(turns, None), (turns, {"layan", "burhan"})]
    assert len(speakers(everyone)) == turns
    assert len(speakers(chosen)) == turns and set(speakers(chosen)) == {"Layan", "Burhan"}
    # Where the lines came from is said once, after the exchange.
    exchange, sources = chosen.split("\n\n[script]", 1)
    assert "[script]" not in exchange
    assert "Layan: scripted line because Ollama is unreachable" in sources


async def test_watch_prints_every_line_before_the_next_one_is_written(console, monkeypatch):
    so_far = []

    async def generate(_self, **_prompt):
        so_far.append(sys.stdout.buffer.getvalue().decode("utf-8"))
        return f"This is line {len(so_far)}."

    monkeypatch.setattr(OllamaProvider, "generate", generate)
    await console("/watch")
    first, second = speakers(so_far[1])
    assert so_far[0].endswith("\n") and speakers(so_far[0]) == [first]
    assert re.search(rf"{first} — \S+\n  This is line 1\.\n\n{second} — \S+\n$", so_far[1])


async def test_watch_shows_when_someone_has_nothing_new_to_say(console, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "generate", AsyncMock(return_value="The lamp went out."))
    screen = await console("/watch")
    assert re.search(r" — \S+\n  The lamp went out\.\n\n\w+ — \S+\n  \.\.\.\n\n\[AI\]", screen)


async def test_watch_answers_kindly_when_it_cannot_start(console):
    screen = await console("/watch dalil zed", "/watch dalil", "/watch dalil Dalil", "/dance", "")
    assert "Nobody here is called zed." in screen
    assert screen.count("Who should Dalil talk to?") == 2
    assert "There is no /dance here." in screen
    assert speakers(screen) == []


async def test_a_typed_message_arrives_intact_and_is_answered(console, tmp_path):
    screen = await console("مساء الخير يا دليل")
    assert speakers(screen) == ["Dalil"]
    assert "[script] Dalil: scripted line because Ollama is unreachable" in screen
    history = await Store(tmp_path / "world.db").visible_history("dalil", "offline", 5)
    assert history[0] == {"author_name": "Observer", "content": "مساء الخير يا دليل"}
