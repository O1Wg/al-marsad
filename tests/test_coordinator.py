from pathlib import Path

import pytest

from marsad_core.agent import StandardAgent
from marsad_core.config import load_manifest
from marsad_core.coordinator import Coordinator
from marsad_core.models import IncomingMessage
from marsad_core.provider import RuleBasedProvider
from marsad_core.store import Store


@pytest.mark.asyncio
async def test_dm_only_routes_to_recipient(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    root = Path(__file__).parents[2] / "dalil"
    dalil = StandardAgent(load_manifest(root), RuleBasedProvider(1), store)
    coordinator = Coordinator([dalil], store, seed=1)
    sent = []
    await coordinator.handle(IncomingMessage("human", "Human", "hello", "dm", recipient_id="nobody"), sent.append)
    assert sent == []


@pytest.mark.asyncio
async def test_response_is_persisted_with_private_scope(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    root = Path(__file__).parents[2] / "dalil"
    dalil = StandardAgent(load_manifest(root), RuleBasedProvider(1), store)
    coordinator = Coordinator([dalil], store, seed=1)

    async def send(_message):
        return None

    await coordinator.handle(IncomingMessage("human", "Human", "hello", "dm", recipient_id="dalil"), send)
    assert len(await store.visible_history("dalil", "dm", 10)) == 2
    assert await store.visible_history("layan", "dm", 10) == []

