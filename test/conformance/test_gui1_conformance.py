"""OVOS-GUI-1 conformance suite.

Encodes the normative *Conformance* clauses (§8) and the wire protocol (§4),
template vocabulary (§3), routing (§5), and adapter contract (§6) of
OVOS-GUI-1 (``ovos/org/architecture/gui-1.md``) as assertions against the
real GUI subsystem in the integrated stack.

GUI-1 is a **bus-protocol** spec with two bus-observable surfaces:

1. **The producer wire shape** — what a conforming producer emits on the
   ``gui.*`` topics (``gui.value.set`` / ``gui.page.show`` /
   ``gui.clear.namespace``). Driven here through the real
   ``ovos_bus_client.apis.gui.GUIInterface`` (the installed producer helper)
   on a ``FakeBus``; every message it emits is captured and its structure
   asserted against §4.1 / §4.2 / §8.1.

2. **The GUI service contract** — the parts of §3.2 / §4.1 / §4.3 / §5 / §8.3
   that the ``ovos_gui.namespace.NamespaceManager`` exposes on the **core
   bus** (namespace activation/removal, ``SYSTEM_`` prefix gating, per-session
   stack). Driven by instantiating the service against a ``FakeBus`` and
   inspecting both its core-bus emissions and its loaded-namespace state.

What is **not** bus-observable is excluded with an explicit ``# not
bus-observable`` note: all *rendering* (§3 visuals, §6.5 degradation), the
backend↔client transport (§5.2, §6.2), the ``opm.gui_adapter`` entry-point
fan-out and adapter exception/threading isolation (§6.1, §6.3, §6.4, §6.6,
§6.7, §6.8), since those run inside an adapter / over the QML websocket and
never reach the core bus a conformance test can observe.

xfail discipline (see ``docs/writing-conformance-tests.md``): every assertion
states what the spec **mandates**; where the installed producer/service
diverges the test is ``@pytest.mark.xfail(strict=True, reason=...)`` citing
the spec clause + the actual behaviour, so it flips green the moment the impl
conforms. Assertions are never weakened to the legacy behaviour.

Coverage map (MUST clause -> status against the installed stack):
- §2.3  producer functions headless (no display required) ........ green
- §3.1  ``show_text`` names a closed-vocabulary template .......... xfail (SYSTEM_TextFrame)
- §3.1  ``show_image`` names a closed-vocabulary template ......... xfail (SYSTEM_ImageFrame)
- §3.1  ``show_face`` names a closed-vocabulary template .......... xfail (SYSTEM_Face)
- §3.2  template name begins with reserved ``SYSTEM_`` prefix ..... green
- §3.2/§4.2 service dispatches only ``SYSTEM_*`` as a template .... green
- §3.3  producer omits absent optional keys, never JSON null ...... xfail (emits __idle: null + None keys)
- §3.5  producer never places a bare filesystem path on the wire .. xfail (no _to_wire_image; green where installed)
- §4.1  every GUI Message names its namespace in the context ...... green
- §4.1  service ignores a Message with no context ``skill_id`` .... green
- §4.1  service never reads the namespace from ``data`` ........... xfail (``__from`` fallback window)
- §4.2  ``gui.page.show`` first page is a ``SYSTEM_*`` template ... green
- §4.2  ``gui.value.set`` carries the flat content map ............ green
- §4.2  ``gui.clear.namespace`` names its namespace in the context  green
- §4.3  service maintains a per-``session_id`` namespace stack .... green
- §5.1  absent or empty ``session_id`` routes to ``"default"`` .... green
- §7.2  interaction response carries the originating session_id .. not bus-observable (adapter-emitted)
- §8.1  producer names only the closed §3.4 vocabulary ............ xfail (SYSTEM_*Frame names)
- §8.3  service-MUST roll-up (SYSTEM_ gate / per-session) ......... green

The service cells also run against the ovos-gui vintage that the ``stable``
and ``testing`` channels pin. That vintage keeps one flat namespace stack,
reads the namespace from ``data['__from']`` and has no adapter contract. The
cells it fails are listed in ``test/channel_gaps/``.
"""
import sys
import time
from unittest import TestCase

