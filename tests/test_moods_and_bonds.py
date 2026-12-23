"""First-day feelings, moods, who talks to whom, trust that takes days, and the database upgrade."""

import asyncio
import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from marsad_core.agent import StandardAgent
from marsad_core.coordinator import MAX_TRUST_PER_DAY, Coordinator
from marsad_core.depth import Bond, Depth, load_depth
from marsad_core.language import ARABIC_ONLY
from marsad_core.models import IncomingMessage, OutgoingMessage, RelationshipDelta
from marsad_core.mood import Mood, describe_mood, resting_mood
from marsad_core.store import SCHEMA_VERSION, Store
from marsad_core.words import feeling_of

DALIL_BONDS = load_depth(Path(__file__).resolve().parents[1] / "characters" / "dalil").bonds


class Clock:
    """A clock the tests move by hand, so nothing has to wait."""

    def __init__(self):
        self.now = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def wait(self, **time):
        self.now += timedelta(**time)


class Resident:
    """A character with a new line every time. The messages in FEELINGS change how it feels."""

    FEELINGS = {"kind": 0.025, "cold": -0.008, "hurtful": -0.025}

    def __init__(self, agent_id, *, bonds=(), initiative=0.5, traits=(), silent=False):
        self.manifest = SimpleNamespace(
            agent_id=agent_id, display_name=agent_id.title(), arabic_name=f"({agent_id})", initiative=initiative,
            baseline_traits=tuple(traits), depth=Depth(bonds=tuple(bonds)))
        self.silent = silent
        self.context_sources = []
        self.context = {}
        self.lines = 0

    async def initiate(self, channel_id):
        self.lines += 1
        return OutgoingMessage(self.manifest.agent_id, f"{self.manifest.agent_id} {self.lines}", channel_id)

    async def respond(self, message):
        for source in self.context_sources:
            self.context.update(await source(message.channel_id, message.author_id))
        return None if self.silent else await self.initiate(message.channel_id)

    async def select_memory(self, _message):
        return None

    async def reflect_relationship(self, message):
        step = self.FEELINGS.get(message.content)
        return RelationshipDelta(message.author_id, step, step / 2, -step) if step else None


async def make_world(folder, *residents, seed=1):
    store = Store(folder / "world.db")
    await store.initialize()
    clock = Clock()
    return Coordinator(residents, store, seed=seed, clock=clock), store, clock


async def say(coordinator, text, *, to="dalil", person="visitor"):
    send = AsyncMock()
    await coordinator.handle(IncomingMessage(person, person.title(), text, "dm", recipient_id=to), send)
    return [call.args[0] for call in send.await_args_list]


async def exchange(coordinator, **options):
    """Run one exchange and return who spoke, in order."""
    send = AsyncMock()
    await coordinator.initiate("observatory", send, **options)
    return [call.args[0].agent_id for call in send.await_args_list]


async def mood_of(coordinator, agent_id="dalil"):
    rest = resting_mood(coordinator.agents[agent_id].manifest)
    return (await coordinator.store.moods({agent_id: rest}, coordinator.clock()))[agent_id]


# ---------------- 1. first-day bonds ----------------

@pytest.mark.parametrize("first_use", [lambda c: say(c, "hello"), exchange], ids=["handle", "initiate"])
async def test_first_day_bonds_are_written_once_and_never_overwritten(tmp_path, first_use):
    dalil = Resident("dalil", bonds=DALIL_BONDS)
    coordinator, store, _ = await make_world(tmp_path, dalil, Resident("takwin"))
    await store.update_relationship("dalil", RelationshipDelta("burhan", affinity=-0.05))
    await first_use(coordinator)
    feelings = await store.relationships("dalil")
    assert feelings.pop("burhan") == {"affinity": -0.05, "trust": 0, "tension": 0}
    feelings.pop("visitor", None)
    assert feelings == {bond.target_id: {"affinity": bond.affinity, "trust": bond.trust, "tension": bond.tension}
                        for bond in DALIL_BONDS if bond.target_id != "burhan"}

    # The feelings move on, and a restart must not take them back to the first day.
    await store.update_relationship("dalil", RelationshipDelta("takwin", affinity=-0.08, tension=0.08))
    before = await store.relationships("dalil")
    await exchange(Coordinator([dalil, Resident("takwin")], Store(tmp_path / "world.db"), seed=1))
    assert await store.relationships("dalil") == before


