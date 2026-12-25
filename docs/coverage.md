# Coverage
<!-- agent-hint
covers: the status of each spec clause by suite, the xfail count tool, the clause tool and the clause ledger
source: test/conformance, test/meta/architecture.sha, test/meta/clause_ledger.tsv, tools/xfail_count.py, tools/must_clauses.py, tools/clause_ledger.py
generated: no
verify: python3 docs/check_examples.py
see: known-gaps.md
-->

This page records which [`OpenVoiceOS/architecture`](https://github.com/OpenVoiceOS/architecture)
specs the harness tests, which sections each suite asserts, and the status of each.

Status legend:

- **green**: the stack meets the clause. The test asserts the spec behaviour and passes.
- **xfail**: a known gap (see [known-gaps.md](known-gaps.md)). The test asserts the spec behaviour,
  and the stack does not meet it.
- **skip**: the clause needs a component that the stack under test does not hold, such as a bridge.
  The row names the component.

## Top-level matrix

The pinned corpus (`test/meta/architecture.sha`) carries 23 specs. 21 of them have a conformance suite.
OVOS-INSTALL-1 and OVOS-TOOLS-1 have none. Every spec has its own `## OVOS-...` section below.
`test/meta/` reads the count and the section list from the pinned corpus, so this page holds a section for each spec.
SESSION-1 and SESSION-2 share one suite. INTENT-4 has a suite for the orchestrator and a suite for each plugin.

| Architecture spec | Spec ID | Suite | Status |
|-------------------|---------|-------|--------|
| Utterance Lifecycle and Pipeline | OVOS-PIPELINE-1 | `test_pipeline1_conformance.py` | implemented |
| Stop Pipeline Plugin | OVOS-STOP-1 | `test_stop1_conformance.py` | implemented |
| Intent & Entity Registration Bus Contract | OVOS-INTENT-4 | `test_intent4_conformance.py` (orchestrator) + `test_intent4_plugins_conformance.py` (per-plugin) | implemented |
| Active Handlers & Interactive Response | OVOS-CONVERSE-1 | `test_converse1_conformance.py` | implemented |
| Fallback Pipeline Plugin | OVOS-FALLBACK-1 | `test_fallback1_conformance.py` | implemented |
| Session Specification | OVOS-SESSION-1 | `test_session_conformance.py` | implemented |
| Session Lifecycle & State Ownership | OVOS-SESSION-2 | `test_session_conformance.py` | implemented |
| Bus Message | OVOS-MSG-1 | `test_msg1_conformance.py` (envelope) + `test_msg1_producers_conformance.py` (§3.3 producers on a real bus) | implemented |
| Audio Input Service | OVOS-AUDIO-IN-1 | `test_audio_in_conformance.py` | implemented |
| Audio Output Service | OVOS-AUDIO-1 | `test_audio_out_conformance.py` | implemented |
| Bus Bridge & Opaque Relay | OVOS-BRIDGE-1 | `test_bridge1_conformance.py` | implemented |
| Common Query Pipeline Plugin | OVOS-COMMON-QUERY-1 | `test_common_query1_conformance.py` | implemented |
| GUI Display Subsystem | OVOS-GUI-1 | `test_gui1_conformance.py` | implemented |
| Sentence Template Grammar | OVOS-INTENT-1 | `test_intent1_conformance.py` | implemented |
| Locale Resource Formats | OVOS-INTENT-2 | `test_intent2_conformance.py` | implemented |
| Intent Definition | OVOS-INTENT-3 | `test_intent3_conformance.py` | implemented |
| Intent Context | OVOS-CONTEXT-1 | `test_context1_conformance.py` | implemented |
| OVOS Common Playback (OCP) | OVOS-OCP-1 | `test_ocp1_conformance.py` | implemented |
| Persona Pipeline Plugin | OVOS-PERSONA-1 | `test_persona1_conformance.py` | implemented |
| Transformer Plugins | OVOS-TRANSFORM-1 | `test_transform1_conformance.py` | implemented |
| Scheduled Events | OVOS-SCHEDULER-1 | `test_scheduler1_conformance.py` | implemented |
| Plugin Installation | OVOS-INSTALL-1 | — | no suite |
| Agent Tools | OVOS-TOOLS-1 | — | no suite |

---

## OVOS-PIPELINE-1 — `test_pipeline1_conformance.py`

*Utterance Lifecycle and Pipeline Specification.* Asserts the §11
conformance clauses and the message-shape rules against the ovos-core
orchestrator. No test of this suite has an `xfail` mark.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec5EffectivePipeline` | §5.1 | A known stage in `session.pipeline` matches & dispatches. An unknown `pipeline_id` is skipped, not aborted. | green |
| `TestSec53BlacklistBackstop` | §5.3 | A match whose `skill_id` is in `session.blacklisted_skills` is suppressed (orchestrator backstop). Utterance still terminates. | green |
| `TestSec95EndMarker` | §6.4, §9.5 | Exactly one `ovos.utterance.handled` per utterance on the no-match and stop terminal paths. | green |
| `TestSec7Dispatch` | §7, §7.1 | Dispatch topic is exactly `<skill_id>:<intent_name>`. `data.utterance` forwarded verbatim. `context.skill_id` and the exact `context.pipeline_id` stamped. | green |
| `TestSec8HandlerTrio` | §8.1 | An accepted dispatch gets one `ovos.intent.handler.start` before it, then exactly one `ovos.intent.handler.complete` and no `error`. The end marker follows (§6.1, §6.4). | green |
| `TestSec91Entry` | §9.1 | An utterance fed on `ovos.utterance.handle` runs the lifecycle to the end-marker. One fed on the legacy `recognizer_loop:utterance` dispatches its intent once. | green |
| `TestSec92Matched` | §9.2 | A successful match emits `ovos.intent.matched`. | green |
| `TestSec93Unmatched` | §9.3 | No-match emits `ovos.intent.unmatched`. No test checks that it comes before the end-marker. | green |
| `TestSec96Speak` | §9.6 | A handler that speaks emits `ovos.utterance.speak` after its dispatch, with the session, the `utterance_id` and the `skill_id` of the dispatch. | green |
| `TestSec64Cancelled` | §6.4 | A `context['canceled']` utterance emits `ovos.utterance.cancelled`, terminates once, and never dispatches. | green |
| `TestSec81HandlerError` | §8.1 | A raising handler gets exactly one `ovos.intent.handler.error` and no `complete`, before the end-marker. The utterance still terminates with exactly one end-marker. | green |

## OVOS-STOP-1 — `test_stop1_conformance.py`

*Stop Pipeline Plugin Specification.* Asserts the §9 conformance clauses
and the §8 bus surface against the in-process stop pipeline of ovos-core, on a `FakeBus`.
`test_stop1_dual_emit_off_conformance.py` runs a subset of these clauses with the legacy bridge off.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec5GlobalStop` | §3.1, §4.1 step 1, §5.1, §5.3 | A generic `stop` with empty active handlers terminates once and broadcasts `ovos.stop` one time. | green |
| `TestSec5GlobalStop.test_global_stop_dispatch_topic` | §3.1, §5.2 | Global stop dispatched on `<pipeline_id>:global_stop` of the stop plugin. | green |
| `TestSec42PingPong.test_ping_broadcast_topic` / `.test_pong_reply_from_active_skill` | §4.1 step 2, §4.2 | With active handlers, the stop plugin broadcasts `ovos.stop.ping` and collects `ovos.stop.pong`. Only a skill that pongs `can_handle: True` is dispatched the targeted stop. | green |
| `TestSec43PerSkillStop` | §4.1 step 3, §4.3, §4 | An active skill yields a targeted `<skill_id>:stop` (not the broadcast). No active skill escalates to the `ovos.stop` global. | green |
| `TestSec31Declines` | §3.1, §4.2 | An utterance with no stop vocabulary gives no stop and no ping. `ovos.stop.ping` is a reply of the utterance: its source and destination are swapped. | green |
| `TestSec41Candidates` | §4.1 | A positive pong from a skill that is not active selects nothing. The plugin's own entry is not a stop target, and a list that holds only that entry gives the global stop. | green |
| `TestSec6Session` | §3.2, §4.1, §6.2, §6.3 | A targeted stop removes only its target from `active_handlers`, and a global stop removes each skill entry. Explicit global vocabulary gives the global stop (advisory: §3.2 is a SHOULD). A blacklisted skill and a blacklisted `<skill_id>:stop` get no stop, and a session with no candidate left gives no stop of any kind. | green |
| `TestSec2ReservedName.test_reserved_stop_registration_not_dispatched` | §2 (+ INTENT-4 §5.3 / PIPELINE-1 §7.3) | A registration naming the reserved `stop` is malformed and must not become matchable. | **xfail** (the `padacioso` engine indexes it from the legacy registration topic) |

## OVOS-INTENT-4 — `test_intent4_conformance.py`

*Intent and Entity Registration Bus Contract.* Asserts the §11 conformance
clauses and the §4 registration bus surface. The suite drives the `padacioso`
pipeline, a template engine. One clause is xfail: keyword registration (§5).

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2FireAndForget` | §2 | A registration is fire-and-forget — no `.response`, ack, or error event. | green |
| `TestSec5KeywordRegistration.test_spec_keyword_registration_is_matchable` | §5 | `ovos.intent.register.keyword` makes an intent matchable. | **xfail** (the suite drives a template engine, and the test payload has no required vocabulary) |
| `TestSec6TemplateRegistration` | §6 | `ovos.intent.register.template` makes an intent matchable. | green |
| `TestSec7EntityRegistration` | §7, §2 | `ovos.entity.register` value-set hint is accepted with no ack/error. | green |
| `TestSec82Deregister` | §8.2 | `ovos.intent.deregister` removes one intent. | green |
| `TestSec83EntityDeregister` | §8.3 | `ovos.entity.deregister` draws no error event. No test checks that the entity is removed. | green |
| `TestSec84SkillDeregister` | §8.4 | `ovos.skill.deregister` removes a whole skill's intents. | green |
| `TestSec85Disable` | §8.5 | `ovos.intent.disable` suppresses an intent. | green |
| `TestSec85Enable` | §8.5 | `ovos.intent.enable` re-arms a disabled intent. | green |
| `TestSec10Introspection` | §10.1, §10.2 | `ovos.intent.list` / `ovos.intent.describe` introspection responds. | green |
| `TestSec53MalformedRejection` | §2, §3.2, §5.3, §6.2 | A template registration with no `samples` draws no ack and no error. After it, and after an entity with an empty value-set, a well-formed registration on the same skill matches. No test checks that the malformed payload is not indexed. The §5.3 WARN-log rule is not bus-observable. | green |
| `TestSec8DeregisterUnregistered` | §8 | Deregistering a never-registered skill is a no-op — no ack/error, and a later well-formed registration still matches. | green |

## OVOS-INTENT-4 (per-plugin) — `test_intent4_plugins_conformance.py`

*Per-plugin registration compliance.* Where the orchestrator suite above
asserts the INTENT-4 bus contract against ovos-core, this data-driven suite
asserts it against each individual intent-pipeline plugin: that the matcher
consumes the INTENT-4 spec registration topic (§5 keyword / §6 template) and
becomes matchable, and that the legacy registration path still matches
(back-compat). One `E2EPipelineHarness` subclass is generated per plugin
from the module-level `PLUGINS` registry. A plugin absent from the
installed combo skips its own case.

Engine kind selects the spec topic. Keyword engines (adapt, palavreado)
consume `ovos.intent.register.keyword`. Template engines (padacioso,
nebulento, padatious, m2v, linha-fina, markov) consume
`ovos.intent.register.template`.

| Plugin | Engine | `test_spec_registration_is_matchable` | `test_legacy_registration_still_matches` |
|--------|--------|----------------------------------------|-------------------------------------------|
| adapt | keyword | green | green |
| palavreado | keyword | green | green |
| padacioso | template | green | green |
| nebulento | template | green | green |
| padatious | template | green | green |
| m2v | template | green | green |
| linha-fina | template | green | green |
| markov | template | green | green |

No entry of `PLUGINS` marks a test as `xfail`. The m2v case runs in prototype mode with
the model `minishlab/potion-base-2M`.

## OVOS-CONVERSE-1 — `test_converse1_conformance.py`

*Active Handlers and Interactive Response Specification.* Driven by the
real `ovos-skill-parrot` fixture against ovos-core's in-process converse
pipeline.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec3Activation` | §3 | Dispatching to a converse-capable skill records it as an active converse owner of the session. | green |
| `TestSec4ConverseRoundTrip` | §4, §6.4 | An active owner consumes the follow-up via `converse:skill` before normal matching. Parrot echoes it. Terminates once. | green |
| `TestSec4Decline` | §4 | With no active owner, converse declines and the utterance falls through to the normal pipeline (no `converse:skill`). | green |
| `TestSec21OwnerOrdering.test_most_recent_owner_first` | §2.1 | The owner that is activated last is at the head of `active_skills` (index 0). | green |
| `TestSec21OwnerOrdering.test_converse_handlers_reflects_owner` | §2.1 | `session.converse_handlers` contains the active owner. No test checks its position. | green |

## OVOS-FALLBACK-1 — `test_fallback1_conformance.py`

*Fallback Pipeline Plugin Specification.* Driven by the
`ovos-skill-fallback-unknown` catch-all skill (priority 100). The fallback stage
follows the matcher, so it runs only on a no-match.

`test_solvers_conformance.py` asserts the contract against the reference fallback skill, and against the
reference question solver for OVOS-PERSONA-1. `test_fallback_ping_wire_twin.py` checks the two names of the
fallback ping: ovos-core emits the legacy name `ovos.skills.fallback.ping`, a `FallbackSkill` subscribes to the
legacy name only, and the `FakeBus` of ovos-utils delivers a message on `ovos.fallback.ping` to that subscriber one time.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec5FallbackOrdering` | §5, §6.4, §6 | Fallback fires only after matchers decline. The query (ping) precedes any handler dispatch. | green |
| `TestSec6QueryResponse` | §6.1, §6.2, §6.4 | The query cycle emits `ovos.skills.fallback.ping`/`.pong`. The chosen skill emits `ovos.skills.fallback.<skill_id>.response`. Terminates once. | green |
| `TestSec5Priority` | §5 | Two registrations keep their `priority` in the registry of the fallback service. No test checks the order in which the service offers an utterance. | green |
| `TestSec4Registration.test_spec_register_topic_consumed` | §3.1 | Registering on `ovos.fallback.register` makes the handler poolable. | **xfail** (core consumes `ovos.skills.fallback.register`. The test also registers no real skill and runs no stage for its priority, so it cannot pass) |

## OVOS-SESSION-1 / OVOS-SESSION-2 — `test_session_conformance.py`

*Session Specification* and *Session Lifecycle and State Ownership
Specification.* A cross-cutting suite over the session-resident state that
PIPELINE-1, CONVERSE-1, and FALLBACK-1 each own, asserting the orchestrator
carries, updates, and echoes the session correctly. Spec session-field
names and their legacy carriers are both asserted.

| Class | Owning spec clause | Asserts | Status |
|-------|--------------------|---------|--------|
| `TestActiveHandlerRecency` | PIPELINE-1 §7.1 | Dispatch records the skill in the session's active list (echoed on the response). Re-activation is head-first dedup. | green |
| `TestActiveHandlerRecency.test_active_handlers_spec_field` | PIPELINE-1 §7.1 | `session.active_handlers` contains the dispatched skill. | green |
| `TestConverseOwnerOrdering` | CONVERSE-1 §2.1 | Converse owners ordered most-recently-activated first. | green |
| `TestConverseOwnerOrdering.test_converse_handlers_spec_field` | CONVERSE-1 §2.1 | `session.converse_handlers` contains the active owner. | green |
| `TestResponseMode.test_get_response_enable_sets_response_state` | CONVERSE-1 §2.2 | Enabling get-response marks the skill RESPONSE. Disabling clears it back to INTENT. | green |
| `TestResponseMode.test_response_mode_spec_field` | CONVERSE-1 §2.2 | `session.response_mode` names the owner holding response mode. | green |
| `TestFallbackHandlersField` | FALLBACK-1 §4 | `session.fallback_handlers` is carried on the session. | green |
| `TestUpdatedSessionEcho` | SESSION-2 §2, §2.6 | The echoed session keeps the entry `session_id`. A pipeline-side mutation rides forward on the response. | green |
| `TestSec26HandlerBoundaryMutation` | SESSION-2 §2.6 | A handler-boundary mutation made through `SessionManager.get(message)` rides `forward`/`reply`/`response`, and the same on `CollectionMessage`/`GUIMessage`. A mutation with no derived Message has no bus-visible effect. `SessionManager.bind` pins the round session for later `get`/derivation calls and refuses a non-store default-shaped session or a session-id mismatch. Needs `ovos-bus-client>=2.11.4a1` and `ovos-spec-tools>=1.10.4a1` (`SessionManager.bind`). | green |
| `TestPreSpecSessionSyncShim` | SESSION-2 §5.1, §2.2, §2.7 | The pre-spec `ovos.session.sync` push, folded by `SessionManager.handle_session_sync` rather than any core-side handler: a default-session push carried in `data["session"]` or `context["session"]` replaces only the fields it names and merges `intent_context` entry-by-entry (an omitted field is unchanged). `data` wins over a decoy `context` carrier on the same Message. A named-session push mid-round never touches that round's other fields or the unrelated default session. A push naming a session this process holds nowhere at all is ignored everywhere, including the registry. Every assertion reads the session off a `forward`-derived Message, not a registry lookup, except the last, which checks the registry gained no stray entry. Needs `ovos-bus-client>=2.11.13a1`. | green |
| `TestSec21OmissionAndNull` | SESSION-1 §2.1 | An omitted field resolves to the deployment default. An explicit `null` is treated as omitted (not a deferral sentinel) and is not rejected. | green |
| `TestSec31SessionIdentity` | SESSION-1 §3.1 | An empty session resolves to `session_id: "default"`. | green |
| `TestSec31PerSessionKeying` | SESSION-1 §3.1 | Per-session state is keyed on `session_id` — an active handler in session A is not visible to session B. | green |
| `TestSec21BusStateless` | SESSION-2 §2.1 | The bus leaves `session` byte-identical in transit — it does not interpret, mutate, or persist it. | green |
| `TestSec23DefaultStoreAcrossUtterances` | SESSION-2 §2.3, §5.1, §6.2 | ovos-core keeps the default session across utterances. An omitted field keeps the stored value, a present one replaces it, and `intent_context` merges entry by entry. | green |
| `TestSec22NamedSessionNotStored` | SESSION-2 §2.2, §6.2 | The orchestrator keeps no state for a named session between utterances. | green |
| `TestUnknownSessionKeys` | SESSION-1 §2.4, §4, §2.1. SESSION-2 §5.1 | A session key that a consumer does not know is carried on every derived Message. A `null` unknown key counts as omitted. | green |
| `TestSec65DefaultClientDoesNotSynthesise` | SESSION-2 §2.5, §6.5 | A client on the default session that adopted no session puts no session on the wire. | **xfail** (`ovos-bus-client` fills a session from its configuration) |
| `TestLocationTimezoneContract` | §3.5 | `location` keeps its `lat`, `lon` and `tz` keys through a serialize and deserialize round trip, and `Session.timezone` returns the zone of the session. A session time zone wins over the configured one, and an absent one falls back to it. | green |

---

## OVOS-GUI-1 — `test_gui1_conformance.py`

*GUI Display Subsystem Specification.* A bus-protocol spec with two
observable surfaces: the producer wire shape (driven through the real
`ovos_bus_client.apis.gui.GUIInterface` on a `FakeBus`) and the GUI service
contract (driven through `ovos_gui.namespace.NamespaceManager` on the core
bus). Rendering, adapter fan-out, and the QML client transport are not
bus-observable and are excluded with `# not bus-observable` notes.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2VoiceFirst` | §2.3 | The producer emits its wire protocol with no display/adapter attached (functions headless). | green |
| `TestSec3ClosedVocabulary.test_show_text_names_closed_vocabulary_template` / `.test_show_image_names_closed_vocabulary_template` / `.test_show_face_names_closed_vocabulary_template` | §3.1 | A producer names only closed-vocabulary `SYSTEM_*` templates. | **xfail** (the producer emits `SYSTEM_*Frame` and `SYSTEM_Face` names) |
| `TestSec3ClosedVocabulary.test_emitted_template_name_has_system_prefix` | §3.2 | The emitted template name has the `SYSTEM_` prefix. | green |
| `TestSec33TypingRules.test_absent_optional_keys_are_omitted_not_null` | §3.3 | A producer omits absent optional keys rather than emitting JSON `null`. | xfail (`__idle: null`, `None` content keys) |
| `TestSec35ImageDelivery.test_local_image_resolved_to_data_uri` | §3.5 | `http(s)` image URLs pass through. A local asset is resolved to a `data:` URI, never a bare filesystem path. | green. **xfail** only on a client without `GUIInterface._to_wire_image` |
| `TestSec41ProducerNamespace` | §4.1 | Every GUI Message of a producer has a context `skill_id`, and it is the producer's own identifier. | green |
| `TestSec42Messages` | §4.2 | `gui.value.set` carries the flat content map and names its namespace in the context `skill_id`. `gui.page.show` carries `page_names`/`index` with a `SYSTEM_*` first entry. `gui.clear.namespace` names its namespace in the context `skill_id`. | green |
| `TestSec81ProducerConformance.test_all_template_names_in_closed_vocabulary` | §8.1 | All template names are in the closed vocabulary. `.test_page_show_present_for_template_request` checks that `gui.page.show` is sent, and is green. | **xfail** (vocabulary) |
| `TestSec32ServiceTemplateGate.test_non_system_page_not_dispatched_as_template` / `.test_system_page_is_loaded` | §3.2, §4.2, §8.3 | A recording adapter receives the `SYSTEM_*` page on its template hook and does not receive the non-`SYSTEM_` page there. A `SYSTEM_*` page activates its namespace. | green |
| `TestSec41ServiceProducingNamespace.test_message_without_skill_id_loads_no_namespace` | §4.1 | A `gui.page.show` whose context names no `skill_id` loads no namespace. | green |
| `TestSec41ServiceProducingNamespace.test_namespace_is_never_read_from_data` | §4.1 | A namespace named only in `data['__from']` does not replace the context `skill_id`. | **xfail** (the service falls back to `data['__from']`) |
| `TestSec43Sec5PerSessionRouting.test_independent_stack_per_session` | §4.3, §5.1, §8.3 | The service maintains an independent namespace stack per `session_id`. | green |
| `TestSec43Sec5PerSessionRouting.test_absent_session_routes_to_default` / `.test_empty_session_id_routes_to_default` | §5.1 | A GUI Message with no session, or with an empty `session_id`, goes to the `"default"` session. | green |
| `TestSec83ServiceConformance` | §8.3, §6.1, §4.3 | The service starts with zero adapters (headless). Emits `gui.namespace.removed` on clear. | green |
| `TestSec72InteractionResponse` | §7.2 | Interaction response carries the originating `session_id`. | skip (adapter-emitted, not bus-observable) |

Not encoded (excluded with `# not bus-observable` notes): §6.1–§6.9 adapter
discovery, construction, fan-out, degradation, exception isolation, state
query, connection-status, and idle-display ownership, plus §7.1 media
transport, all of which live inside an adapter or on the backend's QML
client transport.

The `stable` and `testing` channels pin an ovos-gui that keeps one flat
namespace stack and has no adapter contract. On those channels the template
gate cell and the three `TestSec43Sec5PerSessionRouting` cells fail on their
assertions. The producer of those channels sets no context `skill_id`, so the two `TestSec41ProducerNamespace`
tests and two `TestSec42Messages` tests (`test_value_set_carries_flat_content_map`,
`test_clear_namespace_names_its_namespace_in_the_context`) fail too.
`test/channel_gaps/stable.txt` and `testing.txt` list them.

---

## OVOS-BRIDGE-1 — `test_bridge1_conformance.py`

*Bus Bridge and Opaque Relay Specification.* BRIDGE-1 is mostly emergent:
behaviors that arise when MSG-1, SESSION-1, and SESSION-2 compose across a
bus boundary. No bridge component is in the stack (the reference is
HiveMind), so the suite asserts the bus-observable composition primitives
the bridge relies on against the real ovos-core orchestrator, and documents
the bridge-only MUSTs with `# not bus-observable (no bridge in stack)`
skips.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec31SourceStamping` | §3.1 | Unique `context.source` stamped per inbound. A present `source` is honoured for response routing. | green (routing) / skip (stamping needs a bridge) |
| `TestSec32OutboundRouting` | §3.2 | The orchestrator `.reply()`s with `destination` set to the inbound `source`. MSG-1 derivations swap/preserve source/destination. | green |
| `TestSec33SiteId` | §3.3 | `site_id` survives the orchestrator round and every derivation unchanged. Opaque string round-trips. An absent `site_id` serializes as absent or empty. | green |
| `TestSec34SessionPreservation` | §3.4, §3.4.2 | Inbound session is authoritative for the round. At least one Message of the round carries a session. Managing-mode synthesis needs a bridge. | green / skip (synthesis) |
| `TestSec44SatelliteRegistration` | §4.4 | `ovos.skill.deregister` is the spec-named deregister topic. Disconnect emission needs a bridge. | green / skip (emission) |
| `TestSec5Ordering` | §5 | Grace-period discard and FIFO ordering. | skip (bridge-internal, not bus-observable) |
| `TestSec6Msg1Conformance` | §6 | Every orchestrator emission is a valid MSG-1 envelope. The carried session is a valid SESSION-1 object. | green |

---

## OVOS-MSG-1 — `test_msg1_conformance.py`

*Bus Message Specification.* Asserts the §7 conformance clauses against the
runtime envelope, `ovos_bus_client.message.Message` — the type every
component on the bus exchanges. One test also checks the reference
`ovos_spec_tools.message.Message`. No test of this suite has an `xfail` mark.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2Envelope` | §2 | The envelope carries exactly `type`/`data`/`context`. An absent `data`/`context` is treated as empty. | green |
| `TestSec2Envelope.test_unknown_top_level_key_ignored`, `.test_reference_ignores_unknown_top_level_key` | §2 | A consumer MUST NOT reject a Message over a top-level key it does not know, and MUST ignore the key. | green |
| `TestSec21Type` | §2.1 | `type` is a non-empty, whitespace-free string matching the topic syntax. | green |
| `TestSec22Data` | §2.2 | `data` is a JSON object. Consumers MUST NOT reject a Message on key order. | green |
| `TestSec23Context` | §2.3 | `context` is topic-independent metadata. A consumer MUST NOT reject on unrecognised keys. An empty `context` is well-formed. | green |
| `TestSec211IdentifierSeparator` | §2.1.1 | A topic assembled from colon-free component identifiers stays unambiguously parseable. An identifier containing `:` breaks that guarantee. | green |
| `TestSec3Routing` | §3.2, §3.3, §3.4 | `source`/`destination` are opaque routing strings, round-tripping verbatim. `destination` MAY be an array. Absence means broadcast. | green |
| `TestSec4Session` | §4, §4.1 | `session` rides inside `Message.context`. Propagation (`forward`) preserves it unchanged. A producer MUST NOT mutate an already-present session. | green |
| `TestSec51Forward` | §5.1 | `forward(T', D')` produces `{type: T', data: D', context: C}`, preserving `context` (including `source`/`destination`) unchanged. | green |
| `TestSec52Reply` | §5.2 | `reply(T', D')` copies `C` and reverses the §3 routing keys (source/destination swap). Other context keys are preserved. Mutating the reply's context does not affect the source. | green |
| `TestSec53Response` | §5.3 | `response(D')` is equivalent to `reply(T + '.response', D')`, delegating to the §5.2 routing swap. | green |
| `TestSec6Serialization` | §6 | A Message serializes to a single top-level UTF-8 JSON object. Key order is not significant. A non-finite `data` number rejects rather than serializing. An unparseable payload is treated as malformed. | green |
| `TestSec7Conformance` | §7 | Producer MUST give `data`/`context` JSON-object values when present. Consumer MUST NOT require `source`, `destination`, or other optional context keys. | green |

### §3.3 producer cells, `test_msg1_producers_conformance.py`

One cell per producer family that stamps `destination`, read from the literal
frame a raw websocket reader saw on a real `ovos-messagebus`. §3.3 allows a
string or an array, and each of these producers addresses one component, so
the cells require a string.

The cells run only where `MSG1_PRODUCER_CELLS=1` (the integration job). The
docker cells also need `OVOS_DOCKER_HC` to name the healthcheck script, and
with the variable set a missing script fails them instead of skipping. A
HiveMind bridge needs a hivemind-core between the producer and this bus,
so this repository holds no cell for it.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestEnclosureAPI` | §3.3 | `EnclosureAPI._get_source_message` stamps `destination` `"enclosure"` as a string. `register()` puts that string on the wire in `enclosure.active_skill`. | green |
| `TestListenerContext` | §3.3 | `AudioTransformersService.default_context` and the hotword path's `recognizer_loop:utterance` carry `destination` `"skills"` as a string. The listen-sound `mycroft.audio.play_sound` carries `"audio"`. | green |
| `TestDockerHealthcheck` | §3.3 | `ovos-hc.py -s <svc>` puts `mycroft.<svc>.is_ready` on the wire with `destination` `<svc>` as a string. It exits 0 when answered and non-zero when not. | green |

## OVOS-AUDIO-IN-1 — `test_audio_in_conformance.py`

*Audio Input Service Specification.* Asserts the §7 conformance clauses and
the §6.5 bus surface against the real
`ovos_dinkum_listener.service.OVOSDinkumVoiceService`, with all acquisition
plugins (mic/VAD/STT/hotwords) mocked — audio *acquisition* is out of scope
(§1). The bus runs single-namespace (no legacy bridge) so each assertion
sees what the service natively emits.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec5UtteranceEmission` | §5 | After transcription, the service emits `ovos.utterance.handle` carrying `utterances` + `lang`. No test checks that `lang` is the language of the decoder. | green |
| `TestSec52SessionAssignment` | §5.2 | The service assigns a session in `context.session` on every emission. | green |
| `TestSec51LanguageResolution.test_language_resolution_precedence` | §5.1 | The STT input language is resolved as `session.detected_lang` > `session.request_lang` > `session.lang` (first present wins). | **xfail** (reads `stt_context`/the deployment config, not the session) |
| `TestSec6CaptureSignals` | §6.1, §6.2 | Capture start emits `ovos.listener.record.started`. Capture end emits `ovos.listener.record.ended`. | green |
| `TestSec6SleepAwoken` | §6.3, §6.4 | The service subscribes to `ovos.listener.sleep`. Waking from sleep emits `ovos.listener.awoken`. No test checks that the service goes to sleep. | green |
| `TestSec65BusSurface` | §6.5 | The service subscribes to `ovos.mic.listen`. | green |

Not encoded (`# not bus-observable` note): §3/§4, the STT and
audio-transformer chains internal to acquisition.

## OVOS-AUDIO-1 — `test_audio_out_conformance.py`

*Audio Output Service Specification (audio-out).* Asserts the §8
conformance clauses and the §7 bus surface against the real
`ovos_audio.service.PlaybackService`, driven through
`ovoscope.audio.PlaybackServiceHarness` with a silent `MockTTS`. The bus
runs single-namespace (no legacy bridge) so subscriptions are read from the
service's own handler registry, not rescued by a legacy-topic bridge. The bus
surface is green. The §4.4 listen flag is driven by its spec name and is the
one divergence.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec3LocalRendering` | §3, §8 | The service subscribes to `ovos.utterance.speak`, renders, and plays. | green |
| `TestSec5LifecycleSignals` | §5.1, §5.2 | The service emits `ovos.audio.output.started` on playback start and `ovos.audio.output.ended` on playback end. | green |
| `TestSec44ListenFlag` | §4.4 | A Message carrying the spec field `listen: true` triggers `ovos.mic.listen` after playback. Without the flag the microphone stays shut. | green / **xfail** (`test_mic_listen_after_listen_true`: the `ovos.utterance.speak` handler of the service reads only the legacy `expect_response` key) |
| `TestSec6StopIntegration` | §6 | The service subscribes to `ovos.audio.stop` and `ovos.stop`. No test checks that the queue is cleared or that playback stops. | green |
| `TestSec34RemoteRendering` | §3.4 | The service subscribes to `ovos.utterance.speak.b64` and emits `ovos.audio.speech` for b64 delivery. | green |
| `TestSec41QueuedSound` | §4.1, §8 | The service subscribes to `ovos.audio.queue`. It synthesises two `ovos.utterance.speak` Messages, sent one after the other, in order. No test queues a sound. | green |
| `TestSec42InstantSound` | §4.2, §8 | The service subscribes to `ovos.audio.play_sound`. No test checks when the sound plays. | green |
| `TestSec53SpeakingStatus` | §5.3 | The service subscribes to `ovos.audio.is_speaking`. No test checks the answer. | green |

Not encoded (`# not bus-observable` note): §3.1/§3.3, the dialog/TTS
transformer chains.

## OVOS-COMMON-QUERY-1 — `test_common_query1_conformance.py`

*Common Query Pipeline Plugin Specification.* Asserts the §14 conformance
clauses and the §13 message-shape rules as ovoscope end-to-end assertions
against ovos-core's orchestrator driving the
`ovos-common-query-pipeline-plugin` contest, with an in-process common-query
skill fixture (`_FakeWikiSkill`) as the answering skill. The contest runs
and the answer is spoken. The xfail tests check the spec topic names and the
shape of the match (see [known-gaps.md](known-gaps.md)).

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec6Poll.test_ping_broadcast` / `.test_pong_claim` | §6.1, §6.2 | The plugin broadcasts `ovos.common_query.ping` for discovery. A skill claims on `ovos.common_query.pong`. | green |
| `TestSec6Poll.test_ping_rebroadcast_per_utterance` | §6.1 | A NEW per-utterance contest pings before broadcasting. | **xfail** (plugin pings only at load. Never re-broadcasts during match) |
| `TestSec3ReservedIntent.test_dispatch_topic_is_reserved_common_query` | §3 | The reserved `common_query` intent name dispatches on `<pipeline_id>:common_query`. | **xfail** (legacy `question:action.<skill_id>`) |
| `TestSec7AnswerCollection.test_full_answer_request_topic` | §7.1 | The test asserts a full-answer request on `<skill_id>:common_query` after the poll closes. The pinned spec defines `ovos.common_query.request` and `ovos.common_query.response`. `.test_full_answer_response_collected` (the skill of the suite answers on `<skill_id>.common_query.response`) is green. | **xfail** (the plugin broadcasts the legacy `question:query`) |
| `TestSec9And10WinningContest.test_match_skill_id_is_pipeline_id` / `.test_match_slots_answer` | §9, §10 | A winning answer yields a `Match` whose `skill_id` is the plugin's own `pipeline_id` and whose `slots.answer` carries the answer. `.test_winning_contest_speaks` (the answer is spoken) is green. The skill speaks it after a dispatch to it, and §10 wants the plugin to speak. | **xfail** (skill_id/slots.answer legacy shape. Speak is green) |
| `TestSec9NoWinnerReachesFallback` | §9, §14 | An utterance that is not a question does not pass the gate, so it reaches fallback and no common query answer is spoken. No test runs a contest with no surviving answer. | green |

## OVOS-INTENT-1 — `test_intent1_conformance.py`

*Sentence Template Grammar.* Asserts the §7 conformance roles (Expander,
Dialog renderer, slot model) against `ovos-spec-tools`, the reference
implementation. INTENT-1 is a file-format/grammar spec with no bus surface,
so almost every clause is asserted directly against the spec-tools API.
One class also drives an end-to-end registration/match round. Every clause
is green: `ovos-spec-tools` already conforms.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2InputModel` | §2 | Input-direction templates are authored in normalized form. Brackets cannot be literal, no escape mechanism. | green |
| `TestSec3_2Alternatives` | §3.2 | Parenthesised alternatives expand to one branch each. An empty branch contributes nothing. | green |
| `TestSec3_3Optionals` | §3.3 | `[x]` is exactly equivalent to `(x\|)`. | green |
| `TestSec3_4NamedSlots` | §3.4 | `{name}`/`{{name}}` fold to the same slot. Slot names use the lowercase/digit/underscore charset with no leading digit. | green |
| `TestSec3_5Nesting` | §3.5 | Expansion groups nest without limit. | green |
| `TestSec3_6Malformed` | §3.6 | A tool MUST reject unbalanced metacharacters, the empty group `()`, empty-sample templates, slot-only templates, adjacent slots, repeated slot names, and undefined/cyclic vocabulary references. | green |
| `TestSec3_7VocabularyReference` | §3.7 | `<name>` expands to its named vocabulary as alternatives. | green |
| `TestSec4Expansion` | §4 | A template expands to a finite sample set. Slots stay opaque through expansion. Whitespace is normalized and duplicates removed. | green |
| `TestSec5_1DialogFill` | §5.1 | A `.dialog` template with an unfilled slot MUST NOT render. | green |
| `TestSec5_5SlotConsistency` | §5.5 | A `.dialog` definition MUST NOT mix templates declaring different slot sets. An intent template MAY. | green |
| `TestE2EExpansionDrivesMatch` | §4, §6 | A template registered as training data, once expanded, actually drives an utterance match end-to-end. | green |

## OVOS-INTENT-2 — `test_intent2_conformance.py`

*Locale Resource Formats.* Asserts the normative folder-layout and
file-format clauses of INTENT-2 against `ovos-spec-tools`'s reference
loader (`LocaleResources`), common reader, whole-word matcher, and prompt
renderer, building throwaway `locale/` trees per test class. Every clause
is green.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2FolderLayout` | §2 | Resources resolve recursively under `locale/<lang>/`. A duplicate `(role, base name)` in one lang tree is malformed. The same base name across roles is distinct. BCP-47 tags compare case-insensitively. | green |
| `TestSec3CommonReader` | §3 | The reader discards a leading BOM, accepts LF and CRLF, strips lines, skips blanks and `#`-comments, and allows no inline comments. | green |
| `TestSec4_1Intent` | §4.1 | `.intent` loads as the union of the sample sets of all its lines, slots intact. | green |
| `TestSec4_2Dialog` | §4.2 | A `.dialog` is NOT expanded at load time. | green |
| `TestSec4_3SlotFreeRoles` | §4.3 | `.entity`/`.voc`/`.blacklist` share the slot-free format. A slot-free role with a named slot is malformed. `.blacklist` occurrence is contiguous whole words. | green |
| `TestSec4_4Prompt` | §4.4 | A `.prompt` substitutes only `{{name}}` (double-brace). Single and lone braces pass through. An unfilled `{{name}}` stays literal. The rest of the file is kept verbatim. | green |
| `TestSec5EmptyFile` | §5 | An empty `.voc` and an empty `.dialog` are malformed. The other roles have no test. | green |
| `TestE2EVocOccurrence` | §4.3 | An utterance equal to a registered phrase matches end-to-end on the `padacioso` template pipeline. No test drives a `.voc` on the keyword pipeline. | green |

## OVOS-INTENT-3 — `test_intent3_conformance.py`

*Intent Definition.* Asserts the definition/wire-shape clauses directly
against `ovos-spec-tools`'s keyword-intent data model
(`IntentBuilder`/`Intent`/`open_intent_envelope`, the §5 template
expander), and the matching-semantics clauses end-to-end against the real
adapt (keyword) and padacioso (template) pipelines. Pure-prose,
non-testable clauses are noted with a `# note: §X` comment.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec3Identity` | §3 | A qualified name parses unambiguously into two parts. An intent is identified by the triple (skill id, intent name, language). | green |
| `TestSec4KeywordDefinition.test_payload_exposes_all_four_roles` / `.test_open_intent_envelope_roundtrips_roles` | §4.2 | A keyword intent's payload exposes all four constraint roles. | green |
| `TestSec4KeywordDefinition.test_only_optional_and_excluded_is_malformed` / `.test_vocabulary_under_two_roles_is_malformed` | §4.2 | A keyword intent without a required or one-of constraint, or with a vocabulary under two roles, is malformed. | **xfail** (`ovos-spec-tools` builds both without an error) |
| `TestSec5TemplateDefinition` | §5 | Templates in one intent may declare different slot sets, and the slot set of the intent is their union. | green |
| `TestE2EKeywordConstraints` | §4.2, §4.3, §6.2 | A conformant engine MUST NOT match when a required vocabulary is absent, a one-of group is unsatisfied, or an excluded vocabulary is present. A satisfying utterance dispatches at most one intent (§6.2). No test checks that a matched vocabulary is a captured slot. | green |
| `TestE2ETemplateGeneralizes.test_unseen_phrasing_still_matches` | §5.1 | A capable engine generalizes beyond its templates to unseen phrasings. `.test_known_phrasing_matches_and_fills_slot` (a known phrasing matches) is green. It does not check the slot value. | green / **xfail**, not strict (padacioso is a literal matcher and does not generalize) |

§5.3 (required-slot rules) and the registration-time "MUST be declared by
some template" rule are noted `# note: engine-specific` / `# note:
registration-time` rather than asserted — they are properties of the
engine's own registration path, exercised indirectly by the INTENT-4
per-plugin suite.

## OVOS-CONTEXT-1 — `test_context1_conformance.py`

*Intent Context.* Asserts the §8 conformance clauses and the entry / scope
/ decay / mutation / gating rules against the integrated stack. The carrier
(`session.intent_context` as an OVOS-SESSION-1 field, §2/§3/§4.1 propagation)
is exercised through the real `ovos_bus_client.Session` and is green. The
decay tick (§4) and the gating clauses (§6/§6.1) are green. The two merge
tests that use the pre-spec topic `ovos.session.sync` (§5.3) and the
context-supplied slot test (§7) are xfail — see [known-gaps.md](known-gaps.md).

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec2EntryCarrier` | §2 | `session.intent_context` is a flat key -> entry map carried inside the session. Absence is an empty map. Entry fields (including a null-valued flag entry) round-trip. | green |
| `TestSec3KeyShapes` | §3 | Scope is encoded in the key — a bare key is shared, a prefixed key has exactly one separator. | green |
| `TestSec4Propagation` | §4.1 | `session.intent_context` rides forward/reply derivations and an ordinary Message unchanged. | green |
| `TestSec53HandlerCarrierWrite` | §5.3 | A handler that writes `session.intent_context` through `SessionManager.get(message)` sees the write on `forward`/`reply`/`response`, on `CollectionMessage`/`GUIMessage` derivations, and on a later (not an earlier) derivation. A removal rides as a `null`-entry tombstone. Needs `ovos-bus-client>=2.11.4a1` (#324) and `ovos-spec-tools>=1.10.4a1`. | green |
| `TestSec53SessionSyncMerge.test_sync_sets_entry` / `.test_sync_null_deletes_entry` | §5.3 | A push on the pre-spec topic `ovos.session.sync` applies `intent_context` entry-by-entry: a co-present entry sets, a `null` entry deletes. The spec defines the merge for the default-session store and no topic for it. The tests push a named session. | **xfail** (no sync-merge handler in `ovos-core`) |
| `TestSec4Decay` | §4 | Per-utterance decay: `turns_remaining` decrements after a round. A dead entry is pruned before the next match. | green |
| `TestSec6RequiresContext` | §6 | An engine MUST NOT report an intent matched unless every `requires_context` key names a live entry. | green |
| `TestSec61ExcludesContext` | §6.1 | An engine MUST NOT report an intent matched if any `excludes_context` key names a live entry. | green |
| `TestSec7ContextSuppliedSlot.test_context_value_fills_unfilled_slot` | §7 | A live context entry with a value fills the unfilled slot of the same name in `Match.slots`. | **xfail** (the test templates have no `{person}` slot) |
| `TestSec8ReadOnlyCarrier` | §8 | The orchestrator treats `session.intent_context` on ordinary messages as a read-only carrier. | green |

## OVOS-OCP-1 — `test_ocp1_conformance.py`

`test_ocp1_plugins_conformance.py` asserts the §4.1 and §4.2 discovery contract against the shipped OCP extractor.

*OVOS Common Playback (the Virtual Media Player).* Asserts the OCP-1
clauses end-to-end against the real `ovos_media.player.OCPMediaPlayer`,
driven on a `FakeBus` through `ovoscope.OCPPlayerHarness` with a
`MockOCPBackend`.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec3StateModel` | §3.1, §3.2, §3.3 | `PlayerState`/`MediaState` are fixed enumerations. Loop and shuffle modes are tracked. A single writer emits idempotently (no re-emit on the same state). | green |
| `TestSec41Namespace` | §4.1 | All player traffic is namespaced under `ovos.common_play.`. | green |
| `TestSec43ControlRequests.test_pause_is_noop_with_no_media` | §4.3 | Pause/resume/stop transition the player. Next and stop are no-ops with no media. | green / **xfail** (pause with no media transitions to PAUSED instead of no-op) |
| `TestSec44StateReports` | §4.4 | The player announces state transitions on `…player.state`. The `…media.state` test does not test the player: the stub backend of ovoscope sends that message. `…track.state` has no test. | green |
| `TestSec6Introspection` | §6 | SEI introspection responds (informative. The MPRIS bridge itself is not bus-observable on a `FakeBus`). | green |
| `TestSec7Stop` | §7 | A stop dispatch transitions now-playing to STOPPED. | green |
| `TestSec5SessionScoping.test_now_playing_is_scoped_per_session` | §5 | The Virtual Media Player is per session. A pause for one session MUST NOT affect another. | **xfail** (single global player. See [known-gaps.md](known-gaps.md)) |

## OVOS-PERSONA-1 — `test_persona1_conformance.py`

`test_solvers_conformance.py` asserts the contract against the shipped reference question solver, and against the reference fallback skill for OVOS-FALLBACK-1.

*Persona Pipeline Plugin.* Asserts the §12 conformance clauses and the
message-shape rules as ovoscope end-to-end assertions against ovos-core's
orchestrator driving the `ovos-persona-pipeline-plugin`, with a throwaway
`Alice` persona backed by the always-on `ovos-solver-failure-plugin`.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec3PersonaIdField` | §3 | `persona_id` is the session-resident field identifying the active persona. | green |
| `TestSec4NoPersonaMode` | §4, §7.1 | With no persona active, the persona stage returns `None` on a neutral utterance. An unsupported `persona_id` declines. | green |
| `TestSec5Summon` | §5, §7.1, §11 | A summon utterance is detected and claimed during match, sets `session.persona_id`, and its dispatch is answered (confirmation spoken). A summon broadcasts `ovos.persona.activated` (§11). | green |
| `TestSec6Dismiss` | §6, §7.1 | A release intent is detected during match and clears `session.persona_id`. | green |
| `TestSec7MatchContract` | §7.1, §7.2 | Embedded persona commands (ask/list/check) are claimed. An active persona claims a neutral (non-command) utterance. The dispatch carries the match language. No test checks `Match.lang` (§7.4): ovos-core writes the `lang` of the dispatch. | green |
| `TestSec8Handler` | §8.1, §8.5 | The persona handler generates a response and emits it on `ovos.utterance.speak`. `ovos.persona.query` is answered on `ovos.persona.answer` (§8.5). | green |
| `TestSec87Discovery` | §8.7 | The plugin answers `ovos.persona.list` on `ovos.persona.list.response`. | green |
| `TestSec11DismissBroadcast` | §11 | A persona dismissed from a session broadcasts `ovos.persona.dismissed`. | green |

## OVOS-TRANSFORM-1 — `test_transform1_conformance.py`

`test_transform1_plugins_conformance.py` asserts the §3 and §8.1 contract against the shipped transformer plugins.

*Transformer Plugins (the transformer-chain pattern).* Asserts the
TRANSFORM-1 clauses against the real ovos-core transformer services
(`UtteranceTransformersService`, `MetadataTransformersService`,
`IntentTransformersService`) exercised on a `FakeBus` with inline fixture
transformers injected into each service's loaded set.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec1ChainModel` | §1 | Every transformer in a chain always runs — no early exit. The last transformer's output is what proceeds. | green |
| `TestSec32Utterance` | §3.2 | The utterance chain takes an input list and returns a possibly-modified list. May mutate `Message.context`. An empty (no-transcription) list is returned as-is. | green |
| `TestSec33Metadata` | §3.3 | The metadata chain's only input and output is `Message.context`. A mutation is kept. | green |
| `TestSec34Intent` | §3.4, §9 | The intent chain may enrich `Match.captures`. A returned `Match` whose `skill_id` differs from its input is discarded and the prior `Match` proceeds. | green |
| `TestSec34Intent.test_skill_id_invariant_enforced_against_in_place_mutation` | §3.4, §9 | The identity backstop holds when the transformer mutates the `Match` it was handed instead of returning a new one. | **xfail** (the runner compares the return value against the same object) |
| `TestSec4Ordering` | §4 | A chain runs in ascending priority order (lower number first). | green |
| `TestPerTypeContract` | §1.1 | A transformer is a `(type, transformer_id)` pair over the six defined types. | green |
| `TestSec30Lang.test_lang_is_a_threaded_parameter` | §3.0 | A bidirectional `lang` parameter is threaded through every chain (audio/utterance/dialog/TTS). | **xfail** (installed templates take no `lang` parameter) |
| `TestSec7ErrorHandling` | §7 | A raising transformer is caught and treated as if it returned its input unchanged. After a wrong-shape return the output is still a list and a dict. No test checks that it is the prior output. | green |
| `TestSec13SelfIdentification` | §1.3 | A transformer stamps its own id onto `<type>_transformer_ids` on every Message it touches. | green |
| `TestSec8Cancellation` | §8.1 | A transformer signals cancellation via `canceled`/`cancel_reason`, which propagate through the chain. The orchestrator stamps `cancel_by`. No test checks that a plugin sets `cancel_reason` itself, because the chain runner adds a missing one. | green |
| `TestSec5PerSessionOverrides.test_session_carries_override_fields` | §5.1 | A session that names a chain for a type carries it on the wire as an array of strings, and a consumer reads the same chain back. A session that names no chain omits the field or sends an empty array. This is the wire round trip, not chain selection. | green |
| `TestSec5PerSessionOverrides.test_session_denylist_suppresses_a_transformer` | §5.2, §5.3 | A transformer named in the session's `blacklisted_utterance_transformers` does not run for that session. | **xfail** (no runner reads the §5 session fields) |

---

## OVOS-SCHEDULER-1 — `test_scheduler1_conformance.py`

*Scheduled Events.* Asserts the schedule record (§3), the bus protocol (§4),
durability (§5), ownership (§6), time (§7) and the client library (§8) against
`ovos_bus_client.util.scheduled_events.service.ScheduledEventService`, the
reference scheduler, and `ovos_bus_client.apis.scheduler.SchedulerClient`, its
client. The scheduler runs in process on a `FakeBus` with its store in a
temporary directory. No orchestrator boots. A test that needs another instant
patches `ScheduledEventService.now`. The clauses that bind an owner or an
inventory holder and leave no artifact are `not-observable` in
`test/meta/clause_ledger.tsv`, each with its reason. Needs
`ovos-bus-client>=2.12.5a1`, the first release whose data cap leaves the request
context out.

| Class | Clause(s) | Asserts | Status |
|-------|-----------|---------|--------|
| `TestSec31Event` | §3.1, §6.1, §9.A.8 | An `event` outside `<skill_id>.<name>` (another namespace, no dot, empty name, a colon in the name, a longer skill id with the owner's as prefix) is `bad_event` and is not stored. | green |
| `TestSec31Owner` | §3.1 | The owner is `context["skill_id"]`. A request without one is `invalid_record`. A `skill_id` in the body names nothing. | green |
| `TestSec31Timing` | §3.1, §9.A.1 | Exactly one of `at`, `in`, `every`, `local`. `until` and `count` on a one-shot, and a field of the wrong kind, are `invalid_record`. | green |
| `TestSec32Instants` | §3.2 | An instant without an offset, or not RFC 3339, is `bad_instant` in `at`, `every.start` and `until`. | green |
| `TestSec31DataCap` | §3.1 | `data` of exactly 16384 compact bytes is accepted and one byte more is `payload_too_large`. | green |
| `TestSec31DataCap.test_the_cap_counts_utf8_bytes_not_escapes` | §3.1 | The cap counts UTF-8 bytes of the compact serialization. | green |
| `TestSec31Misfire.test_misfire_all_is_invalid_record` | §3.1 | `misfire` is `late` or `skip`. Any other value is `invalid_record`. | **xfail** (the service accepts `all`) |
| `TestSec31ContextOutsideTheCap.test_a_large_context_does_not_count_against_the_data_cap` | §3.1 | The cap measures `data` only. A large context does not refuse a small `data`. | green |
| `TestSec43MissedReport.test_fired_late_is_the_one_instant_fired` | §4.3 | `fired_late` is the one instant fired under `late`. | **xfail** (the service sends an array) |
| `TestSec4BadRecurrence` | §4 | A malformed `every` or `local`, an unknown zone, empty `days`, and a series that ends before its first occurrence are `bad_recurrence`. | green |
| `TestSec33Identity` | §3.3, §5.2 | The pair (`skill_id`, `id`) is one schedule: a repeat replaces, never adds. Two owners may share an `id`. | green |
| `TestSec341FixedPeriod` | §3.4.1, §5.2 | Occurrences are `start + n × seconds`. A late fire does not shift the next one. A replacement with the same period and no `start` keeps the stored `start`. A new period gets a new one. | green |
| `TestSec342WallClock` | §3.4.2, §7.3 | `local` is evaluated in its zone: across a transition, in a zone other than the device's, with `days`, in a DST gap (the first instant after it) and in an overlap (the first of the two). | green |
| `TestSec343RelativeDelay` | §3.4.3 | An `in` delay does not move on a step of the wall clock. | green |
| `TestSec35ContextReplay` | §3.5, §4.2 | The request message's context comes back on the fire unchanged but for the `scheduler` key, from the message and never from the body, through the store and a restart. | green |
| `TestSec4Answers` | §4, §4.1 | Every request gets exactly one answer, derived with `response`. A refusal names a code of the table. Cancel of a missing schedule is `ok` with `existed: false`. The shapes of `get` and `list`. | green |
| `TestSec4Internal` | §4, §5.1 | A store that cannot be written is `internal`, and the running state and the file stay as they were. Skipped as root. | green |
| `TestSec43MissedReport` | §4.3 | One `ovos.scheduler.missed` per schedule with `id`, `skill_id`, `missed` oldest first, `fired_late` and `next`, before the late fire. An occurrence inside `grace_s` is on time. | green |
| `TestSec43Policy` | §4.3, §3.1 | `late` fires the latest missed occurrence once with its original `due`. `skip` fires none. A dropped occurrence counts against `count` and is never retried. A one-shot is deleted after its fire or its report. | green |
| `TestSec51PersistBeforeAnswer` | §5.1, §9.A.2 | The store holds a request when its answer goes out, for `schedule`, a replacement and `cancel`. | green |
| `TestSec53Ephemeral` | §5.3 | An `ephemeral` schedule is never written and does not survive a restart. | green |
| `TestSec51FiredInstant` | §5.1, §9.A.9 | The due instant of a fire reaches the store before the next emission. A restart does not fire it again. The consumed count survives. | green |
| `TestSec51Atomic` | §5.1 | A write that dies half way, or a failed replace, leaves the previous file. | green |
| `TestSec51StoreContent` | §5.1 | The store carries the §3.1 records unchanged, and a replacement scheduler reads them. | green |
| `TestSec54Replay` | §5.4, §9.A.4 | `ready` goes out before the replayed missed message and late fire, with `schedules`, `missed` and `clock`. Recurring and one-shot schedules survive a restart. | green |
| `TestSec62Scope` | §6.2, §9.A.8 | `get`, `cancel` and `list` act on the requester's schedules only. Another owner's is `skill_id_mismatch`. `*` is not an owner. Only a granted component lists or cancels across owners. | green |
| `TestSec63AbsentOwner` | §6.3, §9.A.10 | A schedule whose owner never answers is restored, fired and kept. A listing of loaded skills removes nothing. Only a privileged cancel does. | green |
| `TestSec71ClockStep` | §7.1, §9.A.9 | A forward step makes the skipped occurrences misfires. A backward step, with or without a restart, does not fire a fired occurrence again. | green |
| `TestSec72Unsynchronized` | §7.2, §9.A.9 | A clock before the newest recorded write is `unsynchronized` in `ready`. An empty store is synchronized. Requests are accepted and persisted and evaluation waits. On synchronization a second `ready` goes out and the replay runs. | green |
| `TestSec8Client` | §8, §9.O.2 | The client raises a refusal with its code, rejects a naive datetime or converts it in the zone it is given, registers the handler before the request, lists the component's own schedules, keeps routing keys and the session out of the body, derives its default `id` from the event, documents the orphaning risk, and owns its handler (cancel removes it, replacing leaves one). | green |

`test/meta/clause_ledger.tsv` holds the status of each of the 55 clauses and
the mutants of the scheduler that turn its tests red.

## OVOS-INSTALL-1 — no suite

*Plugin Installation Bus Contract.* The harness asserts nothing about this spec.
It has no conformance suite and no cell. Its clauses are `todo` in `test/meta/clause_ledger.tsv`.
[known-gaps.md](known-gaps.md) names each section, so the absence is recorded
rather than implied. Read the shipped installing services (ovos-core
`skill_installer.py`, ovos-utils `ServiceInstaller`) as untested against
INSTALL-1, not as conformant.

## OVOS-TOOLS-1 — no suite

*Agent Tools Bus Contract.* The harness asserts nothing about this spec. It has
no conformance suite and no cell. Its clauses are `todo` in `test/meta/clause_ledger.tsv`.
[known-gaps.md](known-gaps.md) names each section, so the absence is recorded
rather than implied. Read the shipped toolbox and tool services as untested
against TOOLS-1, not as conformant.

---

## Mixed-version back-compat matrix (`test/backcompat/`)

Not a conformance suite: no specification mandates the legacy suffixed intent
topic. OVOS-MSG-1 §2.1.1 (the identifier-separator rule that makes a
`<skill_id>:<intent_name>` dispatch topic unambiguously parseable) is covered
by `test_msg1_conformance.py::TestSec211IdentifierSeparator`, not here. This
suite pins **transitional** behaviour — that a stack in the middle of the
INTENT-4 topic migration does not silently drop skill containers built before
it.

It is the only suite here that runs two package sets at once, so it is the
only one that can observe a cross-version break at all.

| Cell | Skill venv | Core venv | Asserts | Status |
|------|-----------|-----------|---------|--------|
| `old-skill/old-core` | `ovos-workshop==9.3.1a2` | `ovos-core==2.5.5a2` + `ovos-padatious==2.0.0a1` | suffixed dispatch reaches the suffixed binding | green (control) |
| `old-skill/new-core` | `ovos-workshop==9.3.1a2` | `ovos-core@dev` + `ovos-padatious>=2.0.1a2` | canonical dispatch must reach a suffixed-only binding | green (the bus client of the core side sends a suffixed twin frame) |
| `new-skill/old-core` | `ovos-workshop@dev` | `ovos-core==2.5.5a2` + `ovos-padatious==2.0.0a1` | canonical dispatch reaches the canonical binding, because the skill registers the canonical name | green (control) |
| `new-skill/new-core` | `ovos-workshop@dev` | `ovos-core@dev` + `ovos-padatious>=2.0.1a2` | canonical dispatch fires the handler exactly once | green (control + double-fire guard) |

The table shows the four cells that cross the skill and core sides. The workflow also builds matcher cells
and channel cells (see [ci.md](ci.md#the-mixed-version-back-compat-matrix-workflow)). The cells
`old-skill/old-core-new-matchers` and `new-skill/old-core-new-matchers` have fixed `xfail` markers.
[ci.md](ci.md#back-compat-cells-with-a-fixed-xfail-marker) lists them and the other kinds of marker.

Every cell also asserts its own pins: the bindings the skill venv actually
made, and whether the core venv canonicalizes at registration. A release that
quietly changes either fails as a wrong-vintage error rather than turning the
red cell green.

---

## Legacy topics in the migration window (`test/migration/`)

Not a conformance suite. During the migration window a component may use the
legacy or the specified name of an event, and both must work.

| Suite | Asserts |
|-------|---------|
| `test_migration_pairs.py` | For each pair in `ovos_spec_tools.messages.MIGRATION_MAP`: an emission on either name reaches a subscriber on each name once, with the payload in the shape of that name. One handler on both names runs once: **xfail** for the four emissions whose payload the bridge changes (`detach_intent`, `ovos.intent.deregister`, `ovos.intent.enable`, `ovos.intent.disable`), because the mirror guard of ovos-spec-tools compares payloads. With the bridge off, nothing crosses. |
| `test_legacy_scheduler_topics.py` | The `mycroft.scheduler.*` topics on the OVOS-SCHEDULER-1 service: a one-shot, a repeat and its removal, a name that is scheduled again, an update, and `get_event`. |

The pairs run on a `FakeBus`, so they prove delivery. They do not prove that the
component behind a topic acts on the legacy name. That needs a cell under
`test/backcompat/`, and `test/meta/untested-migration-topics.txt` lists the
topics that have none.

The stable and testing channels do not run these two suites, because the
packages that they pin have no topic bridge and no scheduler service.

---

## Strict xfail count

The number is the count of collected test items under `test/conformance/` that
carry a strict xfail mark that applies on the installed stack. Each one is a
known gap that has a test: a clause that a spec requires and the stack does not
meet. A clause with no test is not counted. A test that calls `skipTest`
because a clause is not observable on the bus is not counted.

`tools/xfail_count.py` prints it as one JSON line. It collects the suites with
pytest and runs no test, so parametrized cases and module-level marks count
once per test item. It needs the stack from `requirements.txt` to be installed.
It ignores `OVOS_CHANNEL`, so the channel gap marks that the root `conftest.py`
adds are not counted.

```
python tools/xfail_count.py            # one JSON line
python tools/xfail_count.py --pretty   # table for people
```

The fields are:

- `value`: the test items whose applicable xfail mark is strict. Pytest decides
  which mark applies, and whether it is strict, including the `condition`
  argument and the `xfail_strict` and `strict` ini options.
- `by_spec`: `value` split by spec, using the suite-to-spec rows of this file.
  A suite that more than one spec shares is listed under the ids joined by
  `+`. The session suite is reported under `OVOS-SESSION-1+OVOS-SESSION-2`.
- `unmapped_files`: the suite files that no row of this file maps to a spec.
  The tool exits with a non-zero code when this list, or `unmapped` in
  `by_spec`, is not empty, so a new suite needs a row here. The helper tests
  in `test__conformance_helpers.py` are exempt.
- `non_strict`, `non_strict_items`: the items whose applicable xfail mark is
  not strict. `TestE2ETemplateGeneralizes::test_unseen_phrasing_still_matches`
  in the INTENT-3 suite is one.
- `runtime_xfail_calls`: the call sites of `pytest.xfail()`, `add_marker` and
  `applymarker` in the suites. They are not visible at collection and are not
  part of `value`.
- `commit` and `dirty`: the checkout that the tool ran in. `commit` is null
  outside the repository checkout.
- `stack`: the installed versions of the OVOS packages that the count depends
  on, null for a package that is absent.

## Normative clauses

`tools/must_clauses.py` lists the normative clauses of the pinned specification
corpus. Each row has an id, its spec, file, line span, section, heading,
keyword and text. A row is one of these:

- a sentence that holds MUST, MUST NOT, SHALL, SHALL NOT or REQUIRED,
- a list item under a heading or a colon sentence that holds one of those
  keywords, with the heading or the colon sentence as prefix,
- a table cell sentence, with the first cell of the row as prefix.

Sentences with SHOULD, MAY, RECOMMENDED or OPTIONAL are counted per spec in
`advisory_by_spec` and not listed. Boilerplate that names the keyword set is
dropped.

Blocks labelled Note, Informative, Non-normative or Example are not counted. A
row from such a block that holds a MUST-class keyword is listed with
`non_normative` true. The `flagged_by_spec` map counts those rows. Every other
row has `non_normative` false.

```
python tools/must_clauses.py                # one JSON object
python tools/must_clauses.py --pretty       # table for people
python tools/must_clauses.py --spec OVOS-STOP-1
```

Each row has a `hash` field. It is the first eight hex characters of the SHA-256
digest of the row text after lower-case folding and whitespace collapse. Two rows
can share a hash, so a row is keyed by spec, section and hash together.

A sentence that starts with a lower-case letter is not split from the sentence
before it. An item row holds every sentence of its item, so an item with two
keywords gives one row.

The tool maps no clause to a test. A clause with no test is a gap that the
xfail count does not show. The xfail count counts known gaps that have a test.
It does not count a clause that has no test at all.

## Clause ledger

`test/meta/clause_ledger.tsv` maps each normative clause to its status and to
the tests that test it. It has one header line and one line for each clause
that `tools/must_clauses.py` lists. Clauses that the tool flags as
non-normative are not in the ledger. The columns are:

- `spec`, `section`, `hash`: the key of the row. A row is keyed by these three.
- `id`: the clause id. The tool refreshes it, because it changes when a spec
  changes.
- `status`: one of the values below.
- `tests`: the test ids that test the clause, separated by one space. A test
  id has no space.
- `note`: one line of free text. A status that needs a reason has a note.
  Write `"` without a backslash. `check` refuses `\"`.

A row can stop after `tests`, or after `status`. The missing fields read as
empty. `sync` writes rows without trailing empty fields.

A test id is relative to the repo root. It sits under `test/conformance/`. It
names one exact collected test: not a class and not a file. A parametrized
test keeps its `[...]` suffix.

The statuses are:

- `todo`: the clause is not yet reviewed.
- `tested`: at least one test in `tests` tests the clause. The note names a
  mutant that turns such a test red, or says that the current code breaks the
  clause. A note without either has no proof yet. The word "Untested" starts
  the part of the clause that no test covers.
- `gap`: no test tests the clause, and the clause can be tested.
- `not-observable`: the clause cannot be seen on the bus or from outside the
  component.
- `not-a-clause`: the row names a keyword and states no obligation.

A row that repeats a specific MUST of another section is a clause. This
includes a bullet of a conformance summary list and a cell of a field table.
It gets its own status, and its note can name the section that it repeats. A
definition, a reason, a scope statement, or a pointer that only says "conform
to" another section or specification is `not-a-clause`.

```
python tools/clause_ledger.py sync                  # one line per clause
python tools/clause_ledger.py check                 # format and key checks
python tools/clause_ledger.py check --collect       # also checks each test id by collection
```

`sync` keeps the status, tests and note of each clause whose key is unchanged.
It writes each removed row to stderr as the whole line, so that a person can
paste it back.

Two or more clauses can share one key. The later clause gets `#2`, `#3` after
its hash. When the number of clauses with one base key (spec, section and
hash without `#n`) changes, `sync` keeps no mapping for that group. Each row
of the group is `todo`, and each old row of the group is printed as removed.

`check` prints one JSON line. The line holds the row total, the count per
status and the count per spec. With `--collect`, the line also holds
`tested_xfail`, the number of `tested` rows where one test is a strict xfail
that applies. The same count appears per spec. `check --collect` is the full
check. It collects the conformance suites without running them. The test
suite runs it where the suites can be collected.

A row whose test is a strict xfail has a test. The stack does not satisfy the
clause in that case, so `tested_xfail` counts the row.

A pull request that changes `test/meta/architecture.sha` runs `sync` and
reviews each removed line. A removed line can hold a mapping that the changed
spec does not support.

The share of `tested` rows in the total is the share of clauses that have a
test. A test id shows only what that test asserts.

---

## See also

- [known-gaps.md](known-gaps.md): the `xfail` clauses, with what the spec requires and what the stack does.
- [writing-conformance-tests.md](writing-conformance-tests.md): how a clause becomes a row on this page.
- [adoption.md](adoption.md): which repositories use the topics of each spec.

---
[← Writing conformance tests](writing-conformance-tests.md) · [Home](index.md) · [Adoption →](adoption.md)