import pytest
from ovos_bus_client.apis.gui import GUIInterface
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus
from ovos_utils.log import LOG

from . import _conformance

# ── Reserved protocol keys (§4.1) and the closed template vocabulary (§3.4) ──
GUI_VALUE_SET = "gui.value.set"
GUI_PAGE_SHOW = "gui.page.show"
GUI_CLEAR = "gui.clear.namespace"

RESERVED_PREFIX = "__"
SYSTEM_PREFIX = "SYSTEM_"

# The closed §3.4 catalogue — the only template names a conforming producer
# may emit and the only ones a conforming service may dispatch (§3.1, §3.2).
CLOSED_VOCABULARY = {
    "SYSTEM_idle", "SYSTEM_loading", "SYSTEM_status", "SYSTEM_error",
    "SYSTEM_text", "SYSTEM_image", "SYSTEM_animated_image", "SYSTEM_list",
    "SYSTEM_grid", "SYSTEM_table", "SYSTEM_html", "SYSTEM_url",
    "SYSTEM_audio_player", "SYSTEM_video_player", "SYSTEM_media_player",
    "SYSTEM_clock", "SYSTEM_timer", "SYSTEM_weather", "SYSTEM_map",
    "SYSTEM_face", "SYSTEM_confirm", "SYSTEM_select",
}

SKILL_ID = "weather.openvoiceos"


# ─────────────────────────────────────────────────────────────────────────────
# Producer-side capture helper
# ─────────────────────────────────────────────────────────────────────────────

def _producer_resolves_local_assets() -> bool:
    """Whether the installed producer puts a ``data:`` URI on the wire.

    A probe on the real symbol rather than a version compare, which is what
    ``docs/writing-conformance-tests.md`` asks for: the capability arrived in
    ovos-bus-client 2.11.21a1 as ``GUIInterface._to_wire_image``, and the
    channels do not move together. The stable channel still resolves 1.3.7
    and emits the filesystem path, so the clause below stays xfail there and
    is a plain assertion wherever the capability is installed.
    """
    return hasattr(GUIInterface, "_to_wire_image")


def _capture_producer(emit):
    """Run ``emit(gui)`` against a fresh FakeBus + real GUIInterface and return
    the ordered list of ``gui.*`` Messages the producer emitted.

    Routed through the hardened shared :func:`_conformance.capture_emissions`,
    so a ``gui.*`` emission the bus cannot deserialize is recorded as a
    ``_deserialize_error`` sentinel instead of being dropped by a weaker local
    recorder."""
    bus = FakeBus()
    gui = GUIInterface(SKILL_ID, bus=bus)
    return _conformance.capture_emissions(bus, lambda: emit(gui), prefix="gui.")


# ``first`` is the shared helper — a local ``_first`` alias keeps the many call
# sites below unchanged while removing the duplicated implementation.
_first = _conformance.first


# =============================================================================
# §2 — Voice-first invariants
# =============================================================================

class TestSec2VoiceFirst(TestCase):
    """§2.3: a render backend is optional; the producer functions with no
    display attached and the §4 wire protocol is still emitted (observed by
    nobody when headless)."""

    def test_producer_emits_without_any_adapter(self):
        """§2.3 MUST: an application functions with no display attached — the
        producer emits its ``gui.*`` wire protocol even when no GUI service /
        adapter is listening (here: a bare FakeBus)."""
        recs = _capture_producer(lambda g: g.show_text("hello", "Title"))
        self.assertTrue(recs, "producer emitted nothing on the wire")
        self.assertIn(GUI_PAGE_SHOW, [m.msg_type for m in recs])


# =============================================================================
# §3 — The template vocabulary
# =============================================================================

