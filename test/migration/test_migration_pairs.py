"""Every migrating event reaches both of its names, exactly once.

``ovos_spec_tools.messages.MIGRATION_MAP`` lists the events that exist under a
legacy and a spec topic during the migration window. For each pair, an emission
on either name must reach a subscriber on the other name once: a skill that
acts twice on one event is as broken as a skill that never hears it.

The bus is ``ovos_utils.fakebus.FakeBus``, which bridges the two names with the
same ``NamespaceTranslator`` as ``MessageBusClient``. That the component behind
a topic still acts on the legacy name is a back-compat cell of its own;
``test/meta/test_migration_map_cells.py`` counts the pairs that have none.
"""
import pytest
from ovos_bus_client.message import Message
from ovos_spec_tools.messages import MIGRATION_MAP
# A FakeBus from before the release with this name has no complete bridge. The
# import keeps the suite out of the channels that pin such an ovos-utils.
from ovos_utils.fakebus import INTENT_COMPAT_TWIN_KEY, FakeBus  # noqa: F401

SKILL_ID = "migration.test"
INTENT = "probe"

#: The payload of a topic that keeps its shape across the rename.
PLAIN = {"skill_id": SKILL_ID, "utterance": "probe", "uri": "file:///probe.wav"}
#: The INTENT-4 management topics change shape. This is the spec shape, and
#: ``LEGACY_SHAPE`` has the legacy one of each.
SPEC_SHAPE = {"skill_id": SKILL_ID, "intent_name": INTENT}
LEGACY_SHAPE = {
    "detach_intent": {"intent_name": f"{SKILL_ID}:{INTENT}"},
    "mycroft.skill.enable_intent": {"intent_name": INTENT},
    "mycroft.skill.disable_intent": {"intent_name": INTENT},
}
#: These legacy payloads name no skill, so the spec side cannot get one.
NO_SKILL_ID = {"mycroft.skill.enable_intent", "mycroft.skill.disable_intent"}

every_emission = pytest.mark.parametrize("legacy,spec,emit_on", [
    pytest.param(legacy, spec.value, topic, id=f"{topic} of {legacy}")
    for legacy, spec in MIGRATION_MAP.items() for topic in (legacy, spec.value)])


def _payload(topic, legacy):
    if legacy not in LEGACY_SHAPE:
        return PLAIN
    return LEGACY_SHAPE[legacy] if topic == legacy else SPEC_SHAPE


def _expected(listen_on, emit_on, legacy):
    payload = dict(_payload(listen_on, legacy))
    if emit_on == legacy and legacy in NO_SKILL_ID:
        payload.pop("skill_id", None)
    return payload


def _emit(bus, topic, legacy):
    bus.emit(Message(topic, dict(_payload(topic, legacy))))


@every_emission
def test_an_event_reaches_each_name_once(legacy, spec, emit_on):
    """Whichever name a peer emits on, a subscriber on either name gets one
    message, in the shape of the name it subscribed to."""
    bus = FakeBus(modernize=True, emit_legacy=True)
    on_legacy, on_spec = [], []
    bus.on(legacy, lambda m: on_legacy.append(m.data))
    bus.on(spec, lambda m: on_spec.append(m.data))
    _emit(bus, emit_on, legacy)
    assert on_legacy == [_expected(legacy, emit_on, legacy)]
    assert on_spec == [_expected(spec, emit_on, legacy)]


#: The emissions whose payload changes on the way to the other name.
RESHAPED = {"detach_intent", "ovos.intent.deregister", "ovos.intent.enable",
            "ovos.intent.disable"}


@every_emission
def test_a_handler_on_both_names_runs_once(request, legacy, spec, emit_on):
    """A component that subscribes one handler to both names acts once."""
    if emit_on in RESHAPED:
        request.applymarker(pytest.mark.xfail(strict=True, reason=(
            "OpenVoiceOS/ovos-spec-tools#248: the mirror guard compares the payload, and the "
            "bridge changes it for this pair, so the handler runs twice")))
    bus = FakeBus(modernize=True, emit_legacy=True)
    received = []

    def handler(message):
        received.append(message.msg_type)

    bus.on(legacy, handler)
    bus.on(spec, handler)
    _emit(bus, emit_on, legacy)
    assert received == [emit_on]


@every_emission
def test_without_the_bridge_only_the_emitted_name_hears(legacy, spec, emit_on):
    """The control: with both flags off no message crosses, so the tests above
    see the bridge and not a bus that delivers every topic."""
    bus = FakeBus(modernize=False, emit_legacy=False)
    received = []
    bus.on(legacy, lambda m: received.append(legacy))
    bus.on(spec, lambda m: received.append(spec))
    _emit(bus, emit_on, legacy)
    assert received == [emit_on]
