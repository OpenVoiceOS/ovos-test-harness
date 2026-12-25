# Adoption
<!-- agent-hint
covers: the repositories that emit or consume the bus topics of each spec, with evidence links
source: test/test_adoption_matrix_sync.py, docs/coverage.md
generated: no
verify: python3 docs/check_examples.py
see: coverage.md
-->

This page shows which repositories put the bus surface of each spec on the bus, one table for each spec.
Each row has a link to a line at one commit. The row states what that commit does. A later commit can differ.

A row that says "transitional" uses a legacy topic next to, or in place of, the spec topic.
The tables are a sample of the repositories that implement the main verbs of a spec, not a full census.

OVOS-INTENT-1, OVOS-INTENT-2 and OVOS-INTENT-3 define no bus topic. Their tables show the repositories that
implement the grammar, the locale files and the data model.

`test/test_adoption_matrix_sync.py` checks this page. Each spec section of [coverage.md](coverage.md)
needs a section here. Each evidence link must pin a commit, and the linked line must hold the first
code span of its row. The repository of each link must be in the map of the test.

## OVOS-PIPELINE-1

Canonical topics: `ovos.utterance.handle`, `ovos.utterance.handled`,
`ovos.utterance.cancelled`, `ovos.intent.matched`, `ovos.intent.unmatched`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-core | emits `ovos.utterance.handled` at pipeline completion (`_emit_utterance_handled`, §9.5) | adopted | [ovos_core/intent_services/service.py#L408](https://github.com/OpenVoiceOS/ovos-core/blob/996b4483772491c0c7d19ae0c0496115446ee2ea/ovos_core/intent_services/service.py#L408) |
| ovos-audio | consumes `ovos.utterance.handled` to restore playback volume | adopted | [ovos_audio/audio.py#L190](https://github.com/OpenVoiceOS/ovos-audio/blob/8730b0770add2ea75e30badab433499a1219e227/ovos_audio/audio.py#L190) |
| ovos-gui | forwards `ovos.utterance.handled`/`ovos.utterance.cancelled` to the GUI client as spec topics | adopted | [ovos_gui/namespace.py#L466](https://github.com/OpenVoiceOS/ovos-gui/blob/4cf9823efb1280a13a8a9270eaf757f967b7fe18/ovos_gui/namespace.py#L466) |
| pyhtmx-gui-client | consumes `ovos.utterance.handled`/`.cancelled` as typed constants | adopted | [src/pyhtmx_gui/types.py#L40](https://github.com/OpenVoiceOS/pyhtmx-gui-client/blob/d7c23d8dfacf65c961504e2ae15908a5f1c04513/src/pyhtmx_gui/types.py#L40) (default branch `main`) |
| ovoscope | uses `ovos.utterance.handled` as the default end-of-flow topic in its test harness | adopted | [ovoscope/__init__.py#L33](https://github.com/OpenVoiceOS/ovoscope/blob/3243d18bdc6017be08064ff46de36d7838eaa18c/ovoscope/__init__.py#L33) |

## OVOS-STOP-1

Canonical topics: `ovos.stop`, `ovos.stop.ping`, `ovos.stop.pong`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-audio | consumes `ovos.stop` directly; also bridges the legacy `mycroft.stop` alias at the bus-client boundary | transitional (legacy `mycroft.stop` still mirrored) | [ovos_audio/audio.py#L174](https://github.com/OpenVoiceOS/ovos-audio/blob/8730b0770add2ea75e30badab433499a1219e227/ovos_audio/audio.py#L174) |
| ovos-pydantic-models | models `ovos.stop` as the canonical stop message type | adopted | [ovos_pydantic_models/audio/audioservice.py#L443](https://github.com/OpenVoiceOS/ovos-pydantic-models/blob/bda5f4df746528a5c2e0708c0aaf2007769908be/ovos_pydantic_models/audio/audioservice.py#L443) |

## OVOS-INTENT-4

Canonical topics: `ovos.intent.register.keyword`, `ovos.intent.register.template`,
`ovos.intent.deregister`, `ovos.entity.register`/`.deregister`,
`ovos.intent.disable`/`.enable`, `ovos.intent.list`, `ovos.intent.describe`.

The per-plugin status of the registration topics is in the OVOS-INTENT-4 (per-plugin) section of
[coverage.md](coverage.md). This table adds the other repositories.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-core | consumes `ovos.intent.register.keyword`/`.template` into its intent manifest | adopted | [ovos_core/intent_services/manifest.py#L36](https://github.com/OpenVoiceOS/ovos-core/blob/996b4483772491c0c7d19ae0c0496115446ee2ea/ovos_core/intent_services/manifest.py#L36) |
| ovos-workshop | skill base classes emit the legacy `padatious:register_intent`/`register_entity` topics and also `ovos.intent.register.template` and `ovos.intent.register.keyword` | transitional (emits the legacy and the spec topics) | [ovos_workshop/intents.py#L377](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/intents.py#L377) |
| ovos-markov-pipeline-plugin | consumes `ovos.intent.register.template`, `.deregister`, `.disable` | adopted | [ovos_markov_pipeline/__init__.py#L606](https://github.com/OpenVoiceOS/ovos-markov-pipeline-plugin/blob/42601b1f1a1c7c3c0f3af44ba890363aba84c1a3/ovos_markov_pipeline/__init__.py#L606) |
| padacioso | consumes the template registration topic via the `SpecMessage.INTENT_REGISTER_TEMPLATE` enum value (`ovos.intent.register.template`, §6), alongside the legacy bus topics `padatious:register_intent` and `padatious:register_entity` | transitional (also consumes the legacy topics) | [padacioso/opm.py#L84](https://github.com/OpenVoiceOS/padacioso/blob/f03d12a4b3bf422ea7d9ce6a5886ce12008605a5/padacioso/opm.py#L84) |
| ovos-control-panel | queries `ovos.intent.list` for its intent-inspection admin view | adopted (consumer) | [ovos_webui/intents.py#L58](https://github.com/OpenVoiceOS/ovos-control-panel/blob/5acd9ed153239c3e6439d06e0ea57ed866fac310/ovos_webui/intents.py#L58) |

## OVOS-CONVERSE-1

Canonical topics: `ovos.converse.ping`, `ovos.converse.pong`,
`ovos.converse.active.list`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-workshop | skill base class answers `ovos.converse.ping` with `ovos.converse.pong` | adopted | [ovos_workshop/skills/converse.py#L60](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/skills/converse.py#L60) |

## OVOS-FALLBACK-1

Canonical topics: `ovos.fallback.register`, `.deregister`, `.ping`, `.pong`.

No row. `ovos-core` consumes `ovos.skills.fallback.register`, the legacy name of the registration
topic (see [known-gaps.md](known-gaps.md#registration-topic-name)). **Not adopted.**

## OVOS-SESSION-1 / OVOS-SESSION-2

Canonical wire fields: `session.active_handlers`, `session.pipeline`,
`session.response_mode`, `session.intent_context`. SESSION-1 §3 registers them. SESSION-2 defines no bus topic.

SESSION-1 defines the session field registry rather than a dedicated topic,
so adoption here means a repo reads or writes these fields on the `Session`
object rather than subscribing to a topic string.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-bus-client | `session.intent_context` is a flat map from key to entry, held on the `Session` object | adopted | [ovos_bus_client/session.py#L411](https://github.com/OpenVoiceOS/ovos-bus-client/blob/e2acc6845d8fbd79a4652be0321aab947e2aa57f/ovos_bus_client/session.py#L411) |
| ovos-core | filters the active pipeline matchers by `session.pipeline` while dispatching | adopted | [ovos_core/intent_services/service.py#L340](https://github.com/OpenVoiceOS/ovos-core/blob/996b4483772491c0c7d19ae0c0496115446ee2ea/ovos_core/intent_services/service.py#L340) |
| ovos-workshop | skill converse handling reads `session.active_handlers` while looking for a still-active skill | adopted | [ovos_workshop/skills/converse.py#L153](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/skills/converse.py#L153) |

SESSION-2 has no row, because it defines no bus topic. The first message of a session creates it.

## OVOS-GUI-1

Canonical topics: `gui.page.show`, `gui.value.set`, `gui.clear.namespace`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-bus-client | emits `gui.page.show` / `gui.value.set` via the `GUIInterface` API | adopted | [ovos_bus_client/apis/gui.py#L398](https://github.com/OpenVoiceOS/ovos-bus-client/blob/e2acc6845d8fbd79a4652be0321aab947e2aa57f/ovos_bus_client/apis/gui.py#L398) |
| ovos-plugin-manager | emits `gui.clear.namespace` from the GUI plugin template | adopted | [ovos_plugin_manager/templates/gui.py#L77](https://github.com/OpenVoiceOS/ovos-plugin-manager/blob/1abb27e0ff412d9d2d8931e82d38fb821b5283c1/ovos_plugin_manager/templates/gui.py#L77) |
| ovos-gui | consumes `gui.page.show` and dispatches the active page to the adapter plugins | adopted | [ovos_gui/namespace.py#L302](https://github.com/OpenVoiceOS/ovos-gui/blob/5cc881d552c29303d7a4d85ff5e0bed5bfd57227/ovos_gui/namespace.py#L302) |
| ovos-gui-api-client | emits `gui.page.show` from its client library | adopted | [ovos_gui_api_client/__init__.py#L525](https://github.com/OpenVoiceOS/ovos-gui-api-client/blob/622486798ba92a7b7bdc3cb4f3fed58eef54c259/ovos_gui_api_client/__init__.py#L525) |
| ovos-gui-plugin-ag-ui | sends an AG-UI state delta from the adapter hook that ovos-gui calls for `gui.value.set`, and a state snapshot from the hook for `gui.clear.namespace` | adopted (adapter hooks) | [ovos_gui_plugin_ag_ui/__init__.py#L258](https://github.com/OpenVoiceOS/ovos-gui-plugin-ag-ui/blob/e7a3e92ae1df1e3f3a89dbfffa68e06785f5e35a/ovos_gui_plugin_ag_ui/__init__.py#L258) |

## OVOS-BRIDGE-1

The bridge role (relaying the bus across an external transport while
preserving session and routing fields) is implemented by the HiveMind
family of repos. `hivemind-core` (published as `HiveMind-core`, org
`JarbasHiveMind`) is the reference bridge implementation.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| HiveMind-core | stamps `context["source"]`/`context["peer"]` on every message injected from an external client, the bridge identity-stamping duty (§3.1) | adopted | [hivemind_core/protocol.py#L3002](https://github.com/JarbasHiveMind/HiveMind-core/blob/8c3e7436d4f1709aac9c22c7cd85680fab5a0601/hivemind_core/protocol.py#L3002) |
| HiveMind-core | sets `"session"` in `message.context` of an inbound message from the session of the client, with a `session_id` of the connection for a client that is not an admin | adopted | [hivemind_core/protocol.py#L2924](https://github.com/JarbasHiveMind/HiveMind-core/blob/8c3e7436d4f1709aac9c22c7cd85680fab5a0601/hivemind_core/protocol.py#L2924) |
| hivescope | asserts `context["source"]` identity in its bridge conformance test harness | adopted (consumer, test tooling) | [hivescope/assertions.py#L1015](https://github.com/JarbasHiveMind/hivescope/blob/618ea5cf35968604f6aaa0d1a93838fd3289306f/hivescope/assertions.py#L1015) |

## OVOS-MSG-1

Canonical surface: the `Message` envelope (`type`/`data`/`context`) and its
`forward`/`reply` derivations, plus the `context.source`/`context.destination`
routing keys.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-bus-client | defines `Message`, `forward`, `reply`, and bridges legacy topic pairs via `NamespaceTranslator` | transitional (dual-emits spec + legacy topic pairs) | [ovos_bus_client/client/client.py#L29](https://github.com/OpenVoiceOS/ovos-bus-client/blob/e2acc6845d8fbd79a4652be0321aab947e2aa57f/ovos_bus_client/client/client.py#L29) |

Every repository that imports `ovos_bus_client.Message` gets this envelope. The table lists only the
repository that defines it and translates the topic pairs.

## OVOS-AUDIO-IN-1

Canonical topics: `ovos.listener.wakeword`, `ovos.listener.record.started`/`.ended`,
`ovos.listener.awoken`/`.sleep`, `ovos.mic.listen`, `ovos.stt.failed`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-audio | emits `ovos.mic.listen` when a b64-audio response requests a follow-up listen | adopted | [ovos_audio/service.py#L311](https://github.com/OpenVoiceOS/ovos-audio/blob/8730b0770add2ea75e30badab433499a1219e227/ovos_audio/service.py#L311) |
| ovos-ui-enclosure-protocol | documents its handler against `ovos.listener.awoken` | adopted (consumer) | [ovos_ui_enclosure_protocol/listener.py#L45](https://github.com/OpenVoiceOS/ovos-ui-enclosure-protocol/blob/6679185bc2bb7c448980d85af8a926f62a5c18ce/ovos_ui_enclosure_protocol/listener.py#L45) |
| ovoscope | asserts `ovos.mic.listen` ordering in its test harness | adopted (consumer, test tooling) | [ovoscope/audio.py#L823](https://github.com/OpenVoiceOS/ovoscope/blob/3243d18bdc6017be08064ff46de36d7838eaa18c/ovoscope/audio.py#L823) |

`ovos-dinkum-listener` also uses these topics, through the `SpecMessage` enum: it consumes
`ovos.mic.listen` and `ovos.listener.sleep`, and it emits `ovos.listener.awoken`,
`ovos.listener.record.started` and `ovos.listener.record.ended`. It has no row here because the map of the
test does not hold it.

## OVOS-AUDIO-1

Canonical topics: `ovos.audio.is_speaking`, `ovos.audio.output.started`/`.ended`,
`ovos.audio.play_sound`, `ovos.audio.queue`, `ovos.audio.speech`, `ovos.audio.stop`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-audio | answers `ovos.audio.is_speaking` via `SpecMessage.AUDIO_IS_SPEAKING`, and dual-emits the legacy `mycroft.audio.is_speaking` reply alongside it | transitional (dual-emits legacy `mycroft.audio.is_speaking`) | [ovos_audio/service.py#L504](https://github.com/OpenVoiceOS/ovos-audio/blob/8730b0770add2ea75e30badab433499a1219e227/ovos_audio/service.py#L504) |
| ovos-media | consumes `ovos.audio.output.started`/`.ended` from ovos-audio to duck the player while TTS speaks | adopted | [ovos_media/bus/api.py#L240](https://github.com/OpenVoiceOS/ovos-media/blob/2572bb6859f2a4cd6b158f462153e82228055ec7/ovos_media/bus/api.py#L240) |
| ovos-ui-enclosure-protocol | documents handlers against `ovos.audio.output.started`/`.ended` | adopted (consumer) | [ovos_ui_enclosure_protocol/listener.py#L43](https://github.com/OpenVoiceOS/ovos-ui-enclosure-protocol/blob/6679185bc2bb7c448980d85af8a926f62a5c18ce/ovos_ui_enclosure_protocol/listener.py#L43) |

## OVOS-COMMON-QUERY-1

Canonical topics: `ovos.common_query.ping`/`.pong`, `.request`, `.response`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-pydantic-models | models `ovos.common_query.ping`/`.pong` as typed messages | adopted | [ovos_pydantic_models/skills/common_query.py#L75](https://github.com/OpenVoiceOS/ovos-pydantic-models/blob/bda5f4df746528a5c2e0708c0aaf2007769908be/ovos_pydantic_models/skills/common_query.py#L75) |
| ovos-workshop | CQS skill base class subscribes to `ovos.common_query.ping` and answers with `.pong` | adopted | [ovos_workshop/skills/ovos.py#L969](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/skills/ovos.py#L969) |

## OVOS-INTENT-1

This spec defines the sentence-template grammar — an authoring syntax and a
§6 training-data wire *contract*, not a topic of its own. Grepping for a
topic string is the wrong test here; the honest adoption path is: which
repo implements the grammar's expansion algorithm, and which repo carries
expanded templates onto the wire.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-spec-tools | implements the template `expand`/`iter_expand` grammar (§3–§4) that other repos import | adopted (definition model) | [ovos_spec_tools/expansion.py#L60](https://github.com/OpenVoiceOS/ovos-spec-tools/blob/fa72252852d977e90fe972508c18f07b937812f8/ovos_spec_tools/expansion.py#L60) |
| padacioso | carries expanded templates over the §6 wire contract, consuming the template registration topic via `SpecMessage.INTENT_REGISTER_TEMPLATE` (same registration path tabled under OVOS-INTENT-4) | adopted (consumer) | [padacioso/opm.py#L84](https://github.com/OpenVoiceOS/padacioso/blob/f03d12a4b3bf422ea7d9ce6a5886ce12008605a5/padacioso/opm.py#L84) |

## OVOS-INTENT-2

This spec defines locale resource files and no bus topic. `confirm.dialog`, `confirm.intent` and
`person.blacklist` are example file names.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-workshop | names the `"person.blacklist"` example where it loads the `<entity>.blacklist` locale file of an entity | adopted (definition model) | [ovos_workshop/skills/ovos.py#L1557](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/skills/ovos.py#L1557) |

## OVOS-INTENT-3

This spec is explicit that an intent "is therefore not an event... not a
message that any component may emit, and not a topic that any component may
subscribe to" (`intent-3.md` §1). Grepping for a topic string cannot find an
adopter for a spec that defines none by design; the honest adoption path is
the one-owner/one-handler registration binding the spec does mandate.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-spec-tools | defines the `Intent` model (a name and the four role lists `requires`, `at_least_one`, `optional` and `excludes`) this spec's data model maps onto | adopted (definition model) | [ovos_spec_tools/intent.py#L75](https://github.com/OpenVoiceOS/ovos-spec-tools/blob/fa72252852d977e90fe972508c18f07b937812f8/ovos_spec_tools/intent.py#L75) |
| ovos-workshop | `intent_handler` decorator binds exactly one handler function to one intent, the one-owner rule this spec mandates | adopted (consumer) | [ovos_workshop/decorators/__init__.py#L64](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/decorators/__init__.py#L64) |

## OVOS-CONTEXT-1

Canonical surface: `session.intent_context`, a flat map that travels in the session of each Message, and
the `requires_context` and `excludes_context` gates in the payload of an intent registration.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-bus-client | `session.intent_context` is projected as the adapt-facing frame-stack view | adopted | [ovos_bus_client/session.py#L411](https://github.com/OpenVoiceOS/ovos-bus-client/blob/e2acc6845d8fbd79a4652be0321aab947e2aa57f/ovos_bus_client/session.py#L411) |
| ovos-core | consumes `ovos.intent.register.template`, whose payload can carry the `requires_context` and `excludes_context` gates | adopted | [ovos_core/intent_services/manifest.py#L37](https://github.com/OpenVoiceOS/ovos-core/blob/996b4483772491c0c7d19ae0c0496115446ee2ea/ovos_core/intent_services/manifest.py#L37) |

## OVOS-OCP-1

Canonical topics: `ovos.common_play.play`/`.pause`/`.resume`/`.stop`/`.next`/`.previous`/`.seek`,
`.search`/`.search.start`/`.search.end`, `.announce`, `.media.state`, `.player.state`, `.track.state`.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-media | full player implementation: `ovos.common_play.play` and the rest of the `ovos.common_play.*` surface are emitted and consumed | adopted | [ovos_media/player/now_playing.py#L96](https://github.com/OpenVoiceOS/ovos-media/blob/2572bb6859f2a4cd6b158f462153e82228055ec7/ovos_media/player/now_playing.py#L96) |
| ovos-plugin-manager | audio-backend template emits `ovos.common_play.player.state` | adopted | [ovos_plugin_manager/templates/audio.py#L284](https://github.com/OpenVoiceOS/ovos-plugin-manager/blob/1abb27e0ff412d9d2d8931e82d38fb821b5283c1/ovos_plugin_manager/templates/audio.py#L284) |
| ovos-workshop | `ovos.common_play.play` is emitted by the `OVOSCommonPlaybackSkill` base class | adopted | [ovos_workshop/skills/common_play.py#L458](https://github.com/OpenVoiceOS/ovos-workshop/blob/c933068bce3809c253191f978556e3431af68120/ovos_workshop/skills/common_play.py#L458) |
| ovos-bus-client | `ovos.common_play.play` is forwarded by the `OCPInterface` API | adopted | [ovos_bus_client/apis/ocp.py#L391](https://github.com/OpenVoiceOS/ovos-bus-client/blob/e2acc6845d8fbd79a4652be0321aab947e2aa57f/ovos_bus_client/apis/ocp.py#L391) |
| ovos-skill-alerts | emits `ovos.common_play.play` to start the audio of an alarm | adopted (producer) | [util/media.py#L74](https://github.com/OpenVoiceOS/ovos-skill-alerts/blob/411bade969f22d4bb26eff8b00c6c2822fc0aa59/util/media.py#L74) |
| ovoscope | drives `ovos.common_play.play` and asserts the resulting state topics in its test harness | adopted (consumer, test tooling) | [ovoscope/media.py#L459](https://github.com/OpenVoiceOS/ovoscope/blob/3243d18bdc6017be08064ff46de36d7838eaa18c/ovoscope/media.py#L459) |

## OVOS-PERSONA-1

Canonical topics: `ovos.persona.query`/`.register`/`.deregister`/`.list`,
`.activated`/`.answer`/`.dismissed`.

`ovos-persona` is the persona pipeline plugin. The agent tool topics `ovos.persona.tools.*` are a
different surface, of OVOS-TOOLS-1. `ovos-persona` uses all seven topics.

| Repo | Role | State | Evidence |
|------|------|-------|----------|
| ovos-persona | consumes `ovos.persona.query` to answer an out-of-band persona query | adopted | [ovos_persona/__init__.py#L136](https://github.com/OpenVoiceOS/ovos-persona/blob/b9a2a880ffc49d77852b91b96e51ed8c2bb25235/ovos_persona/__init__.py#L136) |
| ovos-persona | consumes `ovos.persona.list` and answers with `ovos.persona.list.response` | adopted | [ovos_persona/__init__.py#L137](https://github.com/OpenVoiceOS/ovos-persona/blob/b9a2a880ffc49d77852b91b96e51ed8c2bb25235/ovos_persona/__init__.py#L137) |
| ovos-persona | emits `ovos.persona.activated` / `ovos.persona.dismissed` on persona lifecycle changes | adopted | [ovos_persona/__init__.py#L733](https://github.com/OpenVoiceOS/ovos-persona/blob/b9a2a880ffc49d77852b91b96e51ed8c2bb25235/ovos_persona/__init__.py#L733) |
| ovos-persona | emits `ovos.persona.answer` in reply to a query | adopted | [ovos_persona/__init__.py#L800](https://github.com/OpenVoiceOS/ovos-persona/blob/b9a2a880ffc49d77852b91b96e51ed8c2bb25235/ovos_persona/__init__.py#L800) |
| ovos-persona | consumes `ovos.persona.register` to add a persona at run time | adopted | [ovos_persona/__init__.py#L227](https://github.com/OpenVoiceOS/ovos-persona/blob/1cc0713f0e18e2645e93f0738a1fa825932c7905/ovos_persona/__init__.py#L227) |
| ovos-persona | consumes `ovos.persona.deregister` to remove a persona | adopted | [ovos_persona/__init__.py#L228](https://github.com/OpenVoiceOS/ovos-persona/blob/1cc0713f0e18e2645e93f0738a1fa825932c7905/ovos_persona/__init__.py#L228) |

## OVOS-TRANSFORM-1

Canonical topics: `ovos.transformer.audio.list`, `.dialog.list`, `.intent.list`,
`.metadata.list`, `.tts.list`, `.utterance.list` (each with a `.response`
counterpart).

No row. `ovos-plugin-manager` discovers transformer plugins in process and not through a bus
topic. **Not adopted.**

## OVOS-SCHEDULER-1

Canonical topics: `ovos.scheduler.schedule`, `.cancel`, `.get` and `.list`
(each with a `.response` counterpart), `ovos.scheduler.missed` and `ovos.scheduler.ready`. A fire goes out on
the `event` topic of the schedule.

The harness tests the reference scheduler of `ovos-bus-client` with
`test_scheduler1_conformance.py` (see [coverage.md](coverage.md)). This page
has no survey of the other repositories. A survey can start from the scheduled event
API of `ovos-workshop` and the legacy `mycroft.scheduler.*` adapter. **Not surveyed.**

---

## OVOS-INSTALL-1

Canonical topics: `ovos.pip.install` and `ovos.pip.uninstall`, each with a
`.complete` and a `.failed` reply, addressed to one installing service by
`service_name`.

The harness has no suite for this spec, so no test measures it against a
running stack. A survey can start from `skill_installer.py` of `ovos-core` and
`ServiceInstaller` of `ovos-utils`. **Not surveyed.**

---

## OVOS-TOOLS-1

Canonical topics: `ovos.persona.tools.discover` and `ovos.persona.tools.call`,
and the tool service topics `ovos.tools.list`, `.get`, `.invoke` and `.reload`.

The harness has no suite for this spec, so no test measures it against a
running stack. A survey can start from the toolbox plugins of `ovos-plugin-manager`
and `ovos-persona`. **Not surveyed.**

---
[← Coverage](coverage.md) · [Home](index.md) · [Known gaps →](known-gaps.md)
