from pathlib import Path

import pytest

from marsad_core.models import IncomingMessage, Memory, RelationshipDelta
from marsad_core.store import Store


@pytest.mark.asyncio
async def test_direct_messages_are_private(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    await store.add_message(IncomingMessage("human", "Human", "private", "dm", recipient_id="dalil"))
    assert len(await store.visible_history("dalil", "dm", 10)) == 1
    assert await store.visible_history("layan", "dm", 10) == []


@pytest.mark.asyncio
async def test_relationship_changes_are_bounded(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    for _ in range(100):
        await store.update_relationship("dalil", RelationshipDelta("human", 1, 1, -1))
    values = (await store.relationships("dalil"))["human"]
    assert values == {"affinity": 1.0, "trust": 1.0, "tension": -1.0}


@pytest.mark.asyncio
async def test_personality_evolution_is_gradual_and_bounded(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    await store.initialize_traits("dalil", [("warmth", 0.5)])
    for _ in range(100):
        await store.evolve_trait("dalil", "warmth", 1.0)
    assert (await store.traits("dalil"))["warmth"] == pytest.approx(0.7)



@pytest.mark.asyncio
async def test_repeated_memories_are_merged_and_capped(tmp_path: Path, monkeypatch):
    from marsad_core import store as store_module

    monkeypatch.setattr(store_module, "MAX_MEMORIES_PER_CHANNEL", 3)
    store = Store(tmp_path / "test.db")
    await store.initialize()
    await store.add_memory("dalil", Memory("a", 0.4), channel_id="c")
    await store.add_memory("dalil", Memory("a", 0.9), channel_id="c")
    assert await store.memories("dalil", 10, channel_id="c") == ["a"]
    for index in range(5):
        await store.add_memory("dalil", Memory(f"m{index}", 0.3), channel_id="c")
    kept = await store.memories("dalil", 10, channel_id="c")
    assert len(kept) == 3 and kept[0] == "a"
