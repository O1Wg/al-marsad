from marsad_core.agent import _MEMORABLE, _NEGATIVE, _POSITIVE, describe_relationship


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