async def test_two_first_messages_at_the_same_moment_both_wait_for_the_bonds(tmp_path, monkeypatch):
    coordinator, store, _ = await make_world(
        tmp_path, Resident("dalil", bonds=DALIL_BONDS), Resident("layan", bonds=[Bond("dalil", 0.3, 0.1, 0.0, "")]))
    write, known = store.initialize_bonds, []

    async def slow_write(*args):
        await asyncio.sleep(0.01)
        await write(*args)

    async def send(_message):
        known.append(len(await store.relationships("dalil")) >= len(DALIL_BONDS)
                     and "dalil" in await store.relationships("layan"))
    slow = AsyncMock(side_effect=slow_write)
    monkeypatch.setattr(store, "initialize_bonds", slow)
    await asyncio.gather(*(coordinator.handle(IncomingMessage(who, who, "hello", who, recipient_id=to), send)
                           for who, to in (("one", "dalil"), ("two", "layan"))))
    assert known == [True, True] and slow.await_count == 2


# ---------------- 2. moods ----------------

def test_resting_mood_comes_from_the_character():
    def rest(initiative, **traits):
        return resting_mood(SimpleNamespace(initiative=initiative, baseline_traits=tuple(traits.items())))
    assert rest(0.5, warmth=0.9).pleasure > rest(0.5, warmth=0.3).pleasure
    assert rest(0.8).energy > rest(0.2).energy
    assert rest(0.5, assertiveness=0.9).energy > rest(0.5, assertiveness=0.1).energy
    assert resting_mood(SimpleNamespace()) == Mood(0, 0)
    for initiative, warmth, openness, assertiveness in product((0, 1), repeat=4):
        extreme = rest(initiative, warmth=warmth, openness=openness, assertiveness=assertiveness)
        assert describe_mood(extreme) == describe_mood(Mood()), "nobody may be tired or low for good"


async def test_a_mood_goes_halfway_back_in_six_hours_even_across_a_restart(tmp_path):
    traits = [("warmth", 0.84), ("assertiveness", 0.3)]
    coordinator, store, clock = await make_world(tmp_path, Resident("dalil", initiative=0.7, traits=traits))
    rest = await mood_of(coordinator)
    assert rest.pleasure > 0 and rest.energy > 0
    await store.nudge_mood("dalil", Mood(-0.6, 0.4), rest, clock())
    clock.wait(hours=3)
    await mood_of(coordinator)  # reading must not change what is saved
    clock.wait(hours=3)
    restarted = Store(tmp_path / "world.db")
    after = (await restarted.moods({"dalil": rest}, clock()))["dalil"]
    assert (after.pleasure, after.energy) == pytest.approx((rest.pleasure - 0.3, rest.energy + 0.2))
    await restarted.nudge_mood("dalil", Mood(0.1, 0), rest, clock())  # lands on the mood as it is by now
    clock.wait(hours=6)
    after = await mood_of(coordinator)
    assert (after.pleasure, after.energy) == pytest.approx((rest.pleasure - 0.1, rest.energy + 0.1))
    clock.wait(days=3)
    after = await mood_of(coordinator)
    assert (after.pleasure, after.energy) == pytest.approx((rest.pleasure, rest.energy), abs=0.001)
    clock.wait(days=-9)  # someone corrected the clock of the computer
    assert (await mood_of(coordinator)).pleasure == pytest.approx(rest.pleasure - 0.2)


