"""OVOS-SCHEDULER-1 conformance suite.

Encodes the normative clauses of OVOS-SCHEDULER-1 (``scheduler-1.md`` of
``OpenVoiceOS/architecture``) as assertions against the reference scheduler,
``ovos_bus_client.util.scheduled_events.service.ScheduledEventService``, and
the component-facing client of §8, ``ovos_bus_client.apis.scheduler``. The owner
clauses of §9 are asserted on a skill: an ``ovos_workshop`` ``OVOSSkill`` that
schedules through its public methods against that scheduler.

The scheduler is a bus service with a file store. The suite runs it in process
on a ``FakeBus`` with a store file in a temporary directory, so no orchestrator
boot is needed. Most tests drive one evaluation by hand with ``tick()``; the
tests of the start-up order (§5.4, §7.2) use the real start path, a thread that
replays and then ticks. A test that needs another instant patches
``ScheduledEventService.now``, the one place the service reads the wall clock
for due-ness. The topics and the response codes are the wire contract; the
store file is read only where §5.1 makes its content part of the contract, and
otherwise a second scheduler started on the same file is the reader.

The clauses that bind a component and leave no artifact (the owner duties
§9.O.4 to §9.O.6, the inventory duties of §6.3, an authenticated identity of §6.2) are
``not-observable`` in ``test/meta/clause_ledger.tsv``; each has its reason
there. A clause that no test of this file turns red with a mutant of the
scheduler is not ``tested`` there.

Coverage map (clause -> status against ovos-bus-client@dev):
- §3.1 event has the form ``<skill_id>.<name>``; bad_event ......... green
- §3.1 the owner is context[\"skill_id\"], never the body ........... green
- §3.1 exactly one timing field; until/count only on recurrences ... green
- §3.2 an instant without an offset is bad_instant ................ green
- §3.1 the data cap of 16384 bytes ................................ green
- §3.1 the cap counts UTF-8 bytes, not ASCII escapes ............... xfail
- §3.1 the cap measures ``data`` only, not the context ............. xfail
- §3.1 ``misfire`` is ``late`` or ``skip``; ``all`` is invalid ...... xfail
- §4.3 ``fired_late`` is the one instant fired under ``late`` ....... xfail
- §4   bad_recurrence for a malformed or empty recurrence ......... green
- §3.3 same (skill_id, id) is one schedule; replace, never add .... green
- §3.4.1 occurrences are anchored; a late fire does not shift them  green
- §3.4.1 a replacement keeps the stored start ..................... green
- §3.4.1 there is no occurrence before the start ................... green
- §3.4.2 wall-clock recurrence in its zone, DST gap and overlap ... green
- §3.4.3 an ``in`` delay ignores a step of the wall clock ......... green
- §3.5 the request context is stored and replayed verbatim ........ green
- §4.2 the fired event adds the ``scheduler`` key and nothing else  green
- §4   exactly one answer, with the response derivation ........... green
- §4   every error is one of the table; ``internal`` keeps state .. green
- §4.1 cancel of a missing schedule; get and list shapes .......... green
- §4.3 missed message: once per schedule, fields, order ........... green
- §4.3 misfire policy, consumption against ``count`` .............. green
- §5.1 persist before answering; ephemeral never persisted ........ green
- §5.1 the fired instant is persisted before the next emission .... green
- §5.1 a failed write leaves the previous state ................... green
- §5.1 the consumed count survives a restart ...................... green
- §5.1 the store carries the §3.1 records unchanged ............... green
- §5.4 ready before the replayed traffic; its three fields ........ green
- §5.4 restart restores recurring and one-shot schedules .......... green
- §6.2 scoping by skill_id; the ``*`` grant ....................... green
- §6.3 a schedule of an absent owner is restored and fired ........ green
- §7.1 a step of the wall clock: skipped over is missed, no refire  green
- §7.2 the clock is unsynchronized before the newest recorded write green
- §7.2 requests accepted and persisted, evaluation deferred ....... green
- §7.2 on synchronization: a second ready and the replay .......... green
- §8   client: errors surface, naive datetime, handler first ...... green
- §8   client: list, no routing keys in the body, handler ownership green
- §8   client: the default id comes from the event, not the handler green
- §9   owner: a restarted skill re-creates with the same id ....... green
- §9   owner: a skill's handler is registered before its request .. green
- §4.2 a fire reaches the skill with the context of its request ... green
- §9   owner: a repeated fire of a one-shot runs its handler once . green
- §9   owner: a repeated fire of a repeat runs its handler once ... xfail
"""
import copy
import json
import os
import shutil
import stat
import time
from datetime import datetime, timedelta, timezone

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_bus_client.apis.scheduler import SchedulerClient, SchedulerError
from ovos_bus_client.util.scheduled_events import store as store_module
from ovos_bus_client.util.scheduled_events.service import ScheduledEventService
from ovos_workshop.skills.ovos import OVOSSkill

SCHEDULE = "ovos.scheduler.schedule"
CANCEL = "ovos.scheduler.cancel"
GET = "ovos.scheduler.get"
LIST = "ovos.scheduler.list"
READY = "ovos.scheduler.ready"
MISSED = "ovos.scheduler.missed"
REQUESTS = (SCHEDULE, CANCEL, GET, LIST)
ERROR_CODES = {"invalid_record", "bad_instant", "bad_recurrence", "bad_event",
               "payload_too_large", "skill_id_mismatch", "internal"}

WAIT = 5.0


def utc_now():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.isoformat()


def instant(text):
    return datetime.fromisoformat(text)


def context_of(skill_id="sk", **extra):
    """A request context with a session, so the bus adds nothing of its own."""
    context = {"skill_id": skill_id, "session": {"session_id": "s7"}}
    context.update(extra)
    return context


def wait_for(condition, timeout=WAIT):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


class Rig:
    """One scheduler on a bus of its own, with a recorder of everything it emits."""

    def __init__(self, store, autostart=False, admins=None, bus=None):
        self.bus = bus or FakeBus()
        self.store = str(store)
        self.stopped = False
        #: every message on the bus, in emission order
        self.log = []
        self.bus.on("message", lambda raw: self.log.append(Message.deserialize(raw)))
        self.service = ScheduledEventService(
            self.bus, store_path=self.store, autostart=autostart,
            admins=admins or [])

    def stop(self):
        """Stop the scheduler. A second call does nothing, so a stopped one
        cannot overwrite the store of its successor."""
        if not self.stopped:
            self.stopped = True
            self.service.shutdown()

    def tick(self):
        self.service.tick()

    def ask(self, topic, data=None, context=None):
        """Send a request and return its one answer. Fails on none or several."""
        before = len(self.log)
        context = context_of() if context is None else context
        self.bus.emit(Message(topic, data or {}, copy.deepcopy(context)))
        answers = [m for m in self.log[before:]
                   if m.msg_type == topic + ".response"]
        assert len(answers) == 1, \
            f"{topic}: {len(answers)} answers, expected exactly one"
        return answers[0]

    def schedule(self, record, context=None):
        return self.ask(SCHEDULE, record, context)

    def of_type(self, msg_type):
        return [m for m in self.log if m.msg_type == msg_type]

    def stored(self):
        with open(self.store) as handle:
            return json.load(handle)

    def listing(self, context=None):
        return self.ask(LIST, {}, context).data["schedules"]

    def ids(self, context=None):
        return sorted(item["record"]["id"] for item in self.listing(context))


@pytest.fixture
def rig(tmp_path):
    made = []

    def make(name="schedule.json", **kwargs):
        built = Rig(tmp_path / name, **kwargs)
        made.append(built)
        return built

    yield make
    for built in reversed(made):
        built.stop()


def past_at(seconds_ago, **extra):
    record = {"id": "a", "event": "sk.go",
              "at": iso(utc_now() - timedelta(seconds=seconds_ago))}
    record.update(extra)
    return record


def one_fire_of(rig_, event="sk.go"):
    fires = rig_.of_type(event)
    assert len(fires) == 1, f"{len(fires)} fires of {event}, expected one"
    return fires[0]


def set_clock(monkeypatch, offset):
    """Make the scheduler read the wall clock ``offset`` after the real one.

    ``offset`` is a one-item list, so a test moves the clock by assigning to it.
    """
    monkeypatch.setattr(
        ScheduledEventService, "now",
        staticmethod(lambda: datetime.now(timezone.utc) + timedelta(seconds=offset[0])))


def fixed_clock(monkeypatch, when):
    monkeypatch.setattr(ScheduledEventService, "now", staticmethod(lambda: when))


def prove_the_clock_step_reaches_evaluation(r, offset):
    """Positive control of a clock-step test: a forward step must fire an `at`.

    A step test that asserts only that nothing happened passes as well when
    the stepped clock never reaches the scheduler's evaluation.
    """
    r.schedule({"id": "ctl", "event": "sk.ctl", "at": iso(utc_now() + timedelta(seconds=3600))})
    offset[0] = 7200
    r.tick()
    one_fire_of(r, "sk.ctl")


# ---------------------------------------------------------------------------
# §3.1, §3.2, §4 validation
# ---------------------------------------------------------------------------

class TestSec31Event:
    """§3.1, §6.1: the ``event`` is ``<skill_id>.<name>``."""

    OUTSIDE = (
        "other.go",        # another component's namespace
        "go",              # no namespace
        "sk.",             # empty name
        "sk",              # no dot
        "sk:go",           # the colon-bearing dispatch shape of MSG-1 §2.1.1
        "sk.a:b",          # a colon in the name
        "sk.:",
        "skx.go",          # a longer skill id that starts with the owner's
        "ovos.utterance.handle",  # a platform message type
        "",
    )

    def test_event_outside_the_namespace_is_bad_event(self, rig):
        r = rig()
        for event in self.OUTSIDE:
            answer = r.schedule(past_at(5, event=event)).data
            assert answer["ok"] is False and answer["error"] == "bad_event", \
                (event, answer)

    def test_event_in_the_namespace_is_accepted(self, rig):
        for event in ("sk.go", "sk.a.b", "sk.a-b_c"):
            answer = rig().schedule(past_at(5, id=event, event=event)).data
            assert answer["ok"] is True, (event, answer)

    def test_a_refused_event_is_not_stored(self, rig):
        r = rig()
        r.schedule(past_at(5, event="other.go"))
        assert r.listing() == []


class TestSec31Owner:
    """§3.1: the owner is ``context[\"skill_id\"]`` and nothing else."""

    def test_request_without_skill_id_is_invalid_record(self, rig):
        context = {"session": {"session_id": "s7"}}
        answer = rig().schedule(past_at(5), context).data
        assert answer["ok"] is False and answer["error"] == "invalid_record", answer

    def test_empty_skill_id_is_invalid_record(self, rig):
        answer = rig().schedule(past_at(5), context_of(skill_id="")).data
        assert answer["ok"] is False and answer["error"] == "invalid_record", answer

    def test_body_skill_id_does_not_name_the_owner(self, rig):
        """A ``skill_id`` in the body is ignored; with none in the context the
        request is invalid, and with one the context wins."""
        r = rig()
        body = past_at(5, skill_id="victim", owner="victim")
        refused = r.schedule(body, {"session": {"session_id": "s7"}}).data
        assert refused["error"] == "invalid_record", refused
        accepted = r.schedule(body, context_of("sk")).data
        assert accepted["ok"] is True and accepted["skill_id"] == "sk", accepted
        assert r.ids(context_of("victim")) == []
        assert r.ids(context_of("sk")) == ["a"]