class TestSec3ClosedVocabulary(TestCase):
    """§3.1/§3.2: the template vocabulary is a closed set; a producer MUST name
    only templates from §3.4, and every template name MUST begin with the
    reserved ``SYSTEM_`` prefix and appear verbatim in the catalogue."""

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §3.1 MUST name only closed-vocabulary "
                              "templates; GUIInterface.show_text emits the "
                              "legacy 'SYSTEM_TextFrame', not the spec "
                              "'SYSTEM_text'")
    def test_show_text_names_closed_vocabulary_template(self):
        """§3.1 MUST: a producer names only templates from the closed §3.4
        vocabulary; ``show_text`` must request ``SYSTEM_text``."""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertIn(page.data["page_names"][0], CLOSED_VOCABULARY)

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §3.1 MUST name only closed-vocabulary "
                              "templates; show_image emits 'SYSTEM_ImageFrame' "
                              "not the spec 'SYSTEM_image'")
    def test_show_image_names_closed_vocabulary_template(self):
        """§3.1 MUST: ``show_image`` must request the spec ``SYSTEM_image``."""
        recs = _capture_producer(
            lambda g: g.show_image("https://example.org/a.png"))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertIn(page.data["page_names"][0], CLOSED_VOCABULARY)

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §3.1 MUST name only closed-vocabulary "
                              "templates; show_face emits 'SYSTEM_Face' not "
                              "the spec 'SYSTEM_face'")
    def test_show_face_names_closed_vocabulary_template(self):
        """§3.1 MUST: ``show_face`` must request the spec ``SYSTEM_face``."""
        recs = _capture_producer(lambda g: g.show_face(awake=True))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertIn(page.data["page_names"][0], CLOSED_VOCABULARY)

    def test_emitted_template_name_has_system_prefix(self):
        """§3.2 MUST: a template name is a string beginning with the reserved
        ``SYSTEM_`` prefix — the discriminator the service uses to recognise a
        template intent. (Case/spelling of the suffix is checked by the
        closed-vocabulary tests above.)"""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertTrue(page.data["page_names"][0].startswith(SYSTEM_PREFIX))


class TestSec33TypingRules(TestCase):
    """§3.3: a producer MUST NOT emit an absent optional key as JSON ``null``
    to mean "absent" — it omits the key instead."""

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §3.3 MUST omit absent optional keys "
                              "rather than emit null; GUIInterface emits "
                              "'__idle': None and sets unset optional content "
                              "keys (title/caption/fill…) to None")
    def test_absent_optional_keys_are_omitted_not_null(self):
        """§3.3 MUST: a producer omits absent optional keys; no GUI Message
        carries a key whose value is JSON ``null``."""
        recs = _capture_producer(lambda g: g.show_text("hi"))  # no title
        for m in recs:
            nulls = [k for k, v in m.data.items() if v is None]
            self.assertEqual(nulls, [],
                             f"{m.msg_type} carried null keys: {nulls}")


