"""OVOS session-evolution conformance suite.

Cross-cuts the session-resident state that PIPELINE-1, CONVERSE-1 and
FALLBACK-1 each own, asserting — through real ovos-core interactions — that the
orchestrator carries and updates the session correctly and echoes the updated
session back on its responses:

- ``active_handlers`` recency / head-first dedup .... PIPELINE-1 §7.1
- ``converse_handlers`` owner ordering .............. CONVERSE-1 §2.1
- ``fallback_handlers`` pool field .................. FALLBACK-1 §4
- ``response_mode`` / get-response capture .......... CONVERSE-1 §2.2
- ``updated_session`` echoed on responses .......... SESSION-2

The installed bus-client carries the spec session fields (``active_handlers``,
``converse_handlers``, ``fallback_handlers``, ``response_mode``) and, per
SESSION-1 §3.4, omits them from the serialized form when empty (empty ≡
omission), so presence is only asserted on populated sessions.
Drivers are described in ``_conformance.py``.

Coverage map (clause -> status against the installed stack):
- PIPELINE-1 §7.1 dispatch records the skill as active ........... green
- PIPELINE-1 §7.1 re-activation dedups head-first ................ green
- PIPELINE-1 §7.1 session.active_handlers carries the skill ...... green
- CONVERSE-1 §2.1 owners ordered most-recently-activated first ... green
- CONVERSE-1 §2.1 session.converse_handlers mirrors the ordering .. green
- CONVERSE-1 §2.2 get-response sets the response state ........... green
- CONVERSE-1 §2.2 session.response_mode carries the state ........ green
- FALLBACK-1 §4   session.fallback_handlers carries the pool ..... green
- SESSION-2       session_id preserved on the response ........... green
- SESSION-2       a session mutation rides the forward ........... green
- SESSION-2 §2.6  a handler-boundary write rides forward/reply/response  green
- SESSION-2 §2.6  the same write on CollectionMessage/GUIMessage . green
- SESSION-2 §2.6  no derived Message means no bus-visible effect . green
- SESSION-2 §2.6  SessionManager.bind pins the round session for get/derive  green
- SESSION-2 §2.6  bind refuses a non-store default / an id mismatch  green
- SESSION-1 §2.1  an omitted field resolves to the deployment default ... green
- SESSION-1 §2.1  an explicit null is treated as omitted (not deferral) . green
- SESSION-1 §3.1  empty/absent session resolves to session_id default ... xfail (bus-client mints a random uuid)
- SESSION-1 §3.1  per-session state keyed on session_id (A not in B) .... green
- SESSION-2 §2.1  the bus leaves session untouched in transit (deep copy) .. green
- SESSION-2 §2.3/§5.1  the default store carries a field across rounds .. green
- SESSION-2 §5.1  the same with ``session: {}`` ........................ green
- SESSION-2 §5.1  a present field replaces, an omitted one keeps, context merges .. green
- SESSION-2 §2.2/§6.2  a named session keeps nothing between rounds .. green
- SESSION-1 §2.4/§4 / SESSION-2 §5.1  an unknown key rides every derived Message .. green
- SESSION-2 §6.5  MessageBusClient adds no configuration-derived session .. xfail (bus-client#451)
- SESSION-2 §6.5  AsyncMessageBusClient adds no configuration-derived session .. xfail (bus-client#451)
- SESSION-2 §5.1  ovos.session.sync default-session push folds field-by-field  green
- SESSION-2 §5.1  the push folds identically via data or context carrier  green
- SESSION-2 §5.1  a data carrier wins over a decoy context carrier ...... green
- SESSION-2 §5.1  the push merges intent_context entry-by-entry ......... green
- SESSION-2 §2.2/§2.7  a named-session push never touches an open round . green
- SESSION-2 §2.2  an unheld named-session push is ignored everywhere .... green
- location/timezone: ``location`` round-trips byte-stable ............... green (implementation-contract)
- location/timezone: ``Session.timezone`` reads the location code ....... green (implementation-contract)
- location/timezone: a per-session zone wins over the configured one .... green (implementation-contract)
- location/timezone: an absent session zone falls back to config ....... green (implementation-contract)

``location`` (``Session.location_preferences`` / ``.timezone``) is not a
SESSION-1 §3 registry field — the spec's closed field set (§3, §2.4) has no
`location`/`timezone` entry, so nothing here is a spec clause. It is pure
``ovos-bus-client`` implementation contract that ``ovos-skill-alerts``' DST
differential (PR #183) already depends on end-to-end
(``SessionManager.get(message).timezone`` -> ``dateutil.tz.gettz``); these
cells catch a breaking rename or precedence change at the producing repo
instead of only downstream in that skill's tests.

SESSION-1 §2.1 / §3.1 are asserted at the consumer (``Session`` deserialize)
level, the same way the recency/ordering clauses above assert against the
``Session`` object directly; the keying and bus-statelessness clauses are
asserted end-to-end against the orchestrator. Clauses that need a capability
not present in this stack (the §4.1 default-materialization-on-derivation
rule, and the SESSION-1 §6 finite-number / unparseable-``session``
malformed path) are tracked in ``docs/known-gaps.md`` rather than encoded, because a blind strict expected-fail could XPASS on the CI stack.
"""
import asyncio
import copy
import json
import time
from typing import Optional
from unittest import TestCase
from unittest.mock import patch

import pytest
from ovos_bus_client.client import MessageBusClient
from ovos_bus_client.message import CollectionMessage, GUIMessage, Message
from ovos_bus_client.session import Session, SessionManager, UtteranceState
import ovos_bus_client.session as bus_client_session
from ovos_utils.log import LOG

from ovoscope import get_minicroft

from ._conformance import (
    ENTRY_TOPIC,
    PADACIOSO_HIGH,
    capture,
    reset_namespace,
    types,
    use_spec_namespace,
    utterance,
)

PARROT_ID = "ovos-skill-parrot.openvoiceos"
CONVERSE_PIPELINE = ["ovos-converse-pipeline-plugin", PADACIOSO_HIGH]

_MC = None


def setUpModule():
    global _MC
    LOG.set_level("ERROR")
    use_spec_namespace()
    try:
        _MC = get_minicroft([PARROT_ID])
        from ._conformance import wait_ready
        wait_ready(_MC)
    except BaseException:
        reset_namespace()
        raise


def tearDownModule():
    try:
        if _MC is not None:
            _MC.stop()
    finally:
        reset_namespace()


def _last_session(recs) -> Optional[Session]:
    """The most recent serialized session carried on the captured messages."""
    for m in reversed(recs):
        if m.context.get("session"):
            return Session.deserialize(m.context["session"])
    return None


