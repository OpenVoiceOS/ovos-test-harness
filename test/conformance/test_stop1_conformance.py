"""OVOS-STOP-1 conformance suite.

Encodes the normative *Conformance* clauses (§9) and the bus surface (§8) of
OVOS-STOP-1 (``ovos/org/architecture/ovos-stop-1.md``) as ovoscope end-to-end
assertions against ovos-core's in-process stop pipeline
(``ovos_core.intent_services.stop_service``).

The stop pipeline is in-core and deterministic on a ``FakeBus`` — no external
matcher is needed. Drivers and the xfail discipline are described in
``_conformance.py``.

During the transition both the legacy and the spec topic names are emitted.

Coverage map (clause -> status against current ovos-core@dev):
- §5.1 empty ``active_handlers`` triggers a global stop ......... green (terminates)
- §5.3 global stop broadcasts on ``ovos.stop`` .................. green (STOP-1 wiring landed, ovos-core#802)
- §4.2 stoppability query broadcast ``ovos.stop.ping`` .......... green (ovos-core#932)
- §4.2 a stoppable skill answers ``ovos.stop.pong`` ............. green (ovos-core#932)
- §4.3 per-skill stop dispatched on ``<skill_id>:stop`` ......... green (STOP-1 wiring landed, ovos-core#802)
- §4   stop with an active skill vs none chooses skill/global ... green (STOP-1 wiring landed, ovos-core#802)
- §4.1/§5.1 no active skill escalates to global ``ovos.stop`` ... green (STOP-1 wiring landed, ovos-core#802)
- §3.1 global-stop self-dispatch ``<id>:global_stop`` ........... green (STOP-1 wiring landed, ovos-core#802)
- §2   a registration naming ``stop`` is malformed (reserved) ... xfail

2026-08-10 harness-credibility repoint: this pin previously installed
ovos-core from ``feat/stop-1-conformance``, the branch of CLOSED PR #777 —
every verdict above, green or xfail, described code that never shipped.
Repointing to ``ovos-core@dev`` flipped the three ``ovos.stop`` / ``ovos.stop.ping``
assertions above from green to xfail: real ovos-core@dev at the time had none
of #777's STOP-1 wiring. ovos-core#802 landed that wiring in the 3.0.x alphas
(2026-08-14): the ``ovos.stop`` broadcast, ``:global_stop`` self-dispatch, and
``<skill_id>:stop`` per-skill dispatch clauses above are green again.
ovos-core#932 landed the ``ovos.stop.ping`` broadcast / ``ovos.stop.pong``
collection pair in 3.2.9a1 (``stop_service.py``): the two clauses above are
green too.
"""
import time
from unittest import TestCase

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_utils.log import LOG

from ovoscope import get_minicroft, register_padatious_intent

from ._conformance import (ENTRY_TOPIC, STOP_HIGH, assert_absent, capture,
                           first, reset_namespace, types, use_spec_namespace,
                           utterance)

# the stop plugin's own pipeline_id: the stage id with no tier suffix
STOP_PIPELINE_ID = STOP_HIGH.removesuffix("-high")

_MC = None


def setUpModule():
    global _MC
    LOG.set_level("ERROR")
    use_spec_namespace()  # assert the ovos.* spec topics
    try:
        _MC = get_minicroft([])
        from ._conformance import wait_ready
        wait_ready(_MC, settle=1.0)
    except BaseException:
        reset_namespace()
        raise


def tearDownModule():
    try:
        if _MC is not None:
            _MC.stop()
    finally:
        reset_namespace()


def _stop_with_active(session_id: str, active_skill: str) -> Message:
    """Entry message for ``stop`` carrying one active handler in the session."""
    sess = Session(session_id)
    sess.lang = "en-US"
    sess.pipeline = [STOP_HIGH]
    sess.activate_skill(active_skill)
    return Message(ENTRY_TOPIC,
                   {"utterances": ["stop"], "lang": "en-US"},
                   {"session": sess.serialize(), "source": "A", "destination": "B"})


