from datetime import datetime
from pathlib import Path

import pytest

from al_marsad.maintenance import backup_database, in_quiet_hours
from marsad_core.config import load_world
from marsad_core.models import Memory
from marsad_core.store import Store


def test_quiet_hours_cover_daytime_and_overnight_ranges():
    assert in_quiet_hours(datetime(2026, 1, 1, 3), (1, 7))
    assert not in_quiet_hours(datetime(2026, 1, 1, 7), (1, 7))
    assert in_quiet_hours(datetime(2026, 1, 1, 23), (22, 6))
    assert in_quiet_hours(datetime(2026, 1, 1, 2), (22, 6))
    assert not in_quiet_hours(datetime(2026, 1, 1, 12), (22, 6))
    assert not in_quiet_hours(datetime(2026, 1, 1, 3), None)
    assert not in_quiet_hours(datetime(2026, 1, 1, 3), (5, 5))


@pytest.mark.asyncio
async def test_backup_is_readable_and_old_copies_are_pruned(tmp_path: Path):
    store = Store(tmp_path / "live.db")
    await store.initialize()
    await store.add_memory("dalil", Memory("kept", 0.9), channel_id="c")
    backups = tmp_path / "backups"
    for day in (1, 2, 3):
        await backup_database(store, backups, keep=2, today=datetime(2026, 1, day))
    names = sorted(path.name for path in backups.iterdir())
    assert names == ["al_marsad-20260102.db", "al_marsad-20260103.db"]
    restored = Store(backups / names[-1])
    assert await restored.memories("dalil", 5, channel_id="c") == ["kept"]


@pytest.mark.asyncio
async def test_backup_can_be_turned_off(tmp_path: Path):
    store = Store(tmp_path / "live.db")
    await store.initialize()
    assert await backup_database(store, tmp_path / "backups", keep=0) is None
    assert not (tmp_path / "backups").exists()


def test_world_config_reads_quiet_hours_and_backups():
    config = load_world(Path(__file__).parents[1] / "config" / "world.toml")
    assert config.quiet_hours == (1, 7)
    assert config.backup_keep == 7
