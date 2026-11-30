from types import SimpleNamespace

from al_marsad.discord_gateway import BotBinding, DiscordSociety
from marsad_core.conversation import FollowUpWindows
from marsad_core.models import OutgoingMessage

HUMAN = SimpleNamespace(id=1, bot=False, display_name="Ahmed")
FRIEND = SimpleNamespace(id=2, bot=False, display_name="Friend")
BOTS = {
    "dalil": SimpleNamespace(id=101, bot=True, display_name="Dalil"),
    "layan": SimpleNamespace(id=102, bot=True, display_name="Layan"),
}
GUILD = SimpleNamespace(id=900)


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeCoordinator:
    """Records which character the gateway routes each message to, then replies."""

    def __init__(self):
        self.agents = {}
        self.handled = []

    async def handle(self, incoming, send, *, typing):
        self.handled.append(incoming)
        async with typing(incoming.recipient_id, incoming.channel_id):
            pass
        await send(OutgoingMessage(incoming.recipient_id, "reply", incoming.channel_id))


def make_society(seconds=90, turns=3):
    clock = FakeClock()
    coordinator = FakeCoordinator()
    society = DiscordSociety(coordinator, follow_ups=FollowUpWindows(seconds=seconds, max_turns=turns, clock=clock))
    for agent_id, user in BOTS.items():
        society.bindings[agent_id] = BotBinding(agent_id, SimpleNamespace(user=user), "unused")
        society.bot_user_ids[user.id] = agent_id
    sent = []

    async def send(outgoing):
        sent.append(outgoing)

    society.send = send
    return society, coordinator, clock, sent


_next_id = iter(range(5000, 9999))


def message(content, *, author=HUMAN, channel=10, mentions=(), guild=GUILD, reply_to=None):
    return SimpleNamespace(
        id=next(_next_id), author=author, content=content, clean_content=content,
        channel=SimpleNamespace(id=channel), guild=guild, mentions=list(mentions),
        role_mentions=[], mention_everyone=False,
        reference=SimpleNamespace(resolved=SimpleNamespace(author=reply_to)) if reply_to else None,
    )


async def deliver(society, msg):
    """Every bot client sees every message, as on Discord."""
    for binding in society.bindings.values():
        await society.on_discord_message(binding, msg)


def routed(coordinator):
    return [m.recipient_id for m in coordinator.handled]


async def test_follow_up_without_mention_reaches_the_same_character():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil what did you see?", mentions=[BOTS["dalil"]]))
    await deliver(society, message("and where was that?"))
    assert routed(coordinator) == ["dalil", "dalil"]
    assert coordinator.handled[1].content == "and where was that?"


async def test_unrelated_chatter_is_ignored_without_a_prior_mention():
    society, coordinator, _, sent = make_society()
    await deliver(society, message("just chatting with everyone"))
    assert coordinator.handled == [] and sent == []


async def test_window_expires_after_quiet_period():
    society, coordinator, clock, _ = make_society(seconds=90)
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    clock.now += 91
    await deliver(society, message("still there?"))
    assert routed(coordinator) == ["dalil"]


async def test_each_reply_restarts_the_expiry_timer():
    society, coordinator, clock, _ = make_society(seconds=90)
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    clock.now += 60
    await deliver(society, message("one"))
    clock.now += 60
    await deliver(society, message("two"))
    assert routed(coordinator) == ["dalil"] * 3


async def test_follow_up_turns_are_capped_and_a_mention_resets_them():
    society, coordinator, _, _ = make_society(turns=2)
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    for text in ("one", "two", "three"):
        await deliver(society, message(text))
    assert [m.content for m in coordinator.handled] == ["@Dalil hi", "one", "two"]
    await deliver(society, message("@Dalil again", mentions=[BOTS["dalil"]]))
    await deliver(society, message("four"))
    assert coordinator.handled[-1].content == "four"


async def test_window_is_per_person_and_per_channel():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    await deliver(society, message("my turn", author=FRIEND))
    await deliver(society, message("other channel", channel=11))
    assert routed(coordinator) == ["dalil"]


async def test_mentioning_another_character_moves_the_window():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    await deliver(society, message("@Layan what do you think?", mentions=[BOTS["layan"]]))
    await deliver(society, message("go on"))
    assert routed(coordinator) == ["dalil", "layan", "layan"]


async def test_mentioning_two_characters_opens_no_follow_up():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil @Layan hi both", mentions=[BOTS["dalil"], BOTS["layan"]]))
    await deliver(society, message("anyway"))
    assert sorted(routed(coordinator)) == ["dalil", "layan"]


async def test_messages_addressed_to_someone_else_are_not_follow_ups():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    await deliver(society, message("@Friend see this", mentions=[FRIEND]))
    await deliver(society, message("replying to my friend", reply_to=FRIEND))
    assert routed(coordinator) == ["dalil"]
    await deliver(society, message("replying to Dalil without a ping", reply_to=BOTS["dalil"]))
    assert routed(coordinator) == ["dalil", "dalil"]


async def test_bot_messages_are_never_answered_through_the_gateway():
    society, coordinator, _, _ = make_society()
    await deliver(society, message("@Dalil hello", author=BOTS["layan"], mentions=[BOTS["dalil"]]))
    await deliver(society, message("unmentioned bot chatter", author=BOTS["layan"]))
    await society.on_discord_message(society.bindings["dalil"], message("bot DM", author=BOTS["layan"], guild=None))
    assert routed(coordinator) == []


async def test_direct_messages_still_always_reply_and_open_no_window():
    society, coordinator, _, _ = make_society()
    await society.on_discord_message(society.bindings["dalil"], message("hi in DM", guild=None))
    await deliver(society, message("server message"))
    assert routed(coordinator) == ["dalil"]
    assert coordinator.handled[0].guild_id is None


async def test_zero_turns_disables_follow_ups():
    society, coordinator, _, _ = make_society(turns=0)
    await deliver(society, message("@Dalil hi", mentions=[BOTS["dalil"]]))
    await deliver(society, message("follow-up"))
    assert routed(coordinator) == ["dalil"]
