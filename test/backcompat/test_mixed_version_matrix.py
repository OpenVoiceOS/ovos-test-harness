"""Mixed-version back-compat matrix: a real bus, two venvs, four combos.

Why this exists
---------------

The conformance suites in ``test/conformance/`` install one stack from
``requirements.txt`` and run against it, and pip installs one package per name.
That is the harness's documented single-ref-per-repo limitation, and it makes a
whole class of bug invisible here: the breakage this suite is about is
*definitionally* cross-version, a skill container frozen months ago talking to
a stack that moved on. Seeing it needs two package sets alive at once, which
means two venvs and a real websocket between them.

This is the harness's cross-repo home for that pattern. ``ovos-core`` carries
its own copy of this suite, deliberately: a stack contract is pinned where the
stack lives, so a breakage is traceable to the repo that caused it. The two
copies are meant to run in parallel and say the same thing.

What moved
----------

OVOS-MSG-1 §2.1.1 builds the per-intent dispatch topic as
``<skill_id>:<intent_name>``. Old ``ovos-workshop`` built it from the
padatious resource **filename**, so the authoring extension leaked onto the
wire as ``<skill_id>:food.order.intent``. Two independent changes then landed:

* ``ovos-padatious >= 2.0.1a1`` folds the suffixed id onto the canonical
  ``<skill_id>:food.order`` at **registration** time, so every match — and
  therefore every dispatch, since ``ovos-core`` forwards ``match.match_type``
  verbatim — is canonical;
* ``ovos-workshop >= 9.3.2a1`` binds the handler to **both** spellings, so a
  skill built against it survives either dispatch.

The interesting cell is the one where those two miss each other: a skill built
against ``ovos-workshop == 9.3.1a2`` binds the suffixed topic **only**, and a
current core dispatches the canonical topic **only**.

The matrix
----------

===================  ==================  =================  ============
combo                skill binds         core dispatches    handler runs
===================  ==================  =================  ============
old skill/old core   suffixed only       suffixed           yes
old skill/new core   suffixed only       canonical          yes (twin)
new skill/old core   both                suffixed           yes
new skill/new core   both                canonical          yes (once)
===================  ==================  =================  ============

``old skill/new core`` binds the suffixed topic only and the core dispatches
the canonical topic only, and its handler still runs. The cause is the
emit-side rule of ``ovos-bus-client#271``: the bus client of the core side
sends a marked suffixed twin frame for every canonical intent topic, and the
receive-side rule canonicalizes suffixed traffic in a modern client. The
three other cells are passing controls: they prove the harness can see a
handler fire at all.

The two channel cells with a suffixed-only skill side, ``stable-skill/dev-core``
and ``testing-skill/dev-core``, build the skill side straight from the OVOS
distro's own constraint files (fetched fresh in ``build_venvs.sh``). Both
resolve an ovos-workshop below the 9.3.2a1 canonical-binding line, and they
pass through the emit-side twin alone. ``dev-skill/stable-core`` and
``dev-skill/testing-core`` are the passing mirror: a dev-workshop skill
against either channel's padatious, which never canonicalizes, so the
suffixed dispatch finds a bound handler.

The only cell whose intent-handler tests carry ``xfail(strict=True)`` is the
one in ``_STILL_XFAIL_COMBOS``: ``old-skill/old-core-new-matchers``. Its old core
resolves a current ``ovos-padatious`` that canonicalizes, and the client of
that core predates ``#271``, so no twin reaches the skill.

How it gets fixed, and why the fix lands where it does
------------------------------------------------------

The old container does **not** ship an old ``ovos-bus-client``. Its workshop
pin declares a floor, not a ceiling, so a rebuilt container resolves the
current client — this suite asserts that, because the whole repair strategy
depends on it. ``ovos-bus-client#271`` bridges in both directions with no state: the
EMITTER also sends a marked ``.intent``-suffixed twin frame for every intent
topic (reaches a truly frozen image whose baked-in old client cannot be fixed
from outside), and a modern RECEIVER canonicalizes unmarked suffixed traffic
locally (serves a rebuilt container whose floor-pin resolved a new client
under old workshop). Either way the old handler runs unchanged.

Kill-switch role
----------------

These four cells are a gate on the compat train, in both directions:

* the day ``#271`` releases, ``old skill/new core`` starts passing,
  ``strict=True`` turns that into a loud XPASS failure, and the marker comes
  off — the guard is then permanent;
* ``ovos-workshop#500`` removes the suffixed binding, which turns
  ``new skill/old core`` red. That cell must not be deleted to make the PR
  green; it is the signal that the inbound direction (suffixed wire topic →
  canonical local listener) is still missing from the client;
* any PR that drops the compat must flip these deliberately.

Running it
----------

The combo is selected by environment, so one script serves all four CI matrix
entries::

    BACKCOMPAT_COMBO=old-skill/new-core \\
    BACKCOMPAT_SKILL_PYTHON=/path/to/venv_skill_old/bin/python \\
    <core-venv>/bin/pytest test/backcompat/

``test/backcompat/build_venvs.sh`` builds the four venvs with the pins above.

Design references below (``design §X.Y``) are to ``docs/matrix-design.md``.
"""
import os
import time
import uuid
from typing import Optional

import pytest

from ovos_bus_client.message import Message

from .cells import (BOUNDARY_ALIASES, CHANNEL_CELLS, MATCHER_SKEW, OTHER,
                    REFERENCE, adapt_vintage, axis_values, resolve_cell)
from .driver import (ACTIVATED_TOPIC,
                     AUDIO_OUTPUT_END_TOPIC, AUDIO_OUTPUT_START_TOPIC,
                     LEGACY_SPEAK_TOPIC,
                     CANONICAL_TOPIC, CONVERSE_FIRED_TOPIC,
                     CONVERSE_MATCH_TOPIC, CONVERSE_REQUEST_TOPIC,
                     CONVERSE_RESPONSE_TOPIC,
                     CONVERSE_TRIGGER_TOPIC, GET_RESPONSE_ANSWER_TOPIC,
                     GET_RESPONSE_DISABLE_TOPIC, GET_RESPONSE_DONE_TOPIC,
                     GET_RESPONSE_ENABLE_TOPIC, GET_RESPONSE_TIMEOUT,
                     GET_RESPONSE_TRIGGER_TOPIC, LEGACY_TOPIC, SKILL_ID,
                     SPEAK_WAIT_DONE_TOPIC, SPEAK_WAIT_STARTED_TOPIC,
                     SPEAK_WAIT_TRIGGER_TOPIC,
                     BusServer, Capture, SkillProcess, AudioProcess,
                     adapt_consumes_intent4_keywords,
                     audio_output_ended_spec_topic,
                     audio_output_started_spec_topic, speak_spec_topic,
                     mic_listen_spec_topic,
                     audio_output_end_topic_probe, converse_match,
                     core_canonicalizes, core_has_pipeline_match_api,
                     core_supports_utterance_dispatch,
                     dispatch, dispatch_match, dispatch_utterance,
                     emitter_side_has_reemit_hook,
                     dispatch_topic_for, make_intent_service,
                     register_padatious_intents,
                     report_intent_state, wait_for_intent_state,
                     session_context, wait_for_active_skill,
                     wait_for_response_mode)

#: What each combo is *supposed* to be, so a silent pin drift (a new workshop
#: release changing what it binds, or the padatious fold being reverted) fails
#: as a wrong-vintage error instead of quietly turning a red cell green.
#:
#: Two kinds of cell, kept in the same table on purpose:
#:
#: * boundary-pin cells (``old-*`` / ``new-*``) pin the exact releases either
#:   side of a known behavior change (workshop 9.3.1a2 last-suffixed-only vs
#:   9.3.2a1 first-canonical; padatious 2.0.0a1 last-no-fold vs 2.0.1a1
#:   first-fold). They document WHERE the line is and fail as wrong-vintage if
#:   a release ever moves it.
#: * channel cells (``stable-*`` / ``testing-*``) pin whatever the OVOS distro
#:   constraint files resolve *today* (fetched fresh in build_venvs.sh, never
#:   vendored), so they verify the fleet reality rather than a boundary. As of
#:   this writing both constraints-stable.txt and constraints-testing.txt
#:   floor ovos-workshop and ovos-padatious well below the canonicalization
#:   boundaries above (stable: workshop>=3.4.0,<3.5.0, padatious>=1.4.2,<1.5.0;
#:   testing: workshop>=7.0.6,<8.0.0, padatious>=1.4.3,<2.0.0), so both
#:   channels behave like the "old" boundary side on both axes. A distro pin
#:   bump past a boundary flips the affected channel cell red at the moment it
#:   happens — that is the alarm this design exists for.
COMBOS = {
    # combo id                skill binds suffixed only, core canonicalizes, fires
    "old-skill/old-core":     (True, False, True),
    "old-skill/new-core":     (True, True, False),
    "new-skill/old-core":     (False, False, True),
    "new-skill/new-core":     (False, True, True),
    # T2.5 -- the M axis crossed against C. Every column below is what the
    # real-symbol probes ACTUALLY returned when these venvs were first
    # built and run (design §2.5's probe discipline; the values were read
    # off `core_canonicalizes()` and `skill.bound_topics` per venv, not
    # copied out of the design doc):
    #
    #   venv_core_new_matchers_old  ovos-core 2.6.3a1 + padatious 2.0.0a1
    #                               -> core_canonicalizes() False
    #   venv_core_old_matchers_new  ovos-core 2.5.5a2 + padatious 2.0.1a2
    #                               -> core_canonicalizes() True
    #
    # i.e. the fold really does live in the matcher package and not in
    # ovos-core -- an old core WILL dispatch canonically if the deployer
    # installed a current padatious, and a current core will NOT if they
    # did not. That is the whole reason M is its own axis.
    "old-skill/new-core-old-matchers":  (True, False, True),
    "new-skill/new-core-old-matchers":  (False, False, True),
    # Cold-Mnew: design §2.2's "canonical dispatch from an *old* core;
    # currently untested". The old-skill half reproduces the #271 gap with
    # ovos-core held at the OLD pin, which pins the blame on padatious.
    "old-skill/old-core-new-matchers":  (True, True, False),
    "new-skill/old-core-new-matchers":  (False, True, True),
    # skew sub-cells: adapt new, padatious old, on a current core. The
    # dispatch spelling must still follow padatious -- see
    # test_matcher_skew_leaves_the_dispatch_spelling_to_padatious.
    "old-skill/new-core-padatious-old-adapt-new": (True, False, True),
    "new-skill/new-core-padatious-old-adapt-new": (False, False, True),
    # channel cells: skill or core side installed per a live distro
    # constraints file, the other side at dev. See build_venvs.sh.
    "stable-skill/dev-core":  (True, True, False),
    "dev-skill/stable-core":  (False, False, True),
    "testing-skill/dev-core": (True, True, False),
    "dev-skill/testing-core": (False, False, True),
}

#: T2.2: the four boundary combo names above are now aliases resolving to a
#: 4-tuple cell (``cells.BOUNDARY_ALIASES``, design §2.5); this asserts the
#: alias table and this dict never drift apart, since ``BOUNDARY_ALIASES``
#: is what ``BACKCOMPAT_COMBO``, the axis-pruning conftest hook, and the CI
#: matrix all resolve through. Checked at import time so a typo in either
#: table is a collection-time failure, not a silent mismatch.
assert set(BOUNDARY_ALIASES) == {c for c in COMBOS if c not in CHANNEL_CELLS}
#: Channel cells stay a separate tier (design §2.5) -- not resolved to a
#: 4-tuple cell, not axis-pruned. This asserts every channel combo COMBOS
#: knows about is one ``cells.py`` also recognizes.
assert CHANNEL_CELLS == {c for c in COMBOS if c in CHANNEL_CELLS}

#: Adversarial-review finding: the two asserts above only ever compared
#: KEY sets, so a value drift -- e.g. flipping new-skill/old-core's M axis
#: to "new" in cells.py -- would pass silently. COMBOS' own columns ARE
#: the S and M axes verified against real symbols: column 0
#: (``want_suffixed_only``) is exactly what ``skill.bound_topics`` probes
#: for the S axis, and column 1 (``want_canon``) is exactly what
#: ``core_canonicalizes()`` probes for the M axis (that probe lives in the
#: padatious pipeline plugin, the M-axis package -- see
#: ``core_canonicalizes``'s own docstring). So the S/M vintage a cell
#: claims must match those columns, checked here per-alias, at import
#: time.
for _combo, _cell in BOUNDARY_ALIASES.items():
    _want_suffixed_only, _want_canon, _ = COMBOS[_combo]
    _values = axis_values(_cell)
    _want_S = OTHER if _want_suffixed_only else REFERENCE
    assert _values["S"] == _want_S, (
        f"{_combo!r}: COMBOS says want_suffixed_only={_want_suffixed_only} "
        f"(S={_want_S!r}), but cells.py's alias {_cell!r} pins S="
        f"{_values['S']!r}")
    _want_M = REFERENCE if _want_canon else OTHER
    assert _values["M"] == _want_M, (
        f"{_combo!r}: COMBOS says want_canon={_want_canon} (M={_want_M!r})"
        f", but cells.py's alias {_cell!r} pins M={_values['M']!r}")
del _combo, _cell, _want_suffixed_only, _want_canon, _values, _want_S, _want_M

#: The live-fleet combos whose skill side is suffixed-only and whose core
#: side canonicalizes — the same shape ``old-skill/new-core`` marks, reached
#: through a distro constraints pin instead of a boundary pin. They are not
#: xfail: ovos-bus-client#271's emit-side twin carries them, and
#: ``test_the_channel_cells_ride_the_emitter_side_twin`` holds that reason.
_BROKEN_CHANNEL_COMBOS = {"stable-skill/dev-core", "testing-skill/dev-core"}

COMBO = os.environ.get("BACKCOMPAT_COMBO", "")
SKILL_PYTHON = os.environ.get("BACKCOMPAT_SKILL_PYTHON", "")


def _combo_core_is_new(combo: str) -> Optional[bool]:
    """Whether ``combo``'s core-side venv is the NEW-core vintage, or
    ``None`` for a combo this module does not recognize.

    Boundary combos read straight off the cell's own C axis (``cells.py``'s
    4-tuple identity, the same one ``test_pins_are_the_intended_vintage``
    checks the M axis against) -- not ``COMBOS[combo][1]`` (``want_canon``),
    which is the M axis and drifts from C on every ``*-matchers`` cell.
    Channel combos pin ``ovos-core`` off a live distro constraints file
    rather than a boundary pin, so C isn't part of that 4-tuple at all for
    them; whichever side names ``dev-core`` is core-at-dev, which is newer
    than the boundary this matrix probes, while ``stable-core`` and
    ``testing-core`` both floor well below it (see ``COMBOS``' channel
    comment).
    """
    cell = resolve_cell(combo)
    if cell is not None:
        return axis_values(cell)["C"] == REFERENCE
    if combo in CHANNEL_CELLS:
        return combo.endswith("dev-core")
    return None


#: The core-side vintage of the running combo, or ``None`` when no combo is
#: set (module import with the matrix skipped -- see ``pytestmark`` below).
CORE_IS_NEW = _combo_core_is_new(COMBO) if COMBO else None



pytestmark = pytest.mark.skipif(
    not COMBO or not SKILL_PYTHON,
    reason="mixed-version matrix needs BACKCOMPAT_COMBO and "
           "BACKCOMPAT_SKILL_PYTHON; see test/backcompat/build_venvs.sh")

