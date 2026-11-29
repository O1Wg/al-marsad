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

