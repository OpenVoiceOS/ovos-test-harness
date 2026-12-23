# Known conformance gaps

This page catalogues the clauses where the
[`OpenVoiceOS/architecture`](https://github.com/OpenVoiceOS/architecture)
specs mandate one behavior but the current ovos-core stack still does the
legacy thing.

Each is recorded in the suite as
`@pytest.mark.xfail(strict=True, reason=...)`, asserting the spec behavior,
with a `reason` that cites the legacy topic and the spec clause.

The markers are strict: when the implementation meets the clause, the test
passes, pytest reports the pass as a failure, and the run is red until the
marker is removed. A red cell with the text `[XPASS(strict)]` is a closed gap,
not a regression. `tools/xfail_count.py` prints the count of strict markers
that apply. See [ci.md](ci.md#interpreting-results).

A `strict=False` marker is the exception. It is for a cell where the installed
stack decides the result, so the same test can fail on one stack and pass on
another: the known-red cells of the back-compat matrix
(`test/backcompat/conftest.py`) and each conformance test whose `reason` says
why it is not strict. A third place is channel mode: the root `conftest.py`
replaces the marker of each `[xpass]` node id of the channel gap file with a
non-strict one (see [ci.md](ci.md#known-gap-baselines)). `pytest.ini` sets no `xfail_strict`, so each marker
states its own strictness.

The framing for every gap is the same: the spec mandates X, current core
emits or consumes the legacy Y. The test asserts X and is marked `xfail`. The harness never records Y as
conformant.

These reasons are the canonical record of the gap. They are kept verbatim
from the test decorators so this page stays accurate.

## OVOS-INTENT-1

### §3.6: a repeated slot name is well formed in an output-direction template

- **Spec mandates:** a repeated slot name is malformed in an input-direction
  template only. In an output-direction template (`.dialog`) each occurrence
  takes the same value, and "a tool MUST NOT reject an output-direction
  template because it repeats a slot name."

- **Current impl:** `ovos-spec-tools` raises `MalformedTemplate` ("repeated
  slot name") for a repeated slot in a `.dialog` phrase, in `render` and in
  `expand(..., direction="output")`.

- **Test:** `TestSec3_6Malformed.test_repeated_slot_name_accepted_in_output_direction`,
  `TestSec3_6Malformed.test_repeated_slot_renders_one_value_in_every_place`

- **`reason`:** `"OVOS-INTENT-1 §3.6 MUST NOT: a tool MUST NOT reject an output-direction template because it repeats a slot name. ovos-spec-tools raises MalformedTemplate ('repeated slot name') for a repeated slot in a .dialog phrase and in expand(..., direction='output'); the release that accepts it lifts this mark."`

### §5.1: a dialog slot is never filled from an `.entity`

- **Spec mandates:** "An implementation MUST NOT take a dialog slot value from
  an `.entity` value set, because `.entity` serves `.intent` files only. A slot
  the caller leaves unfilled makes the phrase unrenderable, and it MUST NOT be
  sent to TTS." (OVOS-INTENT-2 §4.2; OVOS-INTENT-1 §5.1)

- **Current impl:** `ovos_spec_tools.DialogRenderer.render` fills a slot the
  caller left unfilled with a random member of the slot's `.entity` set instead
  of raising `UnfilledSlot`.

- **Test:** `TestSec5_1DialogNeverFillsFromEntity.test_unfilled_slot_is_not_filled_from_entity`

- **`reason`:** `"OVOS-INTENT-2 §4.2 / OVOS-INTENT-1 §5.1 MUST NOT: an implementation MUST NOT take a dialog slot value from an .entity value set, and a phrase with an unfilled slot MUST NOT be sent to TTS. ovos-spec-tools DialogRenderer.render fills an unfilled slot with a random member of the slot's .entity set instead of raising UnfilledSlot."`

## OVOS-MSG-1

### §2: unknown top-level keys MUST be ignored, not rejected

- **Spec mandates:** "A consumer that receives a Message carrying top-level
  keys it does not know MUST NOT reject the Message on that ground alone, and
  MUST ignore those keys." A Message is malformed only when it cannot be parsed
  as a JSON object or when a defined key carries a value of the wrong type.

- **Current impl:** the MSG-1 reference envelope (`ovos_spec_tools.message`),
  which `ovos-bus-client` adopted, raises `MalformedMessage` on any top-level
  key outside `type`/`data`/`context`. A single emitter of an additive
  envelope extension therefore severs valid traffic for every consumer, which
  is the outcome the clause's informative note exists to prevent.

- **Test:** `TestSec2Envelope.test_unknown_top_level_key_ignored`,
  `TestSec2Envelope.test_reference_ignores_unknown_top_level_key`

- **`reason`:** `"OVOS-MSG-1 §2 MUST: a consumer that receives a Message carrying top-level keys it does not know MUST NOT reject the Message on that ground alone, and MUST ignore those keys. ovos-bus-client's Message.deserialize (the MSG-1 reference envelope, ovos_spec_tools/message.py) raises MalformedMessage on any unknown top-level key."`

## OVOS-STOP-1

> §3.1/§5.2 (global stop dispatched on `<stop_plugin_id>:global_stop`) is
> now green against the STOP-1 conformance branch and no longer listed
> here. `TestSec5GlobalStop.test_global_stop_dispatch_topic` is plain
> conformance. The per-skill stop clauses (§4.2/§4.3, pong collection,
> `<skill_id>:stop` dispatch, active-vs-global selection) are green.

### §2: reserved intent name `stop`

- **Spec mandates:** a registration naming the reserved `stop` is malformed
  and MUST NOT be indexed, so it never becomes matchable (STOP-1 §2, with
  INTENT-4 §5.3 / PIPELINE-1 §7.3).

- **Current core:** does not reject such a registration.

- **Test:** `TestSec2ReservedName.test_reserved_stop_registration_not_dispatched`

- **`reason`:** `"ovos-core does not reject registrations naming the reserved 'stop'; STOP-1 §2 / INTENT-4 §5.3 MUST"`

## OVOS-INTENT-4

INTENT-4 defines a fixed registration/introspection bus contract under
`ovos.intent.*` / `ovos.entity.*`. Against the `ovos-workshop`
INTENT-4-producer branch, the ovos-core INTENT-4 §10 manifest consumer, and
the padacioso §6 template consumer (@dev), most of it is now green.

§6 template registration, §8.5 `ovos.intent.disable`, and §10.1/§10.2
introspection (`ovos.intent.list` / `ovos.intent.describe`) all pass and
are no longer listed. Only the §5 keyword-registration spec topic remains a
gap.

The driver in the suite is `PADACIOSO_HIGH` (a template engine), so
keyword registration via the spec topic is not matchable through it, and
core still consumes keyword registration via the legacy path.

| Clause | Spec mandates | Current core (the `reason`) | Test |
|--------|---------------|------------------------------|------|
| §5 | `ovos.intent.register.keyword` makes an intent matchable | consumes keyword registration via the legacy `padatious:register_intent`/`register_intent` | `TestSec5KeywordRegistration` |

> §2 (registrations are fire-and-forget, no ack/`.response`) is green: the
> current core already satisfies it. The deregistration/re-arm consumer has
> landed, so §7 (`ovos.entity.register`), §8.2 (`ovos.intent.deregister`),
> §8.3 (`ovos.entity.deregister`), §8.4 (`ovos.skill.deregister`), and
> §8.5 `ovos.intent.enable` are now green and no longer listed above.

### OVOS-INTENT-4: per-plugin registration compliance (`test_intent4_plugins_conformance.py`)

The per-plugin suite proves each matcher consumes the spec registration
topic (§5 keyword / §6 template) and stays back-compatible. A plugin's spec
test is xfail when its installed ref does not yet carry the INTENT-4
consumer.

| Plugin | Test | `reason` |
|--------|------|----------|
| adapt | `…_adapt.test_spec_registration_is_matchable` | `"adapt INTENT-4 adoption pending on @dev (kept @dev, load-bearing for the INTENT-3 suite)"`. adapt is pinned `@dev` because its `@dev` carries the #47 None-blacklist guard the INTENT-3 orchestrator suite needs. The §5 spec consumer lives only on its `feat/intent-4-adoption` branch. |
| padacioso | `…_padacioso.test_spec_registration_is_matchable` | `"padacioso INTENT-4 adoption pending on @dev (kept @dev, load-bearing PADACIOSO_HIGH driver)"`. padacioso is pinned `@dev` because it is the `PADACIOSO_HIGH` driver with the unhashable-Session lru_cache fix the orchestrator suites depend on. The §6 spec consumer lives only on its `feat/intent-4-adoption` branch. |

> Only the adapt and padacioso spec tests are xfail. Both are deliberately
> kept `@dev` because they are load-bearing for the orchestrator suites.
> Every other per-plugin case is green: the spec test for palavreado /
> nebulento / markov / linha-fina / padatious / m2v (INTENT-4 adoption
> merged to `@dev`), and the legacy back-compat test for all eight plugins.

### Sections with no test

No suite cites §8.6 (`ovos.skill.loaded`) and §10.3 (`ovos.skills.list`), and no test asserts them. Both sections entered the spec after the suite was written.

## OVOS-INTENT-3

The identity triple (§3), the keyword constraint payload (§4.2), the template
definition (§5), and the matching-semantics end-to-end clauses (§4.2, §4.3,
§6.2, §7) are green against `ovos-spec-tools` and the live adapt/padacioso
pipelines. Three gaps remain, all in the definition/validation layer that
`ovos-spec-tools`'s `IntentBuilder`/`Intent` leaves unvalidated, plus one
engine-capability gap.

### §4.2: a keyword intent MUST declare a required/one-of constraint

- **Spec mandates:** "A keyword intent MUST declare at least one required or
  one-of constraint: an intent with only optional and excluded constraints …
  is malformed."

- **Current impl:** `ovos-spec-tools` `IntentBuilder`/`Intent` is a
  dependency-light data model with no validation and builds such a
  definition without error.

- **Test:** `TestSec4KeywordDefinition.test_only_optional_and_excluded_is_malformed`

- **`reason`:** `"INTENT-3 §4.2 MUST: 'A keyword intent MUST declare at least one required or one-of constraint: an intent with only optional and excluded constraints … is malformed'; ovos-spec-tools IntentBuilder/Intent is a dependency-light data model with no validation and builds such a definition without error"`

### §4.2: a vocabulary MUST appear under at most one role

- **Spec mandates:** "A vocabulary MUST appear under at most one role within
  a single intent … [listing it twice] is contradictory and malformed."

- **Current impl:** `ovos-spec-tools` `IntentBuilder`/`Intent` performs no
  cross-role validation and accepts a vocabulary listed under two roles.

- **Test:** `TestSec4KeywordDefinition.test_vocabulary_under_two_roles_is_malformed`

- **`reason`:** `"INTENT-3 §4.2 MUST: 'A vocabulary MUST appear under at most one role within a single intent … [listing it twice] is contradictory and malformed'; ovos-spec-tools IntentBuilder/Intent performs no cross-role validation and accepts a vocabulary under two roles"`

### §5.1: template intent generalization is engine-specific

- **Spec view:** "a capable engine generalizes beyond [the templates] and
  recognizes unseen phrasings" — framed as expected/SHOULD, not a MUST
  (§1.1 leaves matching unconstrained).

- **Current impl:** the padacioso driver this suite uses is a literal
  matcher and does not generalize to an unseen phrasing; a neural engine
  (padatious) would pass this.

- **Test:** `TestE2ETemplateGeneralizes.test_unseen_phrasing_still_matches`

- **`reason`:** `"INTENT-3 §5.1: 'a capable engine generalizes beyond [the templates] and recognizes unseen phrasings'. Generalization is an engine capability the spec frames as expected/SHOULD, not a MUST (§1.1 leaves matching unconstrained); the padacioso driver this harness uses is a literal matcher and does not generalize to 'could you play something relaxing'. A neural engine (padatious) would pass this."`

### Sections with no test

No suite cites §5.6 (required keywords, the `.required` resource), and no test asserts it. The section entered the spec after the suite was written.

## OVOS-CONTEXT-1

The carrier clauses (§2 entry/`session.intent_context` field, §3 key
shapes, §4.1 forward/reply propagation, §8 read-only carry-through) are
green. They ride on `ovos-bus-client`'s spec session.

The engine gating clauses (§6 `requires_context`, §6.1 `excludes_context`)
are now green too, against the merged per-engine gating (padacioso `@dev`
+ `ovos-spec-tools` `gate_satisfied`).

`TestSec6RequiresContext` and `TestSec61ExcludesContext` register an
intent carrying the gate declaration inline and assert both directions:
suppression when the gate is unsatisfied and a match when it is satisfied.
A pass cannot come from an engine that never consults the gate.

The remaining gaps are orchestrator-side. ovos-core still uses the legacy
frame-based `IntentContextManager`, and the flat decaying
`session.intent_context` model is not yet consumed, awaiting the
CONTEXT-1 store PR:

| Clause | Spec mandates | Test |
|--------|---------------|------|
| §5.3 | `ovos.session.sync` merges `intent_context` entry-by-entry (set / null-delete) | `TestSec53SessionSyncMerge` |
| §4 | per-utterance decay: prune dead entries before match, decrement `turns_remaining` after | `TestSec4Decay` |
| §7 | a `requires_context` key naming an unfilled slot is promoted into `Match.slots` | `TestSec7ContextSuppliedSlot` |

## OVOS-FALLBACK-1

### §4: registration topic name

- **Spec mandates:** a fallback skill registers on `ovos.fallback.register`.

- **Current core:** consumes `ovos.skills.fallback.register`.

- **Test:** `TestSec4Registration.test_spec_register_topic_consumed`

- **`reason`:** `"ovos-core consumes 'ovos.skills.fallback.register'; FALLBACK-1 §4 defines 'ovos.fallback.register'"`

### §6.1: broadcast vs per-skill query

- **Spec view:** the query cycle is expressed per-skill
  (`<skill_id>.fallback.ping`).

- **Current core:** uses a single broadcast `ovos.skills.fallback.ping` /
  `ovos.skills.fallback.pong` query plus a per-skill `.response`. The
  suite's §6 query/response tests assert the broadcast topics core emits
  today and are therefore green. The per-skill-query shape is tracked in
  the suite's coverage map as the pending FALLBACK-1 §6.1 form, to be
  asserted when core moves to it.

## OVOS-GUI-1

The GUI-1 suite asserts the spec wire shape against the installed
`GUIInterface` producer and the `ovos_gui.namespace.NamespaceManager`
service. The producer predates the closed-vocabulary model of GUI-1. The
service follows the per-session routing model on the alpha channel only.

### §3.1 / §8.1: closed template vocabulary

- **Spec mandates:** a producer names only the `SYSTEM_*` templates of the
  closed §3.4 catalogue (`SYSTEM_text`, `SYSTEM_image`, `SYSTEM_face`, and
  others).

- **Current impl:** `GUIInterface` emits legacy CamelCase frame names
  (`SYSTEM_TextFrame`, `SYSTEM_ImageFrame`, `SYSTEM_Face`, and others)
  outside the catalogue.

- **Tests:** `TestSec3ClosedVocabulary.test_show_{text,image,face}_names_closed_vocabulary_template`,
  `TestSec81ProducerConformance.test_all_template_names_in_closed_vocabulary`

- **`reason`:** `"GUI-1 §3.1 MUST name only closed-vocabulary templates; …emits the legacy 'SYSTEM_*Frame' …not the spec 'SYSTEM_*'"`

### §3.3: absent optional keys omitted, never null

- **Spec mandates:** a producer omits an absent optional key rather than
  emitting it as JSON `null`.

- **Current impl:** `GUIInterface` emits `'__idle': None` and sets unset
  optional content keys (`title`/`caption`/`fill`, and others) to `None`.

- **Test:** `TestSec33TypingRules.test_absent_optional_keys_are_omitted_not_null`

### §3.5: local image resolved to a `data:` URI (closed on alpha, open on stable)

- **Spec mandates:** a producer resolves a local asset to a `data:` URI and
  MUST NOT place a bare filesystem path on the wire.

- **What closed it:** ovos-bus-client 2.11.21a1 added
  `GUIInterface._to_wire_image` and calls it from `show_image`, citing the
  clause at the call site. 2.11.20a1 still emitted the absolute path.

      2.11.19a1  no _to_wire_image   uploaded 2026-09-23T23:44:59
      2.11.20a1  no _to_wire_image   uploaded 2026-09-24T14:38:07
      2.11.21a1  _to_wire_image      uploaded 2026-09-24T23:25:23

  Driven both ways against the real package: on 2.11.21a1 the `image` key
  carries a `data:` URI and the test passes; on 2.11.20a1 it carries the
  absolute path of the test file and the test fails.

- **Why it reddened CI rather than passing quietly:** the marker was
  `xfail(strict=True)`, so the day the gap closed the cell turned red. dev's
  last green `integration` run was 2026-09-24 16:12, between the two
  releases, which is why dev looked healthy while the next push would not
  have been.

- **Still open on the stable channel.** The channels do not move together:
  the stable stack resolves ovos-bus-client 1.3.7 and emits the path.
  Removing the mark outright reddened the `stable` job, which is the
  channels disagreeing rather than the gap being open or closed fleet-wide.

- **Test:** `TestSec35ImageDelivery.test_local_image_resolved_to_data_uri`.
  The mark is conditional on `_producer_resolves_local_assets()`, a probe on
  `GUIInterface._to_wire_image` rather than a version compare, so the clause
  is a plain assertion wherever the capability is installed and stays xfail
  where it is not. The assertion itself is now the clause rather than the
  weaker "http or data:" it carried before: a local asset has no http
  reading, so that form passed any path beginning with those four letters.

### §4.1: producing namespace read from the context only

- **Spec mandates:** the GUI service reads the producing namespace from the
  `skill_id` of the Message context, never from `data`, and ignores a GUI
  Message whose context names no `skill_id`.

- **Current impl:** `ovos_gui.gui1.producing_namespace` falls back to
  `data['__from']` when the context names no `skill_id`. The architecture
  appendix `divergences.md`, "Producing namespace (GUI-1)", permits that
  fallback for one stable release cycle. The gap closes when ovos-gui
  removes the fallback after that cycle.

- **Test:** `TestSec41ServiceProducingNamespace.test_namespace_is_never_read_from_data`

### §3.2 / §4.2 / §8.3: service dispatches only `SYSTEM_*` templates (closed on alpha, open on stable and testing)

- **Spec mandates:** the GUI service recognises a template by the
  `SYSTEM_` prefix and MUST NOT dispatch to adapters as a template a
  `gui.page.show` whose first page is not `SYSTEM_*`. It MAY reject that
  page or route it to a deployment-specific legacy path.

- **What closed it:** ovos-gui 1.6.0a1 hands a `SYSTEM_*` page to the
  adapter hook `dispatch_template` and a non-`SYSTEM_` page to
  `on_legacy_page`.

- **Still open on the stable and testing channels.** Their ovos-gui has no
  adapter contract: `NamespaceManager.handle_show_page` loads any page name
  and sends it to the QML client. The cell fails there on its assertion and
  is listed in `test/channel_gaps/`.

- **Test:** `TestSec32ServiceTemplateGate.test_non_system_page_not_dispatched_as_template`

### §4.3 / §5.1 / §8.3: independent namespace stack per `session_id` (closed on alpha, open on stable and testing)

- **Spec mandates:** the GUI service maintains an independent namespace
  stack per `session_id` and routes a GUI Message solely by its
  `session_id`. An absent or empty `session_id` is `"default"`.

- **What closed it:** ovos-gui 1.6.0a1 keeps one `GUISession` per
  `session_id` in `NamespaceManager.sessions`. Each one holds its own
  `loaded_namespaces` and `active_namespaces`.

- **Still open on the stable and testing channels.** Their
  `NamespaceManager` keeps a single flat
  `loaded_namespaces`/`active_namespaces` and never reads
  `context.session`, so two sessions share one stack. The cells fail there
  on their assertions and are listed in `test/channel_gaps/`.

- **Tests:** `TestSec43Sec5PerSessionRouting.test_independent_stack_per_session`,
  `.test_absent_session_routes_to_default`,
  `.test_empty_session_id_routes_to_default`

### Sections with no test

No suite cites §5.4 (notifications) and §6.9.1 (ambient data), and no test asserts them. Both sections entered the spec after the suite was written.

### §4.1: the diagnostic for a Message with no `skill_id` has no test

§4.1 takes the producing namespace from the context `skill_id`. The suite
asserts that a producer sets it and that the service ignores a Message with
none. No test asserts the second half of that rule: the service MUST emit an
observable diagnostic that names the `type` of the ignored Message.

## OVOS-BRIDGE-1

The bus-observable composition primitives the bridge relies on (MSG-1
`.reply()` source/destination swap, `site_id` survival through
derivations, session preservation across the orchestrator round) are
already conformant in the stack. One gap remains:

### §3.3: absent `site_id` MUST NOT infer a default

- **Spec mandates:** when neither client nor bridge supplies a `site_id`
  the field is absent. Consumers treat absence as an unknown group and
  MUST NOT infer a default.

- **Current impl:** `ovos-bus-client` `Session` defaults `site_id` to the
  sentinel string `'unknown'` instead of leaving the field absent.

- **Test:** `TestSec33SiteId.test_absent_site_id_yields_no_default`

- **`reason`:** `"BRIDGE-1 §3.3 MUST NOT infer a default: an unsupplied site_id is absent; ovos-bus-client Session defaults site_id to the sentinel string 'unknown' instead of leaving the field absent"`

The bridge's own MUSTs that require a bridge component to exist (§3.1
source stamping, §3.4.2 managing-mode synthesis, §4.4 disconnect
deregister emission, §5 grace-period discard) are not executable here.

No bridge is installed (the reference implementation is HiveMind), and
they are recorded as `# not bus-observable (no bridge in stack)` skips
rather than gaps.

## OVOS-AUDIO-IN-1

### §5.1: STT input-language resolution order

- **Spec mandates:** select the STT input language as
  `session.detected_lang` > `session.request_lang` > `session.lang` (first
  present, non-empty wins), reflected on the emitted utterance's `data.lang`
  (`stt_lang` normally matches).

- **Current impl:** `OVOSDinkumVoiceService._stt_text` resolves the language
  from `stt_context.get("lang")` or the deployment config default, and never
  consults `session.detected_lang` / `session.request_lang` / `session.lang`.

- **Test:** `TestSec51LanguageResolution.test_language_resolution_precedence`

- **`reason`:** `"AUDIO-IN-1 §5.1 MUST resolve the STT input language as detected_lang > request_lang > lang from the session; OVOSDinkumVoiceService._stt_text resolves it from stt_context.get('lang') or the deployment config default and never consults session.detected_lang / session.request_lang / session.lang"`

## OVOS-AUDIO-1

### §4.4: the listen flag is named `listen`

- **Spec mandates:** "When a received Message carries `listen: true`, the audio
  output service MUST emit `ovos.mic.listen` after all audio for that utterance
  has completed and after `ovos.audio.output.ended`." The field is `listen`,
  defined by OVOS-PIPELINE-1 §9.6.

- **Current impl:** `ovos_audio/service.py` reads `expect_response` off the
  `ovos.utterance.speak` payload, so a producer that sends the spec field gets
  no microphone re-open and the follow-up turn is lost.

- **Test:** `TestSec44ListenFlag.test_mic_listen_after_listen_true`

- **`reason`:** `"OVOS-AUDIO-1 §4.4 MUST: when a received ovos.utterance.speak carries listen: true, the audio output service MUST emit ovos.mic.listen after playback and after ovos.audio.output.ended. ovos_audio/service.py reads only the legacy expect_response key on that path, so the spec field never re-opens the microphone."`

### Sections with no test

No suite cites §5.4 (mouth shapes), and no test asserts it. The section entered the spec after the suite was written.

## OVOS-OCP-1

### §5: per-session now-playing isolation

- **Spec mandates:** the Virtual Media Player is per session. An orchestrator
  serving multiple concurrent sessions MUST keep each session's now-playing,
  queue, and transport state isolated — a `pause` for session A MUST NOT
  affect session B.

- **Current impl:** the `ovos-media` `OCPMediaPlayer` holds a single global
  `NowPlaying` and one `PlayerState`, and does not read `context.session` to
  select a per-session player, so two concurrent sessions collide on one
  player. This is the design-probe counterpart of GUI-1's
  `TestSec43Sec5PerSessionRouting`: a single `OCPPlayerHarness` cannot host
  two concurrent player instances, so the test asserts the structural
  precondition isolation requires (state keyed by `session_id`).

- **Test:** `TestSec5SessionScoping.test_now_playing_is_scoped_per_session`

- **`reason`:** `"OVOS-OCP-1 §5 MUST keep each session's now-playing / queue / transport state isolated (a pause for session A MUST NOT affect session B); the ovos-media OCPMediaPlayer holds a single global NowPlaying and one PlayerState and does not read context.session to select a per-session player, so two concurrent sessions collide on one player"`

### §4.3: pause with no media MUST be a no-op

- **Spec mandates:** "issuing pause with nothing playing is a no-op, not an
  error."

- **Current impl:** the `ovos-media` `OCPMediaPlayer` transitions to PAUSED
  on a bare pause request with no now-playing media, instead of doing
  nothing.

- **Test:** `TestSec43ControlRequests.test_pause_is_noop_with_no_media`

- **`reason`:** `"OVOS-OCP-1 §4.3 MUST: 'issuing pause with nothing playing is a no-op, not an error'; the ovos-media player transitions to PAUSED on a bare pause request with no now-playing media."`

## OVOS-PERSONA-1

The summon / release / ask / list / check routes, the active-persona catch-all
(§7.2), `Match.lang` (§7.4), the handler speak contract (§8.1), and the
`ovos.persona.*` discovery / broadcast surface (§8.5, §8.7, §11) are green
against the pinned persona plugin. One behavior gap remains.

### §7.1: unsupported `persona_id` MUST decline

- **Spec mandates:** when `session.persona_id` is set to a value the plugin
  does not support, `match` returns `None` (let another stage handle it) — no
  `persona:*` dispatch fires.

- **Current impl:** the plugin still claims (`persona:query` / fallback)
  instead of declining.

- **Test:** `TestSec4NoPersonaMode.test_unsupported_persona_id_declines`

- **`reason`:** `"PERSONA-1 §7.1 MUST return None when session.persona_id is set to an UNSUPPORTED value; the plugin still claims (persona:query / fallback) instead of declining"`

## OVOS-COMMON-QUERY-1

The discovery poll (§6.1 ping / §6.2 pong), the no-winner path (§9 → fallback,
no spurious speak), and the skill-side spec response topic (§7.1
`<skill_id>.common_query.response`) are green. The answer phase (§7 onward) is
not reachable in the pinned stack: `ovos-common-query-pipeline-plugin` 1.1.13a1
iterates `session.blacklisted_skills` unconditionally, which defaults to `None`
under `ovos-bus-client>=2.4`, so every winning-contest path raises
`TypeError: 'NoneType' object is not iterable` before completing. Each clause
below therefore carries both its spec-vs-legacy divergence AND that crash.

| Clause | Spec mandates | Test | `reason` |
|--------|---------------|------|----------|
| §6.1 | broadcast the ping for each accepted utterance (gate → poll → collect) | `TestSec6Poll.test_ping_rebroadcast_per_utterance` | `"COMMON-QUERY-1 §6.1 MUST broadcast the ping for each accepted utterance (gate -> poll -> collect); the pinned plugin pings only once at load for discovery and never re-broadcasts during match, so no per-utterance ping is observable"` |
| §3 | dispatch the winning contest on `<pipeline_id>:common_query` | `TestSec3ReservedIntent.test_dispatch_topic_is_reserved_common_query` | `"COMMON-QUERY-1 §3 MUST dispatch the winning contest on '<pipeline_id>:common_query'; the pinned plugin would dispatch legacy 'question:action.<skill_id>', and in this stack the contest crashes (blacklisted_skills None) before any dispatch"` |
| §7.1 | request full answers via `<skill_id>:common_query` | `TestSec7AnswerCollection.test_full_answer_request_topic` | `"COMMON-QUERY-1 §7.1 MUST request full answers via '<skill_id>:common_query'; the pinned plugin uses legacy broadcast 'question:query', and the contest crashes (blacklisted_skills None) before requesting anyway"` |
| §9 | `Match.skill_id` = the plugin's own `pipeline_id` | `TestSec9And10WinningContest.test_match_skill_id_is_pipeline_id` | `"COMMON-QUERY-1 §9 MUST set Match.skill_id = the plugin's own pipeline_id; the pinned plugin sets skill_id = the answering skill, and the contest crashes (blacklisted_skills None) before any dispatch"` |
| §9 | `slots.answer` = the selected answer string | `TestSec9And10WinningContest.test_match_slots_answer` | `"COMMON-QUERY-1 §9 MUST carry slots.answer = the selected answer string; the pinned plugin carries the answer in match_data/callback_data, and the contest crashes (blacklisted_skills None) before any dispatch"` |

## OVOS-TRANSFORM-1

The chain semantics (§1 run-to-completion, §4 ascending-priority order), the
per-type IO contracts (§3.2 utterance, §3.3 metadata, §3.4 intent-capture
enrichment), error handling (§7), the `<type>_transformer_ids` stamp (§1.3),
and cancellation (§8.1) are green against the ovos-core transformer services.
The §5.1 preference fields make the round trip on the wire. Three behavior
gaps remain.

### §3.4 / §9: the identity backstop misses an in-place mutation

- **Spec mandates:** if a transformer returns a `Match` whose `skill_id` or
  `intent_name` differs from its input, the orchestrator MUST treat it as a §7
  shape violation — discard the output and proceed with the prior `Match`
  unchanged.

- **Current impl:** `IntentTransformersService.transform` enforces the
  invariant by comparing the returned `Match` against the input one, which
  catches a transformer that builds a new `Match`. A transformer that assigns
  to `intent.skill_id` and returns the object it was handed compares equal to
  itself, so the hijacked identity is dispatched.

- **Test:** `TestSec34Intent.test_skill_id_invariant_enforced_against_in_place_mutation`

- **`reason`:** `"OVOS-TRANSFORM-1 §3.4 / §9 MUST: a transformer that changes the dispatch identity is a §7 shape violation — the orchestrator MUST discard the output and proceed with the prior Match unchanged. IntentTransformersService.transform compares the returned Match against the input Match, so a transformer that mutates its input in place and returns the same object passes the check and the hijacked skill_id is dispatched."`

### §5.2 / §5.3: no runner reads the per-session transformer fields

- **Spec mandates:** twelve session fields select the chain per session — six
  `<type>_transformers` preference fields and six
  `blacklisted_<type>_transformers` policy fields, composed by §5.3 so policy
  overrides preference.

- **Current impl:** `ovos-bus-client` registers the six preference fields but
  none of the six policy fields, and the runner services resolve their chain
  once from deployer configuration into the process-wide
  `TransformersService.plugins` list. Neither channel is read off the session,
  so every session on an orchestrator runs the same chain.

- **Test:** `TestSec5PerSessionOverrides.test_session_denylist_suppresses_a_transformer`

- **`reason`:** `"OVOS-TRANSFORM-1 §5.2/§5.3 MUST: the policy channel blacklisted_<type>_transformers denies a transformer for the session that carries it. The session carries the field, but the runner services resolve their chain once from deployer config into the process-wide TransformersService.plugins list and never read the session off the context, so a per-session denylist carried on the wire has no effect."`

### §3.0: bidirectional `lang` threaded through every chain

- **Spec mandates:** the orchestrator threads a bidirectional `lang` parameter
  through the audio / utterance / dialog / TTS chains (input AND output of each
  transform call).

- **Current impl:** the installed transformer templates take no `lang`
  parameter — `UtteranceTransformer.transform(utterances, context)`,
  `DialogTransformer.transform(dialog, context)`, and so on.

- **Test:** `TestSec30Lang.test_lang_is_a_threaded_parameter`

- **`reason`:** `"OVOS-TRANSFORM-1 §3.0 MUST: the orchestrator threads a bidirectional lang parameter through the audio/utterance/dialog/TTS chains (input AND output of each transform call). The installed transformer templates take no lang parameter."`

### Sections with no test

No suite cites §3.7 (typed-slots transformers), and no test asserts it. The section entered the spec after the suite was written.

## OVOS-SCHEDULER-1

### §3.1: the `data` cap counts UTF-8 bytes

- **Spec mandates:** `data` is "at most 16384 bytes when serialized as compact
  UTF-8 JSON".

- **Current impl:** `ovos-bus-client` measures `json.dumps(data,
  separators=(",", ":"))` with its default `ensure_ascii`. A non-ASCII
  character counts as a six-byte `\uXXXX` escape, so a payload of 16368 UTF-8
  bytes made of `é` is refused with `payload_too_large`.

- **Test:** `TestSec31DataCap.test_the_cap_counts_utf8_bytes_not_escapes`

- **`reason`:** `"ovos-bus-client measures `data` with json.dumps' default ensure_ascii, so each non-ASCII character counts as a 6-byte \\uXXXX escape and a payload of 16368 UTF-8 bytes is refused; SCHEDULER-1 §3.1 caps the compact UTF-8 serialization"`

### §3.1: `misfire` accepts a value outside `late` and `skip`

- **Spec mandates:** `misfire` is `late` (default) or `skip`; a scheduler
  "validate[s] every field of §3.1" (§9#1).

- **Current impl:** `ovos-bus-client` accepts `misfire: "all"` and fires every
  missed occurrence.

- **Test:** `TestSec31Misfire.test_misfire_all_is_invalid_record`

- **`reason`:** `"ovos-bus-client accepts misfire `all` and fires every missed occurrence; SCHEDULER-1 §3.1 lists only `late` and `skip`, and §9 requires a scheduler to validate every field of §3.1"`

### §3.1: the context counts against the `data` cap

- **Spec mandates:** the cap of 16384 bytes is "measured on `data`" (§3.1);
  `payload_too_large` means `data` exceeds the cap (§4); the scheduler stores
  what arrived (§3.5).

- **Current impl:** `ovos-bus-client` also counts the message context against
  the cap. A small `data` with a 17 kB context is refused with
  `payload_too_large` ("context is 17057 bytes, the limit is 16384").

- **Test:** `TestSec31ContextOutsideTheCap.test_a_large_context_does_not_count_against_the_data_cap`

- **`reason`:** `"ovos-bus-client counts the message context against the data cap and refuses a small `data` with a 17 kB context as payload_too_large ('context is 17057 bytes'); SCHEDULER-1 §3.1 and §4 cap `data` only"`

### §4.3: `fired_late` is one instant

- **Spec mandates:** `fired_late` is "the instant fired under `late`, if any".
  `missed` is the array in the same sentence.

- **Current impl:** `ovos-bus-client` sends `fired_late` as an array, empty
  when nothing fired late. Under `late` at most one occurrence fires per
  schedule, so the array has one item.

- **Test:** `TestSec43MissedReport.test_fired_late_is_the_one_instant_fired`

- **`reason`:** `"ovos-bus-client sends `fired_late` as an array of instants; SCHEDULER-1 §4.3 says it is \"the instant fired under `late`\", one instant, and types `missed` as the array"`

  If the array is the intended shape, the text changes first (a specification
  change, which needs Miro's approval), and the test follows it.

### Questions about the text, not gaps in the stack

This does not carry an xfail. The suite asserts the part of the clause that has
one reading and names the rest here.

- §4.2 says a request that carries no context fires with the `scheduler` key
  alone. §3.1 makes a request with no `context["skill_id"]` `invalid_record`.
  A request always carries at least the `skill_id`, so the fire carries it too.
  The suite asserts the second rule.

## OVOS-INTENT-1

### Sections with no test

No suite cites §5.6 (typed slots), and no test asserts it. The section entered
the spec after the suite was written.

## OVOS-INTENT-2

### Sections with no test

No suite cites §2.3 (resource parity across locales) and §4.5 (the `.required`
resource), and no test asserts them. Both sections entered the spec after the
suite was written.

## OVOS-SESSION-1

### Sections with no test

No test asserts §2.3 (the closed set of session fields) and §2.5 (a malformed
session carrier). The suite file is shared with OVOS-SESSION-2 and cites §2.3
and §2.5 of that spec only. The ledger rows of SESSION-1 §2.5 are `gap`.

## OVOS-PIPELINE-1

### Sections with no test

No suite cites §4.5 (the candidate poll) and §9.7 (the `ovos.policy.denied`
diagnostic), and no test asserts them. Both sections entered the spec after the
suite was written.

## OVOS-INSTALL-1

The spec has no conformance suite. No section of `install-1.md` is asserted:
§1 (scope), §2, §2.1, §2.2 and §2.3 (topics, addressing and service names),
§3 (request), §4, §4.1 and §4.2 (reply topics and errors), §5 (enablement),
§6 (fan-out), §7, §7.1, §7.2, §7.3 and §7.4 (conformance of a service and of a
client), and §8 (pre-spec forms). Nothing about the shipped installing services
should be read as conformant until it is.

## OVOS-TOOLS-1

The spec has no conformance suite. No section of `tools-1.md` is asserted:
§1 (scope), §2 (governing rule), §3 (tool definition), §4, §4.1 and §4.2 (the
toolbox topics), §5 (tool service topics), §6 (predecessor topic) and §7
(conformance). Nothing about the shipped toolbox should be read as conformant
until it is.

## Back-compat matrix: known-red cells

The mixed-version matrix (`test/backcompat/`) has a second kind of gap: a
cell that is a real deployment shape, builds, and cannot run. The record is
`KNOWN_RED_CELLS` in `test/backcompat/cells.py`. `conftest.py` runs every
scenario in such a cell under `xfail(strict=False)` with the recorded
reason, so the job is green and the log still names each scenario that
fails. One test per entry, marked `known_red_tripwire` in
`test/backcompat/test_known_red_cells.py`, runs plain and asserts the
reason is still true against the packages the core venv resolved. The day
a release closes the gap, that test fails, which is the signal to drop the
entry and run the cell plain.

### Retired 2026-09-25: the two channel cells are carried by #271's emit-side twin

- **Cells:** `stable-skill/dev-core`, `testing-skill/dev-core`.

- **What the guard said:** the OVOS distro constraints file pins an
  ovos-workshop below the 9.3.2a1 canonical-binding boundary, so the skill
  side is suffixed-only against a dev core that canonicalizes at
  registration. `xfail(strict=True)`, with "XPASS here means the channel
  moved its pin past the boundary".

- **Why it went red:** the cells started passing, through four pushes at dev
  1f5ee23, and strict xfail turns a pass into a failure. The channel had
  not moved its pin. Every clause of the reason was still true at the head
  that reported the XPASS: ovos-workshop 3.4.0, ovos-bus-client 1.3.7, and
  ovos-padatious 2.2.5a1 still carrying `_dealias_intent_name`, so the
  matcher still folds and the primary dispatch is still canonical.

- **What actually carries them:** ovos-bus-client#271 has two rules, and the
  guard was retired against one of them. The receive-side rule
  canonicalizes suffixed traffic inside a modern client, and it cannot reach
  these cells, because the constraints file pins their client at 1.3.7. The
  emit-side rule sends a marked `.intent`-suffixed twin for every canonical
  intent topic, from whichever process calls `emit()` — here the dev core,
  whose client is 2.11.x. The skill's suffixed-only binding hears the twin.
  That is the frozen-image case the twin was written for.

- **Measured (T-4536, dev 1f5ee23, the venv pair built locally):**

      #271 mirror present (skill-side, receive-side probe)=False
      #271 mirror present (driver-side, emitter-side probe)=True
      OVOS_BUS_EMIT_LEGACY unset -> both handler tests XPASS
      OVOS_BUS_EMIT_LEGACY=0     -> both handler tests XFAIL

  The kill switch is the proof: with the twin off the gap comes straight
  back, so the twin is the whole of what closes it.

- **What replaces the guard:**
  `test_the_channel_cells_ride_the_emitter_side_twin` in
  `test_mixed_version_matrix.py`. It asserts the client is still below #271
  on the skill side, that the driver still emits the twin, that the matcher
  still folds, and that the skill still binds the suffixed topic — so the
  day any of those four moves, the reason is re-read rather than silently
  outlived.

- **The fleet finding stands:** a real stable or testing channel container
  still resolves ovos-bus-client 1.3.7, which is below #271. It is carried
  by the core it talks to, not by anything in its own image. A deployment
  that sets `OVOS_BUS_EMIT_LEGACY=0` breaks every such skill.

### C=old, M=new: the ovos-core 2.5.5a2 cohort cannot run current matchers

- **Cells:** `old-skill/old-core-new-matchers`, `new-skill/old-core-new-matchers`
  (venv `venv_core_old_matchers_new`).

- **The two sets:** the core cohort is ovos-core 2.5.5a2 with
  ovos-bus-client 2.7.0a1. That bus client emits `SpecMessage.SESSION_SYNC`
  on connect (removed in ovos-spec-tools 1.11.0a2, spec-tools#138) and calls
  `SessionManager._store` (removed in 1.10.1a1, spec-tools#116), so it needs
  ovos-spec-tools<=1.10.0a1. The matcher side is ovos-padatious 2.2.0a1
  (ovos-padatious-pipeline-plugin#158), which imports `REGISTERED_TYPES`,
  present from ovos-spec-tools 1.11.0a1 (spec-tools#137). No release
  satisfies both.

- **What the cell shows:** `build_venvs.sh` floors ovos-spec-tools with the
  matchers on this venv (`>=1.11.0a1`) and pins only the core packages to the
  cohort, so the venv resolves (2026-09-18: padatious 2.2.0a1, spec-tools
  1.13.0a1, bus-client 2.7.0a1). At run time the core's bus client raises
  `AttributeError('SESSION_SYNC')` on connect and reconnect-loops. Measured
  with the cell run plain: 13 failed, 2 errors, 58 passed. Under the entry:
  1 passed (the tripwire), 20 xfailed, 58 xpassed.

- **Why no pin fixes it:** an upper bound on padatious (`<2.2.0a1`) keeps the
  cell green and hides the break; the fleet ships floor pins only. Moving the
  spec-tools pin alone breaks the bus client. Before 2026-09-17 the cell was
  green because padatious 2.1.5a1 and below imported nothing above 1.10.0a1.

- **What closes it:** an ovos-core cohort whose bus client runs on
  ovos-spec-tools>=1.11.0a1 becomes the C=old vintage (which moves every
  venv that pins 2.5.5a2), or a padatious release that imports nothing above
  1.10.0a1. Until then ovos-padatious's own floor (declared `>=1.5.0a1`
  through 2.2.0a1) makes uv resolve the pair; the floor bump in
  ovos-padatious-pipeline-plugin makes uv refuse it at resolve time instead.

- **`reason`:** see `KNOWN_RED_CELLS` in `test/backcompat/cells.py`; the
  string is the canonical record.

## Follow-up: MUST-clause enumeration (INTENT-1/2/3/4, SESSION-1/2)

A spot-enumeration of each spec's MUST / MUST NOT clauses against its
conformance suite. The high-priority **[C]** clauses from the original sweep
now carry real conformance tests (or a strict-xfail where the installed stack
diverges); see the disposition below. The clauses still listed as remaining
need a capability the local stack cannot drive deterministically — a
strict-xfail added blind could XPASS on the CI stack and fail the run for the
wrong reason — so they stay documented here for a further follow-up.
Prioritized: **[C]** = correctness/security critical, **[N]** = normal.

### OVOS-INTENT-4 — malformed-registration rejection (§3.2 / §5.3 / §6.2)

**Now covered** (`test_intent4_conformance.py`):

- **[C]** §5.3 / §6.2 / §3.2 — `TestSec53MalformedRejection`: a malformed
  registration (`ovos.intent.register.template` with no `samples`,
  `ovos.entity.register` with an empty value-set) draws no `.response`/`.error`
  (§2 fire-and-forget holds for malformed too), is not indexed, and does not
  crash or corrupt the orchestrator — a subsequent well-formed registration on
  the same skill still matches (the bus-observable proxy for "MUST NOT index +
  no crash").
- **[C]** §8 — `TestSec8DeregisterUnregistered`: deregistering a
  never-registered skill is a no-op (no ack/error, a later registration still
  matches).

**Remaining** (not bus-observable / not deterministic here):

- **[C]** §5.3 WARN-log companion: "MUST log the rejection at WARN with
  `skill_id`, the offending value, and the rule violated" (spec §294, §361,
  §398, §728). A logging obligation with no bus emission — not observable
  through the harness. Would need a log-capture fixture.
- **[C]** §5.2 finer descriptors: combined `required` and `one_of` MUST NOT
  both be empty (spec §278); every vocabulary descriptor MUST carry a
  non-empty `samples` array (§284, §286). The keyword-engine §5 spec topic is
  itself still an xfail against `PADACIOSO_HIGH` (a template driver), so the
  per-descriptor keyword-rejection path is not deterministically drivable in
  this combo; the template `samples`-missing case is the one exercised above.
  The per-role overlap rule (§281) is covered as an xfail in the INTENT-3 suite.
- §2 / §11: `intent_name` MUST NOT be one reserved by another spec (§276) — the
  `stop` case **is** covered (STOP-1 §2 xfail); other reserved names
  (`common_query`, `converse`) are not enumerated.

### OVOS-SESSION-1 — wire-shape MUSTs (§2.1 / §3.1 / §5 / §6)

**Now covered** (`test_session_conformance.py`):

- **[C]** §2.1 — `TestSec21OmissionAndNull`: an omitted field resolves to the
  deployment default, and an explicit `null` is treated as omitted (not a
  deferral sentinel) — the consumer substitutes the default and does not reject
  (spec §64, §71). Green against the installed bus-client.
- **[C]** §3.1 keying (spec §227) — `TestSec31PerSessionKeying`: per-session
  state is keyed on `session_id`; an active handler in session A is not visible
  to session B. This is the generic form of the MUST the GUI-1 §5 and OCP-1 §5
  xfails track for those two consumers.
- **[C]** §3.1 identity — `TestSec31SessionIdentity`: an empty/absent session
  MUST resolve to `session_id: "default"` (spec §95, §99). Green on
  `ovos-bus-client>=2.11.47a1`. The stable and testing channels pin an older
  release that mints a random uuid.

**Remaining** (need a capability not present / not deterministic here):

- **[C]** §6: within `session`, "numbers MUST be finite (no NaN, no
  infinities)" and "a consumer that cannot parse `session` as a JSON object
  MUST treat it as malformed" (spec §574, §578). MSG-1 covers this for the
  envelope; the session-object-specific path is not separately asserted (JSON
  cannot carry NaN on the wire, so driving it needs a crafted non-JSON payload).
- **[C]** §4.1 default materialization on derivation: a materialized default
  MUST set `session_id: "default"` and MUST NOT populate no-behaviour fields
  (spec §553). Needs an orchestrator derivation from a no-`session` source; not
  cleanly drivable in this combo.
- **[N]** §5: `secondary_langs` MUST NOT contain `lang` and MUST NOT contain
  duplicates (spec §301); `request_lang` MUST NOT be treated as a guarantee
  (§400). Language-signal invariants — unasserted.
- **[N]** §7 (derivation): "a consumer that derives a Message MUST NOT strip
  session fields it does not understand" (spec §536). BRIDGE-1 asserts session
  **preservation** through the orchestrator round; the unknown-field-preservation
  MUST on an arbitrary consumer derivation is not separately asserted.

### OVOS-SESSION-2 — ownership / statelessness MUSTs

**Now covered** (`test_session_conformance.py`):

- **[C]** §2.1 (spec §543) — `TestSec21BusStateless`: the message bus is
  stateless with respect to session — a Message carrying a session is delivered
  to a bus observer byte-identical; the bus does not interpret, mutate, or
  persist it.
- **[C]** §5.1 (spec §347, §355) — `TestPreSpecSessionSyncShim`: the retiring
  pre-spec `ovos.session.sync` push folds `Message.data.session` (or
  `context.session`) field-by-field into the default session, merging
  `intent_context` entry-by-entry per CONTEXT-1 §5.3, and reflects the merged
  state on the next round. `SessionManager.handle_session_sync`
  (`ovos-bus-client>=2.11.13a1`) is the fold; ovos-core carries no core-side
  handler for the push at all (PR #935, merged 164455c, `ovos-core>=3.2.10a1`).

**Remaining**:

- **[N]** a client MUST make every round self-sufficient via the session
  (spec §625); a component MUST NOT rely on async bus events for session state
  (§596). Client-contract MUSTs — no client in the stack, not bus-observable;
  listed for completeness.

### OVOS-INTENT-1 / INTENT-2 / INTENT-3

INTENT-1 (grammar) and INTENT-2 (locale formats) are asserted against
`ovos_spec_tools` clause-by-clause and are thoroughly covered (see their
coverage maps — every §2–§5 MUST/MUST NOT has a green or xfail row). INTENT-3
covers the identity triple, the four constraint roles, and the match MUSTs;
its two validation MUSTs (§4.2 declare-a-constraint, §4.2 role-overlap) are
already xfail. No additional uncovered MUSTs were found in these three beyond
the INTENT-4 registration-validation overlap noted above (INTENT-3 §5.3
required-slot rules are noted engine-specific in that suite).

## How a gap closes

1. Pin the implementation branch(es) that close the gap in
   `requirements.txt` ([testing-combos.md](testing-combos.md)).

2. Open a PR. CI runs the suite. Each closed clause fails with
   `[XPASS(strict)]` until its marker is removed in the same PR.

3. After the impl branch merges and the ref is flipped to `@dev`, remove
   the `xfail` marker so the clause becomes a plain green conformance
   requirement.

## See also

- [coverage.md](coverage.md): every clause and its status.
- [writing-conformance-tests.md](writing-conformance-tests.md#the-xfail-discipline):
  the discipline these markers follow.

---
[← CI](ci.md) · [Home](../README.md)