class TestSec31Timing:
    """§3.1: exactly one of ``at``, ``in``, ``every``, ``local``."""

    AT = {"at": "2031-03-29T07:30:00+01:00"}
    IN = {"in": {"seconds": 60}}
    EVERY = {"every": {"seconds": 60, "start": "2031-03-29T07:30:00+01:00"}}
    LOCAL = {"local": {"time": "07:30", "zone": "Europe/Lisbon"}}

    def test_none_of_the_four_is_invalid_record(self, rig):
        answer = rig().schedule({"id": "a", "event": "sk.go"}).data
        assert answer["ok"] is False and answer["error"] == "invalid_record", answer

    def test_two_of_the_four_is_invalid_record(self, rig):
        r = rig()
        for pair in (("AT", "IN"), ("AT", "EVERY"), ("AT", "LOCAL"),
                     ("IN", "EVERY"), ("IN", "LOCAL"), ("EVERY", "LOCAL")):
            record = {"id": "a", "event": "sk.go"}
            for name in pair:
                record.update(getattr(self, name))
            answer = r.schedule(record).data
            assert answer["ok"] is False and answer["error"] == "invalid_record", \
                (pair, answer)

    def test_three_or_four_of_the_four_is_invalid_record(self, rig):
        record = {"id": "a", "event": "sk.go", **self.AT, **self.IN, **self.EVERY}
        assert rig().schedule(record).data["error"] == "invalid_record"
        record.update(self.LOCAL)
        assert rig().schedule(record).data["error"] == "invalid_record"

    def test_each_one_alone_is_accepted(self, rig):
        r = rig()
        for timing in ("AT", "IN", "EVERY", "LOCAL"):
            record = {"id": timing, "event": "sk.go", **getattr(self, timing)}
            answer = r.schedule(record).data
            assert answer["ok"] is True, (timing, answer)

    def test_until_or_count_on_a_one_shot_is_invalid(self, rig):
        r = rig()
        for timing in ("AT", "IN"):
            for bound in ({"until": "2032-01-01T00:00:00+00:00"}, {"count": 2}):
                record = {"id": "a", "event": "sk.go", **getattr(self, timing),
                          **bound}
                answer = r.schedule(record).data
                assert answer["ok"] is False and \
                    answer["error"] == "invalid_record", (timing, bound, answer)

    def test_a_field_of_the_wrong_kind_is_invalid_record(self, rig):
        r = rig()
        for change in ({"id": ""}, {"id": None}, {"data": "text"}, {"data": [1]},
                       {"count": 0}, {"count": 1.5}, {"grace_s": -1},
                       {"grace_s": "x"}, {"misfire": "bogus"},
                       {"ephemeral": "yes"}):
            record = {"id": "a", "event": "sk.go", **self.EVERY, **change}
            if record.get("id") is None:
                record.pop("id")
            answer = r.schedule(record).data
            assert answer["ok"] is False and answer["error"] == "invalid_record", \
                (change, answer)


class TestSec31Misfire:
    """§3.1: ``misfire`` is ``late`` (default) or ``skip``."""

    @pytest.mark.xfail(strict=True, reason=(
        "ovos-bus-client accepts misfire `all` and fires every missed "
        "occurrence; SCHEDULER-1 §3.1 lists only `late` and `skip`, and §9 "
        "requires a scheduler to validate every field of §3.1"))
    def test_misfire_all_is_invalid_record(self, rig):
        answer = rig().schedule(past_at(600, misfire="all")).data
        assert answer["ok"] is False and answer["error"] == "invalid_record", answer


class TestSec32Instants:
    """§3.2: an instant is RFC 3339 with a numeric UTC offset."""

    BAD = ("2031-03-29T07:30:00", "2031-03-29", "not a time", "", 1900000000)
    PLACES = (
        ("at", lambda bad: {"at": bad}),
        ("every.start", lambda bad: {"every": {"seconds": 60, "start": bad}}),
        ("until", lambda bad: {"every": {"seconds": 60,
                                         "start": "2031-03-29T07:30:00+01:00"},
                               "until": bad}),
    )

    def test_an_instant_without_an_offset_is_bad_instant(self, rig):
        r = rig()
        for field, build in self.PLACES:
            for bad in self.BAD:
                record = {"id": "a", "event": "sk.go", **build(bad)}
                answer = r.schedule(record).data
                assert answer["ok"] is False and answer["error"] == "bad_instant", \
                    (field, bad, answer)

    def test_offset_forms_are_accepted(self, rig):
        r = rig()
        for number, text in enumerate(("2031-03-29T07:30:00+01:00",
                                       "2031-03-29T07:30:00Z",
                                       "2031-03-29T07:30:00-05:30")):
            answer = r.schedule({"id": f"a{number}", "event": "sk.go", "at": text}).data
            assert answer["ok"] is True, (text, answer)


class TestSec31DataCap:
    """§3.1: ``data`` is at most 16384 bytes of compact UTF-8 JSON."""

    @staticmethod
    def _record(size):
        # {"k":"<filler>"} is 8 bytes longer than the filler
        return {"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00",
                "data": {"k": "x" * (size - 8)}}

    def test_exactly_the_cap_is_accepted(self, rig):
        record = self._record(16384)
        assert len(json.dumps(record["data"], separators=(",", ":")).encode()) == 16384
        assert rig().schedule(record).data["ok"] is True

    def test_one_byte_more_is_payload_too_large(self, rig):
        answer = rig().schedule(self._record(16385)).data
        assert answer["ok"] is False and answer["error"] == "payload_too_large", answer

    def test_a_payload_over_the_cap_in_utf8_bytes_is_refused(self, rig):
        record = self._record(16384)
        record["data"]["k"] = "\u00e9" * 8189   # 16378 + 8 bytes of UTF-8
        assert rig().schedule(record).data["error"] == "payload_too_large"

    @pytest.mark.xfail(strict=True, reason=(
        "ovos-bus-client measures `data` with json.dumps' default ensure_ascii, "
        "so each non-ASCII character counts as a 6-byte \\uXXXX escape and a "
        "payload of 16368 UTF-8 bytes is refused; SCHEDULER-1 §3.1 caps the "
        "compact UTF-8 serialization"))
    def test_the_cap_counts_utf8_bytes_not_escapes(self, rig):
        record = self._record(16384)
        record["data"]["k"] = "\u00e9" * 8184   # 16368 UTF-8 bytes + 8 = 16376
        assert len(json.dumps(record["data"], separators=(",", ":"),
                              ensure_ascii=False).encode("utf-8")) <= 16384
        assert rig().schedule(record).data["ok"] is True


class TestSec31ContextOutsideTheCap:
    """§3.1 caps ``data`` only; §3.5 has the scheduler store what arrived."""

    @pytest.mark.xfail(strict=True, reason=(
        "ovos-bus-client counts the message context against the data cap and "
        "refuses a small `data` with a 17 kB context as payload_too_large "
        "('context is 17057 bytes'); SCHEDULER-1 §3.1 and §4 cap `data` only"))
    def test_a_large_context_does_not_count_against_the_data_cap(self, rig):
        record = {"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00",
                  "data": {"k": 1}}
        answer = rig().schedule(record, context_of(big="x" * 17000)).data
        assert answer["ok"] is True, answer


class TestSec4BadRecurrence:
    """§4: ``bad_recurrence`` for a malformed or empty recurrence."""

    START = "2031-03-29T07:30:00+01:00"

    MALFORMED = (
        {"every": {"seconds": 0, "start": START}},
        {"every": {"seconds": -5, "start": START}},
        {"every": {"seconds": "ten", "start": START}},
        {"every": {"start": START}},
        {"every": "ten"},
        {"local": {"time": "07:30"}},
        {"local": {"zone": "Europe/Lisbon"}},
        {"local": {"time": "25:00", "zone": "Europe/Lisbon"}},
        {"local": {"time": "7h30", "zone": "Europe/Lisbon"}},
        {"local": {"time": "07:30", "zone": "Nowhere/Land"}},
        {"local": {"time": "07:30", "zone": "Europe/Lisbon", "days": ["funday"]}},
        {"local": {"time": "07:30", "zone": "Europe/Lisbon", "days": []}},
        {"local": "07:30"},
        # a series that ends before its first occurrence describes none
        {"every": {"seconds": 60, "start": START}, "until": "2030-01-01T00:00:00+00:00"},
    )

    def test_malformed_or_empty_recurrence(self, rig):
        r = rig()
        for timing in self.MALFORMED:
            answer = r.schedule({"id": "a", "event": "sk.go", **timing}).data
            assert answer["ok"] is False and answer["error"] == "bad_recurrence", \
                (timing, answer)


# ---------------------------------------------------------------------------
# §3.3, §5.2 identity
# ---------------------------------------------------------------------------

class TestSec33Identity:
    """§3.3, §5.2: the pair (skill_id, id) is one schedule."""

    def test_same_pair_replaces_and_never_duplicates(self, rig):
        r = rig()
        first = r.schedule({"id": "a", "event": "sk.one",
                            "at": "2031-03-29T07:30:00+01:00"}).data
        again = r.schedule({"id": "a", "event": "sk.two",
                            "at": "2031-04-29T07:30:00+01:00"}).data
        assert first["replaced"] is False and again["replaced"] is True
        listed = r.listing()
        assert len(listed) == 1
        assert listed[0]["record"]["event"] == "sk.two"
        assert listed[0]["record"]["at"] == "2031-04-29T07:30:00+01:00"

    def test_the_same_request_twice_is_one_schedule(self, rig):
        r = rig()
        record = {"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00"}
        r.schedule(record)
        r.schedule(record)
        assert r.ids() == ["a"]

    def test_many_re_creations_leave_one_record_in_the_store(self, rig):
        r = rig()
        for _ in range(5):
            r.schedule({"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00"})
        assert len(r.stored()["schedules"]) == 1

    def test_two_owners_may_use_the_same_id(self, rig):
        r = rig()
        for owner in ("sk", "other"):
            answer = r.schedule({"id": "a", "event": f"{owner}.go",
                                 "at": "2031-03-29T07:30:00+01:00"},
                                context_of(owner)).data
            assert answer["ok"] is True and answer["replaced"] is False, answer
        assert r.ids(context_of("sk")) == ["a"]
        assert r.ids(context_of("other")) == ["a"]
        assert r.listing(context_of("other"))[0]["record"]["event"] == "other.go"


# ---------------------------------------------------------------------------
# §3.4 recurrence
# ---------------------------------------------------------------------------

