# Known conformance gaps
<!-- agent-hint
covers: the clauses that the stack does not meet, the sections with no test, the known-red back-compat cells
source: test/conformance, test/meta/uncited-sections.txt, test/backcompat/cells.py, test/backcompat/conftest.py, test/backcompat/build_venvs.sh, test/channel_gaps
generated: no
verify: python3 docs/check_examples.py
see: coverage.md
-->

This page lists the clauses where an [`OpenVoiceOS/architecture`](https://github.com/OpenVoiceOS/architecture)
spec requires one behaviour and the stack under test does another.

Each gap has a test marked `@pytest.mark.xfail(strict=True, reason=...)`. The test asserts the spec behaviour, and a
note says where a test differs from the pinned spec.
The `reason` in the decorator holds the full text, and this page gives the short form or a quote.

When the stack meets the clause, the test passes, pytest reports that pass as a failure, and the run is red
until you remove the mark. A red run with the text `[XPASS(strict)]` is a closed gap and not a regression.
`tools/xfail_count.py` prints the count of the strict marks that apply.
See [ci.md](ci.md#interpreting-results).

A `strict=False` mark is the exception. It is for a test whose result depends on the installed stack:

- The known-red cells of the back-compat matrix (`test/backcompat/conftest.py`).
- A conformance test whose `reason` says why it is not strict.
- In channel mode, each `[xpass]` node id of the channel gap file. The root `conftest.py` replaces its mark
  with a non-strict one (see [ci.md](ci.md#known-gap-baselines)).

`pytest.ini` sets no `xfail_strict`, so each mark states its own strictness.

## OVOS-STOP-1

### §2: reserved intent name `stop`

- **Spec requires:** a registration that names the reserved `stop` is malformed and must not be indexed
  (STOP-1 §2, with INTENT-4 §5.3 and PIPELINE-1 §7.3).
- **The stack:** the intent manifest of `ovos-core` refuses the reserved name on the spec registration topics.
  The `padacioso` engine does not refuse it. It indexes a registration on the legacy
  `padatious:register_intent` topic, the topic that the test uses.
- **Test:** `TestSec2ReservedName.test_reserved_stop_registration_not_dispatched`

## OVOS-INTENT-4

| Clause | Spec requires | The stack | Test |
|--------|---------------|-----------|------|
| §5 | `ovos.intent.register.keyword` makes an intent matchable | the suite drives `padacioso`, a template engine that does not read this topic, and the test payload holds `samples` and no required vocabulary | `TestSec5KeywordRegistration` |

The per-plugin suite asserts, with no mark, that adapt and palavreado match a registration on this topic.

### Sections with no test

No suite cites §8.6 (`ovos.skill.loaded`) and §10.3 (`ovos.skills.list`), and no test asserts them.

## OVOS-INTENT-3

Two strict gaps are in the validation of definitions, and one non-strict gap is an engine capability.

### §4.2: a keyword intent must declare a required or one-of constraint

- **Spec requires:** "A keyword intent MUST declare at least one required or one-of constraint: an intent with
  only optional and excluded constraints … is malformed."
- **The stack:** `IntentBuilder.build()` and `Intent.to_keyword_payload()` of `ovos-spec-tools` log a warning for
  that definition and still return it. Only a direct call of `Intent.validate()` raises `MalformedIntent`.
- **Test:** `TestSec4KeywordDefinition.test_only_optional_and_excluded_is_malformed`

### §4.2: a vocabulary must appear under at most one role

- **Spec requires:** "A vocabulary MUST appear under at most one role within a single intent … [listing it twice]
  is contradictory and malformed."
- **The stack:** `IntentBuilder.build()` and `Intent.to_keyword_payload()` log a warning for a vocabulary under two
  roles and still return the definition. Only a direct call of `Intent.validate()` raises `MalformedIntent`.
- **Test:** `TestSec4KeywordDefinition.test_vocabulary_under_two_roles_is_malformed`

### §5.1: template generalization depends on the engine

- **Spec view:** "a capable engine generalizes beyond [the templates] and recognizes unseen phrasings".
  §1.1 leaves matching unconstrained, so this is not a MUST.
- **The stack:** the `padacioso` driver matches literally and does not generalize.
- **Test:** `TestE2ETemplateGeneralizes.test_unseen_phrasing_still_matches`, marked `strict=False`

### Sections with no test

No suite cites §5.6 (required keywords, the `.required` resource), and no test asserts it.

## OVOS-CONTEXT-1

`ovos-core` carries and decays the flat `session.intent_context` map. The table lists the clauses with an
`xfail` mark. The other clauses of the suite have no mark.

| Clause | Spec requires | The stack | Test |
|--------|---------------|-----------|------|
| §5.3 | the merge into the default-session store is entry by entry (set, or delete on `null`) | `ovos-core` has no merge handler for `ovos.session.sync`, the topic that the test uses | `TestSec53SessionSyncMerge` |
| §7 | a live context entry with a value fills the unfilled slot of the same name in `Match.slots` | `padacioso` fills a slot from context only when a template of the intent declares that slot | `TestSec7ContextSuppliedSlot` |

The spec defines no `ovos.session.sync` topic. The two §5.3 tests push a named session on it.
`ovos-bus-client` merges such a push only into a session that its process holds.
`TestSec23DefaultStoreAcrossUtterances` checks the merge into the default-session store through utterances,
and it has no mark.

The §7 test registers templates with no `{person}` slot. The §7 rule applies to a slot of the intent definition.

## OVOS-FALLBACK-1

### Registration topic name

- **Spec requires:** a fallback skill registers on `ovos.fallback.register` (FALLBACK-1, section 3.1).
- **The stack:** `ovos-core` consumes `ovos.skills.fallback.register`.
- **Test:** `TestSec4Registration.test_spec_register_topic_consumed`

The test registers the id `spec.fb.skill` with no skill behind it, at a priority that no stage of its pipeline
covers. A change of the topic in `ovos-core` does not make it pass.

### §6.1: topic names of the willingness poll

- **Spec requires:** the plugin broadcasts one `ovos.fallback.ping` for each round, and each skill answers on
  `ovos.fallback.pong`.
- **The stack:** `ovos-core` sends one broadcast `ovos.skills.fallback.ping`, and each skill answers on
  `ovos.skills.fallback.pong`.

The §6 tests of `test_fallback1_conformance.py` assert the legacy topic names, so they pass.
No test in that file asserts `ovos.fallback.ping` or `ovos.fallback.pong`.

## OVOS-GUI-1

The suite checks the `GUIInterface` producer and the `ovos_gui.namespace.NamespaceManager` service.

### §3.1 / §8.1: closed template vocabulary

- **Spec requires:** a producer names only the `SYSTEM_*` templates of the §3.4 catalogue (`SYSTEM_text`,
  `SYSTEM_image`, `SYSTEM_face` and others).
- **The stack:** `GUIInterface` emits CamelCase frame names (`SYSTEM_TextFrame`, `SYSTEM_ImageFrame`,
  `SYSTEM_Face` and others).
- **Tests:** `TestSec3ClosedVocabulary.test_show_{text,image,face}_names_closed_vocabulary_template`,
  `TestSec81ProducerConformance.test_all_template_names_in_closed_vocabulary`

### §3.3: an absent optional key is omitted, never `null`

- **Spec requires:** a producer omits an absent optional key and does not emit it as JSON `null`.
- **The stack:** `GUIInterface` emits `'__idle': None` and sets unset content keys (`title`, `caption`, `fill`
  and others) to `None`.
- **Test:** `TestSec33TypingRules.test_absent_optional_keys_are_omitted_not_null`

### §3.5: a local image resolves to a `data:` URI

- **Spec requires:** a producer resolves a local asset to a `data:` URI and never puts a bare file path on the wire.
- **The stack:** this is a gap only where the client has no `GUIInterface._to_wire_image`. `ovos-bus-client`
  2.11.21a1 adds that method. The stable channel pins an older client.
- **Test:** `TestSec35ImageDelivery.test_local_image_resolved_to_data_uri`. The mark has a condition on the method,
  so the test is a plain assertion where the method exists.

### §4.1: the producing namespace comes from the context only

- **Spec requires:** the GUI service reads the namespace from the context `skill_id`, never from `data`, and
  ignores a GUI Message whose context names no `skill_id`.
- **The stack:** `ovos_gui.gui1.producing_namespace` falls back to `data['__from']`. The architecture appendix
  `divergences.md`, "Producing namespace (GUI-1)", permits that fallback for one stable release cycle.
- **Test:** `TestSec41ServiceProducingNamespace.test_namespace_is_never_read_from_data`

### §3.2 / §4.2 / §8.3: templates and pages, on the stable and testing channels

- **Spec requires:** the GUI service recognises a template by the `SYSTEM_` prefix. It does not send a
  `gui.page.show` whose first page is not `SYSTEM_*` to an adapter as a template.
- **The stack:** the `ovos-gui` of the `dev` stack meets this clause. The `ovos-gui` of the stable and testing
  channels has no adapter contract and loads any page name. The failing cell is in `test/channel_gaps/`.
- **Test:** `TestSec32ServiceTemplateGate.test_non_system_page_not_dispatched_as_template`

### §4.3 / §5.1 / §8.3: one namespace stack for each `session_id`, on the stable and testing channels

- **Spec requires:** the GUI service keeps a namespace stack for each `session_id`. An absent or empty
  `session_id` is `"default"`.
- **The stack:** the `dev` stack meets this clause. The `NamespaceManager` of the stable and testing channels keeps
  one flat stack and does not read `context.session`. The failing cells are in `test/channel_gaps/`.
- **Tests:** `TestSec43Sec5PerSessionRouting.test_independent_stack_per_session`,
  `.test_absent_session_routes_to_default`, `.test_empty_session_id_routes_to_default`

### Sections with no test

No suite cites §5.4 (notifications) and §6.9.1 (ambient data), and no test asserts them.

### §4.1: the diagnostic for a Message with no `skill_id` has no test

The suite asserts that a producer sets the context `skill_id` and that the service ignores a Message with none.
No test asserts that the service emits a diagnostic that names the `type` of the ignored Message.

## OVOS-BRIDGE-1

The composition rules that a bridge uses pass: the source and destination swap of MSG-1 `.reply()`, `site_id`
through derivations, and session preservation through the orchestrator round.

The clauses that need a bridge component do not run here: §3.1 source stamping, §3.4.2 managing-mode synthesis,
§4.4 disconnect deregister emission and §5 grace-period discard. The stack has no bridge (the reference one is
HiveMind), so the suite records them as skips.

## OVOS-AUDIO-IN-1

### §5.1: input language of speech-to-text

- **Spec requires:** the input language is `session.detected_lang`, then `session.request_lang`, then
  `session.lang`, and the first present value wins.
- **The stack:** `OVOSDinkumVoiceService._stt_text` takes the language from `stt_context` or from the
  configuration, and does not read those session fields.
- **Test:** `TestSec51LanguageResolution.test_language_resolution_precedence`

## OVOS-AUDIO-1

### §4.4: the listen flag is named `listen`

- **Spec requires:** "When a received Message carries `listen: true`, the audio output service MUST emit
  `ovos.mic.listen` after all audio for that utterance has completed and after `ovos.audio.output.ended`."
  OVOS-PIPELINE-1 §9.6 defines the field.
- **The stack:** `ovos_audio/service.py` reads only `expect_response` on that path, so a producer that sends
  `listen` gets no microphone re-open.
- **Test:** `TestSec44ListenFlag.test_mic_listen_after_listen_true`

### Sections with no test

No suite cites §5.4 (mouth shapes), and no test asserts it.

## OVOS-OCP-1

### §5: state of the current track for each session

- **Spec requires:** an orchestrator with several sessions keeps the current track, queue and transport state of
  each session separate.
- **The stack:** the `OCPMediaPlayer` of `ovos-media` holds one `NowPlaying` and one `PlayerState`. By default it
  acts on the `default` session only and ignores playback commands from other sessions. With
  `media.validate_source: false` all sessions share the one player. The test asserts that the state is keyed by `session_id`.
- **Test:** `TestSec5SessionScoping.test_now_playing_is_scoped_per_session`

### §4.3: pause with no media is a no-op

- **Spec requires:** "issuing pause with nothing playing is a no-op, not an error."
- **The stack:** the player goes to PAUSED on a pause request with no media.
- **Test:** `TestSec43ControlRequests.test_pause_is_noop_with_no_media`

## OVOS-COMMON-QUERY-1

The plugin runs the contest and speaks the answer. The gaps are in topic names and in the shape of the match.

| Clause | Spec requires | The stack | Test |
|--------|---------------|-----------|------|
| §6.1 | a ping for each accepted utterance | one ping when the plugin loads | `TestSec6Poll.test_ping_rebroadcast_per_utterance` |
| §3 | dispatch on `<pipeline_id>:common_query` | dispatch on `question:action.<skill_id>` | `TestSec3ReservedIntent.test_dispatch_topic_is_reserved_common_query` |
| §7.1 | full answers requested on `ovos.common_query.request`, with the target `skill_id` in the payload | broadcast `question:query` | `TestSec7AnswerCollection.test_full_answer_request_topic` |
| §9 | `Match.skill_id` is the `pipeline_id` of the plugin | `skill_id` is the answering skill | `TestSec9And10WinningContest.test_match_skill_id_is_pipeline_id` |
| §9 | `slots.answer` holds the answer | the answer is in `match_data` and `callback_data` | `TestSec9And10WinningContest.test_match_slots_answer` |

The §7.1 tests assert `<skill_id>:common_query` and `<skill_id>.common_query.response`.
These are not the topics of the pinned spec. A stack that meets §7.1 can still fail
`test_full_answer_request_topic`.

## OVOS-TRANSFORM-1

The chain rules (§1, §4), the input and output contracts for each type (§3.2, §3.3, §3.4), error handling (§7),
the `<type>_transformer_ids` stamp (§1.3) and cancellation (§8.1) pass against the transformer services of
`ovos-core`. The clause ledger lists the parts of §7 and §8 that no test covers. The §5.1 preference fields make
the round trip on the wire. Three gaps remain.

### §3.4 / §9: the identity check misses a change in place

- **Spec requires:** if a transformer returns a `Match` with a different `skill_id` or `intent_name`, the
  orchestrator discards the output and keeps the prior `Match`.
- **The stack:** `IntentTransformersService.transform` compares the returned `Match` with the input. A transformer
  that changes its input and returns the same object passes the check.
- **Test:** `TestSec34Intent.test_skill_id_invariant_enforced_against_in_place_mutation`

### §5.2 / §5.3: no runner reads the session transformer fields

- **Spec requires:** session fields select the chain for each session, six preference fields and six
  `blacklisted_<type>_transformers` policy fields.
- **The stack:** the runner services resolve their chain once from the deployer configuration and do not read the
  session, so each session runs the same chain.
- **Test:** `TestSec5PerSessionOverrides.test_session_denylist_suppresses_a_transformer`

### §3.0: `lang` goes through each chain

- **Spec requires:** the orchestrator passes a `lang` parameter through the audio, utterance, dialog and TTS
  chains, into and out of each transform call.
- **The stack:** the transformer templates take no `lang` parameter.
- **Test:** `TestSec30Lang.test_lang_is_a_threaded_parameter`

### Sections with no test

No suite cites §3.7 (typed-slots transformers), and no test asserts it.

## OVOS-SCHEDULER-1

### §3.1: `misfire` accepts a value outside `late` and `skip`

- **Spec requires:** `misfire` is `late` (default) or `skip`, and a scheduler validates each field of §3.1 (§9).
- **The stack:** `ovos-bus-client` accepts `misfire: "all"` and fires each missed occurrence
  (OpenVoiceOS/ovos-bus-client#476).
- **Test:** `TestSec31Misfire.test_misfire_all_is_invalid_record`

### §4.3: `fired_late` is one instant

- **Spec requires:** `fired_late` is "the instant fired under `late`, if any", and `missed` is the array.
- **The stack:** `ovos-bus-client` sends `fired_late` as an array (OpenVoiceOS/ovos-bus-client#499).
- **Test:** `TestSec43MissedReport.test_fired_late_is_the_one_instant_fired`

### A question about the text

§4.2 says that a request with no context fires with the `scheduler` key alone. §3.1 makes a request with no
`context["skill_id"]` `invalid_record`, so each fire also carries `skill_id`. The suite asserts the second rule.
This question has no `xfail` mark.

## OVOS-INTENT-1

### Sections with no test

No suite cites §5.6 (typed slots), and no test asserts it.

## OVOS-INTENT-2

### Sections with no test

No suite cites §2.3 (resource parity across locales) and §4.5 (the `.required` resource), and no test asserts them.

## OVOS-SESSION-1

### Sections with no test

No test asserts §2.3 (the closed set of session fields) and §2.5 (a malformed session carrier). The suite file is
shared with OVOS-SESSION-2 and cites §2.3 and §2.5 of that spec only. The clause ledger rows of SESSION-1 §2.5
are `gap`.

## OVOS-SESSION-2

### §6.5: a default client puts no session on the wire

- **Spec requires:** a client on the default session that adopted no session from a Message sends no session
  (§2.5, §6.5).
- **The stack:** `ovos-bus-client` puts its own session on each Message that has none, and a default-session
  client builds that session from its configuration.
- **Tests:** `TestSec65DefaultClientDoesNotSynthesise.test_sync_client_emits_no_synthesised_session` and
  `.test_async_client_emits_no_synthesised_session`

`ovos-bus-client` is a library. The code that creates the bus client is the client, and §6.5 is a rule for the
client. The two tests assert the rule on the library.

## OVOS-PIPELINE-1

### Sections with no test

No suite cites §4.5 (the candidate poll) and §9.7 (the `ovos.policy.denied` diagnostic), and no test asserts them.

## OVOS-INSTALL-1

The spec has no conformance suite. No section of `install-1.md` is asserted:
§1 (scope), §2, §2.1, §2.2 and §2.3 (topics, addressing and service names),
§3 (request), §4, §4.1 and §4.2 (reply topics and errors), §5 (enablement),
§6 (fan-out), §7, §7.1, §7.2, §7.3 and §7.4 (conformance of a service and of a
client), and §8 (pre-spec forms).

## OVOS-TOOLS-1

The spec has no conformance suite. No section of `tools-1.md` is asserted:
§1 (scope), §2 (governing rule), §3 (tool definition), §4, §4.1 and §4.2 (the
toolbox topics), §5 (tool service topics), §6 (predecessor topic) and §7
(conformance).

## Back-compat matrix: known-red cells

The mixed-version matrix (`test/backcompat/`) has a second kind of gap: a cell that is a real deployment shape,
builds, and cannot run. The record is `KNOWN_RED_CELLS` in `test/backcompat/cells.py`.
`conftest.py` marks each scenario of such a cell `xfail(strict=False)` with the recorded reason, so the job is
green and the log names each scenario that fails. One test for each entry, marked `known_red_tripwire` in
`test/backcompat/test_known_red_cells.py`, runs without the mark. It asserts that the reason is true against the
packages that the core venv resolved. When a release closes the gap, that test fails. Then remove the entry.

### C=old, M=new: the `ovos-core` 2.5.5a2 cohort cannot run current matchers

- **Cells:** `old-skill/old-core-new-matchers` and `new-skill/old-core-new-matchers`
  (venv `venv_core_old_matchers_new`).
- **The conflict:** the core cohort is `ovos-core` 2.5.5a2 with `ovos-bus-client` 2.7.0a1. That client emits
  `SpecMessage.SESSION_SYNC` on connect and calls `SessionManager._store`, so it needs
  `ovos-spec-tools` 1.10.0a1 or older. `ovos-padatious` 2.2.0a1 imports `REGISTERED_TYPES`, which is
  present from `ovos-spec-tools` 1.11.0a1. No release satisfies both.
- **The build:** `build_venvs.sh` gives this venv `ovos-spec-tools>=1.11.0a1` with the new matchers, so the venv
  resolves. At run time the client of the core raises `AttributeError('SESSION_SYNC')` when it connects.
- **What closes it:** an `ovos-core` cohort whose client runs with `ovos-spec-tools` 1.11.0a1 or later, or an
  `ovos-padatious` release that imports nothing above 1.10.0a1.

## How a gap closes

1. Point the `requirements.txt` line at the branch that closes the gap
   ([testing-combos.md](testing-combos.md)).
2. Open a pull request. The run fails with `[XPASS(strict)]` for each closed clause.
3. Remove the `xfail` mark in the same pull request, set its line in the coverage map of the module docstring to
   `green`, and update this page and [coverage.md](coverage.md).
4. After the branch merges, set the ref back to `@dev`.

## See also

- [coverage.md](coverage.md): each clause and its status.
- [writing-conformance-tests.md](writing-conformance-tests.md#the-xfail-rules): the rules that the marks follow.

---
[← Adoption](adoption.md) · [Home](index.md) · [CI →](ci.md)