#: True in every cell the compat train has to repair. DERIVED from COMBOS'
#: own columns rather than a hand-kept name list (T2.5): the gap is
#: definitionally "the skill bound the suffixed topic only AND the matcher
#: side canonicalizes, so the dispatch never reaches a bound handler", which
#: is exactly the (want_suffixed_only, want_canon, fires) shape below.
#:
#: This reproduces the previous hard-coded list exactly -- old-skill/new-core
#: and the two broken channel combos are precisely the entries with that
#: shape -- and it is what lets T2.5's new M-crossed cells classify
#: themselves. A hand-kept list would have silently left the new
#: `old-skill/old-core-new-matchers` cell unmarked, i.e. reported a KNOWN gap
#: as a fresh failure.
#:
#: ``.get`` rather than ``[]``: this module is imported (and this line
#: evaluated) even with no BACKCOMPAT_COMBO set, where the pytestmark skipif
#: above is what actually stops the run. The default is the "nothing broken"
#: shape so an unset combo never claims a gap.
IS_BROKEN_CELL = COMBOS.get(COMBO, (False, False, True)) == (True, True, False)

#: ovos-bus-client#271 (the wire-twin bridge) has shipped, and it closes this
#: shape through BOTH of its rules, not one:
#:
#: * the RECEIVE-side rule canonicalizes unmarked suffixed traffic inside a
#:   modern client, which is what carried the boundary-pinned
#:   ``old-skill/new-core`` cell: that venv floats its bus-client, so a
#:   frozen workshop still resolves a current client;
#: * the EMIT-side rule sends a marked ``.intent``-suffixed twin frame for
#:   every canonical intent topic, from whichever process calls ``emit()``.
#:   In this suite that is the driver/core side, never the skill subprocess.
#:
#: The two live-fleet channel combos were kept under the guard on the
#: reasoning that their distro constraints pin the bus-client at 1.3.7, below
#: where #271 lands, so the receive-side rule cannot reach them. That is true
#: and it is not the whole fix: the emit-side twin fires from the dev core's
#: own client and does not care what the skill resolved, which is exactly the
#: frozen-image case it was written for. Measured at dev 1f5ee23 (T-4536),
#: stable-skill/dev-core, with every clause of the old reason still true
#: (ovos-workshop 3.4.0, ovos-bus-client 1.3.7, ovos-padatious 2.2.5a1 still
#: carrying ``_dealias_intent_name``):
#:
#:     #271 mirror present (skill-side, receive-side probe)=False
#:     #271 mirror present (driver-side, emitter-side probe)=True
#:     OVOS_BUS_EMIT_LEGACY unset -> both handler tests XPASS
#:     OVOS_BUS_EMIT_LEGACY=0     -> both handler tests XFAIL
#:
#: The kill switch is the proof: the emit-side twin is the whole of what
#: carries these cells, so the guard comes off and
#: ``test_the_channel_cells_ride_the_emitter_side_twin`` keeps the reason.
#:
#: ``old-skill/old-core-new-matchers`` keeps the guard. Its canonicalization
#: comes from an OLD core resolving a current ``ovos-padatious`` (COMBOS' own
#: comment: "pins the blame on padatious"), and that old core's own client
#: predates #271, so no twin is emitted there to rescue it.
_STILL_XFAIL_COMBOS = {"old-skill/old-core-new-matchers"}
IS_XFAIL_CELL = IS_BROKEN_CELL and COMBO in _STILL_XFAIL_COMBOS

_XFAIL_REASON = (
    f"{COMBO}: an OLD ovos-core resolving a CURRENT ovos-padatious "
    "canonicalizes at registration (the fold lives in the matcher "
    "package, not ovos-core -- see COMBOS' own probe comment above), so "
    "the suffixed-only old skill still never hears a bound handler. "
    "ovos-bus-client#271's emit-side twin does not reach this cell either: "
    "the emitting process here is the OLD core, whose own client predates "
    "#271. XPASS here means either this core pin stopped resolving that "
    "padatious vintage, or padatious changed the fold, or this cell's core "
    "started resolving a client that emits the twin — check which, then "
    "drop the marker.")


@pytest.fixture(scope="module")
def stack():
    """One bus and one skill process, shared by the read-only observations."""
    if COMBO not in COMBOS:
        pytest.fail(f"unknown BACKCOMPAT_COMBO {COMBO!r}; "
                    f"expected one of {sorted(COMBOS)}")
    server = BusServer()
    skill = None
    try:
        bus = server.client()
        # Capture registration before the skill exists, so the name the core
        # side would key its engine entry on is observed, never assumed.
        registrations = Capture(bus, "padatious:register_intent")
        skill = SkillProcess(SKILL_PYTHON, server.xdg)
        registrations.wait(30)
        yield server, bus, skill, registrations
    finally:
        if skill is not None:
            skill.stop()
        server.stop()


def _registered_name(registrations) -> str:
    names = [m.data.get("name") for m in registrations.messages
             if str(m.data.get("name", "")).startswith(f"{SKILL_ID}:")]
    assert names, ("the skill never registered an intent with the padatious "
                   "contract; nothing to dispatch")
    return names[0]


def _skill_binds_canonical_only(skill) -> bool:
    """True iff THIS combo's real skill venv already binds the canonical
    topic only -- feature-detected from the live ``bound_topics`` snapshot
    ``SkillProcess`` reports, never a version compare.

    ``ovos-workshop#500`` (released 9.3.12a1, 2026-08-13) is what makes this
    true: it drops the suffixed ``<skill_id>:<file>.intent`` registration
    AND binding entirely, so a post-#500 skill registers and binds
    ``<skill_id>:<file>`` only. Every vintage before it -- including the
    "new skill" boundary pin back when it tracked pre-#500 dev -- registers
    and binds the suffixed name (possibly alongside the canonical one, per
    #497), never canonical-only. Feature-detecting the live snapshot instead
    of comparing a version string keeps this true regardless of which exact
    workshop release a venv resolves.
    """
    return skill.bound_topics == [CANONICAL_TOPIC]


def _expected_dispatch_topic(skill) -> str:
    """The wire spelling this combo's real probes say the core will
    dispatch, post-``ovos-workshop#500``.

    THE LAW (post-#500; see module docstring's "What moved" section, which
    this supersedes for spelling purposes): the dispatch spelling is
    canonical unless BOTH probes say otherwise --

        canonical if _skill_binds_canonical_only(skill) OR core_canonicalizes()
        else suffixed

    Before #500 this reduced to "spelling tracks M alone", because every
    workshop vintage registered the suffixed name on the wire regardless of
    its own vintage -- ``_skill_binds_canonical_only`` was always False, so
    the OR left only the M-side term standing, and that partial truth is
    what ``test_dispatch_spelling_tracks_the_matcher_axis_not_the_core_axis``
    (module history) asserted. #500 changed what a NEW skill puts on the
    wire at registration -- a post-#500 skill registers canonical directly,
    so the core dispatches canonical even against an OLD (non-dealiasing)
    matcher, because there is nothing left to dealias. That is what flipped
    ``new-skill/old-core``, ``new-skill/new-core-old-matchers``, and
    ``new-skill/new-core-padatious-old-adapt-new`` red under the old
    single-axis (M-only) model: their skill sides now register canonical
    directly while their matcher side is old, and the old M-only law
    predicted suffixed.

    Both probes are real-symbol, never version compares:
    ``_skill_binds_canonical_only`` reads the live subprocess's actual
    ``bound_topics`` snapshot (S-side), ``core_canonicalizes()`` reads
    ``ovos_padatious.opm._dealias_intent_name``'s presence in the installed
    matcher package (M-side). Suffixed survives only in the one cell where
    NEITHER probe fires -- an old (pre-#500) skill against an old
    (non-dealiasing) matcher, i.e. ``old-skill/old-core`` and its
    ``*-new-matchers``/skew siblings that keep S old.
    """
    if _skill_binds_canonical_only(skill) or core_canonicalizes():
        return CANONICAL_TOPIC
    return LEGACY_TOPIC


@pytest.fixture(scope="module")
def intent_service(stack):
    """The real, per-combo ``IntentService`` from ``driver.
    make_intent_service``, with its real pipeline plugins loaded — used by
    the converse/get_response tests below to give the fixture skill real
    OVOS-CONVERSE-1 §3.1 converse eligibility through an actual dispatch
    (``driver.dispatch_utterance``), which ``self.activate()`` alone never
    produces on a core that keeps the two lists apart.

    A separate fixture (not folded into ``stack``) so the plain
    intent-dispatch tests above don't pay for it and aren't coupled to it —
    only the interactive-flow tests below ask for this.

    Skips (own reason, never the #271 marker) when this core venv predates
    the plugin-pipeline architecture ``IntentService``'s own pipeline
    loading assumes — real today only for the "stable" distro channel's
    ``ovos-core==1.3.1`` pin. See ``driver.core_has_pipeline_match_api``.

    ``driver.register_padatious_intents`` replays the fixture skill's
    already-captured real registration onto this instance's own padatious
    pipeline plugin (constructed after the skill registered, so it never
    heard the original broadcast) and blocks until it is actually trained,
    once, here — every test that asks for this fixture gets an
    already-ready matcher.
    """
    if not core_has_pipeline_match_api():
        pytest.skip(
            f"{COMBO}: this core venv predates the plugin-pipeline "
            f"architecture (pre ovos-core pipeline refactor) — "
            f"converse/get_response routing here uses a different, older "
            f"object model this suite does not adapt to yet; unrelated to "
            f"the #271 canonical-topic gap")
    _server, bus, _skill, regs = stack
    service, teardown_intent_service = make_intent_service(bus)
    register_padatious_intents(service, bus, regs)
    try:
        yield service
    finally:
        teardown_intent_service()


def test_make_intent_service_restores_session_manager_bus_on_teardown(stack):
    """``IntentService.__init__`` binds the process-global
    ``SessionManager.bus`` (via ``SessionManager.connect_to_bus``), and its
    own ``shutdown()`` never unbinds it. Left alone, this module's
    ``intent_service`` fixture would leave ``SessionManager.bus`` pointed at
    this module's already-closed client for every later test module sharing
    the same pytest process. ``driver.make_intent_service``'s returned
    ``teardown`` callable is what restores it.
    """
    if not core_has_pipeline_match_api():
        pytest.skip(
            f"{COMBO}: this core venv predates the plugin-pipeline "
            f"architecture; unrelated to what this test probes")
    from ovos_bus_client.session import SessionManager
    _server, bus, _skill, regs = stack
    prior_bus = SessionManager.bus
    service, teardown_intent_service = make_intent_service(bus)
    try:
        register_padatious_intents(service, bus, regs)
        assert SessionManager.bus is bus
    finally:
        teardown_intent_service()
    assert SessionManager.bus is prior_bus, (
        f"{COMBO}: SessionManager.bus was not restored after "
        f"make_intent_service's teardown; a later module in this process "
        f"would inherit a dead bus client")


@pytest.fixture(scope="module")
def converse_service(intent_service):
    """The real ``ConverseService`` instance ``intent_service``'s own
    pipeline loading already constructed (``ovos-converse-pipeline-plugin``
    — the exact entry point ``ovos-core`` registers ``ConverseService``
    under, see ``driver.make_intent_service``), reused rather than built a
    second time: two live ``ConverseService`` objects bound to the same bus
    would each independently react to, and re-emit, the same
    activation/converse traffic.
    """
    return intent_service.pipeline_plugins["ovos-converse-pipeline-plugin"]


def test_pins_are_the_intended_vintage(stack):
    """Fail loudly if either side is not the version this combo assumes.

    Without this, a workshop release that quietly changes what it binds would
    turn the broken cell green and be read as "the compat train landed".
    """
    _server, _bus, skill, _regs = stack
    want_suffixed_only, want_canon, _ = COMBOS[COMBO]

    suffixed_only = skill.bound_topics == [LEGACY_TOPIC]
    assert suffixed_only == want_suffixed_only, (
        f"{COMBO}: expected suffixed-only binding={want_suffixed_only}, but "
        f"the skill venv bound {skill.bound_topics}")
    if not want_suffixed_only:
        assert CANONICAL_TOPIC in skill.bound_topics
    assert core_canonicalizes() == want_canon, (
        f"{COMBO}: expected the core venv to canonicalize at registration="
        f"{want_canon}, got {core_canonicalizes()}")

    # M/adapt axis (design §2.5). T2.5 promoted this from "recorded" to
    # "asserted wherever a venv actually pins ovos-adapt-parser", which is
    # now the *-new-matchers cells and the skew sub-cells (see
    # cells.adapt_vintage). Combos that pin no adapt at all still only
    # record it -- but they assert the probe returns None, so a probe that
    # silently started answering True/False on a venv with no adapt
    # installed is a loud failure rather than an invisible one.
    adapt_probe = adapt_consumes_intent4_keywords()
    want_adapt = adapt_vintage(COMBO)
    print(f"{COMBO}: M/adapt probe "
          f"(INTENT_REGISTER_KEYWORD consumer)={adapt_probe}, cell pins "
          f"adapt={want_adapt}")
    if want_adapt is None:
        assert adapt_probe is None, (
            f"{COMBO}: this cell's venv pins no ovos-adapt-parser, but the "
            f"INTENT_REGISTER_KEYWORD probe returned {adapt_probe!r} "
            f"instead of None -- either adapt arrived as a transitive "
            f"dependency (which would make this cell's M axis a half-truth) "
            f"or the probe stopped distinguishing 'absent' from 'old'")
    else:
        # Only the REFERENCE (>=1.4.0a1) adapt vintage is reachable at all
        # -- 1.3.4a1 caps ovos-spec-tools below every core pin, so no venv
        # can install it (see cells.py / build_venvs.sh). Asserting the
        # vintage here rather than just the probe's truthiness keeps this
        # honest if that ever changes.
        assert want_adapt == REFERENCE, (
            f"{COMBO}: cells.adapt_vintage says {want_adapt!r}, but no "
            f"old-vintage ovos-adapt-parser resolves against any core pin "
            f"this suite builds -- build_venvs.sh cannot have produced this "
            f"venv")
        assert adapt_probe is True, (
            f"{COMBO}: this cell pins ovos-adapt-parser>=1.4.0a1, whose "
            f"keyword engine is supposed to consume SpecMessage."
            f"INTENT_REGISTER_KEYWORD, but the real-symbol probe returned "
            f"{adapt_probe!r}. None means adapt (or ovos-spec-tools' "
            f"INTENT_REGISTER_KEYWORD) is missing from this venv entirely; "
            f"False means the INTENT-4 boundary moved and the pin no longer "
            f"straddles it")

    # A/audio axis (design §2.6): the simulator lands in T2.3, not here.
    # The probe is wired but always returns None today; asserting that
    # keeps this file honest about not having invented the axis, and turns
    # into a loud collection-time signal if someone half-wires it without
    # also wiring a real assertion.
    audio_probe = audio_output_end_topic_probe()
    assert audio_probe is None, (
        f"{COMBO}: audio_output_end_topic_probe() returned {audio_probe!r} "
        f"instead of None -- the A axis is not backed by a real audio "
        f"simulator in this file yet (T2.3); either this was wired early "
        f"(add a real assertion here too) or the probe changed by mistake")