def _require_session(case, recs) -> Session:
    """``_last_session`` or a clear failure.

    Without this guard a strict-xfail test that never got a session at all
    dies with ``AttributeError: 'NoneType'`` — which counts as the expected
    failure and hides the real reason. Failing here names the actual problem.
    """
    sess = _last_session(recs)
    case.assertIsNotNone(
        sess, "no session was echoed on any captured response; the turn did "
              f"not complete. saw: {[m.msg_type for m in recs]}")
    return sess


# ─────────────────────────────────────────────────────────────────────────────
# PIPELINE-1 §7.1 — active-handler recency and head-first dedup
# ─────────────────────────────────────────────────────────────────────────────

class TestActiveHandlerRecency(TestCase):
    """PIPELINE-1 §7.1: on each accepted dispatch the orchestrator stamps the
    skill as the most-recent active handler. Re-activating the same skill must
    not duplicate it — it moves to the head (dedup)."""

    def test_activation_updates_session_active_skills(self):
        """Dispatching to a skill records it in the session's active list,
        echoed back on the response (§7.1)."""
        recs = capture(_MC, utterance("start parrot mode", "se-active",
                                      CONVERSE_PIPELINE), 4.0)
        sess = _last_session(recs)
        self.assertIsNotNone(sess, "no session echoed on any response")
        self.assertIn(PARROT_ID, [s[0] for s in sess.active_skills])

    def test_reactivation_is_head_first_dedup(self):
        """Re-activating an already-active skill keeps a single entry at the head
        of the active list — recency dedup (§7.1)."""
        sess = Session("se-dedup")
        sess.lang = "en-US"
        sess.activate_skill("other.skill")
        sess.activate_skill(PARROT_ID)
        sess.activate_skill(PARROT_ID)  # re-activate
        ids = [s[0] for s in sess.active_skills]
        self.assertEqual(ids.count(PARROT_ID), 1, "duplicate active-skill entry")
        self.assertEqual(ids[0], PARROT_ID, "re-activated skill must be head")

    def test_active_handlers_spec_field(self):
        """The spec field ``session.active_handlers`` carries the dispatched skill
        head-first (§7.1)."""
        recs = capture(_MC, utterance("start parrot mode", "se-active-spec",
                                      CONVERSE_PIPELINE), 4.0)
        sess = _require_session(self, recs)
        handlers = sess.serialize().get("active_handlers") or []
        owners = [h.get("skill_id") if isinstance(h, dict) else h for h in handlers]
        self.assertIn(PARROT_ID, owners)


# ─────────────────────────────────────────────────────────────────────────────
# CONVERSE-1 §2.1 — converse owner ordering
# ─────────────────────────────────────────────────────────────────────────────

class TestConverseOwnerOrdering(TestCase):
    """CONVERSE-1 §2.1: converse owners are ordered most-recently-activated
    first; the active-skill list is the legacy carrier of that ordering."""

    def test_owner_ordering_most_recent_first(self):
        """The most recently activated owner is at index 0 (§2.1)."""
        sess = Session("se-cv-order")
        sess.lang = "en-US"
        sess.activate_skill("a.skill")
        sess.activate_skill("b.skill")
        self.assertEqual(sess.active_skills[0][0], "b.skill")

    def test_converse_handlers_spec_field(self):
        """``session.converse_handlers`` mirrors the converse owner ordering
        (§2.1)."""
        recs = capture(_MC, utterance("start parrot mode", "se-cv-spec",
                                      CONVERSE_PIPELINE), 4.0)
        sess = _require_session(self, recs)
        handlers = sess.serialize().get("converse_handlers") or []
        owners = [h.get("skill_id") if isinstance(h, dict) else h for h in handlers]
        self.assertIn(PARROT_ID, owners)


# ─────────────────────────────────────────────────────────────────────────────
# CONVERSE-1 §2.2 — response mode / get-response capture
# ─────────────────────────────────────────────────────────────────────────────

class TestResponseMode(TestCase):
    """CONVERSE-1 §2.2: a skill in response mode captures the next utterance.
    ovos-core models this with ``session.utterance_states`` (RESPONSE) toggled by
    ``skill.converse.get_response.enable`` / ``.disable``."""

    def test_get_response_enable_sets_response_state(self):
        """Enabling get-response marks the skill RESPONSE in the session, so the
        converse stage routes the next utterance to it; disabling clears it back
        to the default INTENT state (§2.2).

        ``utterance_states`` carries the ``UtteranceState`` *value* (string), and
        under the spec ``response_mode`` model INTENT is the absence of a response
        window — a disabled skill is simply not present in the mapping. The
        assertion accepts either the enum or its value and treats a missing key as
        INTENT so it holds across the legacy dict and the spec projection."""
        sess = Session("se-respmode")
        sess.lang = "en-US"

        sess.enable_response_mode(PARROT_ID)
        self.assertIn(sess.utterance_states.get(PARROT_ID),
                      (UtteranceState.RESPONSE, UtteranceState.RESPONSE.value))

        sess.disable_response_mode(PARROT_ID)
        # INTENT is the default: either stamped explicitly or implied by absence.
        self.assertIn(sess.utterance_states.get(PARROT_ID),
                      (None, UtteranceState.INTENT, UtteranceState.INTENT.value))

    def test_response_mode_spec_field(self):
        """``session.response_mode`` names the owner holding response mode (§2.2).
        Empty response mode is omitted from the serialized form (SESSION-1 §3.4:
        empty ≡ omission), so presence is asserted only while an owner holds it."""
        sess = Session("se-respmode-spec")
        sess.lang = "en-US"
        # no owner -> the field is omitted, not serialized empty (§3.4)
        self.assertNotIn("response_mode", sess.serialize())

        sess.enable_response_mode(PARROT_ID)
        mode = sess.serialize().get("response_mode")
        self.assertIsNotNone(mode, "response_mode not serialized while held")
        owner = mode.get("skill_id") if isinstance(mode, dict) else mode
        self.assertEqual(owner, PARROT_ID)

        sess.disable_response_mode(PARROT_ID)
        self.assertNotIn("response_mode", sess.serialize())


# ─────────────────────────────────────────────────────────────────────────────
# FALLBACK-1 §4 — fallback_handlers session field
# ─────────────────────────────────────────────────────────────────────────────