class TestSec35ImageDelivery(TestCase):
    """§3.5: an image-bearing key carries an ``http(s)`` URL or a ``data:``
    URI; a producer MUST resolve a local asset to a ``data:`` URI before
    emission and MUST NOT place a bare filesystem path on the wire."""

    def test_http_image_url_passes_through(self):
        """§3.5: an ``http(s)`` URL is carried as-is on the ``image`` key."""
        recs = _capture_producer(
            lambda g: g.show_image("https://example.org/cat.png"))
        vals = _first(recs, GUI_VALUE_SET)
        self.assertIsNotNone(vals)
        self.assertEqual(vals.data.get("image"), "https://example.org/cat.png")

    @pytest.mark.xfail(condition=not _producer_resolves_local_assets(),
                       strict=True,
                       reason="GUI-1 §3.5 MUST resolve a local asset to a "
                              "data: URI and MUST NOT place a filesystem path "
                              "on the wire; this GUIInterface carries no "
                              "_to_wire_image and emits the absolute path "
                              "verbatim on 'image'. The capability arrived in "
                              "ovos-bus-client 2.11.21a1; a channel still on "
                              "an older client does not have it")
    def test_local_image_resolved_to_data_uri(self):
        """§3.5 MUST: a local asset is resolved to a ``data:`` URI; no
        ``image`` value is a bare filesystem path.

        The mark is conditional on the probe above rather than removed.
        ovos-bus-client 2.11.21a1 added ``GUIInterface._to_wire_image`` and
        cites the clause at the call site, so the alpha and integration
        stacks conform; the stable channel still resolves 1.3.7 and emits
        the path. Removing the mark reddened stable, which is the channels
        disagreeing rather than the gap being open or closed fleet-wide.

        The assertion is the clause rather than the weaker "http or data:"
        it carried before: a local asset has no http reading, so that form
        passed any path that happened to begin with those four letters.
        """
        # a producer holding a local asset
        recs = _capture_producer(
            lambda g: g.show_image(__file__))  # an existing local file
        vals = _first(recs, GUI_VALUE_SET)
        self.assertIsNotNone(vals)
        img = vals.data.get("image", "")
        self.assertTrue(
            img.startswith("data:"),
            f"§3.5 MUST resolve a local asset to a data: URI; 'image' "
            f"carried {img[:120]!r}")
        self.assertNotIn(
            __file__, img,
            "§3.5 MUST NOT place a bare filesystem path on the wire")


# =============================================================================
# §4 — Wire protocol
# =============================================================================

class TestSec41ProducerNamespace(TestCase):
    """§4.1: the producing namespace of a GUI Message is the ``skill_id`` of its
    context. A producer MUST set it to its own identifier on every GUI Message."""

    def test_every_message_names_its_namespace_in_the_context(self):
        """§4.1 MUST: every GUI Message a producer emits has a context
        ``skill_id``."""
        recs = _capture_producer(lambda g: (g.__setitem__("current_temp", 22),
                                            g.show_text("hi", "T"),
                                            g.clear()))
        self.assertTrue(recs)
        for m in recs:
            self.assertIn("skill_id", m.context,
                          f"{m.msg_type} names no namespace in its context")

    def test_context_skill_id_is_the_producer(self):
        """§4.1 MUST: the context ``skill_id`` is the producer's own identifier."""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        for m in recs:
            self.assertEqual(m.context.get("skill_id"), SKILL_ID)


class TestSec42Messages(TestCase):
    """§4.2: the ``gui.value.set`` / ``gui.page.show`` / ``gui.clear.namespace``
    message shapes."""

    def test_value_set_carries_flat_content_map(self):
        """§4.2 ``gui.value.set``: ``data`` is the flat content map, and the
        context ``skill_id`` names the namespace."""
        recs = _capture_producer(lambda g: (g.show_text("hi", "T")))
        vals = _first(recs, GUI_VALUE_SET)
        self.assertIsNotNone(vals, "no gui.value.set emitted")
        self.assertEqual(vals.context.get("skill_id"), SKILL_ID)
        self.assertEqual(vals.data.get("text"), "hi")

    def test_page_show_carries_page_names_and_index(self):
        """§4.2 ``gui.page.show``: ``data`` carries ``page_names`` (a list) and
        an ``index`` selecting the active entry."""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertIsInstance(page.data.get("page_names"), list)
        self.assertIn("index", page.data)

    def test_clear_namespace_names_its_namespace_in_the_context(self):
        """§4.2 ``gui.clear.namespace``: the context ``skill_id`` names the
        namespace to clear."""
        recs = _capture_producer(lambda g: g.clear())
        clear = _first(recs, GUI_CLEAR)
        self.assertIsNotNone(clear, "no gui.clear.namespace emitted")
        self.assertEqual(clear.context.get("skill_id"), SKILL_ID)

    def test_page_show_first_entry_is_system_template(self):
        """§4.2 MUST: the first entry of ``page_names`` is a ``SYSTEM_*``
        template name."""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        page = _first(recs, GUI_PAGE_SHOW)
        self.assertIsNotNone(page)
        self.assertTrue(page.data["page_names"][0].startswith(SYSTEM_PREFIX))