#: Channel cells pin the whole stack from a distro constraints file, which
#: caps ovos-bus-client too — unlike the boundary cells, where only
#: ovos-workshop is pinned and its dependency floor is left to resolve
#: whatever is current. The "frozen container still gets a modern client"
#: assumption below is therefore a boundary-cell property, not a channel-cell
#: one, and asserting it on a channel combo would just report a real fleet
#: fact (the channel's own bus-client ceiling) as if it were a broken
#: assumption.
_CHANNEL_COMBOS = {"stable-skill/dev-core", "dev-skill/stable-core",
                    "testing-skill/dev-core", "dev-skill/testing-core"}


def test_the_channel_cells_ride_the_emitter_side_twin(stack):
    """T-4536: name the rule that carries a channel cell, not the version.

    These two cells were ``xfail(strict=True)`` on the reasoning that their
    distro constraints pin the bus-client below #271, so its receive-side
    canonicalization cannot reach the skill. That is true, and it is not the
    whole of #271: the emit-side twin fires from the process that calls
    ``emit()``, which here is the dev core, and it does not care what the
    skill resolved. That is the frozen-image case the twin exists for.

    Every clause of the retired reason is still true, so a version compare
    would still predict a break. This asserts the two facts that actually
    decide it, and the suffixed dispatch the skill really hears.
    """
    if COMBO not in _BROKEN_CHANNEL_COMBOS:
        pytest.skip(f"{COMBO} is not a suffixed-only channel cell")
    _server, _bus, skill, _regs = stack

    client = skill.versions.get("ovos_bus_client", "")
    assert int(client.split(".")[0]) < 2, (
        f"{COMBO}: the channel now resolves ovos-bus-client {client}; the "
        f"receive-side rule reaches it, so this cell no longer isolates the "
        f"emit-side twin and this test's premise needs rewriting")
    assert skill.versions.get("has_reemit_hook") in (False, "False"), (
        f"{COMBO}: the skill side reports #271's receive-side hook; see above")

    assert emitter_side_has_reemit_hook(), (
        f"{COMBO}: the driver's own client carries no emit-side twin, so "
        f"nothing puts a suffixed frame on the wire for this skill. The "
        f"cell is broken again and the guard has to come back.")

    assert core_canonicalizes(), (
        f"{COMBO}: the matcher no longer folds at registration, so the "
        f"primary dispatch is already suffixed and this cell would pass "
        f"without the twin. The reason above is then wrong.")

    assert LEGACY_TOPIC in skill.bound_topics, (
        f"{COMBO}: the skill binds {skill.bound_topics}, not the suffixed "
        f"topic this cell is about")


def test_old_container_resolves_a_current_bus_client(stack):
    """The repair strategy assumes the frozen container gets a modern client.

    ``ovos-workshop``'s dependency floor is a lower bound, so even a pinned
    old workshop resolves today's ``ovos-bus-client``. If that ever stopped
    being true, only the emitter-side wire twin of ``#271`` could reach it — so the
    resolution is asserted, not assumed, and the cell documents which
    rule it exercises.

    Channel combos are exempted from the assertion (not skipped outright,
    so the version is still recorded): a distro constraints file pins
    ovos-bus-client alongside everything else, so a low client version there
    is the fleet's own ceiling, not evidence the repair design is broken. A
    real stable/testing-channel container would need a bus-client bump on top
    of a workshop bump to receive the #271 fix; that is a fleet-inventory
    finding for the maintainers, not a compat-design failure.
    """
    _server, _bus, skill, _regs = stack
    client = skill.versions.get("ovos_bus_client", "")
    assert client, f"the skill venv did not report its versions:\n{skill.log}"
    if COMBO not in _CHANNEL_COMBOS:
        assert int(client.split(".")[0]) >= 2, (
            f"the skill venv resolved ovos-bus-client {client}; the "
            f"this cell exercises #271's local canonicalization rule, which "
            f"needs a modern client in the skill process")
    elif int(client.split(".")[0]) < 2:
        print(f"{COMBO}: channel bus-client ceiling is {client} (<2), below "
              f"where #271 would land; this channel needs a bus-client bump "
              f"too, not just a workshop bump, to receive the compat fix")

    # Recorded, not asserted: this is the switch the xfail above waits for.
    # When it turns True the broken cell starts passing and strict xfail
    # converts that into the loud signal to promote the guard.
    print(f"{COMBO}: skill venv = ovos-workshop "
          f"{skill.versions.get('ovos_workshop')}, ovos-bus-client {client}, "
          f"#271 mirror present (skill-side, receive-side probe)="
          f"{skill.versions.get('has_reemit_hook')}")

    # Emitter-side probe: the twin actually fires from whichever process
    # calls emit() for the canonical dispatch, which in this suite is the
    # driver/core side, not the skill subprocess. Additive to the
    # skill-side probe above, not a replacement for it.
    print(f"{COMBO}: #271 mirror present (driver-side, emitter-side probe)="
          f"{emitter_side_has_reemit_hook()}")


def test_core_dispatches_the_topic_this_combo_expects(stack):
    """Positive control on the core half, independent of any handler.

    Proves the dispatch really went out and with which spelling, so a silent
    handler in the broken cell can only mean the handler never heard it.

    The expected spelling is ``_expected_dispatch_topic``'s two-probe law
    (post-``ovos-workshop#500``), not ``core_canonicalizes()`` alone: a
    post-#500 skill registers the canonical name directly, so the core
    dispatches canonical even against an old, non-dealiasing matcher --
    single-axis M-only reasoning under-predicts suffixed on exactly the
    cells #500 flipped (``new-skill/old-core`` and its ``*-old-matchers``/
    skew siblings).
    """
    _server, bus, skill, regs = stack
    topic = dispatch_topic_for(_registered_name(regs))
    want = _expected_dispatch_topic(skill)
    assert topic == want

    seen = Capture(bus, topic)
    try:
        dispatch(bus, topic, food="tacos")
        assert seen.wait(), f"the dispatch on {topic!r} never reached the bus"
    finally:
        seen.close()


def test_the_handler_binding_matches_the_probed_dispatch_topic(stack):
    """Derived from the real probes, not the ``COMBOS`` table's static
    "fires" column: whether the topic this cell's core will actually
    dispatch (``dispatch_topic_for``, itself probe-derived) is one the
    skill actually bound (``skill.bound_topics``, probed from the live
    subprocess).

    This is the T2.2 item 5 truth-fix, UPDATED post-``ovos-workshop#500``
    (landed 2026-08-13, PyPI alpha 9.3.12a1): the original prediction here
    was that #500 landing would flip ``reaches`` to False on
    ``new-skill/old-core``, because it assumed ``dispatch_topic_for`` for an
    old core would keep returning the suffixed name while the post-#500
    skill's ``bound_topics`` dropped it. That did NOT happen --
    ``dispatch_topic_for`` derives its topic from the name the skill
    subprocess REALLY registered on the wire (``_registered_name``), and a
    post-#500 skill registers canonical directly, so an old, non-dealiasing
    core dispatches canonical too (nothing left to dealias) and the
    canonical-only ``bound_topics`` still contains it. ``reaches`` stayed
    True and COMBOS' ``fires=True`` for this cell is still correct -- what
    #500 actually broke was the SPELLING single-axis tests assumed
    (``test_core_dispatches_the_topic_this_combo_expects`` and
    ``test_dispatch_spelling_tracks_registration_and_matcher_not_core``),
    not this test's reachability claim. Kept as a still-live truth-fix
    pattern: if a future change ever does desync ``dispatch_topic_for``
    from ``skill.bound_topics``, this is still the assertion that catches
    it and COMBOS' ``fires``/``IS_BROKEN_CELL`` would be what needs updating.
    """
    _server, _bus, skill, regs = stack
    topic = dispatch_topic_for(_registered_name(regs))
    reaches = topic in skill.bound_topics
    _want_suffixed_only, _want_canon, want_fires = COMBOS[COMBO]
    assert reaches == want_fires, (
        f"{COMBO}: COMBOS says fires={want_fires}, but the probe-derived "
        f"check says {reaches} (dispatch topic {topic!r}, skill bound "
        f"{skill.bound_topics}). If ovos-workshop#500 landed (removing the "
        f"suffixed binding) or the padatious fold changed, the COMBOS "
        f"entry for {COMBO!r} is stale and must be updated to match -- see "
        f"this test's docstring, the #500 hazard it names.")


# ---------------------------------------------------------------------------
# Matcher axis (M): scenario 1 (registration/dispatch), design §2.4 row 1
# ---------------------------------------------------------------------------
#
# T2.5. These live in this file rather than a new one on purpose: they are
# scenario-1 tests, they need the SAME module-scoped `stack` fixture (one bus,
# one skill subprocess) the other scenario-1 tests already share, and a second
# file would either duplicate that fixture -- doubling the subprocess cost of
# every cell -- or import it across modules for no gain. The M axis is a new
# column in an existing scenario, not a new scenario.


def _cell_or_skip() -> str:
    """This cell's 4-tuple id, or skip if the combo has none.

    Channel combos deliberately live outside the 4-tuple space (design §2.5):
    they pin a whole stack from a live distro constraints file, so there is no
    per-axis vintage to check a probe against. Skipping with that reason is
    honest; asserting an axis they do not have would not be.
    """
    cell = resolve_cell(COMBO)
    if cell is None:
        pytest.skip(
            f"{COMBO}: channel-tier combo, not part of the 4-tuple axis "
            f"space (design §2.5) -- no M vintage to check a probe against")
    return cell


@pytest.mark.axes("S", "C", "M")
def test_dispatch_spelling_tracks_registration_and_matcher_not_core(stack):
    """The dispatch spelling is decided by the SKILL's registered name (S,
    via ``_skill_binds_canonical_only``'s live probe) and the MATCHER
    vintage (M), never by the ovos-core vintage (C) alone.

    POST-#500 LAW (supersedes this test's original single-axis claim; see
    ``_expected_dispatch_topic``'s docstring for the full derivation):
    canonical if the skill registers canonical OR the matcher dealiases,
    suffixed only when BOTH are old. Before ``ovos-workshop#500`` (released
    9.3.12a1, 2026-08-13) this test asserted "spelling tracks M alone" --
    true only as a special case, because every pre-#500 workshop vintage put
    the suffixed name on the wire at registration regardless of its own S
    vintage, so the S-side term in the OR was always False and M was the
    only axis left standing. #500 broke that premise: a post-#500 skill
    registers canonical directly, so the wire is canonical even against an
    OLD, non-dealiasing matcher -- exactly the case the old M-only assertion
    got wrong on ``new-skill/old-core`` and its ``*-old-matchers``/skew
    siblings (dev CI run 31746623405: all three went red the day #500's
    PyPI alphas resolved into a boundary venv).

    This is still the assertion the M axis exists to make -- until T2.5 no
    cell could show M independently of C, because every core venv welded
    its padatious pin to its ovos-core pin. The four ``*-matchers`` cells
    break that weld (M != C on them), so a mutant that sourced the spelling
    from ovos-core instead of from the matcher plugin still fails here.

    All probes are real-symbol, never read off the design doc:
    ``core_canonicalizes()`` reads ``ovos_padatious.opm._dealias_intent_name``
    out of the live matcher venv, ``_skill_binds_canonical_only`` reads the
    live skill subprocess's actual ``bound_topics`` snapshot, and
    ``dispatch_topic_for`` derives the topic from the name the skill
    subprocess REALLY registered on the wire.

    Observed when the M venvs were first built (recorded so a future drift
    reads as drift): ovos-core 2.6.3a1 + ovos-padatious 2.0.0a1 does NOT
    canonicalize, ovos-core 2.5.5a2 + ovos-padatious 2.0.1a2 DOES.
    """
    cell = _cell_or_skip()
    _server, _bus, skill, regs = stack
    values = axis_values(cell)
    m_is_new = values["M"] == REFERENCE
    s_registers_canonical = _skill_binds_canonical_only(skill)

    assert core_canonicalizes() is m_is_new, (
        f"{COMBO} (cell {cell}): the registration-time fold is a property of "
        f"the MATCHER package, so it must follow this cell's M axis "
        f"({values['M']}), but core_canonicalizes() returned "
        f"{core_canonicalizes()}. C is {values['C']} here -- if the probe "
        f"followed C instead, the fold does not live where this matrix says "
        f"it does and the M axis is mislabelled.")

    topic = dispatch_topic_for(_registered_name(regs))
    want = CANONICAL_TOPIC if (s_registers_canonical or m_is_new) else LEGACY_TOPIC
    assert topic == want, (
        f"{COMBO} (cell {cell}): S registers canonical={s_registers_canonical}, "
        f"M={values['M']} (canonicalizes={m_is_new}) so the dispatch topic "
        f"must be {want!r} (canonical unless BOTH are old), got {topic!r}")

    if values["C"] != values["M"] and not s_registers_canonical:
        # The falsifying case for the M-vs-C claim, restricted to cells
        # where S does not already force canonical on its own (S=old, so the
        # OR's S-side term is False and only the M-vs-C comparison is being
        # exercised here) -- spelled out separately so the failure message
        # names the mutation it caught rather than leaving a reader to work
        # out why an M!=C cell matters.
        c_would_want = CANONICAL_TOPIC if values["C"] == REFERENCE else LEGACY_TOPIC
        assert topic != c_would_want, (
            f"{COMBO} (cell {cell}): M={values['M']} but C={values['C']}, "
            f"and the dispatch topic came out as {topic!r} -- exactly what "
            f"the CORE vintage would predict, not what the MATCHER vintage "
            f"predicts. Either ovos-core stopped forwarding "
            f"match.match_type verbatim, or the fold moved out of "
            f"ovos-padatious into ovos-core. Both would make M and C the "
            f"same axis again.")


@pytest.mark.axes("S", "C", "M")
def test_matcher_skew_leaves_the_dispatch_spelling_to_padatious(stack):
    """design §2.2's skew sub-cell contract: with the two matcher plugins at
    OPPOSITE vintages, registration/dispatch spelling follows ovos-padatious
    and is untouched by ovos-adapt-parser.

    Only the padatious-old/adapt-new direction exists -- the inverse does not
    resolve against any core pin this suite builds (see ``cells.py``'s skew
    note for uv's verbatim refusal), so it is not built and not claimed.

    What this pins that the test above does not: the two probes are
    independent. A mutant that made ``core_canonicalizes()`` answer from the
    ADAPT package (or from "any modern matcher is installed") would read True
    here -- adapt is at its new vintage -- while padatious is old and the
    wire really is suffixed, so this fails.

    POST-#500: "the dispatch must still be suffixed" is only true on the
    ``old-skill`` half of this skew pair. This test runs against BOTH
    directions in ``MATCHER_SKEW`` (``old-skill/...`` and
    ``new-skill/...-padatious-old-adapt-new``), and a post-#500 new skill
    registers canonical directly regardless of adapt or padatious vintage --
    ``new-skill/new-core-padatious-old-adapt-new`` is one of the three cells
    dev CI run 31746623405 flipped red. The expected spelling here is
    therefore ``_expected_dispatch_topic``'s two-probe law (S OR M), same as
    every other cell in this module -- adapt still proven inert on top of
    that, via the unconditional ``core_canonicalizes() is False`` assertion
    below (adapt cannot be why M reads True, because M reads False here on
    both skew directions).
    """
    if COMBO not in MATCHER_SKEW:
        pytest.skip(f"{COMBO} is not a matcher-skew sub-cell "
                    f"(design §2.2); nothing skewed to observe")
    _server, _bus, skill, regs = stack

    assert adapt_consumes_intent4_keywords() is True, (
        f"{COMBO}: a skew sub-cell must have the NEW ovos-adapt-parser "
        f"installed for the skew to exist at all")
    assert core_canonicalizes() is False, (
        f"{COMBO}: a skew sub-cell pins ovos-padatious==2.0.0a1, which "
        f"predates the registration-time fold, so core_canonicalizes() must "
        f"be False. It returned True -- the skew is not actually skewed, or "
        f"the probe is reading the wrong package.")
    topic = dispatch_topic_for(_registered_name(regs))
    want = _expected_dispatch_topic(skill)
    assert topic == want, (
        f"{COMBO}: with a NEW adapt and an OLD padatious, M contributes "
        f"nothing (core_canonicalizes() is False, asserted above); the "
        f"dispatch topic must be {want!r} -- suffixed for the old-skill "
        f"direction, canonical for the post-#500 new-skill direction (its "
        f"own registration already forces canonical) -- got {topic!r}. If "
        f"this diverges from {want!r} for a reason other than S, the adapt "
        f"vintage is changing the padatious dispatch spelling, which design "
        f"§2.2 says it cannot")


