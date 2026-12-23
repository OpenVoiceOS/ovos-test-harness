"""The ``mycroft.scheduler.*`` topics still work on the OVOS-SCHEDULER-1 service.

They are not in ``MIGRATION_MAP``, because no bus bridge renames them: the
scheduler service itself answers both protocols. A skill from before the
specification re-creates its schedules on each start over these topics. It must
keep its alarms, get one alarm for each name, and be able to remove what it made.

``test/conformance/test_scheduler1_conformance.py`` tests the specified
protocol. Here the tests move the clock by hand and run one evaluation, so no
test waits.
"""
from datetime import datetime, timedelta, timezone

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.util.scheduled_events.service import ScheduledEventService
from ovos_utils.fakebus import FakeBus

SCHEDULE = "mycroft.scheduler.schedule_event"
REMOVE = "mycroft.scheduler.remove_event"
UPDATE = "mycroft.scheduler.update_event"
GET = "mycroft.scheduler.get_event"
GET_REPLY = "mycroft.event_status.callback."

#: ``<skill_id>:<handler>`` is what the old skill framework calls an event that
#: got no name, and the only handle its owner has on it.
EVENT = "migration.probe.skill:on_probe"
START = datetime(2031, 3, 1, 7, 0, tzinfo=timezone.utc)
PERIOD = 60


class Scheduler:
    """A scheduler with a clock that moves only when a test moves it."""

    def __init__(self, store, monkeypatch):
        self.now = START
        monkeypatch.setattr(ScheduledEventService, "now",
                            staticmethod(lambda: self.now))
        self.bus = FakeBus()
        self.fired = []
        self.bus.on(EVENT, lambda m: self.fired.append(m.data))
        self.service = ScheduledEventService(self.bus, store_path=store,
                                             autostart=False, admins=[])

    def send(self, topic, **data):
        self.bus.emit(Message(topic, data, {"skill_id": "migration.probe.skill"}))

    def schedule(self, in_seconds=PERIOD, **data):
        when = self.now + timedelta(seconds=in_seconds)
        self.send(SCHEDULE, event=EVENT, time=when.timestamp(), **data)

    def advance(self, seconds=PERIOD):
        self.now += timedelta(seconds=seconds)
        self.service.tick()


@pytest.fixture
def scheduler(tmp_path, monkeypatch):
    made = Scheduler(str(tmp_path / "schedule.json"), monkeypatch)
    yield made
    made.service.shutdown()


def test_a_one_shot_fires_once_at_its_time_with_its_data(scheduler):
    scheduler.schedule(data={"probe": 1})
    scheduler.advance(PERIOD - 1)
    assert scheduler.fired == []
    scheduler.advance(1)
    scheduler.advance()
    assert scheduler.fired == [{"probe": 1}]


def test_a_repeat_fires_each_period_until_it_is_removed(scheduler):
    scheduler.schedule(repeat=PERIOD)
    for count in (1, 2, 3):
        scheduler.advance()
        assert len(scheduler.fired) == count
    scheduler.send(REMOVE, event=EVENT)
    scheduler.advance()
    scheduler.advance()
    assert len(scheduler.fired) == 3


def test_a_name_that_is_scheduled_again_replaces_the_first(scheduler):
    """A skill that schedules on every start gets one alarm, not one per start."""
    for start in (1, 2, 3):
        scheduler.schedule(data={"start": start})
    scheduler.advance()
    scheduler.advance()
    assert scheduler.fired == [{"start": 3}]


def test_update_event_changes_the_data_of_the_next_fire(scheduler):
    scheduler.schedule(data={"probe": 1})
    scheduler.send(UPDATE, event=EVENT, data={"probe": 2})
    scheduler.advance()
    assert scheduler.fired == [{"probe": 2}]


def test_get_event_answers_with_the_next_time_and_the_period(scheduler):
    replies = []
    scheduler.bus.on(GET_REPLY + EVENT, lambda m: replies.append(m.data))
    scheduler.schedule(repeat=PERIOD, data={"probe": 1})
    scheduler.send(GET, name=EVENT)
    assert len(replies) == 1
    assert replies[0]["event"] == EVENT
    when, repeat, data = replies[0]["schedule"][:3]
    assert (when, repeat, data) == (START.timestamp() + PERIOD, PERIOD, {"probe": 1})