# =============================================================================
# §8.1 — A conforming producer MUST (roll-up)
# =============================================================================

class TestSec81ProducerConformance(TestCase):
    """§8.1: the producer-MUST roll-up — name only closed-vocabulary templates,
    emit ``gui.page.show`` with a ``SYSTEM_*`` first page, name the namespace in
    the context of every message, deliver image content as URL/data URI, omit null keys."""

    def test_page_show_present_for_template_request(self):
        """§8.1 MUST: a producer emits ``gui.page.show`` to present a
        template."""
        recs = _capture_producer(lambda g: g.show_text("hi", "T"))
        self.assertIn(GUI_PAGE_SHOW, [m.msg_type for m in recs])

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §8.1 MUST name only the closed §3.4 "
                              "vocabulary; GUIInterface emits legacy "
                              "'SYSTEM_*Frame' page names outside the catalogue")
    def test_all_template_names_in_closed_vocabulary(self):
        """§8.1 MUST: every ``page_names`` entry a producer emits is a name
        from the closed §3.4 vocabulary."""
        recs = _capture_producer(lambda g: (g.show_text("hi", "T"),
                                            g.show_face(),
                                            g.show_image("https://x/y.png")))
        for m in recs:
            if m.msg_type == GUI_PAGE_SHOW:
                for name in m.data.get("page_names", []):
                    self.assertIn(name, CLOSED_VOCABULARY)


# =============================================================================
# §3.2 / §4.2 / §4.3 / §5 / §8.3 — GUI service contract (core-bus observable)
# =============================================================================

def _service_available():
    """Whether the GUI service is importable.

    Only ImportError counts as "not installed"; any other exception is a
    broken install and must propagate. The skip it produces is itself a CI
    failure — see test/test_install_floor.py.
    """
    try:
        import ovos_gui.namespace  # noqa: F401
        return True
    except ImportError:
        LOG.exception("ovos-gui is not importable; the GUI-1 service clauses "
                      "will skip")
        return False


_requires_gui_service = pytest.mark.skipif(
    not _service_available(),
    reason="ovos-gui (the GUI service / NamespaceManager) is not installed in "
           "the stack under test",
)

# One GUI service for the whole module, built lazily on first use so the
# producer-side suites run even when ovos-gui is absent.
_NM = None


def _service_is_per_session() -> bool:
    """Whether the installed service keeps one namespace stack per session.

    A probe on the real symbol, not a version compare. The vintage without
    ``NamespaceManager.get_session`` keeps one flat stack on the manager,
    reads the namespace from ``data['__from']`` and requires ``__idle``.
    """
    from ovos_gui.namespace import NamespaceManager
    return hasattr(NamespaceManager, "get_session")


def _gui_service():
    """The shared module-level NamespaceManager, built once on a FakeBus.

    A conforming service runs no client transport (§8.3). A vintage that has
    ``ovos_gui.bus`` binds the backend GUI websocket on construction; its port
    is set to 0 so the OS assigns a free one, because the configured port
    collides with anything else that listens on this host.
    """
    global _NM
    if _NM is None:
        from ovos_gui.namespace import NamespaceManager
        try:
            from ovos_gui import bus as _gui_bus
        except ImportError:
            _NM = NamespaceManager(FakeBus())
        else:
            from unittest import mock
            cfg = dict(_gui_bus.get_gui_websocket_config())
            cfg["base_port"] = 0
            with mock.patch.object(_gui_bus, "get_gui_websocket_config",
                                   return_value=cfg):
                _NM = NamespaceManager(FakeBus())
    return _NM