async def test_messages_nudge_the_mood_a_little_and_never_past_the_limits(tmp_path):
    coordinator, store, clock = await make_world(tmp_path, Resident("dalil"), Resident("layan"))
    change = {}
    for text in ("hello", "kind", "hurtful"):
        before = await mood_of(coordinator)
        await say(coordinator, text)
        after = await mood_of(coordinator)
        change[text] = after.pleasure - before.pleasure
    assert change["hurtful"] < 0 < change["hello"] < change["kind"]
    assert max(map(abs, change.values())) <= 0.15
    assert await mood_of(coordinator, "layan") == Mood()

    for _ in range(4):
        await store.nudge_mood("dalil", Mood(0.5, -0.5), Mood(), clock())
    assert await mood_of(coordinator) == Mood(1, -1)


async def test_a_finished_exchange_lifts_the_mood_and_a_broken_one_lowers_it(tmp_path):
    residents = [Resident(name) for name in ("dalil", "layan", "burhan")]
    coordinator, _, _ = await make_world(tmp_path, *residents)
    assert await exchange(coordinator, turns=1) and await exchange(coordinator, turns=4, cast={"dalil"}) == ["dalil"]
    assert await mood_of(coordinator) == Mood(), "nobody could answer, so there is nothing to feel"

    assert len(await exchange(coordinator, turns=4, cast={"dalil", "layan"})) == 4
    after_good = await mood_of(coordinator)
    assert after_good.pleasure > 0 > after_good.energy
    assert await mood_of(coordinator, "layan") == after_good
    assert await mood_of(coordinator, "burhan") == Mood()

    residents[1].silent = True
    residents[1].manifest.initiative = 0
    assert await exchange(coordinator, turns=4, cast={"dalil", "layan"}) == ["dalil"]
    assert (await mood_of(coordinator)).pleasure < after_good.pleasure


async def test_kind_words_between_characters_move_the_mood_less_than_a_persons(tmp_path):
    coordinator, _, _ = await make_world(tmp_path, Resident("dalil", initiative=0), Resident("layan"))
    coordinator.agents["layan"].initiate = AsyncMock(return_value=OutgoingMessage("layan", "kind", "observatory"))
    assert await exchange(coordinator) == ["layan", "dalil"]
    # Both had the same exchange, and only Dalil heard the kind word.
    before = (await mood_of(coordinator)).pleasure
    from_layan = before - (await mood_of(coordinator, "layan")).pleasure
    await say(coordinator, "kind")
    from_a_person = (await mood_of(coordinator)).pleasure - before
    assert 0 < from_layan < from_a_person / 2


async def test_kind_words_between_characters_wear_a_rivalry_down_slowly(tmp_path):
    rivals = Resident("dalil", initiative=0, bonds=[Bond("layan", 0.1, 0.0, 0.3, "An old argument")])
    coordinator, store, _ = await make_world(tmp_path, rivals, Resident("layan"))
    coordinator.agents["layan"].initiate = AsyncMock(return_value=OutgoingMessage("layan", "kind", "observatory"))
    for _ in range(10):
        await exchange(coordinator)
    bond = (await store.relationships("dalil"))["layan"]
    # Ten kind words from a person would have taken 0.25 off the tension.
    assert 0.2 < bond["tension"] < 0.3 and 0.1 < bond["affinity"] < 0.2


async def test_the_mood_reaches_the_prompt(tmp_path):
    for name in ("personality.md", "lore.md"):
        (tmp_path / name).write_text("text", encoding="utf-8")
    manifest = SimpleNamespace(
        agent_id="dalil", display_name="Dalil", arabic_name="دليل", role="The Observer", style="Quiet", model="",
        initiative=0.5, memory_threshold=0.6, baseline_traits=(), depth=Depth(), repo_root=tmp_path)
    provider = SimpleNamespace(generate=AsyncMock(return_value="Evening."))
    store = Store(tmp_path / "world.db")
    await store.initialize()
    clock = Clock()
    coordinator = Coordinator([StandardAgent(manifest, provider, store)], store, clock=clock)
    await store.nudge_mood("dalil", Mood(-0.5, -0.1), Mood(), clock())
    await say(coordinator, "hello")
    await exchange(coordinator, turns=1)
    for call in provider.generate.await_args_list:
        assert "your_mood" in call.kwargs["prompt"] and "a little low" in call.kwargs["prompt"]
    assert provider.generate.await_count == 2