@pytest.mark.xfail(condition=IS_XFAIL_CELL, strict=True, reason=_XFAIL_REASON)
@pytest.mark.axes("S", "C", "M")
def test_the_skill_handler_runs(stack):
    """The contract: a canonical dispatch must reach the skill's handler.

    Emitted exactly the way ``IntentService._dispatch_match`` does — the
    matched topic, forwarded with the utterance data — and observed through
    the marker the skill emits from inside the handler.
    """
    _server, bus, skill, regs = stack
    topic = dispatch_topic_for(_registered_name(regs))

    token = uuid.uuid4().hex
    handled = Capture(bus, "backcompat.skill.handled", token=token)
    spoken = Capture(bus, "speak")
    try:
        bus.emit(Message(topic, {"food": "tacos", "token": token},
                         {"session": {"session_id": "backcompat"}}))
        assert handled.wait(), (
            f"{COMBO}: dispatched {topic!r} but the skill handler never ran.\n"
            f"the skill venv bound: {skill.bound_topics}\n"
            f"skill process log:\n{skill.log}")
        assert handled.messages[0].data["topic"] in (topic, LEGACY_TOPIC)
        assert handled.messages[0].data["data"]["food"] == "tacos"
        # ovos-core on the stable/testing channels is old enough (<=2.1.x)
        # that its dialog/TTS plumbing around a bare ``self.speak()`` differs
        # from what this minimal harness sets up for the "new" core checkout,
        # independently of the intent-topic aliasing this suite exists to
        # test. The handler firing (asserted above) is the compat-relevant
        # fact; whether it also spoke is a realism check that only applies
        # where the core side is current.
        if "-core" not in COMBO or not COMBO.endswith(("stable-core",
                                                        "testing-core")):
            assert spoken.wait(), "the handler ran but never spoke"
    finally:
        handled.close()
        spoken.close()


@pytest.mark.xfail(condition=IS_XFAIL_CELL, strict=True, reason=_XFAIL_REASON)
@pytest.mark.axes("S", "C", "M")
def test_the_handler_runs_exactly_once(stack):
    """A skill bound to both spellings must not answer twice.

    ``new skill/new core`` is where this bites: the skill binds the canonical
    and the suffixed topic, so once the compat mirror of ``#271`` is live the
    same dispatch could reach the same handler down two paths. One utterance,
    one answer.
    """
    _server, bus, skill, regs = stack
    topic = dispatch_topic_for(_registered_name(regs))

    token = uuid.uuid4().hex
    handled = Capture(bus, "backcompat.skill.handled", token=token)
    try:
        bus.emit(Message(topic, {"food": "burritos", "token": token},
                         {"session": {"session_id": "backcompat-once"}}))
        assert handled.wait(), f"{COMBO}: handler never ran for {topic!r}"
        # Keep listening past the first hit for a duplicate, but exit the moment
        # a second dispatch lands: a real double-fire fails fast instead of
        # sleeping out a fixed window, and only the passing case waits the full
        # DUPLICATE_WINDOW deadline (a documented upper bound on how late a
        # duplicate could arrive over the real bus).
        DUPLICATE_WINDOW = 3.0
        handled.wait_for_count(2, timeout=DUPLICATE_WINDOW)
        assert len(handled.messages) == 1, (
            f"{COMBO}: one dispatch on {topic!r} produced "
            f"{len(handled.messages)} handler runs "
            f"(skill bound {skill.bound_topics})")
    finally:
        handled.close()


# ---------------------------------------------------------------------------
# T2.8: RULE 2 (receive-side canonicalization) dispatch cells
# ---------------------------------------------------------------------------
#
# HANDOFF.md's T2.8 backlog items 2-3. The four boundary cells above prove
# RULE 1 (the ovos-bus-client#271 legacy-suffixed TWIN emitted alongside a
# canonical dispatch) via ``test_the_skill_handler_runs`` /
# ``test_kill_switch_disables_the_compat_mirror`` -- but nothing else in this
# file proves RULE 2 (a client that RECEIVES a raw, unmarked suffixed frame
# and canonicalizes it LOCALLY for a listener bound only to the canonical
# spelling), even though ``new-skill/old-core`` looks at first glance like it
# should: on that combo the core does not canonicalize
# (``core_canonicalizes()`` is False), so the topic it actually dispatches is
# already the SUFFIXED name padatious registered under -- the skill's own
# suffixed binding catches it directly, and RULE 2 never has to fire.
#
# ovos-workshop#500 (merged, PyPI alphas 9.3.11a2/9.3.12a1 carry it) is what
# makes a real skill canonical-only. Cell A below runs against a REAL
# ``SkillProcess`` for any combo whose skill venv already resolves one of
# those alphas -- feature-detected live via ``skill.bound_topics``
# (``_skill_binds_canonical_only``), never a version compare -- and skips
# with its own reason on a combo whose skill venv predates the fix, where
# RULE 2 has nothing to prove (the skill's own suffixed binding already
# catches a raw suffixed dispatch regardless of RULE 2).
#
# Cell B still uses a shadow bus client, the same pattern the A-axis's
# Layer 2 tests use (see ``test_spec_only_audio_output_end_reaches_a_
# legacy_listener_via_translator_bridge`` above) for "what a receiving
# process's own client would locally deliver": ``SkillProcess`` has no
# ``modernize`` knob to thread through (only ``BusServer.client()`` does),
# so there is no way to build a real canonical-only skill container with
# RULE 2 turned OFF -- promoting Cell B to a real SkillProcess the way Cell
# A was promoted is a genuine missing-cell follow-up (adding a
# ``modernize`` kwarg to ``SkillProcess.__init__``, threaded into
# ``skill_process.py``'s own client construction), not done here.
#
# Cell A takes the module ``stack`` fixture (a real skill/bus pair, one per
# combo); Cell B does not -- no skill subprocess is needed to prove a
# receive-side bus-client rule with a shadow client, so it runs once per
# venv pair the suite is invoked with, independent of
# ``BACKCOMPAT_COMBO``, guarded only by ``_require_rule2_hook`` (below) on
# whether this core venv's ovos-bus-client carries #271's RULE 2 hook at
# all.

def _require_rule2_hook() -> None:
    """Skip with an honest, own reason on a core venv whose ovos-bus-client
    predates #271 (RULE 2's ``_modernize_intent_topic`` symbol). The
    "old-core" boundary pin and both distro channel pins are all older than
    ovos-bus-client 2.8.0a1 (the release RULE 2 landed in, per
    ``skill_process.py``'s own ``has_reemit_hook`` comment) -- this is a
    real capability gate, not the IS_BROKEN_CELL/#271 xfail marker, which is
    about something else entirely (the suffixed-vs-canonical dispatch gap).
    """
    from ovos_bus_client.client import MessageBusClient
    if not hasattr(MessageBusClient, "_modernize_intent_topic"):
        pytest.skip(
            "this core venv's ovos-bus-client predates #271's RULE 2 "
            "(_modernize_intent_topic) -- unrelated to the IS_BROKEN_CELL "
            "suffixed/canonical dispatch gap this module otherwise tests")


@pytest.mark.skipif(CORE_IS_NEW is None,
                    reason=f"{COMBO!r}: not a recognized combo, no core "
                           "vintage to check the hook against")
def test_new_core_combos_carry_the_rule2_hook():
    """Asserts ``MessageBusClient._modernize_intent_topic`` is present on a
    NEW-core combo, the symbol every RULE 2 test above skips without via
    ``_require_rule2_hook``.

    The hook is imported straight from this pytest process's own installed
    ``ovos-bus-client`` (``_require_rule2_hook``'s own docstring: "a core
    venv whose ovos-bus-client predates #271"), and this suite always runs
    under the core-side venv's pytest binary -- so the vintage that decides
    whether the symbol exists is C, not S, regardless of which venv the
    skill subprocess itself resolves. ``_require_rule2_hook`` only ever
    skips; nothing else in this module asserts the hook is actually there,
    so a refactor that renamed or dropped ``_modernize_intent_topic`` would
    make every RULE 2 cell silently skip instead of failing loud.
    """
    if not CORE_IS_NEW:
        pytest.skip(f"{COMBO}: old-core combo, this pytest process's own "
                    "ovos-bus-client predates #271 -- RULE 2 has nothing to "
                    "prove here, see _require_rule2_hook")
    from ovos_bus_client.client import MessageBusClient
    assert hasattr(MessageBusClient, "_modernize_intent_topic"), (
        f"{COMBO}: MessageBusClient has no _modernize_intent_topic hook on "
        "a NEW-core combo -- every RULE 2 cell would silently skip instead "
        "of exercising the canonicalization it exists to test")


def test_rule2_canonicalizes_a_raw_suffixed_dispatch_for_a_canonical_only_listener(stack):
    """T2.8 Cell A: a raw ``<skill_id>:food.order.intent`` frame, with NO
    RULE 1 twin marker, reaches a REAL canonical-only skill's handler
    exactly once.

    Promoted to a real ``SkillProcess`` (adversarial-review follow-up on an
    earlier revision that used a shadow bus client, before a canonical-only
    skill venv existed to run this against): ovos-workshop#500 shipped
    canonical-only binding and PyPI alphas carrying it exist
    (9.3.11a2/9.3.12a1) -- ``build_venvs.sh``'s ``venv_skill_new`` (tracks
    ``ovos-workshop @ dev``) resolves one of them as of this revision,
    verified directly: ``skill.bound_topics == ['<skill_id>:food.order']``,
    no suffixed binding at all.

    Feature-detected via ``_skill_binds_canonical_only`` (live
    introspection of THIS combo's real skill, never a version compare): a
    combo whose skill venv still binds both spellings (every vintage
    pre-#500) has nothing for RULE 2 to prove here -- its own suffixed
    binding already catches a raw suffixed dispatch directly, with or
    without RULE 2 -- so it skips with its own reason, not the
    IS_BROKEN_CELL/#271 marker. ``test_rule2_kill_switch_...`` below still
    uses a shadow bus client: ``SkillProcess`` has no ``modernize`` knob to
    thread through (only ``BusServer.client()`` does), so Cell B cannot yet
    be promoted the same way -- noted as the missing-cell follow-up in the
    section comment above.

    "Raw" and "no marker" both matter: ``bus.emit()`` only twins a message
    whose topic is ALREADY canonical (``_send_legacy_intent_twin`` no-ops
    when ``legacy_intent_topic(message.msg_type) == message.msg_type``,
    i.e. the message is already suffixed) -- so emitting ``LEGACY_TOPIC``
    directly here can never accidentally exercise RULE 1's marked twin path
    instead of RULE 2's raw-frame path. Verified directly against the
    installed ``ovos_bus_client.client.client`` source, not assumed.

    Mutation-proof both ways: dropping the raw-suffix emit (sending
    ``CANONICAL_TOPIC`` directly instead) would starve RULE 2 of anything to
    canonicalize, and the exactly-once assertion below catches a mutant that
    made RULE 2 double-deliver (e.g. by not checking ``is_twin`` before
    modernizing).
    """
    _require_rule2_hook()
    _server, bus, skill, _regs = stack
    if not _skill_binds_canonical_only(skill):
        pytest.skip(
            f"{COMBO}: this skill venv (ovos-workshop "
            f"{skill.versions.get('ovos_workshop')}) binds "
            f"{skill.bound_topics!r} -- not canonical-only, so a raw "
            f"suffixed dispatch reaches it through its own suffixed "
            f"binding regardless of RULE 2; nothing to prove on this combo "
            f"until its skill venv resolves ovos-workshop#500")

    token = uuid.uuid4().hex
    handled = Capture(bus, "backcompat.skill.handled", token=token)
    try:
        bus.emit(Message(LEGACY_TOPIC, {"food": "tacos", "token": token},
                         {"session": {"session_id": "backcompat-rule2"}}))
        assert handled.wait(), (
            f"{COMBO}: a raw {LEGACY_TOPIC!r} frame (no RULE 1 twin "
            f"marker) never reached the canonical-only skill's handler -- "
            f"RULE 2's receive-side canonicalization did not fire "
            f"(skill bound {skill.bound_topics})")
        # exactly-once: give a duplicate a real window to show up rather
        # than trusting the first hit, same discipline as
        # test_the_handler_runs_exactly_once above.
        handled.wait_for_count(2, timeout=3.0)
        assert len(handled.messages) == 1, (
            f"{COMBO}: one raw suffixed frame produced "
            f"{len(handled.messages)} handler runs -- RULE 2 double-fired")
    finally:
        handled.close()


def test_rule2_kill_switch_silences_the_canonical_only_listener():
    """T2.8 Cell B: RULE 2's negative control, with its positive control
    inline so the silent assertion below can never pass for the wrong
    reason (design instruction: an expected-silent assertion needs a
    same-test positive control to be mutation-proof).

    Two shadow clients, same shape as ``test_rule2_canonicalizes_a_raw_
    suffixed_dispatch_for_a_canonical_only_listener`` above: one with
    ``modernize=True`` (must fire -- proves the harness/emission itself is
    not what is broken), one with ``modernize=False`` (must NOT fire --
    ``OVOS_BUS_MODERNIZE`` is load-bearing for RULE 2, per ovos-workshop#500's
    own "Deployment note": "a canonical-only skill hearing an old core's
    suffixed dispatch depends entirely on bus-client 2.8.0a1's receive-side
    modernization... there is no fallback path once the skill-layer dual
    binding is gone").
    """
    _require_rule2_hook()
    server = BusServer()
    try:
        emitter = server.client()
        on_shadow = server.client(modernize=True)
        off_shadow = server.client(modernize=False)
        try:
            assert on_shadow._translator.modernize is True
            assert off_shadow._translator.modernize is False, (
                "server.client(modernize=False) did not bring the shadow "
                "client's translator up with modernize=False -- the kill "
                "switch is not actually wired to this client")

            # positive control: same dispatch, modernize on, must fire.
            on_token = uuid.uuid4().hex
            on_seen = Capture(on_shadow, CANONICAL_TOPIC, token=on_token)
            try:
                emitter.emit(Message(LEGACY_TOPIC,
                                     {"food": "tacos", "token": on_token},
                                     {"session": {"session_id":
                                                  "backcompat-rule2-on"}}))
                assert on_seen.wait(), (
                    "positive control failed: with modernize=True the "
                    "canonical-only listener never heard the raw suffixed "
                    "frame -- the kill-switch test below would prove "
                    "nothing, since the mechanism it is supposed to "
                    "silence never fires in the first place")
            finally:
                on_seen.close()

            # negative control: same shape, modernize off, must stay silent.
            off_token = uuid.uuid4().hex
            # Validated-delivery control (adversarial-review finding on
            # cf22ba4): without proof that off_shadow actually received the
            # raw frame AT ALL, "the canonical listener stayed silent" is
            # indistinguishable from "off_shadow never got anything" -- a
            # mutant that points off_shadow at a DIFFERENT BusServer (or
            # otherwise breaks its wiring) would pass this test for the
            # wrong reason. Capture the RAW suffixed topic on off_shadow
            # too and require it to arrive before trusting the silent
            # canonical-topic assertion below.
            off_raw = Capture(off_shadow, LEGACY_TOPIC, token=off_token)
            off_seen = Capture(off_shadow, CANONICAL_TOPIC, token=off_token)
            try:
                emitter.emit(Message(LEGACY_TOPIC,
                                     {"food": "tacos", "token": off_token},
                                     {"session": {"session_id":
                                                  "backcompat-rule2-off"}}))
                assert off_raw.wait(), (
                    "off_shadow never got the raw frame -- the silent "
                    "canonical-topic assertion below would prove nothing "
                    "(indistinguishable from a broken/misdirected shadow "
                    "client), see this test's validated-delivery control")
                assert not off_seen.wait(5), (
                    "the canonical-only listener heard a raw suffixed "
                    "frame with OVOS_BUS_MODERNIZE=false -- RULE 2 fired "
                    "with the kill switch off, so the flag is not actually "
                    "load-bearing")
            finally:
                off_raw.close()
                off_seen.close()
        finally:
            emitter.close()
            on_shadow.close()
            off_shadow.close()
    finally:
        server.stop()