def _session_states(nm):
    """``{session_id: state}`` for every session the service holds.

    The flat vintage keeps its one stack on the manager; it is reported under
    the key ``None``, because that stack belongs to no session.
    """
    if _service_is_per_session():
        return dict(nm.sessions)
    return {None: nm}


def _stacks(nm):
    """``{session_id: [namespace, ...]}``, top of the stack first, for every
    session with an active namespace."""
    return {sid: [ns.skill_id for ns in state.active_namespaces]
            for sid, state in _session_states(nm).items()
            if state.active_namespaces}


def _loaded(nm):
    """The sorted names of every namespace the service has loaded."""
    return sorted(name for state in _session_states(nm).values()
                  for name in state.loaded_namespaces)


def _reset_gui_service():
    """Clear the shared service's namespace state.

    The module reuses one instance, so its namespace state is shared: without
    this reset one test's page stays loaded and the next test reads the
    previous test's result. Each activated namespace also holds a removal
    timer (30 s by default, §4.3); a timer left running keeps the process
    alive after the last test.
    """
    if _NM is None:
        return
    for state in _session_states(_NM).values():
        for timer in state.remove_namespace_timers.values():
            timer.cancel()
        state.remove_namespace_timers.clear()
        state.loaded_namespaces.clear()
        del state.active_namespaces[:]
    if _service_is_per_session():
        _NM.sessions.clear()


def tearDownModule():
    """Drop the shared GUI service so it cannot leak into another module."""
    global _NM
    _reset_gui_service()
    _NM = None


class _RecordingAdapter:
    """An adapter (§6.3) that records which hook received each page."""

    def __init__(self):
        self.templates = []
        self.legacy_pages = []

    def dispatch_template(self, template, namespace, data, session_id, **entry):
        self.templates.append((template, namespace))

    def on_legacy_page(self, namespace, page, data, session_id, **entry):
        self.legacy_pages.append((namespace, page))


def _run_service(emits, adapters=()):
    """Replay ``emits`` (a list of Messages) on a clean shared service's core
    bus, with ``adapters`` installed, and return (manager, core_recs)."""
    nm = _gui_service()
    _reset_gui_service()
    nm.adapters = list(adapters)
    recs = []

    def _rec(m):
        recs.append(Message.deserialize(m) if isinstance(m, str) else m)

    nm.core_bus.on("message", _rec)
    try:
        for msg in emits:
            nm.core_bus.emit(msg)
            time.sleep(0.2)
    finally:
        nm.core_bus.remove("message", _rec)
    return nm, recs


def _gui_message(msg_type, data, skill_id, context=None):
    """A GUI Message whose context names the producing namespace (§4.1).

    For the flat vintage the namespace also goes in ``data['__from']``, with
    the ``__idle`` key that vintage requires.
    """
    context = dict(context or {})
    if skill_id:
        context["skill_id"] = skill_id
        if not _service_is_per_session():
            data = {**data, "__from": skill_id, "__idle": None}
    return Message(msg_type, data, context)


def _show(page, skill_id="sk", session_id=None, context=None):
    """A ``gui.page.show`` for ``skill_id``, in ``session_id`` when given."""
    if session_id:
        context = {"session": {"session_id": session_id}}
    return _gui_message(GUI_PAGE_SHOW, {"page_names": [page], "index": 0},
                        skill_id, context)