def test_mood_words_are_plain_and_never_blame_or_ask_anyone():
    steps = [step / 10 for step in range(-10, 11)]
    words = {describe_mood(Mood(pleasure, energy)) for pleasure, energy in product(steps, steps)}
    assert len(words) == 9
    blame = re.compile(r"\b(you|your|because|fault|blame|help|fix|cheer|need|please|sorry|should|must)\b|[?!]", re.I)
    for text in words:
        assert len(text.split()) <= 8 and not blame.search(text), text


@pytest.mark.parametrize("broken", ["moods", "nudge_mood", "feelings_toward", "initialize_bonds", "gain_trust"])
async def test_a_failing_mood_or_bond_never_stops_a_reply(tmp_path, monkeypatch, caplog, broken):
    coordinator, store, _ = await make_world(tmp_path, Resident("dalil", bonds=DALIL_BONDS), Resident("layan"))
    monkeypatch.setattr(store, broken, AsyncMock(side_effect=sqlite3.OperationalError("database is locked")))
    assert len(await say(coordinator, "kind")) == 1
    assert len(await exchange(coordinator, turns=4)) == 4
    assert len(await store.visible_history("dalil", "dm", 10)) == 2
    assert "database is locked" in caplog.text


# ---------------- 3. who talks to whom ----------------

def without_writing(store, monkeypatch):
    """Keep a long series of exchanges fast, and the moods and feelings in it unchanged."""
    for name in ("add_message", "nudge_mood"):
        monkeypatch.setattr(store, name, AsyncMock())


async def test_strong_feelings_draw_an_answer_and_nobody_is_shut_out(tmp_path, monkeypatch):
    coordinator, store, _ = await make_world(
        tmp_path, Resident("dalil"),
        Resident("layan", initiative=0, bonds=[Bond("dalil", 0.9, 0.0, 0.0, "")]),
        Resident("rawiya", initiative=0, bonds=[Bond("dalil", 0.0, 0.0, 0.9, "")]),
        Resident("nader", initiative=0),
        Resident("burhan", initiative=0, bonds=[Bond("dalil", -0.9, -0.9, 0.0, "")]))
    without_writing(store, monkeypatch)
    answers = Counter([(await exchange(coordinator))[1] for _ in range(120)])
    assert set(answers) == {"layan", "rawiya", "nader", "burhan"}
    assert min(answers["layan"], answers["rawiya"]) > 2 * max(answers["nader"], answers["burhan"])

    # However strong her feelings are, someone outside the cast stays outside.
    for _ in range(20):
        assert set(await exchange(coordinator, turns=4, cast={"dalil", "nader"})) == {"dalil", "nader"}


async def test_tired_characters_open_fewer_conversations(tmp_path, monkeypatch):
    coordinator, store, clock = await make_world(tmp_path, *map(Resident, ("dalil", "layan", "burhan")))
    await store.nudge_mood("dalil", Mood(0, -1), Mood(), clock())
    without_writing(store, monkeypatch)
    openers = Counter([(await exchange(coordinator, turns=1))[0] for _ in range(100)])
    assert 0 < openers["dalil"] < min(openers["layan"], openers["burhan"]) / 2

    clock.wait(days=2)
    openers = Counter([(await exchange(coordinator, turns=1))[0] for _ in range(100)])
    assert openers["dalil"] > 20, "a rested character opens about as often as the others"


async def test_the_same_seed_gives_the_same_conversations(tmp_path, monkeypatch):
    async def evening(folder, seed):
        folder.mkdir()
        cast = [Resident(name, initiative=0.3 + index / 10, bonds=[Bond("dalil", index / 10, 0, 0.2, "")])
                for index, name in enumerate(("takwin", "layan", "burhan", "nader"))]
        coordinator, store, clock = await make_world(folder, Resident("dalil"), *cast, seed=seed)
        monkeypatch.setattr(store, "add_message", AsyncMock())
        spoken = []
        for _ in range(3):
            spoken.append(await exchange(coordinator, turns=4))
            clock.wait(minutes=20)
        return spoken
    assert await evening(tmp_path / "a", seed=5) == await evening(tmp_path / "b", seed=5)