class TestFallbackHandlersField(TestCase):
    """FALLBACK-1 §4: ``session.fallback_handlers`` orders the pool when present.
    The field is optional (omission == registered-priority order)."""

    def test_fallback_handlers_spec_field(self):
        """``session.fallback_handlers`` is carried on the session and round-trips
        through serialization (§4). An empty pool is omitted from the serialized
        form (SESSION-1 §3.4: empty ≡ omission)."""
        sess = Session("se-fb-field")
        sess.lang = "en-US"
        # empty pool -> omitted, not serialized as [] (§3.4)
        self.assertNotIn("fallback_handlers", sess.serialize())

        sess.fallback_handlers = ["fallback.a", "fallback.b"]
        data = sess.serialize()
        self.assertEqual(data.get("fallback_handlers"),
                         ["fallback.a", "fallback.b"])
        self.assertEqual(Session.deserialize(data).fallback_handlers,
                         ["fallback.a", "fallback.b"])


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 — updated_session echoed on responses
# ─────────────────────────────────────────────────────────────────────────────

class TestUpdatedSessionEcho(TestCase):
    """SESSION-2: the orchestrator MUST echo the (possibly mutated) session on its
    responses so the next turn rides on the current state."""

    def test_session_id_preserved_on_response(self):
        """The echoed session keeps the same ``session_id`` as the entry (§2)."""
        recs = capture(_MC, utterance("zxqw blah blah", "se-echo-id",
                                      [PADACIOSO_HIGH]), 4.0)
        sess = _last_session(recs)
        self.assertIsNotNone(sess, "no session echoed on any response")
        self.assertEqual(sess.session_id, "se-echo-id")

    def test_mutation_rides_forward(self):
        """A pipeline-side activation is reflected in the echoed session, so the
        change rides forward to the next turn (SESSION-2 §2.6)."""
        recs = capture(_MC, utterance("start parrot mode", "se-echo-mut",
                                      CONVERSE_PIPELINE), 4.0)
        sess = _last_session(recs)
        self.assertIsNotNone(sess)
        self.assertIn(PARROT_ID, [s[0] for s in sess.active_skills])


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 §2.6 — handler-boundary mutation, propagated via SessionManager
# ─────────────────────────────────────────────────────────────────────────────

class TestSec26HandlerBoundaryMutation(TestCase):
    """SESSION-2 §2.6: "a dispatched handler … MAY mutate session in-place;
    its emissions via ``forward``/``reply``/``response`` … carry the mutated
    session forward. A handler that emits no Message has no bus-visible way
    to propagate its session mutations." Exercised directly against
    ``ovos_bus_client``'s ``SessionManager``/``Message`` carrier — the
    handler-boundary write-then-derive round-trip is a property of those
    classes, not of the orchestrator, so no minicroft boot is needed. MUST
    (carrier)."""

    def test_handler_write_rides_forward_reply_response(self):
        """§2.6: a handler that reads its session off the dispatch Message
        via ``SessionManager.get``, mutates it in place, and derives
        ``forward``/``reply``/``response`` sees the mutation on all three.
        MUST."""
        msg = Message("skill.dispatch", {}, {"session": Session("se-26-a").serialize()})
        sess = SessionManager.get(msg)
        sess.activate_skill("probe.skill")
        for derived in (msg.forward("probe.skill.activate"),
                       msg.reply("skill.dispatch.response"),
                       msg.response({})):
            self.assertIn("probe.skill",
                          [s[0] for s in derived.context["session"]["active_skills"]])

    def test_collection_and_gui_message_carry_the_same_mutation(self):
        """§2.6: the handler boundary is not special-cased to plain
        ``Message`` — ``CollectionMessage``/``GUIMessage`` (whose
        non-standard constructors force hand-built derivations) carry a
        mutation made through the session bound via ``SessionManager.get``
        the same way. This is the surface bus-client < 2.11.4a1 lost: their
        ``forward``/``reply`` stamped from the registry's default-session
        fallback only, never from the session a caller actually bound to the
        source Message. MUST."""
        cmsg = CollectionMessage("collect.query", "handler.id", "q-1",
                                 data={}, context={"session": Session("se-26-b").serialize()})
        SessionManager.get(cmsg).activate_skill("probe.skill")
        self.assertIn("probe.skill",
                      [s[0] for s in cmsg.forward("collect.something")
                       .context["session"]["active_skills"]])

        gmsg = GUIMessage("gui.value.set", foo="bar")
        gmsg.context = {"session": Session("se-26-c").serialize()}
        SessionManager.get(gmsg).activate_skill("probe.skill")
        self.assertIn("probe.skill",
                      [s[0] for s in gmsg.forward("gui.something")
                       .context["session"]["active_skills"]])

    def test_emitting_no_message_has_no_bus_visible_effect(self):
        """§2.6, negative control: a handler that mutates the *object*
        returned by ``SessionManager.get`` but never derives a Message from
        the one it was given has nothing on the wire — the spec's "a handler
        that emits no Message has no bus-visible way to propagate its
        session mutations." A message BUILT BEFORE the mutation (frozen at
        construction, never derived from the dispatch Message afterwards)
        still carries its own pre-mutation snapshot. MUST NOT."""
        msg = Message("skill.dispatch", {}, {"session": Session("se-26-d").serialize()})
        unrelated = Message("some.other.topic", {}, {"session": Session("se-26-d").serialize()})
        SessionManager.get(msg).activate_skill("probe.skill")
        self.assertNotIn(
            "probe.skill",
            [s[0] for s in unrelated.context["session"].get("active_skills", [])])

    def test_bind_makes_get_and_derivations_see_the_orchestrator_round_session(self):
        """§2.6 (implementation detail powering it): an orchestrator that
        opens its own round session at intake and wants every later
        ``SessionManager.get``/derivation in that round to see that exact
        object — mutations included, per ``SessionManager.bind``'s
        docstring — binds it explicitly instead of letting ``get`` rebuild
        one lazily. After ``bind``, ``get`` returns the bound object and a
        mutation on it is what a derivation stamps. MUST (implementation
        contract; SessionManager itself is not spec-mandated)."""
        msg = Message("some.topic", {}, {})
        default = SessionManager.get_default_session()
        self.addCleanup(SessionManager.reset_default_session)
        bound = SessionManager.bind(msg, default)
        self.assertIs(bound, default)
        self.assertIs(SessionManager.get(msg), default)
        default.activate_skill("probe.skill")
        derived = msg.forward("some.topic.derived")
        self.assertIn("probe.skill",
                      [s[0] for s in derived.context["session"]["active_skills"]])

    def test_bind_refuses_a_default_shaped_session_that_is_not_the_store(self):
        """§2.6 (implementation contract): binding a freshly built
        default-shaped ``Session`` — rather than the registry's own
        ``get_default_session()`` object — would make ``get`` (which returns
        the binding) and the derivation stamp (which reads the store)
        disagree about the same Message, so ``bind`` refuses it with
        ``ValueError``. MUST NOT silently accept."""
        msg = Message("some.other.topic", {}, {})
        not_the_store = Session.deserialize({"session_id": "default"})
        with self.assertRaises(ValueError):
            SessionManager.bind(msg, not_the_store)

    def test_bind_refuses_a_session_id_mismatch(self):
        """§2.6 (implementation contract): a Message whose own carrier names
        one session id cannot be bound to a different named session — that
        is two disagreeing claims about which session the Message belongs
        to, not "the binding wins", so ``bind`` raises ``ValueError``. MUST
        NOT silently accept."""
        msg = Message("t", {}, {"session": {"session_id": "sat-2"}})
        other_named = Session("sat-1")
        with self.assertRaises(ValueError):
            SessionManager.bind(msg, other_named)


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 §5.1 / §2.7 — the retiring pre-spec ovos.session.sync push
# ─────────────────────────────────────────────────────────────────────────────