class TestSec341FixedPeriod:
    """§3.4.1: occurrence n is ``start + n x seconds``; a late fire does not shift it."""

    def test_a_late_fire_does_not_shift_the_next_occurrence(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=1250)
        answer = r.schedule({"id": "a", "event": "sk.go",
                             "every": {"seconds": 600, "start": iso(start)}}).data
        assert answer["ok"] is True
        r.tick()
        # occurrences at start, +600, +1200 are past; the latest fired late
        fired = r.of_type("sk.go")
        assert fired, "no occurrence fired"
        state = r.ask(GET, {"id": "a"}).data["state"]
        assert instant(state["next"]) == start + timedelta(seconds=1800)

    def test_next_is_on_the_series_after_a_long_gap(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=10_000)
        r.schedule({"id": "a", "event": "sk.go", "misfire": "skip",
                    "every": {"seconds": 700, "start": iso(start)}})
        r.tick()
        state = r.ask(GET, {"id": "a"}).data["state"]
        offset = (instant(state["next"]) - start).total_seconds()
        assert offset % 700 == 0 and offset > 10_000, offset

    def test_fires_carry_the_series_instants(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=25)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        dues = [instant(m.context["scheduler"]["due"]) for m in r.of_type("sk.go")]
        assert dues == [start, start + timedelta(seconds=10),
                        start + timedelta(seconds=20)]

    def test_replacement_with_same_period_keeps_the_stored_start(self, rig):
        r = rig()
        start = iso(utc_now() + timedelta(seconds=3000))
        r.schedule({"id": "a", "event": "sk.go",
                    "every": {"seconds": 600, "start": start}})
        r.schedule({"id": "a", "event": "sk.go", "data": {"v": 2},
                    "every": {"seconds": 600}})
        record = r.ask(GET, {"id": "a"}).data["record"]
        assert instant(record["every"]["start"]) == instant(start)
        assert record["data"] == {"v": 2}

    def test_repeated_re_creation_does_not_move_the_phase(self, rig):
        r = rig()
        r.schedule({"id": "a", "event": "sk.go", "every": {"seconds": 600}})
        first = r.ask(GET, {"id": "a"}).data["record"]["every"]["start"]
        time.sleep(0.05)
        for _ in range(3):
            r.schedule({"id": "a", "event": "sk.go", "every": {"seconds": 600}})
        assert r.ask(GET, {"id": "a"}).data["record"]["every"]["start"] == first

    def test_a_different_period_gets_a_new_start(self, rig):
        r = rig()
        start = iso(utc_now() + timedelta(seconds=3000))
        r.schedule({"id": "a", "event": "sk.go",
                    "every": {"seconds": 600, "start": start}})
        r.schedule({"id": "a", "event": "sk.go", "every": {"seconds": 900}})
        record = r.ask(GET, {"id": "a"}).data["record"]
        assert record["every"]["seconds"] == 900
        assert instant(record["every"]["start"]) != instant(start)

    def test_there_is_no_occurrence_before_the_start(self, rig):
        r = rig()
        start = utc_now() + timedelta(seconds=3000)
        answer = r.schedule({"id": "a", "event": "sk.go",
                             "every": {"seconds": 600, "start": iso(start)}}).data
        assert instant(answer["next"]) == start
        r.tick()
        assert r.of_type("sk.go") == []

    def test_default_start_is_acceptance_plus_one_period(self, rig):
        r = rig()
        before = utc_now()
        answer = r.schedule({"id": "a", "event": "sk.go",
                             "every": {"seconds": 600}}).data
        after = utc_now()
        assert before + timedelta(seconds=600) <= instant(answer["next"]) \
            <= after + timedelta(seconds=600)


class TestSec342WallClock:
    """§3.4.2: wall-clock recurrence in its zone, with the DST rules."""

    def next_after(self, monkeypatch, rig_, when, local, **extra):
        fixed_clock(monkeypatch, instant(when))
        answer = rig_.schedule({"id": "a", "event": "sk.go", "local": local,
                                **extra}).data
        assert answer["ok"] is True, answer
        return instant(answer["next"])

    def test_the_wall_clock_reading_is_evaluated_in_the_zone(self, rig, monkeypatch):
        local = {"time": "07:30", "zone": "Europe/Lisbon"}
        # winter: Lisbon is UTC+0
        assert self.next_after(monkeypatch, rig(), "2031-01-10T08:00:00+00:00", local) \
            == instant("2031-01-11T07:30:00+00:00")

    def test_the_utc_instant_follows_the_zone_rules_across_a_transition(
            self, rig, monkeypatch):
        local = {"time": "07:30", "zone": "Europe/Lisbon"}
        # the clocks go forward on 2031-03-30: 07:30 is then 06:30 UTC
        assert self.next_after(monkeypatch, rig(), "2031-03-29T08:00:00+00:00", local) \
            == instant("2031-03-30T06:30:00+00:00")

    def test_a_zone_other_than_the_device_zone(self, rig, monkeypatch):
        local = {"time": "07:30", "zone": "Asia/Tokyo"}
        assert self.next_after(monkeypatch, rig(), "2031-01-10T12:00:00+00:00", local) \
            == instant("2031-01-10T22:30:00+00:00")

    def test_a_time_inside_the_gap_is_the_first_instant_after_it(
            self, rig, monkeypatch):
        # Lisbon: 01:00 -> 02:00 on 2031-03-30, so 01:30 does not exist
        local = {"time": "01:30", "zone": "Europe/Lisbon"}
        assert self.next_after(monkeypatch, rig(), "2031-03-29T12:00:00+00:00", local) \
            == instant("2031-03-30T01:00:00+00:00")

    def test_a_time_that_exists_twice_is_the_first_of_the_two(self, rig, monkeypatch):
        # Lisbon: 02:00 -> 01:00 on 2031-10-26, so 01:30 reads twice
        local = {"time": "01:30", "zone": "Europe/Lisbon"}
        assert self.next_after(monkeypatch, rig(), "2031-10-25T12:00:00+00:00", local) \
            == instant("2031-10-26T00:30:00+00:00")

    def test_days_select_the_weekdays(self, rig, monkeypatch):
        local = {"time": "07:30", "zone": "Europe/Lisbon", "days": ["mon", "fri"]}
        # 2031-01-10 is a Friday
        assert self.next_after(monkeypatch, rig(), "2031-01-10T08:00:00+00:00", local) \
            == instant("2031-01-13T07:30:00+00:00")

    def test_seconds_in_the_time_are_honoured(self, rig, monkeypatch):
        local = {"time": "07:30:15", "zone": "Europe/Lisbon"}
        assert self.next_after(monkeypatch, rig(), "2031-01-10T07:00:00+00:00", local) \
            == instant("2031-01-10T07:30:15+00:00")

    def test_a_change_of_the_device_zone_changes_nothing(self, rig, monkeypatch):
        """§7.3: the schedule keeps the zone its owner chose."""
        r = rig()
        local = {"time": "07:30", "zone": "Asia/Tokyo"}
        self.next_after(monkeypatch, r, "2031-01-10T12:00:00+00:00", local)
        record = r.ask(GET, {"id": "a"}).data["record"]
        assert record["local"] == local


class TestSec343RelativeDelay:
    """§3.4.3: ``in`` is measured against a monotonic reference."""

    def test_a_step_of_the_wall_clock_does_not_move_the_occurrence(
            self, rig, monkeypatch):
        r = rig()
        offset = [0]
        set_clock(monkeypatch, offset)
        r.schedule({"id": "a", "event": "sk.go", "in": {"seconds": 3600}})
        offset[0] = 7200   # the wall clock jumps two hours ahead
        r.tick()
        assert r.of_type("sk.go") == [], "an `in` delay fired on a wall-clock step"
        assert r.of_type(MISSED) == []
        offset[0] = -7200  # and back
        r.tick()
        assert r.of_type("sk.go") == []
        assert r.ids() == ["a"]
        prove_the_clock_step_reaches_evaluation(r, offset)
        assert r.of_type("sk.go") == [], "an `in` delay fired on a wall-clock step"

    def test_an_in_delay_fires_after_the_delay(self, rig):
        r = rig()
        r.schedule({"id": "a", "event": "sk.go", "in": {"seconds": 0.3}})
        time.sleep(0.4)
        r.tick()
        fire = one_fire_of(r)
        assert fire.context["scheduler"]["id"] == "a"
        assert r.ids() == []


# ---------------------------------------------------------------------------
# §3.5, §4.2 the context
# ---------------------------------------------------------------------------

REMOTE = {"skill_id": "sk", "source": "sat-7", "destination": ["skills"],
          "session": {"session_id": "sat-7-kitchen"},
          "client_note": {"nested": [1, 2, {"k": None}]}, "flag": False,
          "x-unknown-key": "kept"}


class TestSec35ContextReplay:
    """§3.5, §4.2: the stored context is replayed with the ``scheduler`` key only added."""

    def fire(self, r, context=REMOTE, **extra):
        r.schedule(past_at(5, **extra), context)
        r.tick()
        return one_fire_of(r)

    def test_every_key_of_the_request_context_comes_back(self, rig):
        fired = self.fire(rig())
        expected = copy.deepcopy(REMOTE)
        # the message of MSG-1 §3 carries the destination as a string or a list;
        # the scheduler must not rewrite what it was given
        actual = {key: value for key, value in fired.context.items()
                  if key != "scheduler"}
        assert actual == expected

    def test_the_scheduler_key_is_the_only_addition(self, rig):
        fired = self.fire(rig())
        assert set(fired.context) - set(REMOTE) == {"scheduler"}
        occurrence = fired.context["scheduler"]
        assert set(occurrence) == {"id", "skill_id", "due", "fired", "remaining"}
        assert occurrence["id"] == "a" and occurrence["skill_id"] == "sk"
        assert instant(occurrence["due"]) <= instant(occurrence["fired"])

    def test_the_context_comes_from_the_message_not_the_body(self, rig):
        forged = {"source": "attacker", "destination": "victim",
                  "session": {"session_id": "other"}, "skill_id": "sk"}
        r = rig()
        r.schedule(past_at(5, context=forged), REMOTE)
        r.tick()
        fired = one_fire_of(r)
        assert fired.context["source"] == "sat-7"
        assert fired.context["session"] == {"session_id": "sat-7-kitchen"}
        assert fired.context["destination"] == ["skills"]

    def test_a_body_context_with_no_message_context_fires_nowhere_else(self, rig):
        """With only the ``skill_id`` in the message context, a forged routing
        key in the body does not reach the fire."""
        forged = {"source": "attacker", "destination": "victim"}
        r = rig()
        r.schedule(past_at(5, context=forged), context_of("sk"))
        r.tick()
        fired = one_fire_of(r)
        assert "source" not in fired.context
        assert "destination" not in fired.context

    def test_the_context_is_not_rewritten_in_the_store(self, rig):
        r = rig()
        r.schedule(past_at(5, at=iso(utc_now() + timedelta(seconds=999))), REMOTE)
        record = r.ask(GET, {"id": "a"}).data["record"]
        assert record["context"] == REMOTE

    def test_the_context_survives_a_restart(self, rig, tmp_path):
        first = rig("shared.json")
        first.schedule(past_at(5, at=iso(utc_now() + timedelta(seconds=999))), REMOTE)
        first.stop()
        second = rig("shared.json")
        record = second.ask(GET, {"id": "a"}, context_of("sk")).data["record"]
        assert record["context"] == REMOTE

    def test_a_schedule_created_remotely_fires_into_its_context_after_a_restart(
            self, rig):
        first = rig("shared.json")
        first.schedule(past_at(5, at=iso(utc_now() + timedelta(seconds=0.4))), REMOTE)
        first.stop()
        time.sleep(0.5)
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type("sk.go"))
        fired = second.of_type("sk.go")[0]
        assert fired.context["source"] == "sat-7"
        assert fired.context["session"] == {"session_id": "sat-7-kitchen"}
        assert fired.context["client_note"] == REMOTE["client_note"]

    def test_data_is_delivered_as_the_fired_events_data(self, rig):
        fired = self.fire(rig(), data={"k": [1, {"z": None}], "s": "é"})
        assert fired.data == {"k": [1, {"z": None}], "s": "é"}

    def test_data_defaults_to_an_empty_object(self, rig):
        assert self.fire(rig()).data == {}

    def test_the_replayed_context_is_the_one_of_the_latest_request(self, rig):
        r = rig()
        r.schedule(past_at(5, at=iso(utc_now() + timedelta(seconds=999))),
                   context_of("sk", source="first"))
        r.schedule(past_at(5), context_of("sk", source="second"))
        r.tick()
        assert one_fire_of(r).context["source"] == "second"