def _stop_with_two_active(session_id: str, *active_skills: str) -> Message:
    """Entry message for ``stop`` carrying two active handlers, so a §4.2
    pong round has more than one candidate to discriminate between."""
    sess = Session(session_id)
    sess.lang = "en-US"
    sess.pipeline = [STOP_HIGH]
    for skill_id in active_skills:
        sess.activate_skill(skill_id)
    return Message(ENTRY_TOPIC,
                   {"utterances": ["stop"], "lang": "en-US"},
                   {"session": sess.serialize(), "source": "A", "destination": "B"})


# ─────────────────────────────────────────────────────────────────────────────
# §4.1 / §5.1 — Generic stop with no active handlers escalates to global stop
# ─────────────────────────────────────────────────────────────────────────────

class TestSec5GlobalStop(TestCase):
    """§4.1 step 1 / §5.1: a generic ``stop`` with empty ``active_handlers``
    returns a ``global_stop`` Match, whose handler broadcasts the universal
    stop and terminates the utterance."""

    def test_global_stop_terminates(self):
        """The global-stop path terminates with exactly one end-marker
        (§5.1; end-marker per PIPELINE-1 §9.5)."""
        recs = capture(_MC, utterance("stop", "stop-global-eof", [STOP_HIGH]), 4.0, eof_types=None)
        self.assertEqual(types(recs).count("ovos.utterance.handled"), 1)

    def test_global_stop_broadcast_topic(self):
        """The global-stop handler MUST emit ``ovos.stop`` (§5.3), exactly one
        time for one global stop (§3.1)."""
        recs = capture(_MC, utterance("stop", "stop-global-bcast", [STOP_HIGH]), 4.0)
        self.assertEqual(types(recs).count("ovos.stop"), 1)

    def test_global_stop_dispatch_topic(self):
        """Global stop is dispatched on ``<stop_plugin_id>:global_stop``: the
        ``Match.skill_id`` is the plugin's own ``pipeline_id`` (§3.1, §5.2)."""
        recs = capture(_MC, utterance("stop", "stop-global-disp", [STOP_HIGH]), 4.0)
        self.assertIn(f"{STOP_PIPELINE_ID}:global_stop", types(recs))


# ─────────────────────────────────────────────────────────────────────────────
# §4.2 — Stoppability discovery (ping/pong)
# ─────────────────────────────────────────────────────────────────────────────

class TestSec42PingPong(TestCase):
    """§4.1 step 2 / §4.2: with active handlers present, the stop plugin emits a
    broadcast ``ovos.stop.ping`` and collects ``ovos.stop.pong`` responses."""

    def test_ping_broadcast_topic(self):
        """The stoppability query is the broadcast topic ``ovos.stop.ping`` (§4.2)."""
        recs = capture(_MC, _stop_with_active("stop-ping", "fake.skill"), 4.0)
        self.assertIn("ovos.stop.ping", types(recs))

    def test_pong_reply_from_active_skill(self):
        """§4.2: only the active skill that pongs ``can_handle: True`` is
        selected for the targeted stop; a second active skill that pongs
        ``can_handle: False`` never is (§4.1 selection, §4.3 dispatch).
        A tautological ``assertIn("ovos.stop.pong", ...)`` would prove
        nothing here — the fixture itself emits that topic — so this
        asserts the pong's CONTENT changed which skill got dispatched."""
        positive_id = "stoppable.test"
        negative_id = "declining.test"

        def _responder(msg):
            # mimic two ConversationalSkill/stoppable skills answering the
            # broadcast: one offers to stop, the other declines.
            _MC.bus.emit(msg.reply("ovos.stop.pong",
                                   {"skill_id": positive_id, "can_handle": True}))
            _MC.bus.emit(msg.reply("ovos.stop.pong",
                                   {"skill_id": negative_id, "can_handle": False}))

        _MC.bus.on("ovos.stop.ping", _responder)
        try:
            # the declining skill is the most recent entry: a plugin that
            # ignores the pongs and takes the most recent handler selects it
            recs = capture(_MC, _stop_with_two_active(
                "stop-pong", positive_id, negative_id), 4.0)
        finally:
            _MC.bus.remove("ovos.stop.ping", _responder)
        seq = types(recs)
        # the collected, stoppable skill is dispatched its per-skill stop
        # (§4.3 / the §3 topic table): ``<skill_id>:stop``.
        self.assertIn(f"{positive_id}:stop", seq)
        self.assertNotIn(f"{negative_id}:stop", seq)
        # §3.1: the exchange is inside ``match``, so the ping comes first
        self.assertLess(seq.index("ovos.stop.ping"),
                        seq.index(f"{positive_id}:stop"))