class TestPreSpecSessionSyncShim(TestCase):
    """SESSION-2 defines no topic on which one participant pushes a session
    at another (§2.7); the pre-spec ``ovos.session.sync`` push predates that
    rule and is retiring behind a one-cycle shim,
    ``SessionManager.handle_session_sync`` (``ovos-bus-client>=2.11.13a1``).
    Needs ``ovos-bus-client>=2.11.13a1``.

    A default-session push folds field-by-field per §5.1: an omitted field
    leaves the stored field unchanged, a present field replaces it, and
    ``intent_context`` merges entry-by-entry per OVOS-CONTEXT-1 §5.3. A
    named-session push is §2.2 territory — this process is never pushed
    someone else's session — so it merges only ``intent_context``, only into
    a session this process already holds, and never touches an open round's
    other fields. Every assertion here reads the session off a Message
    derivation (``forward``), the same wire-shaped carrier the next round of
    an utterance would see, rather than a registry lookup — the fold is only
    real if it rides forward onto the next turn.

    ovos-core carries no core-side handler for this push (PR #935, merged
    164455c, ``ovos-core>=3.2.10a1``): the shim lives entirely in the
    bus-client singleton every process already imports, so a satellite still
    emitting the pre-spec push keeps working against a current core with no
    core-side code at all."""

    def setUp(self):
        self.addCleanup(SessionManager.reset_default_session)
        self.addCleanup(setattr, SessionManager, "bus", SessionManager.bus)

    @staticmethod
    def _next_round():
        """A dispatch-shaped Message naming the default session — what an
        ordinary next-round Message from a satellite that already saw the
        default session would carry."""
        return Message("some.topic", {}, {"session": {"session_id": "default"}})

    def test_default_session_push_via_data_carrier_changes_only_named_field(self):
        """§5.1: a default-session push carried in ``data["session"]`` with
        only ``lang`` present replaces ``lang`` and leaves every omitted
        field — ``pipeline``, an existing ``intent_context`` entry — as the
        orchestrator already had it."""
        default = SessionManager.get_default_session()
        default.lang = "en-US"
        default.pipeline = ["padatious-high"]
        default.set_intent_context("kept", "here", scope="shared")
        SessionManager.update(default)

        push = Message("ovos.session.sync",
                       {"session": {"session_id": "default", "lang": "pt-pt"}})
        SessionManager.handle_session_sync(push)

        derived = self._next_round().forward("ovos.utterance.handled")
        sess = derived.context["session"]
        self.assertEqual(sess["lang"], "pt-PT")
        self.assertEqual(sess["pipeline"], ["padatious-high"])
        self.assertEqual(sess["intent_context"]["kept"]["value"], "here")

    def test_default_session_push_via_context_carrier_same_result(self):
        """§5.1: the same push, carried in ``context["session"]`` instead of
        ``data["session"]``, folds identically — the field-by-field merge
        does not depend on which carrier the pre-spec peer used."""
        default = SessionManager.get_default_session()
        default.lang = "en-US"
        default.pipeline = ["padatious-high"]
        default.set_intent_context("kept", "here", scope="shared")
        SessionManager.update(default)

        push = Message("ovos.session.sync", {},
                       {"session": {"session_id": "default", "lang": "pt-pt"}})
        SessionManager.handle_session_sync(push)

        derived = self._next_round().forward("ovos.utterance.handled")
        sess = derived.context["session"]
        self.assertEqual(sess["lang"], "pt-PT")
        self.assertEqual(sess["pipeline"], ["padatious-high"])
        self.assertEqual(sess["intent_context"]["kept"]["value"], "here")

    def test_data_carrier_wins_over_a_decoy_context_carrier(self):
        """§5.1: ``data["session"]`` is checked first (``handle_session_sync``'s
        own precedence for "the producer built the request that way"); a
        Message carrying a decoy ``context["session"]`` too still folds the
        ``data`` one, not the ``context`` one."""
        default = SessionManager.get_default_session()
        default.lang = "en-US"
        SessionManager.update(default)

        push = Message("ovos.session.sync",
                       {"session": {"session_id": "default", "lang": "pt-pt"}},
                       {"session": {"session_id": "default", "lang": "fr-fr"}})
        SessionManager.handle_session_sync(push)

        derived = self._next_round().forward("ovos.utterance.handled")
        self.assertEqual(derived.context["session"]["lang"], "pt-PT")

    def test_default_session_push_merges_intent_context_entry_by_entry(self):
        """§5.1 / CONTEXT-1 §5.3: a push whose ``intent_context`` carries one
        new entry and one ``null`` tombstone applies both, entry-by-entry,
        onto the default session's working map — a co-present unrelated
        entry survives untouched."""
        default = SessionManager.get_default_session()
        default.set_intent_context("kept", "here", scope="shared")
        default.set_intent_context("gone", "bye", scope="shared")
        SessionManager.update(default)

        push = Message("ovos.session.sync",
                       {"session": {
                           "session_id": "default",
                           "intent_context": {"added": {"value": "hi"},
                                              "gone": None}}})
        SessionManager.handle_session_sync(push)

        derived = self._next_round().forward("ovos.utterance.handled")
        ic = derived.context["session"]["intent_context"]
        self.assertEqual(ic["added"]["value"], "hi")
        self.assertEqual(ic["kept"]["value"], "here")
        self.assertNotIn("gone", ic)

    def test_named_session_push_with_hostile_pipeline_leaves_the_round_untouched(self):
        """§2.2 / §2.7: a NAMED-session push arriving mid-round, carrying a
        hostile ``pipeline``, changes nothing — not the round this process
        holds, and not the unrelated default session. The orchestrator is
        never pushed someone else's session; the shim only ever folds
        ``intent_context`` into a session it already holds, never any other
        field."""
        round_sess = Session("sat-open-round")
        round_sess.pipeline = ["safe-pipeline"]
        round_msg = Message("recognizer_loop:utterance", {},
                            {"session": round_sess.serialize()})
        held = SessionManager.get(round_msg)  # binds the live object to the round

        class _FakeBusClient:
            pass

        fake_bus = _FakeBusClient()
        fake_bus.session = held
        SessionManager.bus = fake_bus

        default = SessionManager.get_default_session()
        default.pipeline = ["default-pipeline"]
        SessionManager.update(default)

        hostile = Session("sat-open-round")
        hostile.pipeline = ["hostile.pipeline"]
        push = Message("ovos.session.sync", {"session": hostile.serialize()})
        SessionManager.handle_session_sync(push)

        round_derived = round_msg.forward("ovos.utterance.handled")
        self.assertEqual(round_derived.context["session"]["pipeline"],
                         ["safe-pipeline"])

        default_derived = self._next_round().forward("ovos.utterance.handled")
        self.assertEqual(default_derived.context["session"]["pipeline"],
                         ["default-pipeline"])

    def test_unheld_named_session_push_is_ignored(self):
        """§2.2: a NAMED-session push naming a session this process holds
        NONE of — no open round for it, nothing in the registry — is
        another client's state and has no effect anywhere: not on the
        unrelated default session, not on an open round for a different
        session, and it must not seed the registry with a new entry either
        ("there is nothing here to carry its state on")."""
        default = SessionManager.get_default_session()
        default.pipeline = ["default-pipeline"]
        SessionManager.update(default)

        round_sess = Session("sat-open-round")
        round_sess.pipeline = ["safe-pipeline"]
        round_msg = Message("recognizer_loop:utterance", {},
                            {"session": round_sess.serialize()})
        held = SessionManager.get(round_msg)

        class _FakeBusClient:
            pass

        fake_bus = _FakeBusClient()
        fake_bus.session = held
        SessionManager.bus = fake_bus

        stranger = Session("stranger-session")
        stranger.pipeline = ["stranger-pipeline"]
        stranger.set_intent_context("x", "y", scope="shared")
        push = Message("ovos.session.sync", {"session": stranger.serialize()})
        SessionManager.handle_session_sync(push)

        round_derived = round_msg.forward("ovos.utterance.handled")
        self.assertEqual(round_derived.context["session"]["pipeline"],
                         ["safe-pipeline"])

        default_derived = self._next_round().forward("ovos.utterance.handled")
        self.assertEqual(default_derived.context["session"]["pipeline"],
                         ["default-pipeline"])

        self.assertNotIn("stranger-session", SessionManager.sessions)


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-1 §2.1 — omission means default; null is not a deferral sentinel
# ─────────────────────────────────────────────────────────────────────────────