@_requires_gui_service
class TestSec32ServiceTemplateGate(TestCase):
    """§3.2/§4.2: a conforming GUI service recognises a template intent by the
    ``SYSTEM_`` prefix and MUST NOT dispatch to adapters as a template a
    ``gui.page.show`` whose first page name is not a ``SYSTEM_*`` template.
    It MAY reject that page or route it to a deployment-specific legacy
    path."""

    def test_non_system_page_not_dispatched_as_template(self):
        """§3.2/§4.2 MUST: only the ``SYSTEM_*`` page reaches the adapter's
        template hook; a non-``SYSTEM_`` first page name does not."""
        adapter = _RecordingAdapter()
        _run_service([_show("SYSTEM_text", skill_id="weather.sk"),
                      _show("RandomPage", skill_id="legacy.skill")],
                     adapters=[adapter])
        self.assertEqual([("SYSTEM_text", "weather.sk")], adapter.templates)

    def test_system_page_is_loaded(self):
        """§4.3: a ``gui.page.show`` with a valid ``SYSTEM_*`` template
        activates the producing namespace."""
        nm, _ = _run_service([_show("SYSTEM_text", skill_id="weather.sk")])
        self.assertEqual([["weather.sk"]], list(_stacks(nm).values()))


@_requires_gui_service
class TestSec41ServiceProducingNamespace(TestCase):
    """§4.1: the producing namespace of a GUI Message is the ``skill_id`` of
    its context. The GUI service reads it from the context, never from
    ``data``, and MUST ignore a GUI Message whose context names none."""

    def test_message_without_skill_id_loads_no_namespace(self):
        """§4.1 MUST: a ``gui.page.show`` whose context names no ``skill_id``
        is ignored — the service loads no namespace for it."""
        nm, recs = _run_service([_show("SYSTEM_text", skill_id=None)])
        self.assertEqual([], _loaded(nm))
        self.assertNotIn("gui.namespace.displayed",
                         [m.msg_type for m in recs])

    @pytest.mark.xfail(strict=True,
                       reason="GUI-1 §4.1 MUST read the producing namespace "
                              "from the context and never from data; "
                              "ovos_gui.gui1.producing_namespace falls back to "
                              "data['__from'] when the context names no "
                              "skill_id. The architecture appendix "
                              "divergences.md, 'Producing namespace (GUI-1)', "
                              "permits that fallback for one stable release "
                              "cycle; the cell goes green when ovos-gui "
                              "removes it after that cycle, not before")
    def test_namespace_is_never_read_from_data(self):
        """§4.1 MUST: a namespace named only in ``data`` does not stand in for
        the context ``skill_id`` — the Message is still ignored."""
        show = _show("SYSTEM_text", skill_id=None)
        show.data.update({"__from": "data.only.sk", "__idle": None})
        nm, _ = _run_service([show])
        self.assertEqual([], _loaded(nm))


@_requires_gui_service
class TestSec43Sec5PerSessionRouting(TestCase):
    """§4.3/§5.1: the lifecycle is per session — each ``session_id`` owns an
    independent namespace stack, and a GUI Message is routed solely by its
    ``session_id`` (an absent/empty session defaulting to ``"default"``)."""

    def test_independent_stack_per_session(self):
        """§4.3/§5.1 MUST: activating a namespace in session A must not place it
        on session B's stack. A page shown only in session ``A`` is absent
        from session ``B``, and the reverse."""
        nm, _ = _run_service([
            _show("SYSTEM_text", skill_id="skA", session_id="A"),
            _show("SYSTEM_text", skill_id="skB", session_id="B"),
        ])
        self.assertEqual({"A": ["skA"], "B": ["skB"]}, _stacks(nm))

    def _stacks_after_direct_show(self, context):
        """Hand one show straight to the service. ``FakeBus.emit`` stamps a
        ``"default"`` session on a Message that has none, so a Message sent
        through the bus never reaches the service without a session."""
        nm, _ = _run_service([])
        show = _show("SYSTEM_text", skill_id="skD", context=context)
        self.assertNotEqual("default", show.context.get("session", {})
                            .get("session_id", ""))
        nm.handle_show_page(show)
        return _stacks(nm)

    def test_absent_session_routes_to_default(self):
        """§5.1 MUST: a GUI Message with no session is routed to the reserved
        ``"default"`` session."""
        self.assertEqual({"default": ["skD"]},
                         self._stacks_after_direct_show({}))

    def test_empty_session_id_routes_to_default(self):
        """§5.1 MUST: a GUI Message whose ``session_id`` is empty is routed to
        the reserved ``"default"`` session."""
        self.assertEqual(
            {"default": ["skD"]},
            self._stacks_after_direct_show({"session": {"session_id": ""}}))