# ---------------------------------------------------------------------------
# T2.8: enable/disable-intent round trip (S x C scenario)
# ---------------------------------------------------------------------------
#
# HANDOFF.md's T2.8 backlog item 4. ``mycroft.skill.disable_intent`` /
# ``mycroft.skill.enable_intent`` take an ``intent_name`` payload that can be
# spelled either way -- the padatious-file-derived bare name
# (``food.order.intent``, this suite's stand-in for the backlog note's
# ``time.intent``) or the canonical bare name (``food.order`` / ``time``).
#
# ovos-workshop#500 (MERGED upstream -- ``gh pr view 500 --repo
# OpenVoiceOS/ovos-workshop`` -> ``mergedAt`` is now set, head ``eb68a6e``)
# changes what ``register_intent_file`` stores AND what
# ``disable_intent``/``enable_intent`` look up, together, in the same
# commit: pre-#500, ``register_intent_file`` stores the bare FILE-derived
# name (``food.order.intent``) and neither disable nor enable canonicalizes
# the author-supplied spelling before the lookup, so only the suffixed
# spelling ever matches; post-#500, registration itself stores the
# CANONICAL bare name (``food.order``) and both disable/enable canonicalize
# the author-supplied name first, so EITHER spelling matches.
#
# This is deliberately NOT gated on a version string or a
# merged/unmerged/released calendar (the harness's own #30 pattern,
# ``core_canonicalizes()``/``core_has_pipeline_match_api()`` above): whether
# the skill venv's ``ovos-workshop`` carries the fix is read straight off
# the live registry state every test here already captures via
# ``report_intent_state`` -- ``CANONICAL_NAME`` (fix present) vs
# ``INTENT_FILE`` (fix absent) is exactly the bare name
# ``register_intent_file`` itself stored, a real runtime observation, not an
# assumption. Verified against both directions with a real venv:
# ``build_venvs.sh``'s ``venv_skill_old`` (ovos-workshop==9.3.1a2, pre-#500)
# reports the bare FILE-derived name and hits the xfail branch; a freshly
# rebuilt ``venv_skill_new`` (tracks ``ovos-workshop @ dev``, resolved
# ovos-workshop==9.3.12a1, a PyPI alpha published after #500 merged) reports
# the CANONICAL bare name and genuinely PASSES the "fix present" branch
# below with no marker at all. ``test_cells.py`` additionally covers the
# probe's decision logic in isolation (no venv, no bus --
# ``test_disable_enable_probe_flips_xfail_to_pass_once_the_registry_key_is_
# canonical`` and its siblings) as a fast regression guard on top of the
# real end-to-end venv run, not in place of it.
#
# State is read through ``report_intent_state`` (a dedicated trigger/done
# round trip skill_process.py answers -- see its module docstring) rather
# than by re-dispatching and checking whether the handler ran: on
# ovos-workshop==9.3.1a2 (old-skill), ``disable_intent`` computes the
# skill-id-PREFIXED name and calls ``IntentServiceInterface.remove_intent``
# with it, but that vintage's ``remove_intent`` checks
# ``intent_name in self.intent_names`` with NO prefix stripping (verified
# directly against the installed 9.3.1a2 source) -- the prefixed name it is
# given never matches the bare names ``intent_names`` holds, so the call is
# a silent no-op and NOTHING about the skill's real dispatch behavior
# changes. A raw-dispatch probe would misread that no-op as "still enabled"
# and never distinguish it from a real disable; the registry state read here
# is what ``disable_intent`` itself actually mutates (or fails to), so it is
# the direct, vintage-honest signal.

#: Bare (no ``<skill_id>:`` prefix) intent names -- what
#: ``IntentServiceInterface.registered_intents``/``.detached_intents`` key
#: on, derived from the module's own topic constants so a rename of either
#: never lets these two drift out of sync with what the skill actually
#: registers. Which ONE of these two is the live registry key is itself the
#: #500 probe -- see the section comment above.
INTENT_FILE = LEGACY_TOPIC[len(f"{SKILL_ID}:"):]
CANONICAL_NAME = CANONICAL_TOPIC[len(f"{SKILL_ID}:"):]


def _assert_registered(state: dict, bare_name: str, combo: str, when: str) -> None:
    assert bare_name in state["registered"], (
        f"{combo}: expected {bare_name!r} to be registered {when}, got "
        f"registered={state['registered']} detached={state['detached']}")
    assert bare_name not in state["detached"], (
        f"{combo}: {bare_name!r} is in BOTH registered and detached {when} "
        f"-- inconsistent IntentServiceInterface bookkeeping "
        f"({state!r})")


def _assert_detached(state: dict, bare_name: str, combo: str, when: str) -> None:
    assert bare_name in state["detached"], (
        f"{combo}: expected {bare_name!r} to be detached {when}, got "
        f"registered={state['registered']} detached={state['detached']}")
    assert bare_name not in state["registered"], (
        f"{combo}: {bare_name!r} is in BOTH registered and detached {when} "
        f"-- inconsistent IntentServiceInterface bookkeeping "
        f"({state!r})")


def _live_registry_bare_name(before: dict, combo: str) -> str:
    """Which bare name THIS venv's ``register_intent_file`` really stored --
    the #500 probe. Exactly one of the two must be present; anything else
    means neither this section's assumption (every vintage stores one of
    these two bare forms) nor the registry read itself can be trusted, and
    failing loudly here is better than a downstream assertion whose failure
    message would not point at the real cause.
    """
    canonical_present = CANONICAL_NAME in before["registered"]
    suffixed_present = INTENT_FILE in before["registered"]
    assert canonical_present != suffixed_present, (
        f"{combo}: expected EXACTLY ONE of {CANONICAL_NAME!r} (post-#500 "
        f"registry key) or {INTENT_FILE!r} (pre-#500 registry key) in "
        f"registered={before['registered']!r} -- the #500 probe's own "
        f"assumption is wrong for this vintage, not just this test's setup")
    return CANONICAL_NAME if canonical_present else INTENT_FILE


@pytest.mark.axes("S")
def test_disable_then_enable_intent_round_trips_the_suffixed_spelling(stack):
    """T2.8 Cell C, suffixed leg: ``mycroft.skill.disable_intent`` then
    ``mycroft.skill.enable_intent``, both spelled ``food.order.intent`` (the
    backlog note's ``time.intent`` stand-in), must move the intent
    registered -> detached -> registered again.

    This is the leg the backlog note says "must pass everywhere", and
    ``bare_name`` below is probe-derived (see the section comment above) so
    "everywhere" really does include a post-#500 venv, where the registry
    key itself has moved to the canonical bare name but disable/enable's own
    canonicalization still makes the suffixed SPELLING match it.

    old-skill is a narrower case: verified directly against the installed
    9.3.1a2 source, its own ``remove_intent`` never actually matches a
    skill-id-prefixed name (no prefix stripping), so its ``disable_intent``
    is ALWAYS a no-op regardless of spelling. That is not this scenario's
    gap (T2.8 backlog item 4 is about the enable/disable SPELLING mismatch,
    not about old-skill's prefix handling), so it is recorded, not asserted
    strictly, via the ``still_registered_after_disable`` flag below rather
    than a second silent xfail marker layered onto an already-narrow cell.
    """
    _cell_or_skip()
    _server, bus, _skill, _regs = stack
    combo = COMBO

    before = report_intent_state(bus)
    bare_name = _live_registry_bare_name(before, combo)

    bus.emit(Message("mycroft.skill.disable_intent", {"intent_name": INTENT_FILE}))
    after_disable = wait_for_intent_state(bus, bare_name, want_registered=False)
    still_registered_after_disable = bare_name in after_disable["registered"]
    print(f"{combo}: registry key={bare_name!r} (#500 "
          f"{'present' if bare_name == CANONICAL_NAME else 'absent'}); "
          f"after disable_intent({INTENT_FILE!r}), still "
          f"registered={still_registered_after_disable} "
          f"(old-skill's remove_intent is a known no-op on a "
          f"skill-id-prefixed name -- see this test's docstring)")
    if not still_registered_after_disable:
        _assert_detached(after_disable, bare_name, combo, "after disable_intent")

    bus.emit(Message("mycroft.skill.enable_intent", {"intent_name": INTENT_FILE}))
    after_enable = wait_for_intent_state(bus, bare_name, want_registered=True)
    _assert_registered(after_enable, bare_name, combo,
                       "after the disable/enable round trip")


@pytest.mark.axes("S")
def test_disable_then_enable_intent_round_trips_the_canonical_spelling(request, stack):
    """T2.8 Cell C, canonical leg: same round trip as the suffixed-spelling
    test above, but both calls are spelled ``food.order`` (no ``.intent``) --
    the modern, author-facing name the backlog note's ``time``/``time.intent``
    example is about.

    Probe-derived xfail (harness #30 pattern), not a version compare: this
    venv's live registry key (``_live_registry_bare_name``, same probe the
    suffixed-leg test above uses) says whether ovos-workshop#500's
    canonicalize-before-lookup fix is present. When it is absent the
    canonical spelling matches nothing -- a real, verified-red failure (this
    marker's own reason string was checked by running the assertions below
    with no xfail marker at all and confirming a genuine ``AssertionError``,
    not assumed) -- so the marker is added dynamically, ``strict=True``, only
    for that case. When the probe says the fix IS present, no marker is
    added at all: this test must then genuinely PASS, and a real failure
    here would not be silently swallowed by a stale calendar-based marker
    the way a static ``@pytest.mark.xfail`` would have as soon as any S
    vintage's ovos-workshop resolved #500's fix -- exactly the bug this
    dynamic version replaces (see PR discussion: #500 merged upstream while
    the static version of this marker was still in flight).
    """
    _cell_or_skip()
    _server, bus, _skill, _regs = stack
    combo = COMBO

    before = report_intent_state(bus)
    bare_name = _live_registry_bare_name(before, combo)
    fix_present = bare_name == CANONICAL_NAME
    print(f"{combo}: #500 probe -- registry key={bare_name!r}, "
          f"fix_present={fix_present}")
    if not fix_present:
        request.node.add_marker(pytest.mark.xfail(strict=True, reason=(
            f"{combo}: probe-derived (not a version compare) -- this "
            f"venv's register_intent_file stored the bare name under "
            f"{INTENT_FILE!r} (pre-#500 shape), not the canonical "
            f"{CANONICAL_NAME!r} ovos-workshop#500 registers under. "
            f"Pre-#500, neither disable_intent nor enable_intent "
            f"canonicalizes the author-supplied intent_name before the "
            f"registry lookup, so a round trip spelled with the canonical "
            f"name matches nothing and is a silent no-op. Verified as a "
            f"real red failure (this exact assertion, no marker) before "
            f"writing this reason. XPASS here would mean the registry key "
            f"is canonical but the lookup still fails -- a real "
            f"regression in #500 itself, not a signal to drop this "
            f"marker; the marker only stops applying on its own once "
            f"``_live_registry_bare_name`` reports {CANONICAL_NAME!r} for "
            f"this venv, which is the codepath the PASS side below "
            f"exercises.")))

    bus.emit(Message("mycroft.skill.disable_intent", {"intent_name": CANONICAL_NAME}))
    after_disable = wait_for_intent_state(bus, bare_name, want_registered=False)
    _assert_detached(after_disable, bare_name, combo,
                     f"after disable_intent({CANONICAL_NAME!r}) -- the "
                     f"canonical spelling")

    bus.emit(Message("mycroft.skill.enable_intent", {"intent_name": CANONICAL_NAME}))
    after_enable = wait_for_intent_state(bus, bare_name, want_registered=True)
    _assert_registered(after_enable, bare_name, combo,
                       f"after the disable/enable round trip via the "
                       f"canonical spelling {CANONICAL_NAME!r}")


#: The interactive-flow tests below are NOT marked with the IS_BROKEN_CELL
#: xfail. That marker exists for one specific gap: an old skill binds the
#: suffixed `<skill_id>:<file>.intent` topic only, and a canonicalizing core
#: dispatches `<skill_id>:<file>` only, so registered-intent names never line
#: up. converse and get_response are routed through the real, per-combo
#: `ovos_core.intent_services.converse_service.ConverseService` (see the
#: `converse_service` fixture / `driver.make_intent_service`) — genuine
#: core-side code decides the match, the driver only forwards
#: `match.match_type` verbatim, same as `dispatch()` already does for
#: intents. That match_type is a FIXED literal
#: (`<skill_id>.converse.request` / `<skill_id>.converse.get_response`) in
#: every venv this suite builds, never derived from a registered intent
#: name, so it never touches padatious's registration-time canonicalization.
#: wait_while_speaking is legitimately audio-service territory — there is no
#: core-side code to route it through — and stays a direct simulation of
#: `recognizer_loop:audio_output_end`, also a fixed literal, also unchanged
#: across every venv checked (including the "stable" distro channel's
#: ovos-bus-client==1.3.8a4). There is no boundary pin on any of these three
#: flows, so nothing here should need the same kill switch; if a real gap
#: ever does show up on one of them, give it its own xfail with its own
#: reason instead of folding it into this one (see module docstring: "any PR
#: that drops the compat must flip these deliberately" — a borrowed marker
#: would hide the wrong signal).


@pytest.mark.skipif(CORE_IS_NEW is None,
                    reason=f"{COMBO!r}: not a recognized combo, no core "
                           "vintage to check the probe against")