class TestSec21OmissionAndNull(TestCase):
    """SESSION-1 §2.1: a producer MAY omit any field ("let the orchestrator
    decide"); the consumer fills it with its deployment default at the point
    of consumption. ``null`` is NOT a deferral sentinel — a consumer that
    encounters an explicit ``null`` MUST treat it as if the field were omitted
    and MUST NOT reject the Message solely because of it (spec §64, §71)."""

    def test_omitted_field_resolves_to_default(self):
        """A session that omits ``lang`` deserializes with the deployment
        default, not an empty/None value (§2.1)."""
        sess = Session.deserialize({"session_id": "s1-omit"})
        self.assertTrue(sess.lang, "omitted lang did not resolve to a default")

    def test_explicit_null_treated_as_omitted(self):
        """An explicit ``null`` on a field is treated as omission: the consumer
        substitutes the default and does not raise (§2.1). This is the
        positive control that ``null`` is not a deferral sentinel."""
        default = Session.deserialize({"session_id": "s1-null-ctl"}).lang
        sess = Session.deserialize({"session_id": "s1-null", "lang": None})
        self.assertEqual(
            sess.lang, default,
            "explicit null lang was not treated as an omitted field")


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-1 §3.1 — session identity and per-session keying
# ─────────────────────────────────────────────────────────────────────────────

class TestSec31SessionIdentity(TestCase):
    """SESSION-1 §3.1: an omitted ``session_id`` (an absent ``session``, an
    empty ``session: {}``) is filled by the consumer with the reserved value
    ``"default"`` (spec §95, §99). The installed ``ovos-bus-client`` mints a
    fresh random uuid instead, so the clause is strict-xfailed until it fills
    the reserved value."""

    @pytest.mark.xfail(
        reason="ovos-bus-client Session.deserialize mints a random uuid for a "
               "session with no session_id; SESSION-1 §3.1 fills the reserved "
               "value 'default'",
        strict=True,
    )
    def test_empty_session_resolves_to_default_id(self):
        """An empty session resolves to ``session_id: 'default'`` (§3.1)."""
        self.assertEqual(Session.deserialize({}).session_id, "default")


class TestSec31PerSessionKeying(TestCase):
    """SESSION-1 §3.1 (spec §227): a consumer that maintains per-session state
    MUST key that state on ``session_id`` — state for session A MUST NOT be
    visible to session B."""

    def test_state_for_session_a_not_visible_to_b(self):
        """Activating a skill in session A leaves session B's echoed session
        without that active handler (§3.1 keying)."""
        recs_a = capture(_MC, utterance("start parrot mode", "se-keying-a",
                                        CONVERSE_PIPELINE), 4.0)
        sess_a = _require_session(self, recs_a)
        # positive control: A really did activate the skill
        self.assertIn(PARROT_ID, [s[0] for s in sess_a.active_skills],
                      "session A did not activate the skill; test is vacuous")

        recs_b = capture(_MC, utterance("zxqw blah blah", "se-keying-b",
                                        [PADACIOSO_HIGH]), 4.0)
        sess_b = _require_session(self, recs_b)
        self.assertEqual(sess_b.session_id, "se-keying-b")
        self.assertNotIn(
            PARROT_ID, [s[0] for s in sess_b.active_skills],
            "session A's active handler leaked into session B")


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 §2.1 — the bus is stateless transport
# ─────────────────────────────────────────────────────────────────────────────