# ---------------------------------------------------------------------------
# §4 the protocol
# ---------------------------------------------------------------------------

class TestSec4Answers:
    """§4: every request gets exactly one answer, derived with ``response``."""

    OK = {"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00"}

    REQUESTS = (
        (SCHEDULE, OK), (CANCEL, {"id": "a"}), (GET, {"id": "a"}), (LIST, {}),
        # refusals are answered too
        (SCHEDULE, {"id": "a", "event": "x.go", "at": "2031-03-29T07:30:00+01:00"}),
        (SCHEDULE, {}), (CANCEL, {}), (GET, {}),
        (CANCEL, {"id": "nope"}), (GET, {"id": "nope"}))

    def test_each_request_gets_exactly_one_answer(self, rig):
        for topic, data in self.REQUESTS:
            r = rig()
            r.schedule(self.OK)
            answer = r.ask(topic, data)   # asserts there is exactly one
            assert "ok" in answer.data, (topic, data)

    def test_the_answer_is_derived_from_the_request(self, rig):
        context = {"skill_id": "sk", "source": "sat-7", "destination": ["skills"],
                   "session": {"session_id": "sat-7-kitchen"}, "extra": "kept"}
        for topic, data in self.REQUESTS:
            r = rig()
            r.schedule(self.OK)
            answer = r.ask(topic, data, context)
            # MSG-1 response derivation: the addressing swaps, the rest is carried
            assert answer.context["destination"] == "sat-7", (topic, data)
            assert answer.context["source"] == "skills", (topic, data)
            assert answer.context["session"] == {"session_id": "sat-7-kitchen"}
            assert answer.context["skill_id"] == "sk"
            assert answer.context["extra"] == "kept"

    def test_a_request_without_context_is_still_answered_once(self, rig):
        answer = rig().ask(SCHEDULE, self.OK, {"session": {"session_id": "s7"}})
        assert answer.data["error"] == "invalid_record"

    REFUSED = (
        ({"id": "a", "event": "other.go", "at": "2031-03-29T07:30:00+01:00"},
         "bad_event"),
        ({"id": "a", "event": "sk.go"}, "invalid_record"),
        ({"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00"}, "bad_instant"),
        ({"id": "a", "event": "sk.go", "every": {"seconds": 0}}, "bad_recurrence"),
        ({"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00",
          "data": {"k": "x" * 20000}}, "payload_too_large"),
    )

    def test_a_refusal_carries_a_code_of_the_table_and_a_reason(self, rig):
        r = rig()
        for request, code in self.REFUSED:
            answer = r.schedule(request).data
            assert answer["ok"] is False, request
            assert answer["error"] == code in ERROR_CODES, (request, answer)
            assert isinstance(answer["reason"], str) and answer["reason"]

    def test_a_refusal_leaves_the_store_as_it_was(self, rig):
        r = rig()
        r.schedule(self.OK)
        r.schedule({**self.OK, "event": "other.go"})
        r.schedule({**self.OK, "at": "2031-03-29T07:30:00"})
        assert r.listing()[0]["record"]["event"] == "sk.go"
        assert r.listing()[0]["record"]["at"] == self.OK["at"]

    def test_a_schedule_answer_carries_the_fields_of_4_1(self, rig):
        r = rig()
        at = utc_now() + timedelta(seconds=999)
        answer = r.schedule({"id": "a", "event": "sk.go", "at": iso(at)}).data
        assert answer["ok"] is True and answer["id"] == "a"
        assert answer["skill_id"] == "sk" and answer["replaced"] is False
        assert instant(answer["next"]) == at
        done = r.schedule({"id": "b", "event": "sk.go", "at": iso(at),
                           "ephemeral": True}).data
        assert done["ok"] is True

    def test_next_is_null_when_no_occurrence_remains(self, rig):
        answer = rig().schedule(past_at(600)).data
        assert answer["ok"] is True and answer["next"] is None

    def test_cancel_of_a_missing_schedule_is_not_an_error(self, rig):
        answer = rig().ask(CANCEL, {"id": "nope"}).data
        assert answer["ok"] is True and answer["existed"] is False

    def test_cancel_deletes_and_reports_existence(self, rig):
        r = rig()
        r.schedule(self.OK)
        answer = r.ask(CANCEL, {"id": "a"}).data
        assert answer["ok"] is True and answer["existed"] is True
        assert r.listing() == []
        assert r.ask(CANCEL, {"id": "a"}).data["existed"] is False

    def test_get_answers_with_record_and_state(self, rig):
        r = rig()
        r.schedule(self.OK)
        answer = r.ask(GET, {"id": "a"}).data
        assert answer["ok"] is True
        assert answer["record"]["id"] == "a" and answer["record"]["at"] == self.OK["at"]
        assert set(answer["state"]) == {"next", "last_fired", "missed", "remaining"}

    def test_list_answers_with_record_state_pairs(self, rig):
        r = rig()
        r.schedule(self.OK)
        r.schedule({**self.OK, "id": "b"})
        answer = r.ask(LIST, {}).data
        assert answer["ok"] is True
        assert sorted(item["record"]["id"] for item in answer["schedules"]) == ["a", "b"]
        assert all(set(item) == {"record", "state"} for item in answer["schedules"])

    def test_there_is_no_update_request(self, rig):
        """An owner changes a schedule by sending the same identity again; the
        change is atomic, and the previous timing is discarded."""
        r = rig()
        r.schedule(self.OK)
        r.schedule({**self.OK, "at": "2032-01-01T00:00:00+00:00"})
        assert r.ask(GET, {"id": "a"}).data["record"]["at"] == "2032-01-01T00:00:00+00:00"
        assert len(r.listing()) == 1


def _read_only(path):
    os.chmod(path, stat.S_IRUSR | stat.S_IXUSR)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
class TestSec4Internal:
    """§4: ``internal``: the store could not be written; the state is unchanged."""

    OK = {"id": "a", "event": "sk.go", "at": "2031-03-29T07:30:00+01:00"}

    def test_an_unwritable_store_is_internal_and_changes_nothing(self, rig, tmp_path):
        directory = tmp_path / "state"
        directory.mkdir()
        r = rig("state/schedule.json")
        assert r.schedule(self.OK).data["ok"] is True
        _read_only(directory)
        try:
            refused = r.schedule({**self.OK, "id": "b"}).data
            replaced = r.schedule({**self.OK, "event": "sk.two"}).data
            cancelled = r.ask(CANCEL, {"id": "a"}).data
        finally:
            os.chmod(directory, stat.S_IRWXU)
        for answer in (refused, replaced, cancelled):
            assert answer["ok"] is False and answer["error"] == "internal", answer
        # the running scheduler agrees with the store it would restart from
        assert r.ids() == ["a"]
        assert r.listing()[0]["record"]["event"] == "sk.go"
        again = rig("state/schedule.json")
        assert again.ids() == ["a"]


# ---------------------------------------------------------------------------
# §4.3 misfire
# ---------------------------------------------------------------------------

def dues(message):
    return [instant(text) for text in message.data["missed"]]


class TestSec43MissedReport:
    """§4.3: ``ovos.scheduler.missed``, once per schedule, with its fields."""

    def test_a_late_one_shot_is_reported_and_fired_once(self, rig):
        r = rig()
        due = utc_now() - timedelta(seconds=600)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due)})
        r.tick()
        report, = r.of_type(MISSED)
        assert report.data["id"] == "a" and report.data["skill_id"] == "sk"
        assert dues(report) == [due]
        assert report.data["next"] is None
        fire = one_fire_of(r)
        assert instant(fire.context["scheduler"]["due"]) == due
        r.tick()
        assert len(r.of_type("sk.go")) == 1 and len(r.of_type(MISSED)) == 1

    @pytest.mark.xfail(strict=True, reason=(
        "ovos-bus-client sends `fired_late` as an array of instants; "
        "SCHEDULER-1 §4.3 says it is \"the instant fired under `late`\", "
        "one instant, and types `missed` as the array"))
    def test_fired_late_is_the_one_instant_fired(self, rig):
        r = rig()
        due = utc_now() - timedelta(seconds=600)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due)})
        r.tick()
        report, = r.of_type(MISSED)
        fired = report.data.get("fired_late")
        assert isinstance(fired, str) and instant(fired) == due, fired

    def test_the_report_comes_before_the_late_fire(self, rig):
        r = rig()
        r.schedule(past_at(600))
        r.tick()
        order = [m.msg_type for m in r.log if m.msg_type in (MISSED, "sk.go")]
        assert order == [MISSED, "sk.go"]

    def test_one_report_per_schedule_names_every_missed_instant_oldest_first(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=1000)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 60,
                    "every": {"seconds": 300, "start": iso(start)}})
        r.tick()
        report, = r.of_type(MISSED)
        expected = [start + timedelta(seconds=300 * n) for n in range(4)]
        assert dues(report) == expected
        assert report.data["next"] is not None
        assert instant(report.data["next"]) == start + timedelta(seconds=1200)

    def test_two_schedules_give_two_reports(self, rig):
        r = rig()
        r.schedule(past_at(600, id="a"))
        r.schedule(past_at(600, id="b"))
        r.tick()
        assert sorted(m.data["id"] for m in r.of_type(MISSED)) == ["a", "b"]

    def test_an_occurrence_inside_its_grace_is_on_time(self, rig):
        r = rig()
        r.schedule(past_at(30, grace_s=60))
        r.tick()
        one_fire_of(r)
        assert r.of_type(MISSED) == []

    def test_a_fire_exactly_at_due_plus_grace_is_on_time(self, rig, monkeypatch):
        """A misfire is an occurrence not fired by ``due + grace_s``."""
        r = rig()
        due = utc_now() + timedelta(seconds=3600)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due), "grace_s": 60})
        fixed_clock(monkeypatch, due + timedelta(seconds=60))
        r.tick()
        one_fire_of(r)
        assert r.of_type(MISSED) == []

    def test_a_fire_just_after_due_plus_grace_is_missed(self, rig, monkeypatch):
        r = rig()
        due = utc_now() + timedelta(seconds=3600)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due), "grace_s": 60})
        fixed_clock(monkeypatch, due + timedelta(seconds=60, milliseconds=1))
        r.tick()
        assert len(r.of_type(MISSED)) == 1

    def test_the_grace_period_is_the_schedules_own(self, rig):
        r = rig()
        r.schedule(past_at(30, grace_s=10))
        r.tick()
        assert len(r.of_type(MISSED)) == 1

    def test_a_missed_instant_is_visible_in_the_state(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=1000)
        r.schedule({"id": "a", "event": "sk.go", "misfire": "skip",
                    "every": {"seconds": 300, "start": iso(start)}})
        r.tick()
        state = r.ask(GET, {"id": "a"}).data["state"]
        assert [instant(x) for x in state["missed"]] \
            == [start + timedelta(seconds=300 * n) for n in range(4)]
        assert state["last_fired"] is None