def test_new_core_combos_support_utterance_dispatch():
    """Asserts ``core_supports_utterance_dispatch()`` on a NEW-core combo,
    the probe the two branching tests below key their converse/get_response
    setup on but never themselves assert.

    A refactor that moves the ``add_converse_handler`` bytecode probe behind
    a helper, or otherwise breaks it, would silently flip the probe False on
    a NEW-core combo -- both branching tests would then fall back to their
    ``self.activate()``-only setup and keep passing for the wrong reason,
    the same failure mode ``test_pins_are_the_intended_vintage`` exists to
    catch on the S/M axes. This is the missing C-axis half of that net; an
    OLD-core combo asserts nothing here, since the probe is genuinely
    expected False there.
    """
    if not CORE_IS_NEW:
        pytest.skip(f"{COMBO}: old-core combo, "
                    "core_supports_utterance_dispatch() is expected False")
    assert core_supports_utterance_dispatch(), (
        f"{COMBO}: core_supports_utterance_dispatch() returned False on a "
        "NEW-core combo -- the converse/get_response tests would silently "
        "fall back to the self.activate()-only path instead of exercising "
        "the real utterance dispatch")


def _require_converse_api(skill) -> None:
    """Skip with an honest, own reason if this vintage genuinely has no
    converse/get_response call surface at all — NOT the #271 xfail marker,
    which is about a completely different gap (suffixed vs canonical intent
    topics). Every vintage this suite currently builds against (9.3.1a2,
    dev, and both the "stable" and "testing" distro channel pins) reports
    ``has_converse_api: true`` — see ``skill_process.py``'s ``VERSIONS``
    line — so this is a safety net for a vintage nobody has pinned yet, not
    a marker anyone should expect to see flip today.
    """
    if not skill.versions.get("has_converse_api", True):
        pytest.skip(
            f"{COMBO}: ovos-workshop {skill.versions.get('ovos_workshop')} "
            f"has no converse/get_response machinery on either "
            f"ConversationalSkill or plain OVOSSkill — unrelated to the "
            f"#271 canonical-topic gap, this vintage simply predates the "
            f"call surface these tests exercise")


@pytest.mark.axes("S", "C")
def test_converse_fires_before_a_followup_utterance_matches_an_intent(
        stack, converse_service):
    """An activated skill's converse() must be offered a follow-up utterance
    ahead of intent matching.

    This is the multi-turn-dialog contract every bus-only skill container
    leans on: a dispatch puts the skill on the converse-eligible list, and
    the pipeline is supposed to try ``converse()`` before falling through to
    intent matching. Genuinely cross-version this time: the driver calls the
    real, per-combo ``ConverseService.match()`` (see ``converse_service``
    fixture / ``driver.make_intent_service``) to decide whether and how to
    route the follow-up utterance, then forwards ``match.match_type``
    verbatim — the same shortcut ``dispatch()`` already takes for the
    food-order intent, except the topic now comes from real core code
    instead of a constant the driver assumes.

    Converse eligibility (OVOS-CONVERSE-1 §2.1's ``session.
    converse_handlers``) is earned the real way, on a core that can reach
    it (``driver.core_supports_utterance_dispatch``): a real utterance is
    sent to the real ``IntentService.handle_utterance`` (``driver.
    dispatch_utterance``), whose real installed padatious pipeline plugin
    matches it against the fixture skill's real registered intent and
    dispatches — §3.1's automatic ``converse_handlers`` stamp is that
    dispatch's own side effect, never something ``self.activate()`` alone
    produces on this vintage; the dispatch message's own wire carrier is
    what confirms it landed, needing no separate probe of the stamp
    itself. A core old enough to predate the spec-side utterance-dispatch
    surface entirely (this combo's ``old-core`` boundary pin,
    ``ovos-core==2.5.5a2``, which also predates the ``converse_handlers``/
    ``active_handlers`` split) has no such surface to dispatch through, so
    it keeps the ``self.activate()``-only setup — ``ConverseService.
    get_active_skills`` there reads whatever that push already wrote
    directly.
    """
    _server, bus, skill, regs = stack
    _require_converse_api(skill)
    token = uuid.uuid4().hex
    session_id = f"backcompat-converse-{token[:8]}"
    # the real second hop: ConverseService.handle_converse (triggered by
    # dispatch_match below) re-emits to this exact skill-facing topic —
    # capturing it independently of the "converse_fired" marker proves the
    # WIRE contract, not just that the skill's converse() method ran.
    requested = Capture(bus, CONVERSE_REQUEST_TOPIC)
    fired = Capture(bus, CONVERSE_FIRED_TOPIC)
    responded = Capture(bus, CONVERSE_RESPONSE_TOPIC)
    try:
        if core_supports_utterance_dispatch():
            topic = dispatch_topic_for(_registered_name(regs))
            session = dispatch_utterance(bus, topic, session_id,
                                         "order some tacos")
            assert session is not None, (
                f"{COMBO}: the real utterance dispatch never reached "
                f"{topic!r} on the wire\nskill process log:\n{skill.log}")
        else:
            activated = Capture(bus, ACTIVATED_TOPIC, token=token)
            # subscribed before the trigger below fires it — this is the
            # real wire evidence wait_for_active_skill reads.
            activation = Capture(bus, "intent.service.skills.activated",
                                 session_id=session_id)
            try:
                bus.emit(Message(CONVERSE_TRIGGER_TOPIC, {"token": token},
                                 session_context(session_id)))
                assert activated.wait(), (
                    f"{COMBO}: skill never confirmed activation:\n{skill.log}")
                session = wait_for_active_skill(activation, SKILL_ID)
            finally:
                activated.close()
                activation.close()
            assert session is not None, (
                f"{COMBO}: skill confirmed activation but never showed up "
                f"on the orchestrator's own activation emission")

        match = converse_match(converse_service, ["i changed my mind"],
                               "en-us", session_id, session=session)
        assert match is not None, (
            f"{COMBO}: ConverseService.match() found no active skill to "
            f"converse with — activation never reached the real core-side "
            f"session state.\nskill process log:\n{skill.log}")
        assert match.match_type == CONVERSE_MATCH_TOPIC, (
            f"{COMBO}: real ConverseService.match() picked "
            f"{match.match_type!r}, not the expected {CONVERSE_MATCH_TOPIC!r}")
        dispatch_match(bus, match)

        assert requested.wait(), (
            f"{COMBO}: real ConverseService.handle_converse never re-emitted "
            f"onto {CONVERSE_REQUEST_TOPIC!r} — the skill-facing wire hop "
            f"itself never fired, not just the marker.")
        assert fired.wait(), (
            f"{COMBO}: an activated skill's converse() was never reached by "
            f"a follow-up utterance routed through the real converse "
            f"service — a real skill container would silently lose "
            f"multi-turn dialog on this core.\nskill process log:\n"
            f"{skill.log}")
        assert fired.messages[0].data["utterances"] == ["i changed my mind"]

        assert responded.wait(), (
            f"{COMBO}: converse() ran but the skill never answered "
            f"{CONVERSE_RESPONSE_TOPIC!r}")
        assert responded.messages[0].data["result"] is True, (
            "converse() claimed the utterance (returned True) but the "
            "pipeline-facing response says it did not consume it")
    finally:
        requested.close()
        fired.close()
        responded.close()


@pytest.mark.axes("S", "C")
def test_get_response_receives_the_answer_utterance(stack, converse_service):
    """A handler blocked in ``get_response()`` must unblock on the answer,
    delivered through the real core-side response-mode match.

    ``OVOSSkill.get_response`` enables response-mode over the real
    ``skill.converse.get_response.enable`` topic, which the real
    ``ConverseService.handle_get_response_enable`` uses to flip
    ``session.utterance_states[skill_id]`` — genuine per-version core state,
    not something the driver sets by hand. The driver then calls the real
    ``ConverseService.match()`` with the answer utterance, gets back
    ``match_type == f"{skill_id}.converse.get_response"`` from that real
    state, and forwards it verbatim, same as the converse test above.

    ``ConverseService.match()`` only considers a skill for
    response-mode if it is ALSO converse-eligible (``_collect_converse_
    skills`` / ``get_active_skills`` gate, reading ``session.
    converse_handlers`` — see ``match()``'s ``gr_skills`` computation) — in
    a real deployment this is implicit, since ``get_response`` is normally
    called from inside a handler for an intent that was just dispatched to
    this skill, and OVOS-CONVERSE-1 §3.1 makes that dispatch itself what
    stamps ``converse_handlers``. This harness earns that the same real
    way, sending a real utterance through the real orchestrator first (see
    the converse test above for why ``self.activate()`` alone is not
    enough on a core that can reach it).

    ``wait_for_response_mode`` proves the round trip off the wire itself —
    the real ``skill.converse.get_response.enable`` message the skill emits
    — rather than polling ``SessionManager.sessions`` (OVOS-SESSION-2 §2.2:
    the registry never holds a named session to poll). On a starved runner
    the skill's real enable/disable pair can both get processed by the
    driver process's bus-handler thread in one scheduling burst, so this
    also watches the disable event directly: if the enable wait times out
    but both events prove the round trip landed and the response-mode
    window has since closed, that is not a failure — it is "proven once,
    window since closed" — so the trigger is re-armed and retried rather
    than failed on a scheduler artifact.
    """
    _server, bus, skill, regs = stack
    _require_converse_api(skill)
    token = uuid.uuid4().hex
    session_id = f"backcompat-getresp-{token[:8]}"
    done = Capture(bus, GET_RESPONSE_DONE_TOPIC, token=token)
    enabled = Capture(bus, GET_RESPONSE_ENABLE_TOPIC, session_id=session_id)
    disabled = Capture(bus, GET_RESPONSE_DISABLE_TOPIC, session_id=session_id)
    try:
        if core_supports_utterance_dispatch():
            topic = dispatch_topic_for(_registered_name(regs))
            session = dispatch_utterance(bus, topic, session_id,
                                         "order some tacos")
            assert session is not None, (
                f"{COMBO}: the real utterance dispatch never reached "
                f"{topic!r} on the wire\nskill process log:\n{skill.log}")
        else:
            activated = Capture(bus, ACTIVATED_TOPIC, token=token)
            # subscribed before the trigger below fires it — this is the
            # real wire evidence wait_for_active_skill reads.
            activation = Capture(bus, "intent.service.skills.activated",
                                 session_id=session_id)
            try:
                bus.emit(Message(CONVERSE_TRIGGER_TOPIC, {"token": token},
                                 session_context(session_id)))
                assert activated.wait(), (
                    f"{COMBO}: skill never confirmed activation:\n{skill.log}")
                session = wait_for_active_skill(activation, SKILL_ID)
            finally:
                activated.close()
                activation.close()
            assert session is not None, (
                f"{COMBO}: skill confirmed activation but never showed up "
                f"on the orchestrator's own activation emission")

        # Up to two attempts: the first is the normal path. The second only
        # runs if the first attempt's live sampling missed a round trip the
        # enable/disable events prove already happened — see the docstring.
        match = None
        for attempt in range(2):
            bus.emit(Message(GET_RESPONSE_TRIGGER_TOPIC, {"token": token},
                             session_context(session_id, session)))
            # get_response's real "skill.converse.get_response.enable" round
            # trip is async over the wire; wait for the actual evidence — the
            # enable message itself — rather than guessing a delay long
            # enough.
            with_response_mode = wait_for_response_mode(enabled, SKILL_ID, session)
            if with_response_mode is not None:
                # Seen live: do the converse match immediately, before the
                # skill's own get_response poll window can close underneath
                # it and disable response-mode again.
                match = converse_match(converse_service, ["tacos please"],
                                       "en-us", session_id,
                                       session=with_response_mode)
                break

            if enabled.wait(timeout=0) and disabled.wait(timeout=0):
                # Never sampled it live, but the real events prove the round
                # trip happened and the window has since expired -- not "it
                # never happened", just "happened, sampled late". Re-arm by
                # triggering get_response again (the skill's previous call
                # already returned, since disable fired) and retry once.
                enabled.reset()
                disabled.reset()
                done.reset()
                continue

            # Neither seen live nor proven by the events: a genuine miss,
            # not a sampling artifact. Stop retrying and fail below.
            break

        assert match is not None, (
            f"{COMBO}: get_response() never showed up on the wire — "
            f"neither {GET_RESPONSE_ENABLE_TOPIC!r} nor "
            f"{GET_RESPONSE_DISABLE_TOPIC!r} ever proved a round trip"
            f"\nskill process log:\n{skill.log}")
        assert match.match_type == GET_RESPONSE_ANSWER_TOPIC, (
            f"{COMBO}: real ConverseService.match() picked "
            f"{match.match_type!r}, not the expected "
            f"{GET_RESPONSE_ANSWER_TOPIC!r}")
        dispatch_match(bus, match)

        assert done.wait(), (
            f"{COMBO}: get_response() never returned after the real "
            f"converse-service match landed.\nskill process log:\n{skill.log}")
        assert done.messages[0].data["answer"] == "tacos please", (
            f"{COMBO}: get_response() returned "
            f"{done.messages[0].data['answer']!r} instead of the answer "
            f"utterance sent")
    finally:
        done.close()
        enabled.close()
        disabled.close()


@pytest.mark.axes("S", "C", "A")
def test_get_response_completes_without_hanging_when_unanswered(stack):
    """The no-answer path must complete, not hang, within a generous bound.

    This is a plain no-hang smoke test, not a boundedness proof for any
    specific historical fix: ``get_response``'s internal poll loop
    (``__get_response``) has always been bounded by
    ``skills.get_response_timeout`` — pinned low here (see
    :data:`driver.GET_RESPONSE_TIMEOUT` / ``make_shared_config``) so this
    stays fast — regardless of the separate killable-thread stall that
    ovos-workshop 9.3.5a1 fixed for the *external abort* path
    (``mycroft.skills.abort_question`` / ``_handle_killed_wait_response``),
    which this test does not exercise. No answer is ever sent here; this
    only proves the ordinary no-answer path returns.
    """
    _server, bus, skill, _regs = stack
    _require_converse_api(skill)
    token = uuid.uuid4().hex
    session = {"session_id": f"backcompat-getresp-timeout-{token[:8]}"}
    done = Capture(bus, GET_RESPONSE_DONE_TOPIC, token=token)
    try:
        start = time.monotonic()
        bus.emit(Message(GET_RESPONSE_TRIGGER_TOPIC, {"token": token},
                         {"session": session}))
        # A generous multiple of the pinned poll window, not the window
        # itself: proves the path completes promptly without turning a
        # slightly slow CI runner into a false "it hung" failure.
        assert done.wait(timeout=GET_RESPONSE_TIMEOUT * 4), (
            f"{COMBO}: get_response() never returned with no answer sent — "
            f"looks like a hang rather than a timeout.\nskill process log:\n"
            f"{skill.log}")
        elapsed = time.monotonic() - start
        # Lower bound: catches a "get_response was never actually called"
        # false green (e.g. an instant `answer = None` short-circuit) that
        # would otherwise sail through the upper-bound hang check above.
        assert elapsed >= GET_RESPONSE_TIMEOUT * 0.8, (
            f"{COMBO}: get_response() returned in {elapsed:.2f}s, well "
            f"under its {GET_RESPONSE_TIMEOUT}s poll window — looks like "
            f"it never actually ran the bounded no-answer path.\nskill "
            f"process log:\n{skill.log}")
        assert done.messages[0].data["answer"] is None, (
            f"{COMBO}: get_response() returned "
            f"{done.messages[0].data['answer']!r} with no answer ever sent")
    finally:
        done.close()


