from pathlib import Path
from types import SimpleNamespace

import pytest

from marsad_core.agent import StandardAgent
from marsad_core.config import load_manifest, load_world
from marsad_core.coordinator import Coordinator
from marsad_core.models import IncomingMessage
from marsad_core.provider import RuleBasedProvider
from marsad_core.store import Store

WORLD = load_world(Path(__file__).parents[1] / "config" / "world.toml")
DALIL = next(root for root in WORLD.agent_roots if root.name == "dalil")


@pytest.mark.asyncio
async def test_dm_only_routes_to_recipient(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    dalil = StandardAgent(load_manifest(DALIL), RuleBasedProvider(1), store)
    coordinator = Coordinator([dalil], store, seed=1)
    sent = []
    await coordinator.handle(IncomingMessage("human", "Human", "hello", "dm", recipient_id="nobody"), sent.append)
    assert sent == []


@pytest.mark.asyncio
async def test_response_is_persisted_with_private_scope(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    await store.initialize()
    dalil = StandardAgent(load_manifest(DALIL), RuleBasedProvider(1), store)
    coordinator = Coordinator([dalil], store, seed=1)

    async def send(_message):
        return None

    await coordinator.handle(IncomingMessage("human", "Human", "hello", "dm", recipient_id="dalil"), send)
    assert len(await store.visible_history("dalil", "dm", 10)) == 2
    assert await store.visible_history("layan", "dm", 10) == []


@pytest.mark.parametrize(("text", "called"), [
    ("Nader, how is the stall?", True),
    ("What do you make of it, nader?", True),
    ("نادر، كيف حالك؟", True),
    ("مرحبا نادر", True),
    ("ما رأيك يا نادر؟", True),
    ("هذا شيء نادر جدا", False),  # "this is a very rare thing"
    ("عندي حصة رياضيات", False),  # "I have a maths class"
    ("Has anyone seen the granader?", False),
])
def test_a_name_calls_a_character_but_an_everyday_word_does_not(text, called):
    agents = [
        SimpleNamespace(manifest=SimpleNamespace(agent_id=name.lower(), display_name=name, arabic_name=arabic,
                                                 initiative=0.5))
        for name, arabic in (("Nader", "نادر"), ("Hissa", "حصة"), ("Ghareeb", "غريب"))
    ]
    coordinator = Coordinator(agents, store=None, seed=1)
    message = IncomingMessage("human", "Human", text, "offline")
    answering = [agent.manifest.agent_id for agent in coordinator.authorized_agents(message)]
    assert answering == (["nader"] if called else ["nader", "hissa", "ghareeb"])