class TestSec43Policy:
    """§4.3: ``late`` fires the latest missed occurrence once, ``skip`` fires none."""

    START = 1000

    def recurring(self, r, **extra):
        start = utc_now() - timedelta(seconds=self.START)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 60,
                    "every": {"seconds": 300, "start": iso(start)}, **extra})
        return start

    def test_late_fires_only_the_most_recent_with_its_original_due(self, rig):
        r = rig()
        start = self.recurring(r)
        r.tick()
        fire = one_fire_of(r)
        assert instant(fire.context["scheduler"]["due"]) == start + timedelta(seconds=900)

    def test_skip_fires_none_and_keeps_the_series(self, rig):
        r = rig()
        self.recurring(r, misfire="skip")
        r.tick()
        assert r.of_type("sk.go") == []
        assert len(r.of_type(MISSED)) == 1
        assert r.ids() == ["a"]

    def test_skip_reports_nothing_as_fired_late(self, rig):
        r = rig()
        self.recurring(r, misfire="skip")
        r.tick()
        report, = r.of_type(MISSED)
        assert not report.data.get("fired_late")

    def test_the_default_policy_is_late(self, rig):
        r = rig()
        self.recurring(r)
        assert r.ask(GET, {"id": "a"}).data["record"]["misfire"] == "late"

    def test_a_skipped_one_shot_never_fires_and_is_deleted(self, rig):
        r = rig()
        r.schedule(past_at(600, misfire="skip"))
        r.tick()
        assert r.of_type("sk.go") == []
        assert len(r.of_type(MISSED)) == 1
        assert r.ids() == []

    def test_a_one_shot_is_deleted_after_it_fires(self, rig):
        r = rig()
        r.schedule(past_at(5))
        r.tick()
        one_fire_of(r)
        assert r.ids() == []

    def test_dropped_occurrences_are_consumed_against_count(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=1000)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 60, "count": 3,
                    "every": {"seconds": 300, "start": iso(start)}})
        r.tick()
        # three occurrences were due and late: two dropped, the latest fired.
        # All three are consumed, so the series is spent.
        assert dues(r.of_type(MISSED)[0]) == [start + timedelta(seconds=300 * n)
                                              for n in range(3)]
        assert r.ids() == []
        r.tick()
        assert len(r.of_type("sk.go")) == 1

    def test_dropped_occurrences_under_skip_are_consumed_too(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=1000)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 60, "count": 5,
                    "misfire": "skip",
                    "every": {"seconds": 300, "start": iso(start)}})
        r.tick()
        # four occurrences were dropped; one of five is left
        state = r.ask(GET, {"id": "a"}).data["state"]
        assert state["remaining"] == 1
        assert state["next"] is not None

    def test_a_dropped_occurrence_is_never_retried(self, rig):
        r = rig()
        self.recurring(r, misfire="skip")
        r.tick()
        r.tick()
        r.tick()
        assert r.of_type("sk.go") == []
        assert len(r.of_type(MISSED)) == 1

    def test_until_ends_the_series(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=25)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                    "until": iso(start + timedelta(seconds=15)),
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        assert len(r.of_type("sk.go")) == 2
        assert r.ids() == []

    def test_count_bounds_the_fires_and_remaining_counts_down(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=25)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600, "count": 5,
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        remaining = [m.context["scheduler"]["remaining"] for m in r.of_type("sk.go")]
        assert remaining == [4, 3, 2]
        assert r.ask(GET, {"id": "a"}).data["state"]["remaining"] == 2


# ---------------------------------------------------------------------------
# §5 durability
# ---------------------------------------------------------------------------

class TestSec51PersistBeforeAnswer:
    """§5.1: a request is persisted before its answer goes out."""

    FAR = "2031-03-29T07:30:00+01:00"

    def stored_ids_at_answer(self, r, topic, act):
        seen = []

        def at_answer(message):
            seen.append(sorted(entry["record"]["id"]
                               for entry in r.stored()["schedules"]))
        r.bus.on(topic + ".response", at_answer)
        act()
        assert len(seen) == 1
        return seen[0]

    def test_schedule_is_in_the_store_when_the_answer_goes_out(self, rig):
        r = rig()
        seen = self.stored_ids_at_answer(
            r, SCHEDULE,
            lambda: r.schedule({"id": "a", "event": "sk.go", "at": self.FAR}))
        assert seen == ["a"]

    def test_a_replacement_is_in_the_store_when_the_answer_goes_out(self, rig):
        r = rig()
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        events = []

        def at_answer(message):
            events.append([e["record"]["event"] for e in r.stored()["schedules"]])
        r.bus.on(SCHEDULE + ".response", at_answer)
        r.schedule({"id": "a", "event": "sk.two", "at": self.FAR})
        assert events == [["sk.two"]]

    def test_cancel_is_in_the_store_when_the_answer_goes_out(self, rig):
        r = rig()
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        seen = self.stored_ids_at_answer(r, CANCEL,
                                         lambda: r.ask(CANCEL, {"id": "a"}))
        assert seen == []

    def test_a_refused_request_does_not_touch_the_store(self, rig):
        r = rig()
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        before = r.stored()["schedules"]
        r.schedule({"id": "b", "event": "other.go", "at": self.FAR})
        assert r.stored()["schedules"] == before

    def test_a_schedule_is_there_for_a_scheduler_that_starts_after_a_kill(self, rig):
        """No shutdown runs: only what reached the file before the answer counts."""
        r = rig("shared.json")
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        r.schedule({"id": "b", "event": "sk.go", "every": {"seconds": 600}})
        # the second scheduler reads the file while the first still runs
        copy_path = os.path.join(os.path.dirname(r.store), "copy.json")
        shutil.copy(r.store, copy_path)
        second = rig("copy.json")
        assert second.ids() == ["a", "b"]


class TestSec53Ephemeral:
    """§5.3: an ephemeral schedule is held in memory only."""

    FAR = "2031-03-29T07:30:00+01:00"

    def test_an_ephemeral_schedule_is_never_written(self, rig):
        r = rig()
        r.schedule({"id": "e", "event": "sk.go", "at": self.FAR, "ephemeral": True})
        r.schedule({"id": "p", "event": "sk.go", "at": self.FAR})
        assert [e["record"]["id"] for e in r.stored()["schedules"]] == ["p"]

    def test_an_ephemeral_schedule_is_listed_while_the_scheduler_runs(self, rig):
        r = rig()
        r.schedule({"id": "e", "event": "sk.go", "at": self.FAR, "ephemeral": True})
        assert r.ids() == ["e"]

    def test_an_ephemeral_schedule_does_not_survive_a_restart(self, rig):
        r = rig("shared.json")
        r.schedule({"id": "e", "event": "sk.go", "at": self.FAR, "ephemeral": True})
        r.schedule({"id": "p", "event": "sk.go", "at": self.FAR})
        r.stop()
        assert rig("shared.json").ids() == ["p"]

    def test_an_ephemeral_schedule_fires_while_the_scheduler_runs(self, rig):
        r = rig()
        r.schedule(past_at(5, ephemeral=True))
        r.tick()
        one_fire_of(r)


class TestSec51FiredInstant:
    """§5.1: the most recent fire is persisted after its emission and before any further one."""

    def test_the_first_fire_is_persisted_before_the_second_goes_out(self, rig, tmp_path):
        r = rig("live.json")
        start = utc_now() - timedelta(seconds=15)
        snapshots = []

        def on_fire(message):
            path = tmp_path / f"snapshot{len(snapshots)}.json"
            shutil.copy(r.store, path)
            snapshots.append((instant(message.context["scheduler"]["due"]), path))
        r.bus.on("sk.go", on_fire)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        assert [due for due, _ in snapshots] == [start, start + timedelta(seconds=10)]
        # a scheduler restarted from the store as it was at the second emission
        # must not fire the first occurrence again
        restarted = rig("snapshot1.json", autostart=True)
        assert wait_for(lambda: restarted.of_type(READY))
        assert restarted.ids() == ["a"], "the restarted scheduler restored nothing"
        time.sleep(0.3)
        refired = {instant(m.context["scheduler"]["due"])
                   for m in restarted.of_type("sk.go")}
        # the second occurrence was not yet recorded in that snapshot: it is
        # the control that the schedule was restored and evaluated
        assert start + timedelta(seconds=10) in refired
        assert start not in refired

    def test_a_fired_occurrence_is_not_fired_again_after_a_restart(self, rig):
        first = rig("shared.json")
        start = utc_now() - timedelta(seconds=15)
        first.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                        "every": {"seconds": 10, "start": iso(start)}})
        first.tick()
        fired = {m.context["scheduler"]["due"] for m in first.of_type("sk.go")}
        assert len(fired) == 2
        first.stop()
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.ids() == ["a"], "the restarted scheduler restored nothing"
        time.sleep(0.3)
        again = {m.context["scheduler"]["due"] for m in second.of_type("sk.go")}
        assert not (fired & again), "an occurrence was fired a second time"

    def test_last_fired_is_the_due_instant_of_the_latest_fire(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=15)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        state = r.ask(GET, {"id": "a"}).data["state"]
        assert instant(state["last_fired"]) == start + timedelta(seconds=10)

    def test_the_count_already_consumed_survives_a_restart(self, rig):
        first = rig("shared.json")
        start = utc_now() - timedelta(seconds=14.5)
        first.schedule({"id": "a", "event": "sk.go", "grace_s": 600, "count": 3,
                        "every": {"seconds": 10, "start": iso(start)}})
        first.tick()
        assert len(first.of_type("sk.go")) == 2
        first.stop()
        second = rig("shared.json")
        state = second.ask(GET, {"id": "a"}).data["state"]
        assert state["remaining"] == 1
        assert instant(state["last_fired"]) == start + timedelta(seconds=10)

    def test_a_replacement_does_not_ask_for_a_fired_occurrence_again(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=15)
        record = {"id": "a", "event": "sk.go", "grace_s": 600,
                  "every": {"seconds": 10, "start": iso(start)}}
        r.schedule(record)
        r.tick()
        before = len(r.of_type("sk.go"))
        r.schedule(record)
        r.tick()
        assert len(r.of_type("sk.go")) == before


class TestSec51Atomic:
    """§5.1: a crash at any point leaves the previous or the new state."""

    FAR = "2031-03-29T07:30:00+01:00"

    def test_a_write_that_dies_halfway_leaves_the_previous_file(self, rig, monkeypatch):
        r = rig("shared.json")
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        previous = open(r.store).read()

        class Dying:
            @staticmethod
            def dump(content, handle, *args, **kwargs):
                handle.write(json.dumps(content)[:20])
                handle.flush()
                raise OSError("power lost")

            loads = staticmethod(json.loads)
            load = staticmethod(json.load)
            dumps = staticmethod(json.dumps)

        monkeypatch.setattr(store_module, "json", Dying)
        answer = r.schedule({"id": "b", "event": "sk.go", "at": self.FAR}).data
        monkeypatch.undo()
        assert answer["ok"] is False
        assert open(r.store).read() == previous
        assert rig("shared.json").ids() == ["a"]

    def test_a_failed_replace_leaves_the_previous_file(self, rig, monkeypatch):
        r = rig("shared.json")
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR})
        previous = open(r.store).read()

        def dying(*args, **kwargs):
            raise OSError("power lost")
        monkeypatch.setattr(os, "replace", dying)
        r.schedule({"id": "b", "event": "sk.go", "at": self.FAR})
        monkeypatch.undo()
        assert open(r.store).read() == previous


