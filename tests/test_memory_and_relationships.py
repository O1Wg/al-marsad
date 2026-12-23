from types import SimpleNamespace

from marsad_core.agent import _MEMORABLE, _NEGATIVE, _POSITIVE, StandardAgent, describe_relationship
from marsad_core.models import IncomingMessage


def test_arabic_and_english_cues_are_recognised():
    assert _MEMORABLE.search("تذكر وعدي")
    assert _MEMORABLE.search("Please remember this")
    assert _POSITIVE.search("شكراً لك")
    assert _NEGATIVE.search("أنت كذاب")
    assert not _POSITIVE.search("hello there")


def test_relationship_description_is_plain_language():
    assert describe_relationship({}) == "no history yet"
    assert "fond of them" in describe_relationship({"affinity": 0.5, "trust": 0.0, "tension": 0.0})
    assert "wary of them" in describe_relationship({"affinity": 0.0, "trust": -0.5, "tension": 0.5})
    assert describe_relationship({"affinity": 0.0, "trust": 0.0, "tension": 0.0}) == "still getting to know each other"


async def test_arabic_messages_change_memory_and_feelings(tmp_path):
    for name in ("personality.md", "lore.md"):
        (tmp_path / name).write_text("text", encoding="utf-8")
    manifest = SimpleNamespace(agent_id="layan", repo_root=tmp_path, memory_threshold=0.6)
    agent = StandardAgent(manifest, provider=None, store=None)

    memory = await agent.select_memory(IncomingMessage("visitor", "Visitor", "لا تنس موعدنا", "majlis"))
    assert memory is not None and "موعدنا" in memory.summary
    warm = await agent.reflect_relationship(IncomingMessage("visitor", "Visitor", "شكراً لك", "majlis"))
    assert warm.target_id == "visitor" and warm.affinity > 0
    cold = await agent.reflect_relationship(IncomingMessage("visitor", "Visitor", "أنت كذاب", "majlis"))
    assert cold.affinity < 0 < cold.tension
