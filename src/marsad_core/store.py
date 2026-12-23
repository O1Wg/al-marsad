from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

from .depth import Bond
from .models import IncomingMessage, Memory, RelationshipDelta
from .mood import Mood

# Version 3 only adds the tables moods and trust_gains. Tables from version 2 are
# never rebuilt or copied, so an upgrade cannot lose a row.
SCHEMA_VERSION = 3
# Each character keeps at most this many memories per channel; the least
# important (then oldest) are dropped first.
MAX_MEMORIES_PER_CHANNEL = 200


class Store:
    def __init__(self, path: Path):
        self.path = path
        self._lock = asyncio.Lock()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    async def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        async with self._lock:
            await asyncio.to_thread(self._initialize_sync)

    def _initialize_sync(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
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
                CREATE TABLE IF NOT EXISTS moods(
                    agent_id TEXT PRIMARY KEY,
                    pleasure REAL NOT NULL CHECK(pleasure BETWEEN -1 AND 1),
                    energy REAL NOT NULL CHECK(energy BETWEEN -1 AND 1), updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trust_gains(
                    agent_id TEXT NOT NULL, target_id TEXT NOT NULL, day TEXT NOT NULL,
                    gained REAL NOT NULL, PRIMARY KEY(agent_id, target_id)
                );
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(memories)")}
            if "channel_id" not in columns:
                db.execute("ALTER TABLE memories ADD COLUMN channel_id TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS idx_memories_scope ON memories(agent_id, channel_id)")
            db.execute("INSERT OR REPLACE INTO meta VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))

    async def backup(self, destination: Path) -> None:
        """Write a consistent copy of the database, even while the app is running."""
        def copy() -> None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            source, target = self._connect(), sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
        async with self._lock:
            await asyncio.to_thread(copy)

    async def add_message(self, message: IncomingMessage) -> None:
        async with self._lock:
            await asyncio.to_thread(self._add_message_sync, message)

    def _add_message_sync(self, message: IncomingMessage) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO messages(external_id, author_id, author_name, content, channel_id,
                   guild_id, recipient_id, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
                (message.message_id, message.author_id, message.author_name, message.content,
                 message.channel_id, message.guild_id, message.recipient_id, message.created_at.isoformat()),
            )

    async def visible_history(self, agent_id: str, channel_id: str, limit: int) -> list[dict[str, str]]:
        def query() -> list[dict[str, str]]:
            with self._connect() as db:
                rows = db.execute(
                    """SELECT author_name, content FROM messages WHERE channel_id = ?
                       AND (recipient_id IS NULL OR recipient_id = ? OR author_id = ?)
                       ORDER BY id DESC LIMIT ?""", (channel_id, agent_id, agent_id, limit),
                ).fetchall()
                return [dict(row) for row in reversed(rows)]
        async with self._lock:
            return await asyncio.to_thread(query)

    async def add_memory(self, agent_id: str, memory: Memory, *, channel_id: str) -> None:
        async with self._lock:
            await asyncio.to_thread(self._add_memory_sync, agent_id, memory, channel_id)

    def _add_memory_sync(self, agent_id: str, memory: Memory, channel_id: str) -> None:
        importance = max(0.0, min(1.0, memory.importance))
        with self._connect() as db:
            repeated = db.execute(
                "SELECT id FROM memories WHERE agent_id = ? AND channel_id = ? AND summary = ?",
                (agent_id, channel_id, memory.summary),
            ).fetchone()
            if repeated:
                db.execute("UPDATE memories SET importance = max(importance, ?) WHERE id = ?",
                           (importance, repeated["id"]))
                return
            db.execute(
                "INSERT INTO memories(agent_id, summary, importance, subject_id, channel_id) VALUES(?, ?, ?, ?, ?)",
                (agent_id, memory.summary, importance, memory.subject_id, channel_id),
            )
            db.execute(
                """DELETE FROM memories WHERE agent_id = ? AND channel_id = ? AND id NOT IN (
                       SELECT id FROM memories WHERE agent_id = ? AND channel_id = ?
                       ORDER BY importance DESC, id DESC LIMIT ?)""",
                (agent_id, channel_id, agent_id, channel_id, MAX_MEMORIES_PER_CHANNEL),
            )

    async def memories(self, agent_id: str, limit: int, *, channel_id: str) -> list[str]:
        def query() -> list[str]:
            with self._connect() as db:
                rows = db.execute(
                    """SELECT summary FROM memories WHERE agent_id = ? AND channel_id = ?
                       ORDER BY importance DESC, id DESC LIMIT ?""",
                    (agent_id, channel_id, limit),
                ).fetchall()
                return [str(row[0]) for row in rows]
        async with self._lock:
            return await asyncio.to_thread(query)

    async def update_relationship(self, agent_id: str, delta: RelationshipDelta, max_step: float = 0.08) -> None:
        values = [max(-max_step, min(max_step, x)) for x in (delta.affinity, delta.trust, delta.tension)]
        def update() -> None:
            with self._connect() as db:
                db.execute(
                    """INSERT INTO relationships(agent_id,target_id,affinity,trust,tension) VALUES(?,?,?,?,?)
                    ON CONFLICT(agent_id,target_id) DO UPDATE SET
                    affinity=max(-1,min(1,affinity+excluded.affinity)),
                    trust=max(-1,min(1,trust+excluded.trust)),
                    tension=max(-1,min(1,tension+excluded.tension)),updated_at=CURRENT_TIMESTAMP""",
                    (agent_id, delta.target_id, *values),
                )
        async with self._lock:
            await asyncio.to_thread(update)

    async def relationships(self, agent_id: str) -> dict[str, dict[str, float]]:
        def query() -> dict[str, dict[str, float]]:
            with self._connect() as db:
                rows = db.execute("SELECT target_id, affinity, trust, tension FROM relationships WHERE agent_id=?", (agent_id,)).fetchall()
                return {str(r[0]): {"affinity": r[1], "trust": r[2], "tension": r[3]} for r in rows}
        async with self._lock:
            return await asyncio.to_thread(query)

    async def feelings_toward(self, target_id: str) -> dict[str, dict[str, float]]:
        """The same numbers seen from the other side: who feels what about target_id."""
        def query() -> dict[str, dict[str, float]]:
            with self._connect() as db:
                rows = db.execute("SELECT agent_id, affinity, trust, tension FROM relationships WHERE target_id=?",
                                  (target_id,)).fetchall()
                return {str(r[0]): {"affinity": r[1], "trust": r[2], "tension": r[3]} for r in rows}
        async with self._lock:
            return await asyncio.to_thread(query)

    async def initialize_bonds(self, agent_id: str, bonds: Iterable[Bond]) -> None:
        """Write first-day feelings. A relationship that already exists keeps its own values."""
        def initialize() -> None:
            with self._connect() as db:
                db.executemany(
                    """INSERT OR IGNORE INTO relationships(agent_id,target_id,affinity,trust,tension)
                       VALUES(?,?,max(-1,min(1,?)),max(-1,min(1,?)),max(-1,min(1,?)))""",
                    [(agent_id, bond.target_id, bond.affinity, bond.trust, bond.tension) for bond in bonds],
                )
        async with self._lock:
            await asyncio.to_thread(initialize)

    async def gain_trust(self, agent_id: str, target_id: str, amount: float, *, day: str,
                         daily_limit: float) -> None:
        """Add trust, but never more than daily_limit for the same two on the same day."""
        def gain() -> None:
            with self._connect() as db:
                row = db.execute("SELECT gained FROM trust_gains WHERE agent_id=? AND target_id=? AND day=?",
                                 (agent_id, target_id, day)).fetchone()
                gained = row["gained"] if row else 0.0
                step = min(amount, daily_limit - gained)
                if step <= 0:
                    return
                db.execute("INSERT OR REPLACE INTO trust_gains(agent_id,target_id,day,gained) VALUES(?,?,?,?)",
                           (agent_id, target_id, day, gained + step))
                db.execute(
                    """INSERT INTO relationships(agent_id,target_id,trust) VALUES(?,?,?)
                    ON CONFLICT(agent_id,target_id) DO UPDATE SET
                    trust=max(-1,min(1,trust+excluded.trust)),updated_at=CURRENT_TIMESTAMP""",
                    (agent_id, target_id, step),
                )
        async with self._lock:
            await asyncio.to_thread(gain)

    async def moods(self, resting: Mapping[str, Mood], now: datetime) -> dict[str, Mood]:
        """How each character in resting feels right now; resting holds where each one settles."""
        def query() -> dict[str, Mood]:
            with self._connect() as db:
                return {agent_id: self._mood_sync(db, agent_id, rest, now) for agent_id, rest in resting.items()}
        async with self._lock:
            return await asyncio.to_thread(query)

    async def nudge_mood(self, agent_id: str, change: Mood, rest: Mood, now: datetime) -> None:
        def update() -> None:
            with self._connect() as db:
                mood = self._mood_sync(db, agent_id, rest, now).nudged(change)
                db.execute("INSERT OR REPLACE INTO moods(agent_id,pleasure,energy,updated_at) VALUES(?,?,?,?)",
                           (agent_id, mood.pleasure, mood.energy, now.isoformat()))
        async with self._lock:
            await asyncio.to_thread(update)

    def _mood_sync(self, db: sqlite3.Connection, agent_id: str, rest: Mood, now: datetime) -> Mood:
        row = db.execute("SELECT pleasure, energy, updated_at FROM moods WHERE agent_id=?", (agent_id,)).fetchone()
        if row is None:
            return rest
        saved_at = datetime.fromisoformat(row["updated_at"])
        return Mood(row["pleasure"], row["energy"]).settled(rest, (now - saved_at).total_seconds())

    async def initialize_traits(self, agent_id: str, traits: Iterable[tuple[str, float]]) -> None:
        def initialize() -> None:
            with self._connect() as db:
                db.executemany(
                    "INSERT OR IGNORE INTO traits(agent_id,name,value,baseline) VALUES(?,?,?,?)",
                    ((agent_id, name, max(0.0, min(1.0, value)), max(0.0, min(1.0, value)))
                     for name, value in traits),
                )
        async with self._lock:
            await asyncio.to_thread(initialize)

    async def evolve_trait(self, agent_id: str, name: str, delta: float,
                           *, max_step: float = 0.01, max_drift: float = 0.20) -> None:
        step = max(-max_step, min(max_step, delta))
        def evolve() -> None:
            with self._connect() as db:
                db.execute(
                    """UPDATE traits SET value=max(0,min(1,max(baseline-?,min(baseline+?,value+?))))
                       WHERE agent_id=? AND name=?""",
                    (max_drift, max_drift, step, agent_id, name),
                )
        async with self._lock:
            await asyncio.to_thread(evolve)

    async def traits(self, agent_id: str) -> dict[str, float]:
        def query() -> dict[str, float]:
            with self._connect() as db:
                rows = db.execute("SELECT name,value FROM traits WHERE agent_id=? ORDER BY name", (agent_id,)).fetchall()
                return {str(row[0]): float(row[1]) for row in rows}
        async with self._lock:
            return await asyncio.to_thread(query)

    async def ensure_daily_activity(self, agent_id: str, description: str, starts_at: str, ends_at: str) -> None:
        def insert() -> None:
            with self._connect() as db:
                # One statement, so two processes planning at the same midnight cannot record a day twice.
                db.execute(
                    """INSERT INTO activities(agent_id,description,starts_at,ends_at) SELECT ?,?,?,?
                       WHERE NOT EXISTS (SELECT 1 FROM activities
                                         WHERE agent_id=? AND substr(starts_at,1,10)=substr(?,1,10))""",
                    (agent_id, description, starts_at, ends_at, agent_id, starts_at),
                )
        async with self._lock:
            await asyncio.to_thread(insert)

    async def activities(self, agent_id: str, limit: int = 3) -> list[str]:
        def query() -> list[str]:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT description FROM activities WHERE agent_id=? ORDER BY starts_at DESC LIMIT ?",
                    (agent_id, limit),
                ).fetchall()
                return [str(row[0]) for row in rows]
        async with self._lock:
            return await asyncio.to_thread(query)