class TestSec51StoreContent:
    """§5.1: the store carries the records of §3.1 unchanged."""

    def test_the_stored_records_equal_the_submitted_ones(self, rig):
        r = rig()
        requests = [
            {"id": "at", "event": "sk.one", "at": "2031-03-29T07:30:00+01:00",
             "data": {"k": "v"}, "misfire": "skip", "grace_s": 5},
            {"id": "every", "event": "sk.two", "ephemeral": False,
             "every": {"seconds": 600, "start": "2031-03-29T07:30:00+01:00"},
             "until": "2032-03-29T07:30:00+01:00", "count": 9, "data": {}},
            {"id": "local", "event": "sk.three",
             "local": {"time": "07:30", "days": ["mon", "tue"],
                       "zone": "Europe/Lisbon"}},
        ]
        for request in requests:
            assert r.schedule(request, REMOTE).data["ok"] is True
        stored = {e["record"]["id"]: e["record"] for e in r.stored()["schedules"]}
        for request in requests:
            record = stored[request["id"]]
            for field, value in request.items():
                assert record[field] == value, (request["id"], field)
            assert record["context"] == REMOTE
            assert record["skill_id"] == "sk"
        assert stored["at"]["data"] == {"k": "v"}
        assert stored["local"]["data"] == {}

    def test_a_replacement_scheduler_reads_the_records_back(self, rig):
        r = rig("shared.json")
        r.schedule({"id": "a", "event": "sk.go", "data": {"k": 1},
                    "every": {"seconds": 600, "start": "2031-03-29T07:30:00+01:00"}},
                   REMOTE)
        before = r.ask(GET, {"id": "a"}, REMOTE).data["record"]
        r.stop()
        after = rig("shared.json").ask(GET, {"id": "a"}, REMOTE).data["record"]
        assert after == before


class TestSec54Replay:
    """§5.4: load, then ``ready``, then the replayed traffic."""

    def test_ready_goes_out_before_the_replayed_traffic(self, rig, tmp_path):
        # the first scheduler never ticks, so its due one-shot is still stored
        first = rig("seeded.json")
        first.schedule(past_at(600, id="missed"), REMOTE)
        first.schedule({"id": "later", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(seconds=999))})
        shutil.copy(first.store, tmp_path / "restart.json")
        second = rig("restart.json", autostart=True)
        assert wait_for(lambda: second.of_type("sk.go"))
        order = [m.msg_type for m in second.log
                 if m.msg_type in (READY, MISSED, "sk.go")]
        assert order == [READY, MISSED, "sk.go"], order

    def test_ready_carries_schedules_missed_and_clock(self, rig, tmp_path):
        first = rig("seeded.json")
        first.schedule(past_at(600, id="missed"))
        first.schedule(past_at(600, id="missed2"))
        first.schedule({"id": "later", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(seconds=999))})
        shutil.copy(first.store, tmp_path / "restart.json")
        second = rig("restart.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        ready = second.of_type(READY)[0].data
        assert ready == {"schedules": 3, "missed": 2, "clock": "synchronized"}

    def test_an_empty_store_starts_synchronized_with_nothing_restored(self, rig):
        second = rig("fresh.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.of_type(READY)[0].data == {"schedules": 0, "missed": 0,
                                                 "clock": "synchronized"}

    def test_an_owner_need_not_re_create_its_schedules(self, rig, tmp_path):
        """The scheduler dies without a shutdown: the file as it is on disk is
        all the next one has."""
        first = rig("shared.json")
        first.schedule({"id": "once", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(seconds=999))})
        first.schedule({"id": "series", "event": "sk.go",
                        "every": {"seconds": 600}})
        shutil.copy(first.store, tmp_path / "after-kill.json")
        second = rig("after-kill.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.ids() == ["once", "series"]

    def test_recurring_schedules_survive_a_clean_restart_with_their_anchor(self, rig):
        first = rig("shared.json")
        start = iso(utc_now() + timedelta(seconds=3000))
        first.schedule({"id": "series", "event": "sk.go",
                        "every": {"seconds": 600, "start": start}})
        first.stop()
        second = rig("shared.json")
        record = second.ask(GET, {"id": "series"}).data["record"]
        assert instant(record["every"]["start"]) == instant(start)

    def test_ephemeral_schedules_are_not_counted_in_ready(self, rig):
        first = rig("shared.json")
        first.schedule({"id": "e", "event": "sk.go", "ephemeral": True,
                        "at": iso(utc_now() + timedelta(seconds=999))})
        first.schedule({"id": "p", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(seconds=999))})
        first.stop()
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.of_type(READY)[0].data["schedules"] == 1

    def test_a_delay_that_spans_a_restart_is_an_at_on_the_stored_estimate(self, rig):
        first = rig("shared.json")
        first.schedule({"id": "d", "event": "sk.go", "in": {"seconds": 0.5}})
        first.stop()
        time.sleep(0.7)
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type("sk.go"))
        assert one_fire_of(second).context["scheduler"]["id"] == "d"


# ---------------------------------------------------------------------------
# §6 ownership
# ---------------------------------------------------------------------------

class TestSec62Scope:
    """§6.2: every request acts on the requester's schedules only."""

    FAR = "2031-03-29T07:30:00+01:00"

    def seed(self, r):
        r.schedule({"id": "a", "event": "sk.go", "at": self.FAR}, context_of("sk"))
        r.schedule({"id": "b", "event": "other.go", "at": self.FAR},
                   context_of("other"))

    def test_get_of_another_owners_schedule_is_skill_id_mismatch(self, rig):
        r = rig()
        self.seed(r)
        answer = r.ask(GET, {"id": "a"}, context_of("other")).data
        assert answer["ok"] is False and answer["error"] == "skill_id_mismatch", answer

    def test_cancel_of_another_owners_schedule_is_refused_and_changes_nothing(self, rig):
        r = rig()
        self.seed(r)
        answer = r.ask(CANCEL, {"id": "a"}, context_of("other")).data
        assert answer["ok"] is False and answer["error"] == "skill_id_mismatch", answer
        assert r.ids(context_of("sk")) == ["a"]

    def test_list_shows_only_the_requesters_schedules(self, rig):
        r = rig()
        self.seed(r)
        assert r.ids(context_of("sk")) == ["a"]
        assert r.ids(context_of("other")) == ["b"]
        assert r.ids(context_of("nobody")) == []

    def test_a_schedule_request_is_scoped_to_the_requester(self, rig):
        r = rig()
        self.seed(r)
        # `other` creating id "a" is its own schedule, and leaves sk's alone
        r.schedule({"id": "a", "event": "other.go", "at": "2032-01-01T00:00:00+00:00"},
                   context_of("other"))
        assert r.listing(context_of("sk"))[0]["record"]["event"] == "sk.go"

    def test_the_wildcard_is_not_an_owner(self, rig):
        r = rig()
        answer = r.schedule({"id": "a", "event": "*.go", "at": self.FAR},
                            context_of("*")).data
        assert answer["ok"] is False and answer["error"] in ERROR_CODES

    def test_an_unprivileged_component_cannot_use_the_wildcard(self, rig):
        r = rig()
        self.seed(r)
        for topic in (LIST, CANCEL):
            answer = r.ask(topic, {"id": "a"}, context_of("*")).data
            assert answer["ok"] is False, (topic, answer)
        assert r.ids(context_of("sk")) == ["a"]

    def test_a_granted_component_lists_every_owners_schedules(self, rig):
        r = rig(admins=["admin"])
        self.seed(r)
        listed = r.listing(context_of("admin"))
        assert sorted((i["record"]["skill_id"], i["record"]["id"]) for i in listed) \
            == [("other", "b"), ("sk", "a")]

    def test_a_granted_component_can_cancel_another_owners_schedule(self, rig):
        r = rig(admins=["admin"])
        self.seed(r)
        answer = r.ask(CANCEL, {"id": "a"}, context_of("admin")).data
        assert answer["ok"] is True and answer["existed"] is True, answer
        assert r.ids(context_of("sk")) == []
        assert r.ids(context_of("other")) == ["b"]


class TestSec63AbsentOwner:
    """§6.3, §9.A.10: the scheduler never removes a schedule of an absent owner."""

    def test_a_fire_with_no_listener_is_not_an_error(self, rig):
        r = rig()
        r.schedule(past_at(5, event="ghost.go"), context_of("ghost"))
        r.tick()
        one_fire_of(r, "ghost.go")
        assert r.of_type(MISSED) == []

    def test_a_recurring_schedule_of_an_owner_that_never_answers_stays(self, rig):
        r = rig()
        start = utc_now() - timedelta(seconds=25)
        r.schedule({"id": "a", "event": "ghost.go", "grace_s": 600,
                    "every": {"seconds": 10, "start": iso(start)}},
                   context_of("ghost"))
        for _ in range(3):
            r.tick()
        assert len(r.of_type("ghost.go")) == 3
        assert r.ids(context_of("ghost")) == ["a"]
        assert r.stored()["schedules"][0]["record"]["id"] == "a"

    def test_it_is_restored_and_fired_after_a_restart_with_no_owner_running(self, rig):
        first = rig("shared.json")
        first.schedule({"id": "a", "event": "ghost.go",
                        "every": {"seconds": 600,
                                  "start": iso(utc_now() + timedelta(seconds=0.4))}},
                       context_of("ghost"))
        first.stop()
        time.sleep(0.5)
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type("ghost.go"))
        assert second.ids(context_of("ghost")) == ["a"]

    def test_a_skill_listing_without_the_owner_removes_nothing(self, rig):
        """``ovos.skills.list`` names the loaded skills, a smaller set."""
        r = rig()
        r.schedule({"id": "a", "event": "ghost.go",
                    "at": iso(utc_now() + timedelta(seconds=999))}, context_of("ghost"))
        r.bus.emit(Message("ovos.skills.list.response",
                           {"skills": ["sk", "other"]}, context_of("ghost")))
        r.bus.emit(Message("ovos.skills.list", {}, context_of("ghost")))
        r.tick()
        assert r.ids(context_of("ghost")) == ["a"]

    def test_only_a_privileged_cancel_removes_it(self, rig):
        r = rig(admins=["loader"])
        r.schedule({"id": "a", "event": "ghost.go",
                    "at": iso(utc_now() + timedelta(seconds=999))}, context_of("ghost"))
        refused = r.ask(CANCEL, {"id": "a"}, context_of("sk")).data
        assert refused["ok"] is False
        assert r.ids(context_of("ghost")) == ["a"]
        done = r.ask(CANCEL, {"id": "a"}, context_of("loader")).data
        assert done["ok"] is True and done["existed"] is True
        assert r.ids(context_of("ghost")) == []


# ---------------------------------------------------------------------------
# §7 time
# ---------------------------------------------------------------------------

