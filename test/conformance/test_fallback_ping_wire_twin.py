"""The wire twin of the fallback ping on the FakeBus.

OVOS-FALLBACK-1 §6.1 names the topic ``ovos.fallback.ping``. A skill of an
older ovos-workshop binds only the legacy name ``ovos.skills.fallback.ping``
(see ``appendix/divergences.md``). The twin is a mechanism of the bus bridge,
not a clause: it re-emits a message on the legacy name that ``SPEC_TO_LEGACY``
of ovos-spec-tools maps to the spec name.

The first test reads the source of the fallback service of ovos-core and
requires the legacy name there and not the canonical one. The second test
emits ``ovos.fallback.ping`` on the ``FakeBus`` of ovos-utils and requires one
pong from a subscriber that binds only the legacy name.

The real-bus cells are ``test/backcompat/test_fallback_poll_two_vintages.py``
and ``test/backcompat/test_fallback_twin_quadrants.py``.
"""
import ast
import inspect
import os
import unittest

from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_workshop.decorators import fallback_handler
from ovos_workshop.skills.fallback import FallbackSkill

CANONICAL_PING = "ovos.fallback.ping"
LEGACY_PING = "ovos.skills.fallback.ping"
LEGACY_PONG = "ovos.skills.fallback.pong"


class _LegacyOnlyFallbackSkill(FallbackSkill):
    """A FallbackSkill with no bus code of its own: the base class binds the
    ping."""

    def can_answer(self, *args, **kwargs):
        return True

    @fallback_handler(priority=50)
    def handle_fallback(self, message):
        return True


def _mirror_on():
    """The flag position, read from the same env the bus resolves it from."""
    return os.environ.get("OVOS_BUS_EMIT_LEGACY", "true").strip().lower() in (
        "1", "true", "yes", "on")


class TestCoreFallbackEmitSpelling(unittest.TestCase):
    """The delivery test has a meaning only while ovos-core emits the legacy
    name. A fallback service that names ``ovos.fallback.ping`` fails this test:
    ovos-workshop must bind both names before ovos-core emits the spec name."""

    def test_core_still_emits_the_legacy_fallback_ping(self):
        from ovos_core.intent_services import fallback_service
        src = inspect.getsource(fallback_service)
        emits = set()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and node.value in (CANONICAL_PING, LEGACY_PING):
                emits.add(node.value)
        self.assertIn(LEGACY_PING, emits,
                      "the fallback service of ovos-core does not name the legacy ping")
        self.assertNotIn(
            CANONICAL_PING, emits,
            "the fallback service of ovos-core names ovos.fallback.ping: a "
            "FallbackSkill binds the legacy name only, so ovos-workshop must bind "
            "both names first, or a deployment with OVOS_BUS_EMIT_LEGACY off loses "
            "its fallback skills")


class TestCanonicalPingReachesLegacyOnlySubscriber(unittest.TestCase):
    """The ``FakeBus`` of ovos-utils, with the ``SPEC_TO_LEGACY`` map of
    ovos-spec-tools, delivers ``ovos.fallback.ping`` to a subscriber that binds
    only the legacy name. The core emit is the legacy name, so a failure here
    shows a gap in the ``FakeBus`` and is no outage of the fallback."""

    def setUp(self):
        self.bus = FakeBus()
        self.pongs = []
        self.bus.on(LEGACY_PONG, self.pongs.append)
        self.skill = _LegacyOnlyFallbackSkill(bus=self.bus, skill_id="legacy.fallback.test")

    def tearDown(self):
        self.skill.default_shutdown()

    def test_skill_binds_only_the_legacy_ping(self):
        self.assertTrue(self.bus.ee.listeners(LEGACY_PING),
                        "a FallbackSkill must subscribe to the legacy ping")
        self.assertFalse(self.bus.ee.listeners(CANONICAL_PING),
                         "a legacy-only skill must not bind the canonical ping")

    def test_canonical_ping_reaches_the_legacy_subscriber_via_the_twin(self):
        self.bus.emit(Message(CANONICAL_PING, {"utterance_id": "u1"},
                              {"session": {"session_id": "s1"}}))
        position = "mirror-on" if _mirror_on() else "mirror-off"
        self.assertEqual(
            len(self.pongs), 1,
            f"[{position}] canonical ping produced {len(self.pongs)} pongs "
            f"(expected 1 via the wire twin)")
        self.assertEqual(self.pongs[0].data.get("skill_id"), "legacy.fallback.test")
        self.assertTrue(self.pongs[0].data.get("can_handle"))
