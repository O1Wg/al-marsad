"""What a character does with a day: a step of their long story, or one of their interests.

Nothing stores how far a story has come. The store keeps one activity for every day
Al-Marsad ran, so the days since the story first appeared there are its progress, and
the story waits while Al-Marsad is off.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from .depth import Story
from .interface import AgentManifest

# During a story every fourth day goes to an interest, so nobody talks about one thing only.
INTEREST_EVERY = 4
# Once the story is over, every seventh day looks back at it.
LOOK_BACK_EVERY = 7


def plan_activity(manifest: AgentManifest, earlier: Sequence[str], today: date) -> str:
    """Choose what the character does today.

    earlier holds one activity per recorded day, newest first, as Store.activities returns them.
    """
    story, interests = manifest.depth.story, manifest.interests
    if story is None:
        return _spend_day_on(interests[today.toordinal() % len(interests)])
    day, length = days_into(story, earlier), len(story.stages) * story.days_per_stage
    if day < length:
        # An interest would take all of a stage that lasts one day and leave a hole in the story.
        if story.days_per_stage == 1 or (day + 1) % INTEREST_EVERY:
            return story.stages[day // story.days_per_stage]
    elif (day - length + 1) % LOOK_BACK_EVERY == 0:
        return _look_back(story)
    return _spend_day_on(_left_alone_longest(interests, earlier))


def days_into(story: Story, earlier: Sequence[str]) -> int:
    """Count the recorded days since the story began.

    Days before its first stage do not count. Al-Marsad recorded days long before it had
    stories, and nobody should start in the middle of one.
    """
    for days in range(len(earlier), 0, -1):
        oldest = earlier[days - 1]
        if oldest in story.stages:
            # This is the first stage unless its text was edited later on. Then a later stage
            # is the oldest one left, and the days before it are added back to keep the place.
            return days + story.stages.index(oldest) * story.days_per_stage
    return 0


def stage_reached(story: Story, lived: Sequence[str]) -> int:
    """The stage the story is in: 0 before it begins, and one more than it has stages once it is over.

    lived holds one activity per recorded day, newest first, today included.
    """
    return min((days_into(story, lived) - 1) // story.days_per_stage, len(story.stages)) + 1


def _spend_day_on(interest: str) -> str:
    return f"Spending part of the day on {interest}"


def _look_back(story: Story) -> str:
    ending = story.stages[-1]
    return f'Looking back on "{story.title}" now that it is finished: {ending[:1].lower()}{ending[1:]}'


def _left_alone_longest(interests: Sequence[str], earlier: Sequence[str]) -> str:
    """Give every interest its turn. Choosing by date could land on the same one every fourth day."""
    def days_ago(interest: str) -> int:
        activity = _spend_day_on(interest)
        return earlier.index(activity) if activity in earlier else len(earlier)
    return max(interests, key=days_ago)