# ─────────────────────────────────────────────────────────────────────────────
# §4.3 / §4 — Per-skill stop dispatch and active-vs-none selection
# ─────────────────────────────────────────────────────────────────────────────

class TestSec43PerSkillStop(TestCase):
    """§4.1 step 3 / §4.3: once a stoppable skill is selected, the stop plugin
    dispatches a targeted stop on ``<skill_id>:stop`` (not the universal
    broadcast). With at least one active skill, a generic ``stop`` is per-skill,
    not global."""

    def test_per_skill_stop_topic(self):
        """With an active skill, ``stop`` dispatches ``<skill_id>:stop`` (§4.3)."""
        recs = capture(_MC, _stop_with_active("stop-perskill", "fake.skill"), 4.0)
        self.assertIn("fake.skill:stop", types(recs))

    def test_active_skill_does_not_global_stop(self):
        """A generic ``stop`` with an active skill targets that skill — the
        universal ``ovos.stop`` broadcast is NOT emitted (§4 step ordering)."""
        recs = capture(_MC, _stop_with_active("stop-noglobal", "fake.skill"), 4.0)
        seq = types(recs)
        self.assertIn("fake.skill:stop", seq)  # positive control
        assert_absent(recs, "ovos.stop", positive_control="fake.skill:stop")

    def test_no_active_skill_goes_global(self):
        """A generic ``stop`` with no active skill escalates to the global stop
        broadcast ``ovos.stop`` (§4.1 step 1 / §5.1)."""
        recs = capture(_MC, utterance("stop", "stop-none-global", [STOP_HIGH]), 4.0)
        seq = types(recs)
        self.assertIn("ovos.stop", seq)
        self.assertFalse(any(t.endswith(".stop") and t != "ovos.stop"
                             and t != "mycroft.stop" for t in seq),
                         "no per-skill stop should fire when no skill is active")


def _stop_message(session_id: str, *active_skills: str, text: str = "stop",
                  lang: str = "en-US", **session_fields) -> Message:
    """Entry message for a stop utterance. ``active_skills`` are activated in
    order, so the last one is the most recent; ``session_fields`` are set on
    the session before it is serialized."""
    sess = Session(session_id)
    sess.lang = lang
    sess.pipeline = [STOP_HIGH]
    for skill_id in active_skills:
        sess.activate_skill(skill_id)
    for name, value in session_fields.items():
        setattr(sess, name, value)
    return Message(ENTRY_TOPIC, {"utterances": [text], "lang": lang},
                   {"session": sess.serialize(), "source": "A", "destination": "B"})


def _active_ids(message: Message) -> list:
    """The skill ids of ``active_handlers`` in the session of ``message``."""
    return [h["skill_id"] for h in message.context["session"]["active_handlers"]]


# ─────────────────────────────────────────────────────────────────────────────
# §3.1 / §4.2 — What the plugin declines, and how it derives the ping
# ─────────────────────────────────────────────────────────────────────────────