class TestSec71ClockStep:
    """§7.1: a step of the wall clock re-evaluates every schedule."""

    def test_occurrences_skipped_over_by_a_forward_step_are_misfires(
            self, rig, monkeypatch):
        r = rig()
        offset = [0]
        set_clock(monkeypatch, offset)
        due = utc_now() + timedelta(seconds=3600)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due)})
        r.tick()
        assert r.of_type("sk.go") == []
        offset[0] = 7200
        r.tick()
        report, = r.of_type(MISSED)
        assert dues(report) == [due]
        fire = one_fire_of(r)
        assert instant(fire.context["scheduler"]["due"]) == due

    def test_occurrences_moved_into_the_future_are_waited_for(self, rig, monkeypatch):
        r = rig()
        offset = [0]
        set_clock(monkeypatch, offset)
        due = utc_now() + timedelta(seconds=30)
        r.schedule({"id": "a", "event": "sk.go", "at": iso(due)})
        offset[0] = -3600
        r.tick()
        assert r.of_type("sk.go") == [] and r.of_type(MISSED) == []
        assert r.ids() == ["a"]
        offset[0] = 31
        r.tick()
        assert len(r.of_type("sk.go")) == 1

    def test_a_backward_step_does_not_fire_a_fired_occurrence_again(
            self, rig, monkeypatch):
        r = rig()
        offset = [0]
        set_clock(monkeypatch, offset)
        start = utc_now() - timedelta(seconds=25)
        r.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                    "every": {"seconds": 10, "start": iso(start)}})
        r.tick()
        fired = [m.context["scheduler"]["due"] for m in r.of_type("sk.go")]
        assert len(fired) == 3
        offset[0] = -3600
        r.tick()
        offset[0] = 0
        r.tick()
        again = [m.context["scheduler"]["due"] for m in r.of_type("sk.go")]
        assert len(again) == len(set(again)), "an occurrence fired twice"
        assert again[:3] == fired
        prove_the_clock_step_reaches_evaluation(r, offset)

    def test_a_backward_step_across_a_restart_does_not_refire(self, rig, monkeypatch):
        first = rig("shared.json")
        start = utc_now() - timedelta(seconds=25)
        first.schedule({"id": "a", "event": "sk.go", "grace_s": 600,
                        "every": {"seconds": 10, "start": iso(start)}})
        first.tick()
        fired = {m.context["scheduler"]["due"] for m in first.of_type("sk.go")}
        first.stop()
        offset = [-3600]
        set_clock(monkeypatch, offset)
        second = rig("shared.json")
        assert second.ids() == ["a"], "the restarted scheduler restored nothing"
        second.tick()
        offset[0] = 0
        second.tick()
        again = {m.context["scheduler"]["due"] for m in second.of_type("sk.go")}
        assert not (fired & again)
        prove_the_clock_step_reaches_evaluation(second, offset)


class TestSec72Unsynchronized:
    """§7.2: a clock that reads earlier than a recorded instant is unsynchronized."""

    def started_behind(self, rig, monkeypatch, tmp_path, behind=3600):
        """A store written now, and a scheduler whose clock reads earlier."""
        first = rig("shared.json")
        first.schedule({"id": "keep", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(days=10))})
        first.stop()
        offset = [-behind]
        set_clock(monkeypatch, offset)
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        return second, offset

    def test_the_clock_before_the_last_store_write_is_unsynchronized(
            self, rig, monkeypatch, tmp_path):
        second, _ = self.started_behind(rig, monkeypatch, tmp_path)
        assert second.of_type(READY)[0].data["clock"] == "unsynchronized"

    def test_a_first_boot_with_an_empty_store_is_synchronized(
            self, rig, monkeypatch):
        set_clock(monkeypatch, [-3600])
        fresh = rig("fresh.json", autostart=True)
        assert wait_for(lambda: fresh.of_type(READY))
        assert fresh.of_type(READY)[0].data["clock"] == "synchronized"

    def test_requests_are_accepted_and_persisted_while_unsynchronized(
            self, rig, monkeypatch, tmp_path):
        second, offset = self.started_behind(rig, monkeypatch, tmp_path)
        due = utc_now() - timedelta(seconds=3610)
        answer = second.schedule({"id": "early", "event": "sk.go",
                                  "at": iso(due)}).data
        assert answer["ok"] is True, answer
        answer = second.schedule({"id": "series", "event": "sk.go",
                                  "every": {"seconds": 600}}).data
        assert answer["ok"] is True, answer
        # persisted: a scheduler that reads the file finds them
        shutil.copy(second.store, tmp_path / "read.json")
        monkeypatch.undo()
        reader = rig("read.json")
        assert reader.ids() == ["early", "keep", "series"]

    def test_evaluation_is_deferred_while_unsynchronized(
            self, rig, monkeypatch, tmp_path):
        second, offset = self.started_behind(rig, monkeypatch, tmp_path)
        second.schedule({"id": "early", "event": "sk.go",
                         "at": iso(utc_now() - timedelta(seconds=3610))})
        time.sleep(1.2)   # two ticks of the running scheduler
        assert second.of_type("sk.go") == []
        assert second.of_type(MISSED) == []
        assert "early" in second.ids()

    def test_startup_replay_is_deferred_while_unsynchronized(
            self, rig, monkeypatch, tmp_path):
        """The replay of §5.4 runs at start-up, before any tick."""
        first = rig("shared.json")
        first.schedule(past_at(600))   # past due, stored, never evaluated
        first.stop()
        set_clock(monkeypatch, [-600])  # earlier than the last write
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.of_type(READY)[0].data["clock"] == "unsynchronized"
        time.sleep(1.2)
        assert second.of_type("sk.go") == []
        assert second.of_type(MISSED) == []
        assert second.ids() == ["a"]

    def test_on_synchronization_a_second_ready_goes_out_and_the_replay_runs(
            self, rig, monkeypatch, tmp_path):
        second, offset = self.started_behind(rig, monkeypatch, tmp_path)
        due = utc_now() - timedelta(seconds=3610)
        second.schedule({"id": "early", "event": "sk.go", "at": iso(due)})
        assert second.of_type("sk.go") == []
        offset[0] = 3600     # the clock is now set, an hour past the last write
        assert wait_for(lambda: len(second.of_type(READY)) == 2)
        assert second.of_type(READY)[1].data["clock"] == "synchronized"
        assert wait_for(lambda: second.of_type("sk.go"))
        fire = one_fire_of(second)
        assert instant(fire.context["scheduler"]["due"]) == due
        order = [m.msg_type for m in second.log
                 if m.msg_type in (READY, MISSED, "sk.go")]
        assert order == [READY, READY, MISSED, "sk.go"], order

    def test_the_write_time_of_every_store_write_counts(self, rig, monkeypatch, tmp_path):
        """§7.2 records the time of every write, not only of the first one."""
        first = rig("shared.json")
        first.schedule({"id": "a", "event": "sk.go",
                        "at": iso(utc_now() + timedelta(days=10))})
        time.sleep(1.0)
        first.ask(CANCEL, {"id": "a"})   # the latest write, a second later
        first.stop()
        # a clock half a second before the latest write, a second after the first
        set_clock(monkeypatch, [-0.5])
        second = rig("shared.json", autostart=True)
        assert wait_for(lambda: second.of_type(READY))
        assert second.of_type(READY)[0].data["clock"] == "unsynchronized"


# ---------------------------------------------------------------------------
# §8 client library
# ---------------------------------------------------------------------------

@pytest.fixture
def client_rig(rig):
    r = rig()
    clients = []

    def make(skill_id="sk"):
        client = SchedulerClient(r.bus, skill_id)
        clients.append(client)
        return client
    yield r, make
    for client in clients:
        client.events.clear()


class TestSec8Client:
    """§8: what a component-facing library MUST do."""

    def test_a_refusal_is_raised_as_an_error_with_its_code(self, client_rig):
        r, make = client_rig
        with pytest.raises(SchedulerError) as raised:
            make().schedule("go", at=utc_now() + timedelta(seconds=60),
                            data={"k": "x" * 20000})
        assert raised.value.error == "payload_too_large"
        assert r.ids() == []

    def test_a_refused_cancel_is_raised_too(self, client_rig):
        r, make = client_rig
        r.schedule({"id": "a", "event": "other.go",
                    "at": iso(utc_now() + timedelta(seconds=99))}, context_of("other"))
        with pytest.raises(SchedulerError) as raised:
            make("sk").cancel("a")
        assert raised.value.error == "skill_id_mismatch"

    def test_the_call_returns_after_the_scheduler_has_stored_the_schedule(
            self, client_rig):
        r, make = client_rig
        make().schedule("go", at=utc_now() + timedelta(seconds=60), schedule_id="a")
        assert r.ids() == ["a"]

    def test_a_naive_datetime_is_rejected(self, client_rig):
        r, make = client_rig
        with pytest.raises(ValueError):
            make().schedule("go", at=datetime.now() + timedelta(seconds=60))
        assert r.ids() == []

    def test_a_naive_datetime_with_a_configured_zone_is_converted_in_that_zone(
            self, client_rig):
        r, make = client_rig
        naive = datetime(2031, 3, 29, 7, 30)
        make().schedule("go", at=naive, zone="Asia/Tokyo", schedule_id="a")
        record = r.ask(GET, {"id": "a"}).data["record"]
        assert instant(record["at"]) == instant("2031-03-29T07:30:00+09:00")

    def test_an_aware_datetime_is_sent_with_its_offset(self, client_rig):
        r, make = client_rig
        at = datetime(2031, 3, 29, 7, 30, tzinfo=timezone(timedelta(hours=1)))
        make().schedule("go", at=at, schedule_id="a")
        assert r.ask(GET, {"id": "a"}).data["record"]["at"] == "2031-03-29T07:30:00+01:00"

    def test_the_handler_is_registered_before_the_request_goes_out(self, client_rig):
        r, make = client_rig
        listeners_at_request = []

        def spy(message):
            listeners_at_request.append(len(r.bus.ee.listeners("sk.go")))
        r.bus.on(SCHEDULE, spy)
        make().schedule("go", handler=lambda m: None,
                        at=utc_now() + timedelta(seconds=60), schedule_id="a")
        assert listeners_at_request == [1]

    def test_an_occurrence_due_at_once_reaches_the_handler(self, client_rig):
        r, make = client_rig
        heard = []
        make().schedule("go", handler=heard.append,
                        at=utc_now() - timedelta(seconds=2), schedule_id="a")
        r.tick()
        assert len(heard) == 1

    def test_list_enumerates_the_components_own_schedules(self, client_rig):
        r, make = client_rig
        r.schedule({"id": "x", "event": "other.go",
                    "at": iso(utc_now() + timedelta(seconds=99))}, context_of("other"))
        mine = make("sk")
        mine.schedule("one", at=utc_now() + timedelta(seconds=60), schedule_id="a")
        mine.schedule("two", every={"seconds": 600}, schedule_id="b")
        assert sorted(item["record"]["id"] for item in mine.list()) == ["a", "b"]

    def test_no_routing_key_or_session_goes_into_the_request_body(self, client_rig):
        r, make = client_rig
        bodies = []
        r.bus.on(SCHEDULE, lambda m: bodies.append(m))
        context = {"source": "sat-7", "destination": ["skills"],
                   "session": {"session_id": "sat-7-kitchen"}}
        make().schedule("go", at=utc_now() + timedelta(seconds=60),
                        data={"k": 1}, schedule_id="a", context=context)
        body = bodies[0].data
        for forbidden in ("source", "destination", "session", "context",
                          "skill_id", "owner", "session_id"):
            assert forbidden not in body, (forbidden, body)
        # the context travels as the message's own, with the owner added
        assert bodies[0].context["source"] == "sat-7"
        assert bodies[0].context["session"] == {"session_id": "sat-7-kitchen"}
        assert bodies[0].context["skill_id"] == "sk"
        # and the scheduler stored it from there
        assert r.ask(GET, {"id": "a"}).data["record"]["context"] == bodies[0].context

    def test_the_default_id_comes_from_the_event_not_the_handler(self, client_rig):
        r, make = client_rig
        client = make()

        def first_handler(message):
            pass

        def renamed_handler(message):
            pass
        at = utc_now() + timedelta(seconds=60)
        id_one = client.schedule("go", handler=first_handler, at=at)
        id_two = client.schedule("go", handler=renamed_handler, at=at)
        assert id_one == id_two
        assert r.ids() == [id_one]
        assert "first_handler" not in id_one and "renamed_handler" not in id_one

    def test_the_documentation_names_the_orphaning_risk(self, client_rig):
        doc = SchedulerClient.schedule.__doc__.lower()
        assert "orphan" in doc and "renamed" in doc

    def test_cancel_removes_the_handler_the_schedule_registered(self, client_rig):
        r, make = client_rig
        client = make()
        client.schedule("go", handler=lambda m: None,
                        at=utc_now() + timedelta(seconds=60), schedule_id="a")
        assert len(r.bus.ee.listeners("sk.go")) == 1
        assert client.cancel("a") is True
        assert r.bus.ee.listeners("sk.go") == []

    def test_replacing_a_schedule_does_not_leave_a_second_handler(self, client_rig):
        r, make = client_rig
        client = make()
        calls = []
        at = utc_now() - timedelta(seconds=2)
        client.schedule("go", handler=lambda m: calls.append("old"), at=at,
                        schedule_id="a")
        client.schedule("go", handler=lambda m: calls.append("new"), at=at,
                        schedule_id="a")
        assert len(r.bus.ee.listeners("sk.go")) == 1
        r.tick()
        assert calls == ["new"]

    def test_a_recurring_handler_is_replaced_not_stacked(self, client_rig):
        r, make = client_rig
        client = make()
        every = {"seconds": 600}
        for _ in range(3):
            client.schedule("tick", handler=lambda m: None, every=every,
                            schedule_id="a")
        assert len(r.bus.ee.listeners("sk.tick")) == 1
        assert r.ids() == ["a"]

    def test_re_creating_a_recurring_schedule_keeps_its_phase(self, client_rig):
        r, make = client_rig
        client = make()
        client.schedule("tick", every={"seconds": 600}, schedule_id="a")
        first = client.get("a")["record"]["every"]["start"]
        client.schedule("tick", every={"seconds": 600}, schedule_id="a")
        assert client.get("a")["record"]["every"]["start"] == first