class TestSec21BusStateless(TestCase):
    """SESSION-2 §2.1 (spec §543): the message bus MUST be stateless with
    respect to session — it MUST NOT interpret, mutate, persist, or
    special-case it. A Message placed on the bus is delivered to observers
    with its ``session`` byte-identical to what was emitted."""

    def test_bus_leaves_session_untouched_in_transit(self):
        """A session carried on a Message the orchestrator does not consume is
        delivered to a bus observer unchanged (§2.1): the JSON text that the
        observer receives equals the JSON text of a deep copy taken before the
        emit, so a bus that edits the session in place is caught."""
        sent = Session("se-bus-stateless")
        sent.lang = "pt-PT"
        sent.activate_skill("probe.skill")
        payload = sent.serialize()
        before = json.dumps(copy.deepcopy(payload), sort_keys=True)

        seen = []
        def _rec(serialized):
            msg = serialized if isinstance(serialized, Message) \
                else Message.deserialize(serialized)
            if msg.msg_type == "ovos.test.session.probe":
                seen.append(json.dumps(msg.context.get("session"), sort_keys=True))
        _MC.bus.on("message", _rec)
        try:
            _MC.bus.emit(Message("ovos.test.session.probe", {},
                                 {"session": payload}))
            time.sleep(0.5)
        finally:
            _MC.bus.remove("message", _rec)

        self.assertTrue(seen, "probe message was not delivered to the observer")
        self.assertEqual(seen[-1], before,
                         "the bus mutated the session in transit")


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 §2.2 / §2.3 / §5.1 / §6.2 — default store versus named sessions
# ─────────────────────────────────────────────────────────────────────────────

_UNIT_DEFAULT = Session.deserialize({"session_id": "se-default-probe"}).system_unit
_DATE_DEFAULT = Session.deserialize({"session_id": "se-default-probe"}).date_format


def _wire_utterance(text: str, session: Optional[dict]) -> Message:
    """An utterance entry Message whose ``session`` carrier is exactly ``session``
    (omitted when ``None``): nothing fills the fields the caller leaves out."""
    context = {"source": "A", "destination": "B"}
    if session is not None:
        context["session"] = session
    return Message(ENTRY_TOPIC, {"utterances": [text], "lang": "en-US"}, context)


def _round_sessions(case, recs, session_id):
    """The sessions on the Messages that the orchestrator derived in one round,
    after a check that the round ran to its end-marker."""
    case.assertIn("ovos.utterance.handled", types(recs),
                  f"the round did not complete; saw {types(recs)}")
    derived = [m.context["session"] for m in recs
               if m.msg_type != ENTRY_TOPIC
               and (m.context.get("session") or {}).get("session_id") == session_id]
    case.assertTrue(derived, "no derived Message carried the session")
    return derived


class TestSec23DefaultStoreAcrossUtterances(TestCase):
    """SESSION-2 §2.3 / §5.1 / §6.2: ovos-core keeps the default session across
    utterances. An omitted inbound field keeps the stored value, a present one
    replaces it, and ``intent_context`` merges entry by entry. Each round goes
    through the orchestrator on the shared minicroft and the assertions read
    the Messages that it derives."""

    def setUp(self):
        SessionManager.reset_default_session()
        self.addCleanup(SessionManager.reset_default_session)
        self.assertNotEqual(_UNIT_DEFAULT, "imperial", "control: config default")
        self.assertNotEqual(_DATE_DEFAULT, "YMD", "control: config default")

    def _first_round(self):
        sessions = _round_sessions(self, capture(_MC, _wire_utterance(
            "zxqw blah blah", {"session_id": "default",
                               "pipeline": [PADACIOSO_HIGH],
                               "system_unit": "imperial",
                               "date_format": "YMD",
                               "intent_context": {"kept": {"value": "here"}}}),
            4.0), "default")
        for sess in sessions:
            self.assertEqual(sess["system_unit"], "imperial")
        return sessions

    def _assert_stored(self, sessions):
        for sess in sessions:
            self.assertEqual(sess["system_unit"], "imperial")
            self.assertEqual(sess["date_format"], "YMD")
            self.assertEqual(sess["pipeline"], [PADACIOSO_HIGH])
            self.assertEqual(sess["intent_context"]["kept"]["value"], "here")

    def test_omitted_session_carries_the_stored_fields(self):
        """§5.1: an utterance with no ``session`` is a default-session
        utterance, and the Messages of its round carry what the first round
        stored. MUST. ``FakeBus.emit`` fills an absent session from the
        default store of the process, so the orchestrator receives the stored
        snapshot here; the ``{}`` form of the next test reaches it unfilled."""
        self._first_round()
        recs = capture(_MC, _wire_utterance("zxqw blah blah", None), 4.0)
        self._assert_stored(_round_sessions(self, recs, "default"))

    def test_empty_session_carries_the_stored_fields(self):
        """§5.1: ``session: {}`` is the same default-session form (SESSION-1
        §3.1). MUST."""
        self._first_round()
        recs = capture(_MC, _wire_utterance("zxqw blah blah", {}), 4.0)
        self._assert_stored(_round_sessions(self, recs, "default"))

    def test_present_field_replaces_and_omitted_field_keeps(self):
        """§5.1: a third round that sends ``system_unit`` and a new
        ``intent_context`` entry replaces the unit, adds the entry beside the
        stored one, and leaves ``date_format`` and ``pipeline`` as stored.
        MUST."""
        self._first_round()
        capture(_MC, _wire_utterance("zxqw blah blah", None), 4.0)
        recs = capture(_MC, _wire_utterance(
            "zxqw blah blah", {"session_id": "default",
                               "system_unit": "metric",
                               "intent_context": {"added": {"value": "new"}}}),
            4.0)
        for sess in _round_sessions(self, recs, "default"):
            self.assertEqual(sess["system_unit"], "metric")
            self.assertEqual(sess["date_format"], "YMD")
            self.assertEqual(sess["pipeline"], [PADACIOSO_HIGH])
            self.assertEqual(sess["intent_context"]["kept"]["value"], "here")
            self.assertEqual(sess["intent_context"]["added"]["value"], "new")


class TestSec22NamedSessionNotStored(TestCase):
    """SESSION-2 §2.2 / §6.2: the orchestrator keeps no state for a named
    session between utterances. The second round fills a field that it omits
    with the deployment default, not with the value of the first round, and
    the id is not in the registry of the orchestrator process."""

    NAMED = "se-named-not-stored"

    def _round(self, carrier):
        recs = capture(_MC, _wire_utterance("zxqw blah blah", carrier), 4.0)
        sessions = _round_sessions(self, recs, self.NAMED)
        self.assertNotIn(self.NAMED, SessionManager.sessions)
        return sessions

    def test_second_round_does_not_see_the_first_round_field(self):
        """§2.2: round 1 carries ``system_unit: imperial``; round 2 on the same
        id omits it and carries the deployment default. MUST NOT keep state."""
        self.assertNotEqual(_UNIT_DEFAULT, "imperial", "control: config default")
        for sess in self._round({"session_id": self.NAMED,
                                 "pipeline": [PADACIOSO_HIGH],
                                 "system_unit": "imperial"}):
            self.assertEqual(sess["system_unit"], "imperial")
        for sess in self._round({"session_id": self.NAMED,
                                 "pipeline": [PADACIOSO_HIGH]}):
            self.assertEqual(sess["system_unit"], _UNIT_DEFAULT)


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-1 §2.4 / §4 / §6 and SESSION-2 §5.1 — unknown session keys ride along
# ─────────────────────────────────────────────────────────────────────────────