class TestSec31Declines(TestCase):
    """§3.1: the stop plugin returns ``None`` when no stop vocabulary matches,
    so the orchestrator goes on to the next stage."""

    def test_utterance_with_no_stop_vocabulary_is_not_a_stop(self):
        """§3.1 / §9: no stop vocabulary gives no stop Match."""
        recs = capture(_MC, _stop_message("stop-novoc", "fake.skill",
                                          text="what a nice day"), 4.0)
        seq = types(recs)
        self.assertIn("ovos.intent.unmatched", seq)
        self.assertNotIn("fake.skill:stop", seq)
        self.assertNotIn("ovos.stop", seq)
        self.assertNotIn("ovos.stop.ping", seq)

    def test_ping_is_a_reply_of_the_utterance(self):
        """§4.2 / §9: ``ovos.stop.ping`` is derived with ``reply`` from the
        utterance Message, so its source and destination are swapped."""
        recs = capture(_MC, _stop_message("stop-ping-reply", "fake.skill"), 4.0)
        ping = first(recs, "ovos.stop.ping")
        self.assertIsNotNone(ping)
        self.assertEqual((ping.context.get("source"), ping.context.get("destination")),
                         ("B", "A"))
        self.assertEqual(ping.context["session"]["session_id"], "stop-ping-reply")


# ─────────────────────────────────────────────────────────────────────────────
# §4.1 — Candidate filter and pongs from skills that are not active
# ─────────────────────────────────────────────────────────────────────────────

class TestSec41Candidates(TestCase):
    """§4.1: which ``active_handlers`` entries can be the stop target."""

    def test_pong_from_a_skill_that_is_not_active_is_ignored(self):
        """§4.1 MUST: a positive pong from a skill outside ``active_handlers``
        selects nothing; the stop goes to the active skill."""
        def _responder(msg):
            _MC.bus.emit(msg.reply("ovos.stop.pong",
                                   {"skill_id": "stranger.test", "can_handle": True}))
        _MC.bus.on("ovos.stop.ping", _responder)
        try:
            recs = capture(_MC, _stop_message("stop-stranger", "fake.skill"), 4.0)
        finally:
            _MC.bus.remove("ovos.stop.ping", _responder)
        seq = types(recs)
        self.assertIn("fake.skill:stop", seq)
        self.assertNotIn("stranger.test:stop", seq)

    def test_own_entry_is_not_a_stop_target(self):
        """§4.1 MUST: the stop plugin's own ``active_handlers`` entry is skipped,
        also when it is the most recent one."""
        recs = capture(_MC, _stop_message("stop-own", "fake.skill",
                                          STOP_PIPELINE_ID), 4.0)
        seq = types(recs)
        self.assertIn("fake.skill:stop", seq)
        self.assertNotIn(f"{STOP_PIPELINE_ID}:stop", seq)

    def test_only_own_entry_gives_the_global_stop(self):
        """§4.1 step 1: a list that holds only the plugin's own entry is a
        global stop."""
        recs = capture(_MC, _stop_message("stop-own-only", STOP_PIPELINE_ID), 4.0)
        seq = types(recs)
        self.assertIn(f"{STOP_PIPELINE_ID}:global_stop", seq)
        self.assertNotIn(f"{STOP_PIPELINE_ID}:stop", seq)


# ─────────────────────────────────────────────────────────────────────────────
# §6.2 / §6.3 — Session drain and blacklists
# ─────────────────────────────────────────────────────────────────────────────