# ---------------------------------------------------------------------------
# §9 the owner clauses, on a skill
# ---------------------------------------------------------------------------

BRIEF = "brief.test"


class BriefSkill(OVOSSkill):
    """A skill that schedules with the public methods of ``OVOSSkill`` only."""

    def __init__(self, *args, **kwargs):
        #: every message a scheduled handler was called with
        self.heard = []
        super().__init__(*args, **kwargs)

    def handle_brief(self, message):
        self.heard.append(message)


class RenamedBriefSkill(BriefSkill):
    """The next version of the skill, whose handler has another name."""

    def handle_morning_brief(self, message):
        self.heard.append(message)


@pytest.fixture
def skill_rig(rig, tmp_path, monkeypatch):
    # a skill writes its settings file under the XDG config directory
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    r = rig()
    skills = []

    def make(cls=BriefSkill):
        skill = cls(bus=r.bus, skill_id=BRIEF)
        skills.append(skill)
        return skill
    yield r, make
    for skill in skills:
        skill.default_shutdown()


def answered(r, count):
    """Wait for ``count`` answered ``schedule`` requests and return the requests.

    A skill sends them from a thread of its own.
    """
    topic = SCHEDULE + ".response"
    if not wait_for(lambda: len(r.of_type(topic)) >= count):
        pytest.fail(f"{len(r.of_type(topic))} schedule answers, expected {count}")
    for answer in r.of_type(topic):
        if not answer.data["ok"]:
            pytest.fail(f"the scheduler refused a request: {answer.data}")
    return r.of_type(SCHEDULE)


def due_of(message):
    scheduler = message.context["scheduler"]
    return scheduler["id"], scheduler["due"]


class TestSec9OwnerStableId:
    """§9.O.1: "Use a stable `id` for a schedule it re-creates across its own
    restarts, and rely on replacement rather than cancel-and-create."
    """

    def restart(self, skill_rig, first, second, again=BriefSkill):
        """Run ``first`` on a skill, restart the skill, run ``second`` on it."""
        r, make = skill_rig
        skill = make()
        first(skill)
        answered(r, 1)
        skill.default_shutdown()
        second(make(again))
        requests = answered(r, 2)
        assert len(requests) == 2
        assert requests[0].data["id"] == requests[1].data["id"]
        assert r.of_type(CANCEL) == []
        assert [a.data["replaced"] for a in r.of_type(SCHEDULE + ".response")] \
            == [False, True]
        assert r.ids(context_of(BRIEF)) == [requests[0].data["id"]]

    def test_a_named_one_shot_keeps_its_id(self, skill_rig):
        def create(skill):
            skill.schedule_event(skill.handle_brief, 600, name="morning")
        self.restart(skill_rig, create, create)

    def test_a_named_repeat_keeps_its_id(self, skill_rig):
        def create(skill):
            skill.schedule_repeating_event(skill.handle_brief, None, 600,
                                           name="morning")
        self.restart(skill_rig, create, create)

    def test_an_unnamed_schedule_keeps_its_id(self, skill_rig):
        def create(skill):
            skill.schedule_event(skill.handle_brief, 600)
        self.restart(skill_rig, create, create)

    def test_a_named_schedule_keeps_its_id_when_its_handler_is_renamed(
            self, skill_rig):
        self.restart(
            skill_rig,
            lambda skill: skill.schedule_event(
                skill.handle_brief, 600, name="morning"),
            lambda skill: skill.schedule_event(
                skill.handle_morning_brief, 600, name="morning"),
            again=RenamedBriefSkill)


class TestSec9OwnerHandlerFirst:
    """§9.O.2: "Register its handler for `event` before scheduling."

    The scheduler here fires as soon as it has answered, before the skill's
    call to it returns, so a handler registered after the request misses it.
    """

    def fired_at_once(self, skill_rig, create):
        r, make = skill_rig
        r.bus.on(SCHEDULE + ".response", lambda _: r.tick())
        skill = make()
        create(skill)
        event = answered(r, 1)[0].data["event"]
        # the positive control: the occurrence did go out
        assert wait_for(lambda: r.of_type(event))
        assert wait_for(lambda: skill.heard, timeout=1), \
            "the handler missed an occurrence due at once"

    def test_a_one_shot_due_at_once_reaches_the_handler(self, skill_rig):
        self.fired_at_once(skill_rig, lambda skill: skill.schedule_event(
            skill.handle_brief, 0, name="morning"))

    def test_a_repeat_due_at_once_reaches_the_handler(self, skill_rig):
        self.fired_at_once(
            skill_rig, lambda skill: skill.schedule_repeating_event(
                skill.handle_brief, 0, 600, name="morning"))


class TestSec42SkillContext:
    """§4.2: the fire a skill gets carries its ``data`` and the context of its
    request, plus the ``scheduler`` key."""

    def test_the_fire_carries_the_request_context_and_data(self, skill_rig):
        r, make = skill_rig
        skill = make()
        context = {"source": "sat-7", "destination": ["skills"],
                   "session": {"session_id": "sat-7-kitchen"}}
        skill.schedule_event(skill.handle_brief, 0, data={"topic": "news"},
                             name="morning", context=context)
        request = answered(r, 1)[0]
        assert request.data["event"] == f"{BRIEF}.morning"
        assert request.data["data"] == {"topic": "news"}
        assert request.context == {**context, "skill_id": BRIEF}
        r.tick()
        assert len(skill.heard) == 1
        fired = skill.heard[0]
        assert fired.data == {"topic": "news"}
        scheduler = fired.context.pop("scheduler")
        assert fired.context == request.context
        assert (scheduler["id"], scheduler["skill_id"]) == ("morning", BRIEF)
        assert instant(scheduler["due"]) == instant(request.data["at"])


class TestSec9OwnerIdempotent:
    """§9.O.3, §5.1: "Owners MUST therefore treat the fired event as idempotent
    per (`id`, `due`)."

    The repeated fire is the one §5.1 allows: the scheduler dies after it
    emits the fire and before it persists it, and the next one replays it.
    """

    def fire_repeated(self, r, skill, rig, tmp_path):
        """Fire what is due, lose the write of that fire, and replay.

        A broken setup calls ``pytest.fail``, which the ``raises`` of the
        xfail below does not accept.
        """
        event = answered(r, 1)[0].data["event"]
        shutil.copy(r.store, tmp_path / "before-the-fire.json")
        r.tick()
        r.stop()
        rig("before-the-fire.json", bus=r.bus).tick()
        fires = [due_of(m) for m in r.of_type(event)]
        if len(fires) != 2 or fires[0] != fires[1]:
            pytest.fail(f"expected one occurrence fired twice, got {fires}")
        if not skill.heard:
            pytest.fail("the handler heard no fire at all")

    def test_a_repeated_fire_of_a_one_shot_runs_the_handler_once(
            self, skill_rig, rig, tmp_path):
        r, make = skill_rig
        skill = make()
        skill.schedule_event(skill.handle_brief, 0, name="morning")
        self.fire_repeated(r, skill, rig, tmp_path)
        assert len(skill.heard) == 1

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-workshop runs the handler of a repeating schedule again when the scheduler repeats a fire with the same (`id`, `due`); SCHEDULER-1 §5.1 and §9 require an owner to treat the fired event as idempotent per that pair (OpenVoiceOS/ovos-workshop#818)")
    def test_a_repeated_fire_of_a_repeat_runs_the_handler_once(
            self, skill_rig, rig, tmp_path):
        r, make = skill_rig
        skill = make()
        skill.schedule_repeating_event(skill.handle_brief, 0, 600, name="morning")
        self.fire_repeated(r, skill, rig, tmp_path)
        assert len(skill.heard) == 1

    def test_two_occurrences_of_a_repeat_both_run_the_handler(
            self, skill_rig, monkeypatch):
        """Another ``due`` is another occurrence, never a repeat."""
        r, make = skill_rig
        offset = [0]
        set_clock(monkeypatch, offset)
        skill = make()
        skill.schedule_repeating_event(skill.handle_brief, 0, 600, name="morning")
        answered(r, 1)
        r.tick()
        offset[0] = 601
        r.tick()
        assert len({due_of(m) for m in skill.heard}) == len(skill.heard) == 2