# ---------------- 4. trust that grows with time ----------------

async def test_one_evening_cannot_farm_trust(tmp_path, monkeypatch):
    dalil = Resident("dalil")
    coordinator, store, clock = await make_world(tmp_path, dalil)
    without_writing(store, monkeypatch)
    await say(coordinator, "hello")
    first = (await store.relationships("dalil"))["visitor"]["trust"]
    assert 0 < first < 0.02
    for _ in range(11):
        await say(coordinator, "kind")
    # A restart on the same day does not start a new allowance.
    coordinator = Coordinator([dalil], Store(tmp_path / "world.db"), clock=clock)
    await say(coordinator, "kind")
    evening = (await store.relationships("dalil"))["visitor"]
    assert evening["trust"] == pytest.approx(MAX_TRUST_PER_DAY) and evening["trust"] < 0.12
    assert evening["affinity"] == pytest.approx(12 * 0.025), "only trust has a daily limit"

    await say(coordinator, "hello", person="friend")
    assert (await store.relationships("dalil"))["friend"]["trust"] == pytest.approx(first)
    clock.wait(days=1)
    await say(coordinator, "hello")
    assert (await store.relationships("dalil"))["visitor"]["trust"] == pytest.approx(MAX_TRUST_PER_DAY + first)


async def test_ordinary_talk_opens_the_layers_after_days(tmp_path, monkeypatch):
    coordinator, store, clock = await make_world(tmp_path, Resident("dalil"))
    without_writing(store, monkeypatch)
    opened = {}
    for day in range(1, 13):
        for _ in range(5):
            await say(coordinator, "hello")
        trust = (await store.relationships("dalil"))["visitor"]["trust"]
        for level in (0.12, 0.3, 0.4):
            if trust >= level:
                opened.setdefault(level, day)
        clock.wait(days=1)
    assert opened == {0.12: 4, 0.3: 9, 0.4: 12}


async def test_unanswered_and_unkind_messages_earn_no_trust(tmp_path):
    coordinator, store, _ = await make_world(tmp_path, Resident("dalil", silent=True), Resident("layan"))
    assert await say(coordinator, "hello") == []
    assert "visitor" not in await store.relationships("dalil")
    for text, trust in (("hurtful", -0.0125), ("cold", -0.0165)):
        assert len(await say(coordinator, text, to="layan")) == 1
        assert (await store.relationships("layan"))["visitor"]["trust"] == pytest.approx(trust)


# ---------------- one activity a day ----------------

async def test_a_day_is_recorded_only_once(tmp_path):
    path = tmp_path / "world.db"
    await Store(path).initialize()
    # A store of its own for each call: like separate processes, they do not wait for each other's lock.
    await asyncio.gather(*(Store(path).ensure_daily_activity("dalil", "Walking", f"2026-03-01T{hour}:00", "later")
                           for hour in range(10, 16)))
    store = Store(path)
    await store.ensure_daily_activity("dalil", "A second plan", "2026-03-01T17:00", "later")
    assert await store.activities("dalil", limit=10) == ["Walking"]
    await store.ensure_daily_activity("dalil", "Drawing", "2026-03-02T09:00", "later")
    await store.ensure_daily_activity("layan", "Reading", "2026-03-01T09:00", "later")
    assert await store.activities("dalil", limit=10) == ["Drawing", "Walking"]
    assert await store.activities("layan", limit=10) == ["Reading"]


# ---------------- 5. upgrading the database ----------------

# Exactly what version 2 of the program created. Never update this text.
VERSION_2 = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY, external_id TEXT, author_id TEXT NOT NULL,
    author_name TEXT NOT NULL, content TEXT NOT NULL, channel_id TEXT NOT NULL,
    guild_id TEXT, recipient_id TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_scope
    ON messages(channel_id, recipient_id, id DESC);