class TestSec6Session(TestCase):
    """§6: what the stop Match does to the session, and the blacklists."""

    def test_targeted_stop_removes_only_the_target(self):
        """§6.2 MUST: a ``stop`` Match removes the dispatch target from
        ``active_handlers`` and keeps each other entry."""
        recs = capture(_MC, _stop_message("stop-drain", "older.test", "recent.test"), 4.0)
        dispatch = first(recs, "recent.test:stop")
        self.assertIsNotNone(dispatch)
        self.assertEqual(_active_ids(dispatch), ["older.test"])

    def test_explicit_global_vocabulary_gives_the_global_stop(self):
        """§3.2 (advisory): explicit global-stop vocabulary is a ``global_stop``,
        also with an active handler. §3.2 is a SHOULD: a plugin with no such
        vocabulary conforms and fails this test."""
        recs = capture(_MC, _stop_message("stop-explicit", "fake.skill",
                                          text="stop all"), 4.0)
        seq = types(recs)
        self.assertIn(f"{STOP_PIPELINE_ID}:global_stop", seq)
        self.assertIn("ovos.stop", seq)
        self.assertNotIn("fake.skill:stop", seq)

    def test_global_stop_empties_active_handlers(self):
        """§6.2 MUST: a ``global_stop`` Match empties ``active_handlers``. The
        orchestrator stamps the stop plugin's own entry (PIPELINE-1 §7.1), before
        or after it emits the dispatch, so that entry may be present."""
        recs = capture(_MC, _stop_message("stop-gdrain", "older.test", "recent.test",
                                          text="stop all"), 4.0)
        dispatch = first(recs, f"{STOP_PIPELINE_ID}:global_stop")
        self.assertIsNotNone(dispatch)
        self.assertLessEqual(set(_active_ids(dispatch)), {STOP_PIPELINE_ID})

    def test_blacklisted_skill_is_not_a_stop_target(self):
        """§4.1 / §6.3 MUST: an entry in ``blacklisted_skills`` is skipped
        before the recency comparison."""
        recs = capture(_MC, _stop_message("stop-bl-skill", "older.test", "recent.test",
                                          blacklisted_skills=["recent.test"]), 4.0)
        seq = types(recs)
        self.assertIn("older.test:stop", seq)
        self.assertNotIn("recent.test:stop", seq)

    def test_blacklisted_stop_intent_is_not_returned(self):
        """§6.3 MUST NOT: no Match for a ``<skill_id>:stop`` that is in
        ``blacklisted_intents``."""
        recs = capture(_MC, _stop_message("stop-bl-intent", "older.test", "recent.test",
                                          blacklisted_intents=["recent.test:stop"]), 4.0)
        seq = types(recs)
        self.assertIn("older.test:stop", seq)
        self.assertNotIn("recent.test:stop", seq)

    def test_no_surviving_candidate_declines(self):
        """§4.1 MUST: when the filter leaves no candidate, ``match`` returns
        ``None``: no stop of any kind, and the next stage runs."""
        recs = capture(_MC, _stop_message("stop-bl-all", "only.test",
                                          blacklisted_skills=["only.test"]), 4.0)
        seq = types(recs)
        self.assertIn("ovos.intent.unmatched", seq)
        self.assertNotIn("only.test:stop", seq)
        self.assertNotIn("ovos.stop", seq)


# ─────────────────────────────────────────────────────────────────────────────
# §2 — Reserved intent_name `stop`
# ─────────────────────────────────────────────────────────────────────────────

class TestSec2ReservedName(TestCase):
    """§2 (with INTENT-4 §5.3 / PIPELINE-1 §7.3): skills and pipelines MUST NOT
    register the reserved intent_name ``stop``; such a registration is malformed
    and must not be indexed, so it never dispatches."""

    @pytest.mark.xfail(strict=True,
                       reason="ovos-core does not reject registrations naming the "
                              "reserved 'stop'; STOP-1 §2 / INTENT-4 §5.3 MUST")
    def test_reserved_stop_registration_not_dispatched(self):
        """A registered intent named ``stop`` must not become matchable (§2)."""
        register_padatious_intent(_MC.bus, "rogue.skill:stop",
                                  ["please halt everything now"])
        time.sleep(1)
        from ._conformance import PADACIOSO_HIGH
        recs = capture(_MC,
                       utterance("please halt everything now", "stop-reserved",
                                 [PADACIOSO_HIGH]),
                       3.0)
        assert_absent(recs, "rogue.skill:stop")