#: ovos-workshop#526: SessionManager.bus is never connected inside a
#: standalone skill container of this vintage, so speak(wait=True) silently
#: no-ops. Module-level so every A-axis speak-wait test that hits this SAME
#: upstream gap references the ONE string (design instruction: cells
#: failing for the identical upstream reason share one reason, not a
#: character-divergent copy) -- see test_speak_wait_bridges_from_spec_only_
#: audio below, the A=new sibling of the test this decorates.
_SPEAK_WAIT_526_XFAIL_REASON = (
    "product bug, not a fixture bug: SessionManager.bus is never "
    "connected inside a standalone skill container of this workshop "
    "vintage, so SessionManager.wait_while_speaking's own "
    "'if not cls.bus: return' guard fires immediately and "
    "speak(wait=True) silently no-ops instead of blocking. Confirmed "
    "live (cls.bus is None at wait_while_speaking entry) against "
    "ovos-workshop 9.3.9a1 / ovos-bus-client 2.7.3a1. The only real "
    "caller of SessionManager.connect_to_bus() is ovos-core's own "
    "IntentService, in the CORE process (ovos_core/intent_services/"
    "service.py, 'SessionManager.connect_to_bus(self.bus)' right "
    "after building the intent dispatcher) — that wires the CORE "
    "process's own SessionManager, not a separate skill container "
    "process's. Neither ovos_workshop.skill_launcher.SkillContainer "
    "(the real standalone-container launcher) nor OVOSSkill.__init__/"
    "bind/_startup (ovos_workshop/skills/ovos.py) ever calls it for "
    "the skill's own process. This is a real gap in every standalone "
    "skill container of this vintage, not something this test's "
    "fixture can or should paper over — see a follow-up ovos-workshop "
    "issue/PR. Strict so this flips to a loud XPASS failure the day "
    "that gap is closed upstream, which is the signal to remove this "
    "marker.")


@pytest.mark.xfail(strict=True, reason=_SPEAK_WAIT_526_XFAIL_REASON)
@pytest.mark.axes("S", "A")
def test_speak_wait_unblocks_on_audio_output_end(stack):
    """``speak(..., wait=True)`` must unblock once audio output ends.

    Exercises the receive side of whatever topic the CURRENT core emits for
    output-end against whatever the OLD workshop's ``wait_while_speaking``
    listens for. Both ``venv_skill_old`` and ``venv_skill_new`` resolve the
    same current ``ovos-bus-client`` off their workshop floor (the property
    ``test_old_container_resolves_a_current_bus_client`` already asserts),
    and that client's ``SessionManager.wait_while_speaking`` is where this
    listens — reading both venvs' ``ovos_bus_client/session.py`` side by
    side shows the same literal ``recognizer_loop:audio_output_end`` topic
    in both, so there is no cross-version drift here for this suite to
    catch today. The driver plays the audio service's part the way
    ``ovoscope`` does: it does not run one, it just emits the end-of-output
    message the real one would.
    """
    _server, bus, skill, _regs = stack
    token = uuid.uuid4().hex
    session = {"session_id": f"backcompat-speakwait-{token[:8]}"}
    started = Capture(bus, SPEAK_WAIT_STARTED_TOPIC, token=token)
    done = Capture(bus, SPEAK_WAIT_DONE_TOPIC, token=token)
    try:
        bus.emit(Message(SPEAK_WAIT_TRIGGER_TOPIC, {"token": token},
                         {"session": session}))
        # Wait for the real evidence that the worker thread actually
        # reached self.speak(...) — not a fixed sleep from trigger
        # dispatch. A fixed sleep races the thread's own scheduling: under
        # a starved/CPU-pinned runner the thread can take longer than the
        # sleep just to get picked up, which would make the positive
        # control below pass for the wrong reason ("nothing happened yet"
        # rather than "the call genuinely blocked") — this is what let the
        # test XPASS under pinning even though the underlying #526 no-op
        # bug was still present. See SPEAK_WAIT_STARTED_TOPIC.
        assert started.wait(), (
            f"{COMBO}: the skill's speak_wait worker thread never reached "
            f"self.speak() at all\nskill process log:\n{skill.log}")
        # give speak() a moment to actually enter wait_while_speaking and
        # register its audio_output_end listener before the driver plays
        # audio-service and ends the "output" — wait_while_speaking bails
        # out immediately if it does not see is_speaking already set (see
        # session.py), so firing too early would make this a false pass
        # for the wrong reason (skipped the wait entirely) rather than the
        # wait actually unblocking. Anchored to the real "started" event
        # above rather than to trigger dispatch, this only has to cover
        # speak()'s own internal setup, not also the worker thread's own
        # scheduling delay.
        time.sleep(0.5)
        # Positive control: if speak(wait=True) was never actually called
        # (or never actually blocked), the "done" marker would already be
        # here by now, and firing AUDIO_OUTPUT_END_TOPIC afterward would
        # prove nothing about the wait unblocking. Catch that false green
        # before triggering the real unblock signal.
        assert not done.messages, (
            f"{COMBO}: speak(wait=True) returned before audio output "
            f"ended — it never waited.\nskill process log:\n{skill.log}")
        t_end = time.monotonic()
        bus.emit(Message(AUDIO_OUTPUT_END_TOPIC, {}, {"session": session}))
        assert done.wait(), (
            f"{COMBO}: speak(wait=True) never unblocked after "
            f"{AUDIO_OUTPUT_END_TOPIC!r} fired for its session — the old "
            f"skill container would hang forever waiting for audio output "
            f"it will never see end.\nskill process log:\n{skill.log}")
        elapsed = time.monotonic() - t_end
        # SessionManager.wait_while_speaking's own timeout defaults to 15s;
        # unblocking well under that proves the bridge fired the wait open
        # rather than the call merely timing out on its own. Measured from
        # t_end (when the unblock signal fired), not from the original
        # trigger, so the deliberate 0.5s settle sleep above doesn't eat
        # into this bound.
        assert elapsed < 10, (
            f"{COMBO}: speak(wait=True) took {elapsed:.1f}s to unblock — "
            f"looks like it rode out its own internal timeout instead of "
            f"reacting to {AUDIO_OUTPUT_END_TOPIC!r}")
    finally:
        started.close()
        done.close()


@pytest.mark.skipif(not IS_BROKEN_CELL,
                    reason="the kill switch only has meaning where the "
                           "compat mirror is what makes the handler run")
def test_kill_switch_disables_the_compat_mirror():
    """Inverse control: with ``emit_legacy`` off, the old handler stays silent.

    This is what proves the broken cell above measures the compat bridge and
    not some accident of the fixture. It passes today for the trivial reason
    that no mirror exists; once ``#271`` ships it becomes the real negative
    half of the pair, and a compat-drop PR has to flip the cell above while
    leaving this one green.

    The kill switch is applied on BOTH sides, belt and braces, but the one
    that actually matters here is the DRIVER's: bus-client#271 rule 1 (the
    legacy ``.intent``-suffixed twin) fires inside ``emit()`` in whichever
    process calls it, and the canonical dispatch below is emitted from the
    driver's own bus client, not the skill subprocess. ``server.client(
    emit_legacy=False)`` sets ``OVOS_BUS_EMIT_LEGACY`` for that client before
    it is constructed (see ``BusServer.client``); ``SkillProcess(...,
    emit_legacy=False)`` sets the same flag in the skill subprocess's own
    environment, which matters once the skill side ever emits anything of
    its own.
    """
    server = BusServer()
    skill = None
    try:
        bus = server.client(emit_legacy=False)
        # Positive control: prove emit_legacy actually landed False on the
        # translator the driver's client will emit through, rather than
        # relying on OVOS_BUS_EMIT_LEGACY silently being ignored (e.g. by
        # an env override) and leaving this test green for the wrong
        # reason.
        assert bus._translator.emit_legacy is False, (
            "server.client(emit_legacy=False) did not disable the "
            "translator's emit_legacy flag — the kill switch is not "
            "actually wired to this client")
        skill = SkillProcess(SKILL_PYTHON, server.xdg, emit_legacy=False)
        token = uuid.uuid4().hex
        handled = Capture(bus, "backcompat.skill.handled", token=token)
        canonical = Capture(bus, CANONICAL_TOPIC, token=token)
        try:
            bus.emit(Message(CANONICAL_TOPIC, {"food": "tacos", "token": token},
                             {"session": {"session_id": "backcompat-off"}}))
            assert canonical.wait(), "the dispatch never reached the bus"
            assert not handled.wait(5), (
                "the old handler ran with emit_legacy disabled — the compat "
                "mirror is not actually gated by the kill switch")
        finally:
            handled.close()
            canonical.close()
    finally:
        if skill is not None:
            skill.stop()
        server.stop()


# ---------------------------------------------------------------------------
# Audio axis (A): speak-wait against a spec-only (AUDIO-1) audio simulator
# ---------------------------------------------------------------------------
#
# design §2.6 / T2.3. test_speak_wait_unblocks_on_audio_output_end above
# already covers A=old (the driver plays the legacy
# ``recognizer_loop:audio_output_end`` part itself, matching the OLD
# workshop's own listener with no bridge involved at all -- vintages agree,
# nothing to prove about a translator). These tests cover the A=new half of
# design §2.4's row 4: a real ``audio_process.py`` subprocess (T2.3) that
# implements ONLY today's AUDIO-1 ``ovos_audio/playback.py`` contract --
# spec-only ``SpecMessage.AUDIO_OUTPUT_ENDED`` -- talking to an old-vintage
# skill container that only ever knew the legacy topic.
#
# Two-layer design (keeps the scenario meaningful even while workshop's own
# #526 gap blocks the skill-side wait):
#
# * Layer 1 (test_speak_wait_bridges_from_spec_only_audio) drives the FULL
#   real path: skill.speak(wait=True) -> SessionManager.wait_while_speaking
#   -> unblocked by whatever topic actually reaches ITS listener. This is
#   the end-to-end proof, but it inherits the SAME upstream gap the existing
#   speak-wait test is xfailed for: ovos-workshop's SessionManager.bus is
#   never connected inside a standalone container of this vintage (#526),
#   so wait=True no-ops regardless of what audio does. Marked xfail with
#   THE SAME reason string as the sibling test above -- cells failing for
#   the identical upstream reason share one reason string, so they read as
#   one finding, not two.
# * Layer 2 (test_spec_only_audio_output_end_reaches_a_legacy_listener_via_
#   translator_bridge / its inverse control) proves the actual thing this
#   scenario is about -- that a modern ``MessageBusClient``'s receive-side
#   ``NamespaceTranslator`` really does deliver the legacy counterpart of a
#   spec-only emission to a LOCAL listener -- with a second bus client
#   standing in for "what the skill's own client would receive", entirely
#   independent of workshop's SessionManager plumbing. This keeps the
#   translator bridge itself proven and mutation-tested even while #526
#   makes Layer 1 xfail; it is what stays meaningful, and green, right now.
#
# Which process's flag matters: bus-client's own receive path
# (``MessageBusClient.on_message`` -> ``self._translator.counterpart_topics``,
# verified against ``ovos-bus-client`` origin/dev,
# ``ovos_bus_client/client/client.py`` -- the mirror is emitted to LOCAL
# listeners at message-receive time, keyed off the RECEIVING client's own
# ``self._translator``, built from THAT client's ``OVOS_BUS_EMIT_LEGACY``/
# ``OVOS_BUS_MODERNIZE`` env at construction time). So it is the flag on
# whichever client needs to see the counterpart LOCALLY that matters -- the
# emitting audio process's own flag is irrelevant to whether a *different*
# process's listener sees the mirror. Layer 2's shadow client therefore
# toggles its OWN ``emit_legacy`` to build the inverse control, not the
# audio process's.

AUDIO_PYTHON = os.environ.get("BACKCOMPAT_AUDIO_PYTHON", "")

#: SAME reason string object as test_speak_wait_unblocks_on_audio_output_end's
#: xfail above (design instruction: cells failing for the identical upstream
#: reason -- #526 -- must share ONE reason string, not a character-divergent
#: copy).
_SPEAK_WAIT_526_XFAIL_REASON_A_NEW = _SPEAK_WAIT_526_XFAIL_REASON


@pytest.fixture(scope="module")
def audio_stack(stack):
    """The shared ``stack`` fixture (bus + old-vintage skill container) plus
    a NEW-vintage (spec-only) audio simulator on the same bus. A separate
    fixture, not folded into ``stack`` itself, so the S×C scenarios above
    don't pay for an audio process they never touch.
    """
    if not AUDIO_PYTHON:
        pytest.skip("BACKCOMPAT_AUDIO_PYTHON not set")
    server, bus, skill, regs = stack
    audio = AudioProcess(AUDIO_PYTHON, server.xdg, vintage="new")
    try:
        yield server, bus, skill, audio
    finally:
        audio.stop()


@pytest.fixture(scope="module")
def audio_stack_old(stack):
    """Same shape as ``audio_stack``, but an OLD-vintage (legacy-topic)
    audio simulator -- covers the A=old half of the C1 finding (a
    legacy-vintage cell test asserting ``recognizer_loop:audio_output_start``
    /``..._end`` ordering), since A=old cells are the design's whole point
    and this branch of ``audio_process.py`` deserves the same falsifiability
    as the A=new one, not deletion as YAGNI.
    """
    if not AUDIO_PYTHON:
        pytest.skip("BACKCOMPAT_AUDIO_PYTHON not set")
    server, bus, skill, regs = stack
    audio = AudioProcess(AUDIO_PYTHON, server.xdg, vintage="old")
    try:
        yield server, bus, skill, audio
    finally:
        audio.stop()


@pytest.mark.axes("A")
def test_audio_simulator_emits_legacy_start_then_end_in_order(audio_stack_old):
    """C1 (BLOCKING, adversarial review): mutation proof that something in
    the suite actually observes an emission FROM the simulator, for the
    ``old`` vintage branch (``audio_process._play``). Drives a real legacy
    ``speak`` message onto the bus -- the topic ``audio_process.py``'s
    ``old`` vintage subscribes -- and asserts the subprocess itself emits
    ``AUDIO_OUTPUT_START_TOPIC`` then, only after ``PLAYBACK_DELAY``,
    ``AUDIO_OUTPUT_END_TOPIC``. Replacing ``_play``'s body with a bare
    ``return`` must fail this test.
    """
    _server, bus, _skill, audio = audio_stack_old
    session_id = f"backcompat-audiosim-old-{uuid.uuid4().hex[:8]}"
    session = {"session_id": session_id}
    # session_id-scoped: _play emits both legacy topics with empty `data`
    # (matching the real recognizer_loop:audio_output_{start,end} contract,
    # which carries no correlation id either), so scoping has to go through
    # `context` rather than a data-borne token.
    started = Capture(bus, AUDIO_OUTPUT_START_TOPIC, session_id=session_id)
    ended = Capture(bus, AUDIO_OUTPUT_END_TOPIC, session_id=session_id)
    try:
        assert not started.messages and not ended.messages, (
            "legacy audio-output capture already had traffic before this "
            "test's own trigger -- the capture isn't scoped correctly")
        bus.emit(Message(LEGACY_SPEAK_TOPIC, {}, {"session": session}))
        assert started.wait(10), (
            f"the old-vintage audio simulator never emitted "
            f"{AUDIO_OUTPUT_START_TOPIC!r} for a legacy speak "
            f"message.\naudio process log:\n{audio.log}")
        # Ordering, not just presence: PLAYBACK_DELAY (0.3s) means a
        # genuine simulator cannot have emitted 'end' yet immediately
        # after 'start' arrived -- a mutant that fires both at once (or
        # end-before-start) would still pass a presence-only check.
        assert not ended.messages, (
            f"{AUDIO_OUTPUT_END_TOPIC!r} arrived together with (or before) "
            f"{AUDIO_OUTPUT_START_TOPIC!r} -- the simulator isn't actually "
            f"staggering start/end by its own PLAYBACK_DELAY")
        assert ended.wait(10), (
            f"the old-vintage audio simulator emitted "
            f"{AUDIO_OUTPUT_START_TOPIC!r} but never followed with "
            f"{AUDIO_OUTPUT_END_TOPIC!r}.\naudio process log:\n{audio.log}")
    finally:
        started.close()
        ended.close()