CREATE TABLE IF NOT EXISTS memories(
    id INTEGER PRIMARY KEY, agent_id TEXT NOT NULL, summary TEXT NOT NULL,
    importance REAL NOT NULL CHECK(importance BETWEEN 0 AND 1),
    subject_id TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS relationships(
    agent_id TEXT NOT NULL, target_id TEXT NOT NULL,
    affinity REAL NOT NULL DEFAULT 0, trust REAL NOT NULL DEFAULT 0,
    tension REAL NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(agent_id, target_id)
);
CREATE TABLE IF NOT EXISTS traits(
    agent_id TEXT NOT NULL, name TEXT NOT NULL, value REAL NOT NULL,
    baseline REAL NOT NULL, PRIMARY KEY(agent_id, name)
);
CREATE TABLE IF NOT EXISTS activities(
    id INTEGER PRIMARY KEY, agent_id TEXT NOT NULL, description TEXT NOT NULL,
    starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'planned'
);
ALTER TABLE memories ADD COLUMN channel_id TEXT;
CREATE INDEX IF NOT EXISTS idx_memories_scope ON memories(agent_id, channel_id);
INSERT OR REPLACE INTO meta VALUES('schema_version', '2');
"""


def build_version_2(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(VERSION_2)
    db.executemany(
        """INSERT INTO messages(external_id, author_id, author_name, content, channel_id, guild_id, recipient_id,
           created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
        [(str(day), "102", "Ahmed", f"رسالة {day}", "dm", None, "dalil", f"2026-02-0{day}T18:00:00+00:00")
         for day in range(1, 6)])
    db.executemany(
        "INSERT INTO memories(agent_id, summary, importance, subject_id, channel_id) VALUES(?, ?, ?, ?, ?)",
        [("dalil", "Ahmed said: تذكر الموعد", 0.85, "102", "dm"), ("layan", "older, no channel", 0.4, None, None)])
    db.executemany(
        """INSERT INTO relationships(agent_id, target_id, affinity, trust, tension, updated_at)
           VALUES(?, ?, ?, ?, ?, '2026-02-05 18:00:00')""",
        [("dalil", "102", 0.4, 0.2, -0.1), ("dalil", "takwin", -0.3, 0.05, 0.6), ("dalil", "dalil", 0.1, 0.05, -0.1)])
    db.execute("INSERT INTO traits VALUES('dalil', 'warmth', 0.7, 0.62)")
    db.execute("INSERT INTO activities(agent_id, description, starts_at, ends_at) VALUES('dalil', 'Walking', 'a', 'b')")
    db.commit()
    db.close()


def contents(path):
    """Every row and every CREATE statement in the file, by name."""
    db = sqlite3.connect(path)
    made = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"))
    tables = [name for name, sql in made.items() if sql.startswith("CREATE TABLE")]
    rows = {name: db.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in tables}
    db.close()
    return made, rows


async def test_a_version_2_database_is_upgraded_in_place_without_losing_a_row(tmp_path):
    path = tmp_path / "al_marsad.db"
    build_version_2(path)
    old_made, old_rows = contents(path)
    assert old_rows["meta"] == [("schema_version", "2")] and all(old_rows.values())

    store = Store(path)
    for _start in range(2):  # the second start must find nothing left to do
        await store.initialize()
        made, rows = contents(path)
        assert rows.pop("meta") == [("schema_version", str(SCHEMA_VERSION))]
        assert {name: rows[name] for name in old_rows if name != "meta"} == {
            name: old for name, old in old_rows.items() if name != "meta"}
        assert {name: made[name] for name in old_made} == old_made, "an old table was rebuilt"
        assert set(rows) - set(old_rows) == {"moods", "trust_gains"}

    # The upgraded file works at once, and what the characters felt before still counts.
    coordinator = Coordinator([Resident("dalil", bonds=DALIL_BONDS), Resident("takwin")], store, clock=Clock())
    assert len(await say(coordinator, "hello", person="102")) == 1
    feelings = await store.relationships("dalil")
    assert feelings["takwin"] == {"affinity": -0.3, "trust": 0.05, "tension": 0.6}
    assert feelings["102"]["affinity"] == 0.4 and 0.2 < feelings["102"]["trust"] < 0.22
    assert {bond.target_id for bond in DALIL_BONDS} <= set(feelings)
    assert (await mood_of(coordinator)).pleasure > 0
    assert SCHEMA_VERSION == 3


# ---------------- when someone says they feel bad ----------------

@pytest.mark.parametrize("text, feeling", [
    ("أنا تعبان", "tired"),
    ("انا تعبانه مره اليوم", "tired"),
    ("والله تعبان اليوم", "tired"),
    ("تعبت من الشغل", "tired"),
    ("أنا تعبان وش أسوي؟", "tired"),
    ("أحس بتعب", "tired"),
    ("أنا مُتْعَب جدًا", "tired"),
    ("أنا حزين", "sad"),
    ("أشعر بالحزن", "sad"),
    ("أنا مرة زعلانة", "sad"),
    ("مرحبا، متضايق شوي", "sad"),
    ("ضايق صدري", "sad"),
    ("أنا مهموم شوي", "worried"),
    ("قلقان من الاختبار", "worried"),
    ("عندي اختبار وأنا خايف", "worried"),
    ("أشعر بالقلق", "worried"),
    ("I'm tired", "tired"),
    ("I’m so tired today", "tired"),
    ("im exhausted", "tired"),
    ("So tired...", "tired"),
    ("I feel really sad", "sad"),
    ("I am feeling down", "sad"),
    ("I feel really down", "sad"),
    ("I'm really feeling so down today", "sad"),
    ("Hi! I've been a bit worried lately", "worried"),
    ("I'm not sad, I'm tired", "tired"),
    # not about the speaker, not now, or not true
    ("أنا مو تعبان", ""),
    ("ما تعبت", ""),
    ("ماني زعلان", ""),
    ("لست حزينا", ""),
    ("ما أحس بتعب", ""),
    ("مو ضايق صدري", ""),
    ("أنت تعبان؟", ""),
    ("تعبان؟", ""),
    ("ليش زعلان", ""),
    ("هل أنا حزين", ""),
    ("شفت فيلم حزين", ""),
    ("أنا شفت فيلم حزين", ""),
    ("أمي تعبت", ""),
    ("تعبت أمي اليوم", ""),
    ("إذا أنا تعبان أنام", ""),
    ("يقول إني زعلان", ""),
    ("كيف حالك اليوم؟", ""),
    ("I'm not tired", ""),
    ("I am never sad", ""),
    ("I don't feel sad", ""),
    ("Are you tired?", ""),
    ("She is sad", ""),
    ("What a sad story", ""),
    ("I'm down for tea", ""),
    ("When I'm tired I drink tea", ""),
    ("I'm tired of this song", ""),
    ("", ""),
])
def test_a_person_who_feels_bad_is_noticed(text, feeling):
    assert feeling_of(text) == feeling


@pytest.mark.parametrize("reactions", [(), (("sadness", "Offers to walk along."),)])
async def test_the_prompt_says_that_someone_feels_bad_and_nothing_is_stored(tmp_path, reactions):
    for name in ("personality.md", "lore.md"):
        (tmp_path / name).write_text("text", encoding="utf-8")
    manifest = SimpleNamespace(
        agent_id="dalil", display_name="Dalil", arabic_name="دليل", role="", style="", model="", repo_root=tmp_path,
        baseline_traits=(), initiative=0.5, memory_threshold=0.6, depth=Depth(reactions=reactions))
    store = Store(tmp_path / "test.db")
    await store.initialize()
    provider = SimpleNamespace(generate=AsyncMock(return_value="reply"))
    agent = StandardAgent(manifest, provider, store)

    async def last_line(text):
        message = IncomingMessage("visitor", "Visitor", text, "majlis")
        assert await agent.select_memory(message) is None
        await agent.respond(message)
        return provider.generate.await_args.kwargs["prompt"].splitlines()[-1]

    noticed = await last_line("أنا تعبان اليوم")
    assert "they feel tired" in noticed and noticed.endswith(" " + ARABIC_ONLY)
    assert ('the way Dalil answers sadness: "Offers to walk along."' in noticed) == bool(reactions)
    assert "they feel" not in await last_line("أنا مو تعبان اليوم")
    assert "they feel sad" in await last_line("I'm sad")