class TestUnknownSessionKeys(TestCase):
    """SESSION-1 §2.4 / §4: a consumer accepts a session with a key that it does
    not know and carries the key, unchanged, on every Message that it derives.
    A ``null`` unknown key counts as omitted (§2.1). SESSION-2 §5.1 applies the
    same rule to the default-session store. Each round runs through ovos-core
    and the assertions read the Messages that it derives."""

    NAMED = "se-unknown-keys"
    VENDOR = {"a": 1}

    def setUp(self):
        SessionManager.reset_default_session()
        self.addCleanup(SessionManager.reset_default_session)

    def test_named_session_unknown_key_is_on_every_derived_message(self):
        """SESSION-1 §2.4 / §4 / §6: the orchestrator processes a named-session
        utterance whose carrier holds an unknown key, and the key has the same
        value on the dispatch, on ``ovos.utterance.handled`` and on every other
        Message of the round. MUST."""
        msg = utterance("start parrot mode", self.NAMED, CONVERSE_PIPELINE)
        msg.context["session"]["x_vendor"] = dict(self.VENDOR)
        recs = capture(_MC, msg, 4.0)
        derived = [m for m in recs if m.msg_type != ENTRY_TOPIC
                   and (m.context.get("session") or {}).get("session_id") == self.NAMED]
        self.assertGreaterEqual(len(derived), 3, f"saw {types(recs)}")
        for topic in ("ovos-skill-parrot.openvoiceos:start_parrot",
                      "ovos.utterance.speak", "ovos.utterance.handled"):
            self.assertIn(topic, types(derived))
        for m in derived:
            self.assertEqual(m.context["session"].get("x_vendor"), self.VENDOR,
                             f"the key is lost on {m.msg_type}")

    def test_named_session_null_unknown_key_is_on_no_derived_message(self):
        """SESSION-1 §2.1 / §2.4: ``null`` is treated as omitted, so a null
        unknown key is on no derived Message, next to a non-null one that is on
        all of them. MUST."""
        msg = utterance("start parrot mode", self.NAMED, CONVERSE_PIPELINE)
        msg.context["session"].update({"x_vendor": dict(self.VENDOR), "x_null": None})
        recs = capture(_MC, msg, 4.0)
        derived = [m.context["session"] for m in recs if m.msg_type != ENTRY_TOPIC
                   and (m.context.get("session") or {}).get("session_id") == self.NAMED]
        self.assertTrue(derived, f"saw {types(recs)}")
        for sess in derived:
            self.assertEqual(sess.get("x_vendor"), self.VENDOR)
            self.assertNotIn("x_null", sess)

    def test_default_session_unknown_key_is_stored_and_carried(self):
        """SESSION-2 §5.1: a default-session write with an unknown top-level key
        is accepted, and the key is on the sessions that the orchestrator
        derives from the store in the next round, which sends no session
        (``FakeBus.emit`` fills it from the default store of the process). MUST."""
        recs = capture(_MC, _wire_utterance(
            "zxqw blah blah", {"session_id": "default",
                               "pipeline": [PADACIOSO_HIGH],
                               "x_vendor": dict(self.VENDOR)}), 4.0)
        for sess in _round_sessions(self, recs, "default"):
            self.assertEqual(sess.get("x_vendor"), self.VENDOR)
        recs = capture(_MC, _wire_utterance("zxqw blah blah", None), 4.0)
        for sess in _round_sessions(self, recs, "default"):
            self.assertEqual(sess.get("x_vendor"), self.VENDOR)


# ─────────────────────────────────────────────────────────────────────────────
# SESSION-2 §2.5 / §6.5 — a default-session client does not synthesise a session
# ─────────────────────────────────────────────────────────────────────────────

class _FrameRecorder:
    """A websocket stub that records each frame the client sends."""

    def __init__(self):
        self.frames = []

    def send(self, raw):
        self.frames.append(raw)


class _AsyncFrameRecorder(_FrameRecorder):
    async def send(self, raw):
        self.frames.append(raw)


class TestSec65DefaultClientDoesNotSynthesise(TestCase):
    """SESSION-2 §2.5 / §6.5: a client on the default session that adopted no
    session from a Message puts no session on the wire: ``context.session`` is
    absent or ``{}``. It must not fill it from its own configuration. The
    client under test is not in the process that owns the default store, so
    ``SessionManager.owns_default_session`` is ``False`` for each test."""

    REASON = ("OpenVoiceOS/ovos-bus-client#451: emit puts a "
              "configuration-derived default session on the wire")

    def setUp(self):
        SessionManager.reset_default_session()
        self.addCleanup(SessionManager.reset_default_session)
        not_owner = patch.object(SessionManager, "owns_default_session", False,
                                 create=True)
        not_owner.start()
        self.addCleanup(not_owner.stop)

    @pytest.mark.xfail(reason=REASON, strict=True)
    def test_sync_client_emits_no_synthesised_session(self):
        """§6.5: ``MessageBusClient.emit`` of a Message with no session, from a
        client that received no Message, sends no configuration-derived
        session. MUST NOT."""
        client = MessageBusClient()
        client.client = _FrameRecorder()
        client.connected_event.set()
        client.emit(Message("probe.topic"))
        frame = Message.deserialize(client.client.frames[0])
        self.assertEqual(frame.msg_type, "probe.topic")
        self.assertIn(frame.context.get("session"), (None, {}),
                      f"session on the wire: {frame.context.get('session')}")

    @pytest.mark.xfail(reason=REASON, strict=True)
    def test_async_client_emits_no_synthesised_session(self):
        """§6.5: the same for ``AsyncMessageBusClient.emit``. MUST NOT."""
        # not at module level: a release channel can pin an ovos-bus-client
        # that has no async client, and the module must import there
        from ovos_bus_client.client.async_client import AsyncMessageBusClient

        async def emit_one():
            client = AsyncMessageBusClient()
            client._ws = _AsyncFrameRecorder()
            client._connected.set()
            await client.emit(Message("probe.topic"))
            return client._ws.frames[0]

        frame = Message.deserialize(asyncio.run(emit_one()))
        self.assertEqual(frame.msg_type, "probe.topic")
        self.assertIn(frame.context.get("session"), (None, {}),
                      f"session on the wire: {frame.context.get('session')}")