@_requires_gui_service
class TestSec83ServiceConformance(TestCase):
    """§8.3: the GUI-service-MUST roll-up. The observable parts: dispatch only
    ``SYSTEM_*`` templates (§3.2), route per ``session_id`` (§5.1), and run
    headless with zero adapters (§6.1)."""

    def test_service_starts_with_zero_adapters(self):
        """§8.3/§6.1 MUST: the GUI service starts and operates with zero
        adapters installed (headless no-op) — construction must not raise and
        the service is live on the bus."""
        nm = _gui_service()
        self.assertIsNotNone(nm)
        self.assertTrue(hasattr(nm, "core_bus"))

    def test_namespace_removed_emitted_on_clear(self):
        """§4.3: on ``gui.clear.namespace`` the service removes the namespace
        from the active stack (observable on the core bus as
        ``gui.namespace.removed``)."""
        nm, recs = _run_service([
            _show("SYSTEM_text", skill_id="sk.clearme"),
            _gui_message(GUI_CLEAR, {}, "sk.clearme"),
        ])
        removed = [m.data for m in recs if m.msg_type == "gui.namespace.removed"]
        self.assertEqual([{"skill_id": "sk.clearme"}], removed)
        self.assertEqual({}, _stacks(nm))


# =============================================================================
# §6 / §7 — adapter contract and interaction path
# =============================================================================
#
# The following GUI-1 MUSTs are deliberately NOT encoded as bus assertions
# because their behaviour lives entirely inside an adapter or on the backend's
# private client transport, never on the core bus a conformance test observes:
#
# not bus-observable: §6.1 adapter discovery via the opm.gui_adapter
#   entry-point group and skip-and-log of a failing adapter (in-process
#   plugin enumeration; no bus surface).
# not bus-observable: §6.2 adapter constructed quickly / non-blocking on a
#   background thread (timing of an in-process constructor).
# not bus-observable: §6.3/§6.4 every adapter receives every event / fan-out
#   (adapter-facing dispatch goes over the QML websocket, not the core bus).
# not bus-observable: §6.5 graceful degradation of an unrenderable template
#   (rendering decision inside an adapter).
# not bus-observable: §6.6 adapter exception/threading isolation and
#   no-shared-state-mutation (in-adapter control flow).
# not bus-observable: §6.7 read-only state query surface (backend-facing,
#   non-normative API).
# not bus-observable: §6.8 connection-status aggregation (can_use_gui probe
#   is request/response but the report shape is backend-internal).
# not bus-observable: §6.9 idle/resting-display ownership by the backend
#   (a property of the rendering surface, not a bus message).
# not bus-observable: §7.1 media transport controls act on the media
#   subsystem (owned by the media spec, out of scope here).


class TestSec72InteractionResponse(TestCase):
    """§7.2: when the user acts on an interactive companion the render backend
    SHOULD emit an interaction event back to the originating namespace carrying
    the originating ``session_id``."""

    def test_interaction_response_session_id_is_adapter_emitted(self):
        """§7.2 MUST (the one normative invariant of the input path): an
        interaction response carries its originating ``session_id`` so the
        application routes the answer to the correct session.

        # not bus-observable: the interaction event is emitted by a render
        backend (an adapter) in response to a *user* gesture on a rendered
        widget; no adapter and no user gesture exist in a headless conformance
        run, and the exact topic/payload is explicitly non-normative (§7.2).
        Documented here for traceability; the session-carrying invariant is
        exercised by the MSG-1 / SESSION-1 derivation suites."""
        self.skipTest("not bus-observable: §7.2 interaction event is "
                      "adapter-emitted on a user gesture; topic is non-normative")
