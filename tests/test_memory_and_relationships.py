import time
from types import SimpleNamespace

import pytest

from marsad_core.agent import StandardAgent, describe_relationship
from marsad_core.models import IncomingMessage
from marsad_core.words import feeling_of, is_hostile, is_kind, is_memorable


def lines(text):
    return [line.strip() for line in text.strip().splitlines()]


KIND = lines("""
    شكراً لك
    شكرا يا دليل
    شُكْرًا
    شكـــرا
    شكررررا
    مشكور
    مشكورة على كل شي
    يعطيك العافية
    الله يعطيك العافية
    ما قصرت
    والله ما قصرتي
    تسلم
    تسلم يا دليل
    جزاك الله خير
    أشكرك من قلبي
    أحبك
    وأحبك بعد
    لا والله أحبك
    أنت لطيف
    انتي لطيفة
    كلامك رائع
    مو بس لطيف
    أتفق معك
    معك حق
    الشاي هنا ممتاز
    Thanks a lot
    THANK YOU
    I agree with you
    You are very kind
    That was great
    I can't thank you enough
    I couldn't agree more
    I don't know, I love it
""")

HOSTILE = lines("""
    أنت كذاب
    انتي كذابة
    يا غبي
    والله انك غبي
    أكرهك
    اسكت
    انقلع من هنا
    مالك دخل
    يا حمار
    I hate you
    You're stupid
    You are a liar
    Shut up!
""")

NEITHER = lines("""
    كلمت عبداللطيف أمس
    كلمت عبد اللطيف أمس
    يا لطيف وش صار
    ما أحبك
    لا أحبك
    ولا أحبك
    مو لطيف
    مب رائع
    مهب لطيف
    مش لطيفة
    أنت مو مرة لطيف
    ما كان لطيف
    لم يكن لطيفا
    ليس رائعا
    لن أشكرك
    ما أتفق
    ما أعتقد إنك لطيف
    لا أكرهك
    ما أكرهك
    مو غبي
    أنت مو كذاب
    ما أظن إنك غبي
    أنا غبي
    متى تسلم المشروع؟
    أمي تسلم عليك
    شفت حمار في المزرعة
    hello there
    I don't agree
    I dont agree
    I don’t agree
    I disagree
    That was not kind
    That wasn't very kind
    It was never great
    I don't think that's great
    What kind of tea is that?
    I'm great, and you?
    I don't hate you
    I never said I hate Mondays
    You are not stupid
    I'm so stupid
    Do you agree?
    https://example.com/great/stupid
""")


@pytest.mark.parametrize("text", KIND)
def test_kind_words(text):
    assert is_kind(text) and not is_hostile(text)


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_words(text):
    assert is_hostile(text) and not is_kind(text)


@pytest.mark.parametrize("text", NEITHER)
def test_words_that_are_neither(text):
    assert not is_kind(text) and not is_hostile(text)


@pytest.mark.parametrize("text", lines("""
    تذكر وعدي
    لا تنس موعدنا
    لا تنسى
    لا تنسين الشاي
    لاتنسى
    لا تنساني
    ذكرني بكرة
    ذكريني بالموعد
    عندي موعد بكرة
    عندي مواعيد كثيرة
    الموعد الساعة خمس
    وعدتك وما نسيت
    أوعدك
    هذا مهم
    بكرة عيد ميلادي
    عندي اختبار الأحد
    خايف من الامتحان
    أنا مسافر الخميس
    بسافر جدة
    أحب القهوة
    ما أحب القهوة
    أكره الزحمة
    Please remember this
    Remind me tomorrow
    Don't forget the tea
    don’t forget
    It's important
    I have an exam on Sunday
    My birthday is in May
    I promised her
    I don't love crowds
"""))
def test_words_worth_remembering(text):
    assert is_memorable(text)


@pytest.mark.parametrize("text", lines("""
    أنا مهموم شوي
    أنا تعبان
    مو مهم
    غير مهم
    المهم كيف حالك
    لا تنسحب
    اشتريت تذكرة
    ما أتذكر
    كيف حالك اليوم؟
    It's not important
    I don't remember
    I'm tired
    This is unimportant
    hello there
"""))
def test_words_not_worth_remembering(text):
    assert not is_memorable(text)


def test_long_messages_of_repeated_words_are_read_quickly():
    """Everyone waits while a message is read, so a hostile one must not take long."""
    texts = [(start + word * 2000)[:2000 - len(end)] + end for start, word, end in (
        ("don't ", "think ", " a b c d kind"),
        ("ما ", "احس ", " ا ب ت ث لطيف"),
        ("", "انا ", " ا ب ت ث غبي"),
        ("", "احس ", " ا ب ت ث"),
        ("i'm ", "so ", " x"),
        ("don't ", "so ", " x kind"),
        ("ما ", "والله ", " ا لطيف"),
        ("", "not ", " x kind"),
        ("", "don't think ", " a b c d"),
        ("", "not kind ", " x"),
        ("", "ما احس لطيف ", " ا"),
        ("if ", "i'm tired ", " x"),
        ("", "i feel ", " x"),
        ("", "a", "!"),
    )]
    started = time.perf_counter()
    for text in texts:
        for read in (is_kind, is_hostile, is_memorable, feeling_of):
            read(text)
    # It takes a small part of this; the rest is for a busy computer.
    assert time.perf_counter() - started < 5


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