@pytest.mark.axes("A")
def test_audio_simulator_emits_started_then_ended_in_order_for_a_spec_speak(audio_stack):
    """C1 (BLOCKING, adversarial review): the A=new counterpart of the test
    above. Mutation proof: replacing ``audio_process._play_spec``'s body
    with a bare ``return`` left the pre-fix suite byte-identical green,
    because both Layer-2 bridge tests hand-emit the spec topic themselves
    from a shadow client, and the probe test only reads the simulator's
    stdout handshake, never the bus. This test drives a real
    ``SpecMessage.SPEAK`` onto the bus and asserts the subprocess itself
    emits ``AUDIO_OUTPUT_STARTED_SPEC_TOPIC`` then, only after
    ``PLAYBACK_DELAY``, ``AUDIO_OUTPUT_ENDED_SPEC_TOPIC`` -- scoped by
    ``message.forward(...)`` preserving the trigger's token, so this can't
    pass on stale traffic from another test.
    """
    _server, bus, _skill, audio = audio_stack
    # Resolved lazily, inside the test body: driver.py's spec-topic
    # accessors defer the ovos_spec_tools import to here specifically so
    # V0-channel cells (no ovos-spec-tools installed) can still collect
    # this module -- see driver.py's module comment above _spec_message.
    started_topic = audio_output_started_spec_topic()
    ended_topic = audio_output_ended_spec_topic()
    token = uuid.uuid4().hex
    session_id = f"backcompat-audiosim-{token[:8]}"
    session = {"session_id": session_id}
    # session_id-scoped, NOT token-scoped: verified live that
    # Message.forward(topic) -- what both audio_process._play_spec and the
    # real PlaybackThread.begin_audio/end_audio use -- carries `context`
    # forward but resets `data` to `{}`, so a `token` placed in the
    # triggering SPEAK's data never survives onto the simulator's own
    # STARTED/ENDED emissions (real ovos-audio behaviour, not a simulator
    # bug). Capture's session_id matching reads message.context instead.
    started = Capture(bus, started_topic, session_id=session_id)
    ended = Capture(bus, ended_topic, session_id=session_id)
    try:
        assert not started.messages and not ended.messages, (
            "spec audio-output capture already had traffic before this "
            "test's own trigger -- the capture isn't scoped correctly")
        bus.emit(Message(speak_spec_topic(), {"token": token},
                         {"session": session}))
        assert started.wait(10), (
            f"the new-vintage audio simulator never emitted "
            f"{started_topic!r} for a spec-only speak "
            f"message.\naudio process log:\n{audio.log}")
        assert not ended.messages, (
            f"{ended_topic!r} arrived together with (or "
            f"before) {started_topic!r} -- the simulator "
            f"isn't actually staggering start/end by its own PLAYBACK_DELAY")
        assert ended.wait(10), (
            f"the new-vintage audio simulator emitted "
            f"{started_topic!r} but never followed with "
            f"{ended_topic!r}.\naudio process log:\n"
            f"{audio.log}")
    finally:
        started.close()
        ended.close()


@pytest.mark.axes("A")
def test_audio_simulator_emits_mic_listen_after_ended_when_expect_response(audio_stack):
    """C4 (adversarial review): MIC_LISTEN must be gated on ``expect_response``
    -- the key ``OVOSSkill.speak``/``speak_dialog`` actually send and
    ``ovos_audio/service.py`` (~L366) actually reads -- not a ``listen`` key
    no producer ever sends.

    Not an ordering assertion against ``ended`` (deliberately): the real
    ``end_audio(listen, ...)`` fires ENDED and MIC_LISTEN back-to-back with
    no delay between them (unlike start->end, which the simulator's
    PLAYBACK_DELAY genuinely staggers), so a "not yet arrived" check in the
    gap between the two would be racing the network round trip rather than
    proving anything -- confirmed flaky live when first written this way.
    The gate itself (this test) and its inverse (the sibling test below,
    which proves MIC_LISTEN does NOT fire without expect_response) are
    what's actually falsifiable here.
    """
    _server, bus, _skill, audio = audio_stack
    ended_topic = audio_output_ended_spec_topic()
    mic_topic = mic_listen_spec_topic()
    token = uuid.uuid4().hex
    session_id = f"backcompat-audiosim-listen-{token[:8]}"
    session = {"session_id": session_id}
    # session_id-scoped, same reason as the ordering test above:
    # Message.forward(topic) resets `data` (drops any token there) but
    # carries `context` forward -- verified live against the real
    # Message.forward implementation.
    ended = Capture(bus, ended_topic, session_id=session_id)
    mic = Capture(bus, mic_topic, session_id=session_id)
    try:
        assert not ended.messages and not mic.messages, (
            "spec audio capture already had traffic before this test's "
            "own trigger -- the capture isn't scoped correctly")
        bus.emit(Message(speak_spec_topic(),
                         {"token": token, "expect_response": True},
                         {"session": session}))
        assert ended.wait(10), (
            f"the new-vintage audio simulator never emitted "
            f"{ended_topic!r} for an expect_response "
            f"speak.\naudio process log:\n{audio.log}")
        assert mic.wait(10), (
            f"expect_response=True never produced "
            f"{mic_topic!r} after audio output ended.\naudio "
            f"process log:\n{audio.log}")
    finally:
        ended.close()
        mic.close()


@pytest.mark.axes("A")
def test_audio_simulator_does_not_emit_mic_listen_without_expect_response(audio_stack):
    """Inverse of the gate proof above: without ``expect_response``, MIC_LISTEN
    must NOT fire at all. Mutation proof for C4's fix: a mutant that reverts
    the gate back to checking a ``listen`` key (which no producer sends) --
    or drops the gate entirely -- makes this test XPASS-equivalent (MIC_LISTEN
    fires unconditionally), so this is what actually pins the gate's
    condition, not just its positive side.
    """
    _server, bus, _skill, audio = audio_stack
    ended_topic = audio_output_ended_spec_topic()
    mic_topic = mic_listen_spec_topic()
    token = uuid.uuid4().hex
    session_id = f"backcompat-audiosim-nolisten-{token[:8]}"
    session = {"session_id": session_id}
    ended = Capture(bus, ended_topic, session_id=session_id)
    mic = Capture(bus, mic_topic, session_id=session_id)
    try:
        assert not ended.messages and not mic.messages, (
            "spec audio capture already had traffic before this test's "
            "own trigger -- the capture isn't scoped correctly")
        bus.emit(Message(speak_spec_topic(), {"token": token},
                         {"session": session}))
        assert ended.wait(10), (
            f"the new-vintage audio simulator never emitted "
            f"{ended_topic!r} for a plain speak (no "
            f"expect_response).\naudio process log:\n{audio.log}")
        assert not mic.wait(3), (
            f"{mic_topic!r} fired without expect_response -- "
            f"the C4 gate is not actually gating.\naudio process log:\n"
            f"{audio.log}")
    finally:
        ended.close()
        mic.close()


@pytest.mark.axes("A")
def test_audio_probe_observes_spec_only_emission(audio_stack):
    """Positive control for the probe itself (design §2.5's real-symbol-probe
    discipline): the audio simulator's own ``VERSIONS`` handshake must say
    it emits the spec topic, not a version string this test would have to
    assume. This is what ``driver.audio_output_end_topic_probe()`` now
    reads (T2.3 wiring, replacing the old unconditional ``None``).
    """
    _server, _bus, _skill, audio = audio_stack
    ended_topic = audio_output_ended_spec_topic()
    assert audio.versions.get("vintage") == "new"
    probed = audio_output_end_topic_probe(audio)
    assert probed == ended_topic, (
        f"audio_output_end_topic_probe() observed {probed!r}, expected the "
        f"spec topic {ended_topic!r} from a 'new'-vintage "
        f"audio_process.py")


@pytest.mark.xfail(strict=True, reason=_SPEAK_WAIT_526_XFAIL_REASON_A_NEW)
@pytest.mark.axes("S", "A")
def test_speak_wait_bridges_from_spec_only_audio(audio_stack):
    """Layer 1 -- the full real path: ``speak(wait=True)`` against a
    NEW-vintage (spec-only) audio simulator, for an OLD-vintage skill
    container that only ever knew the legacy topic. Would only unblock via
    the bus-client ``NamespaceTranslator`` mirroring the spec-only emission
    onto the legacy topic locally inside the skill's own client. Currently
    unreachable regardless of the bridge, because of #526 -- see the module
    section docstring's two-layer note above; Layer 2 below proves the
    bridge itself.
    """
    _server, bus, skill, audio = audio_stack
    token = uuid.uuid4().hex
    session = {"session_id": f"backcompat-speakwait-spec-{token[:8]}"}
    started = Capture(bus, SPEAK_WAIT_STARTED_TOPIC, token=token)
    done = Capture(bus, SPEAK_WAIT_DONE_TOPIC, token=token)
    try:
        bus.emit(Message(SPEAK_WAIT_TRIGGER_TOPIC, {"token": token},
                         {"session": session}))
        # Same anchoring fix as test_speak_wait_unblocks_on_audio_output_end:
        # wait for the real evidence the worker thread reached self.speak()
        # before starting the positive-control settle window, instead of
        # measuring a fixed sleep from trigger dispatch -- a starved/pinned
        # runner can delay the thread's own scheduling past a fixed sleep,
        # which let this XPASS(strict) for the wrong reason even with #526
        # still unfixed.
        assert started.wait(), (
            f"{COMBO}: the skill's speak_wait worker thread never reached "
            f"self.speak() at all\nskill process log:\n{skill.log}")
        # Same positive-control shape as test_speak_wait_unblocks_on_audio_
        # output_end (#26's mutation-proof pattern): the audio simulator's
        # own PLAYBACK_DELAY (0.3s) means a genuinely-waiting speak() cannot
        # have unblocked yet at 0.5s. If it HAS -- #526's "SessionManager.bus
        # is never connected" no-op returns immediately, regardless of the
        # translator bridge -- this is the false green the assertion below
        # exists to catch, converting it into the expected xfail rather than
        # a silent, meaningless XPASS.
        time.sleep(0.5)
        assert not done.messages, (
            f"{COMBO}: speak(wait=True) returned before the spec-only "
            f"audio simulator's own audio-output-ended emission -- it "
            f"never waited.\nskill process log:\n{skill.log}\naudio "
            f"process log:\n{audio.log}")
        assert done.wait(15), (
            f"{COMBO}: speak(wait=True) never unblocked against a "
            f"spec-only (A=new) audio simulator.\nskill process log:\n"
            f"{skill.log}\naudio process log:\n{audio.log}")
    finally:
        started.close()
        done.close()


@pytest.mark.axes("A")
def test_spec_only_audio_output_end_reaches_a_legacy_listener_via_translator_bridge(audio_stack):
    """Layer 2 -- proves the translator bridge itself, decoupled from
    workshop's #526 gap: a second bus client (standing in for "what the
    skill's own client would locally receive") subscribes to the LEGACY
    ``AUDIO_OUTPUT_END_TOPIC`` with ``emit_legacy`` on (the default), a
    spec-only emission is sent, and the shadow listener must still see the
    legacy counterpart -- delivered locally by its own receiving client,
    per ``ovos_bus_client.client.client.MessageBusClient.on_message``'s
    ``counterpart_topics`` fan-out (section docstring above). Mutation-proof
    positive half of the pair; the inverse control follows.
    """
    server, _bus, _skill, _audio = audio_stack
    ended_topic = audio_output_ended_spec_topic()
    shadow = server.client(emit_legacy=True)
    try:
        assert shadow._translator.emit_legacy is True, (
            "shadow client's translator did not come up with emit_legacy "
            "True -- the positive-control setup itself is wrong")
        token = uuid.uuid4().hex
        session = {"session_id": f"backcompat-bridge-{token[:8]}"}
        legacy_seen = Capture(shadow, AUDIO_OUTPUT_END_TOPIC, token=token)
        try:
            # Positive control: nothing on the legacy topic yet, so a wait()
            # below that returns True can only be the emission this test
            # sends, never leftover traffic from an earlier test.
            assert not legacy_seen.messages, (
                "legacy listener already had traffic before the spec "
                "emission -- the capture isn't scoped correctly")
            shadow.emit(Message(ended_topic, {"token": token},
                                {"session": session}))
            assert legacy_seen.wait(10), (
                f"a spec-only {ended_topic!r} emission "
                f"never reached a local listener on the legacy "
                f"{AUDIO_OUTPUT_END_TOPIC!r} topic -- the NamespaceTranslator "
                f"receive-side bridge did not fire")
        finally:
            legacy_seen.close()
    finally:
        shadow.close()


@pytest.mark.xfail(strict=True, reason=(
    "inverse control: with the RECEIVING client's own OVOS_BUS_EMIT_LEGACY "
    "off, the receive-side NamespaceTranslator bridge in "
    "MessageBusClient.on_message never produces the legacy counterpart "
    "locally, so a listener bound only to the legacy topic must NOT see a "
    "spec-only emission. This is the flag that matters for this direction "
    "(the RECEIVING side's flag, not the emitter's -- see the section "
    "docstring's 'which process's flag matters' note above). XPASS here "
    "would mean the bridge fired anyway with the kill switch off, which is "
    "a real bug in the translator's flag gating, not a reason to drop this "
    "marker."))
@pytest.mark.axes("A")
def test_spec_only_audio_output_end_does_not_reach_a_legacy_listener_with_bridge_off(audio_stack):
    """Inverse control for the Layer 2 bridge proof above: same shape, but
    the shadow (receiving) client has ``emit_legacy=False``, so it must NOT
    locally deliver the legacy counterpart of a spec-only emission.
    """
    server, _bus, _skill, _audio = audio_stack
    ended_topic = audio_output_ended_spec_topic()
    shadow = server.client(emit_legacy=False)
    try:
        assert shadow._translator.emit_legacy is False, (
            "shadow client's translator did not come up with emit_legacy "
            "False -- the negative-control setup itself is wrong")
        token = uuid.uuid4().hex
        session = {"session_id": f"backcompat-bridge-off-{token[:8]}"}
        spec_seen = Capture(shadow, ended_topic, token=token)
        legacy_seen = Capture(shadow, AUDIO_OUTPUT_END_TOPIC, token=token)
        try:
            shadow.emit(Message(ended_topic, {"token": token},
                                {"session": session}))
            # C2 (BLOCKING, adversarial review): without this check, a
            # mutant that renames/breaks the spec topic (so
            # the spec emission itself never lands) makes legacy_seen.wait()
            # below time out for the WRONG reason -- an absent emission
            # reads identically to "the bridge correctly stayed silent".
            # Asserting the spec side actually arrived first is what proves
            # the xfail below is measuring the translator's emit_legacy
            # gate specifically, not a broken emission.
            assert spec_seen.wait(10), (
                "spec emission never reached the shadow client -- the "
                "inverse control's own emit is broken, not just the "
                "bridge (nothing to test if the emission never landed at "
                "all)")
            assert legacy_seen.wait(3), (
                "expected-failure path: the legacy listener should have "
                "stayed silent with the bridge off")
        finally:
            spec_seen.close()
            legacy_seen.close()
    finally:
        shadow.close()