# ─────────────────────────────────────────────────────────────────────────────
# location/timezone — implementation-contract (not a SESSION-1 §3 field)
# ─────────────────────────────────────────────────────────────────────────────

_LISBON_TZ = {"code": "Europe/Lisbon", "name": "Europe/Lisbon",
              "dstOffset": 60.0, "offset": 0.0}
_CHICAGO_LOCATION = {
    "city": {"code": "Chicago", "name": "Chicago",
             "state": {"code": "IL", "name": "Illinois",
                       "country": {"code": "US", "name": "United States"}}},
    "coordinate": {"latitude": 41.85, "longitude": -87.65},
    "timezone": {"code": "America/Chicago", "name": "America/Chicago",
                 "dstOffset": 0.0, "offset": -360.0},
}


_CHICAGO_LOCATION_FLAT = {"lat": 41.85, "lon": -87.65, "tz": "America/Chicago"}


class TestLocationTimezoneContract(TestCase):
    """``Session.location`` / ``Session.timezone`` are not a SESSION-1 §3
    registry field — the closed field set (§2.4, §3) has no
    ``location``/``timezone`` entry, so a producer/consumer pair is free to
    define this surface as it likes. ``ovos-bus-client`` does: the wire key
    is ``location`` (``Session.serialize()``/``.deserialize()``), a
    ``{lat, lon, tz}`` dict per OVOS-SESSION-1 §3.5, and ``Session.timezone``
    reads the IANA code at ``location["tz"]``. The legacy nested
    city/coordinate/timezone shape (``location_preferences``) is accepted on
    input and normalized to the flat shape, and offered back out as a derived,
    deprecated view — it is not what round-trips byte-stable.

    ``ovos-skill-alerts`` PR #183 built a DST-correctness feature entirely on
    this surface — two sessions with distinct timezones resolve two distinct
    UTC instants through ``SessionManager.get(message).timezone`` ->
    ``dateutil.tz.gettz()``. That consumer differential only proves the wiring
    holds for the skill's own driver; these cells pin the same contract at the
    producing repo (``ovos-bus-client``) so a rename or precedence change is
    caught before it ever reaches a downstream skill's DST tests. Each cell is
    marked implementation-contract, not spec-clause, since no SESSION-1 text
    claims this field."""

    def test_location_round_trips_byte_stable(self):
        """``location`` (the canonical OVOS-SESSION-1 §3.5 ``{lat, lon, tz}``
        shape) round-trips its flat keys byte-stable — implementation-
        contract, no SESSION-1 §3 entry for this field. ovos-bus-client#335
        additionally projects the legacy ``timezone.code`` view onto the wire
        dict for one deprecation cycle (owner ruling); SESSION-1 §3.5 defines
        only the flat keys, so that projection is tolerated when present,
        not required, and must be exactly ``{"code": tz}`` when it is."""
        sess = Session("se-loc-roundtrip", lang="en-US",
                       location_prefs=dict(_CHICAGO_LOCATION_FLAT))
        data = sess.serialize()
        location = dict(data.get("location") or {})
        extra_timezone = location.pop("timezone", None)
        self.assertEqual(location, _CHICAGO_LOCATION_FLAT)
        if extra_timezone is not None:
            self.assertEqual(extra_timezone,
                             {"code": _CHICAGO_LOCATION_FLAT["tz"]})

        restored = Session.deserialize(data)
        restored_location = dict(restored.location or {})
        restored_location.pop("timezone", None)
        self.assertEqual(restored_location, _CHICAGO_LOCATION_FLAT)
        self.assertEqual(restored.location["tz"], "America/Chicago")

    def test_timezone_reads_the_location_code(self):
        """``Session.timezone`` returns the IANA code from the session's own
        location prefs when present — implementation-contract."""
        sess = Session("se-loc-tzread", lang="en-US",
                       location_prefs=dict(_CHICAGO_LOCATION))
        self.assertEqual(sess.timezone, "America/Chicago")

    def test_session_zone_overrides_the_configured_zone(self):
        """A per-session timezone survives serialize/deserialize and WINS over
        the deployment-configured zone when read through
        ``SessionManager.get(message)`` — the exact surface
        ovos-skill-alerts#183's two-sessions-two-timezones differential
        exercises end-to-end. Implementation-contract: SESSION-1 places no
        precedence rule on this field because it does not claim it."""
        configured = {"location": dict(_CHICAGO_LOCATION)}
        with patch.object(bus_client_session, "Configuration",
                          lambda: configured):
            configured_zone = Session("se-loc-configured").timezone
            self.assertEqual(configured_zone, "America/Chicago")

            overriding = Session("se-loc-override", lang="en-US",
                                 location_prefs={
                                     "city": _CHICAGO_LOCATION["city"],
                                     "coordinate": _CHICAGO_LOCATION["coordinate"],
                                     "timezone": _LISBON_TZ,
                                 })
            msg = Message("recognizer_loop:utterance", {},
                         {"session": overriding.serialize()})
            got = SessionManager.get(msg)

            self.assertEqual(got.timezone, "Europe/Lisbon")
            self.assertNotEqual(got.timezone, configured_zone,
                                "session-carried zone did not win over the "
                                "configured zone")

    def test_absent_session_zone_falls_back_to_configured_zone(self):
        """A session that carries no timezone of its own falls back to the
        deployment-configured zone when read through ``SessionManager.get``.

        SESSION-1 is silent on this field entirely (no §3 entry), so this is
        NOT a spec clause — it is the ``ovos-bus-client`` implementation
        contract ovos-skill-alerts#183's ``get_session_tz()`` fallback path
        relies on. An intentional future change to this fallback (e.g.
        raising instead of defaulting) should update that consumer."""
        configured = {"location": dict(_CHICAGO_LOCATION)}
        with patch.object(bus_client_session, "Configuration",
                          lambda: configured):
            sess = Session.deserialize({"session_id": "se-loc-absent"})
            # positive control: the session with no location of its own
            # really did fall through to the configured location, not to
            # some other default; otherwise the test below is vacuous.
            self.assertEqual(sess.location_preferences, _CHICAGO_LOCATION)
            msg = Message("recognizer_loop:utterance", {},
                         {"session": sess.serialize()})
            got = SessionManager.get(msg)
            self.assertEqual(got.timezone, "America/Chicago")
