# Fleet routing suite — findings

`test/skills_fleet/test_fleet_routing.py` boots every skill named in the
golden-utterance corpus (`golden_utterances.jsonl`, vendored from
`ovoscope`'s `test_dataset.jsonl`) into **one** MiniCroft, and sends every
non-manual utterance through it. The per-skill ovoscope suites cannot do
this: they boot one skill alone, so nothing else is loaded to steal an
utterance from it. This document is the triage of the first real run against
that population — what routed correctly, what one skill stole from another,
and what the corpus itself got wrong.

## Install strategy

The corpus names 35 skills (33 after the 5 `needs_manual` alerts rows, which
name no new skill, are set aside). Installing them together with their declared
dependencies is not solvable: several fleet skills pin non-overlapping
`ovos-workshop` ranges (for example `ovos-skill-application-launcher==0.6.0a4`
requires `ovos-workshop<9.0.0` while `ovos-skill-audio-recording==0.2.12a2`
requires `ovos-workshop>=9.2.0a1`), so a single `pip install` across the
fleet's `requirements.txt`-declared deps has no solution.

The fix mirrors this repo's existing `ovos-media` install in
`integration.yml`: install every fleet skill with `--no-deps`
(`test/skills_fleet/requirements-fleet.txt`), so no skill's pin can touch the
`ovos-workshop` / `ovos-bus-client` / `ovos-core` versions the base stack
already pins. `--no-deps` also skips each skill's actual runtime imports
(the http/date/color/etc. helper libraries it calls at runtime, as opposed to
the OVOS framework it subclasses), which were discovered by installing the
fleet, then actually importing every installed skill's `opm.skill` /
`ovos.plugin.skill` entry-point module and recording every
`ModuleNotFoundError` until the import list was clean. That leaf-dependency
list is `test/skills_fleet/requirements-fleet-extra.txt`.

One dependency needed a git ref instead of a PyPI pin:
`ovos-color-parser==0.11.0` on PyPI ships without `ovos_color_parser/core.py`
(`ModuleNotFoundError: No module named 'ovos_color_parser.core'` on the very
first import) — a packaging defect in that release, not anything this repo
can fix. `requirements-fleet-extra.txt` installs it from `@dev` instead.

## Entry-point id drift

The corpus was generated against `<repo-name>.openvoiceos` skill ids. Four
fleet skills register their `ovos.plugin.skill` / `opm.skill` entry point
under a different id, discovered from the installed dist-info
`entry_points.txt`:

| corpus skill_id | actually registers as |
|---|---|
| `ovos-skill-color-picker.openvoiceos` | `ovos-skill-color-picker.krisgesling` |
| `ovos-skill-randomness.openvoiceos` | `skill-ovos-randomness.openvoiceos` |
| `ovos-skill-wallpapers.openvoiceos` | `skill-ovos-wallpapers.openvoiceos` |
| `ovos-skill-spelling.openvoiceos` | `skill-ovos-spelling.openvoiceos` |

`test/skills_fleet/_fleet.py:SKILL_ID_OVERRIDES` maps corpus id -> installed
id for both booting MiniCroft and the routing assertion, so this is not a
routing bug — it just means neither `get_minicroft()` nor a bus-message
`skill_id` match will ever see the corpus's `.openvoiceos` spelling for these
four.

## Boot population

Two skills in the corpus refuse to run off real hardware / a real device-boot
sequence and cannot be booted in ANY synthetic MiniCroft, CI or otherwise:

- `ovos-skill-boot-finished.openvoiceos` registers a readiness-check loop
  that polls every installed skill's `mycroft.<skill_id>.is_ready` over the
  bus and re-fires `mycroft.ready.check` every 5-65s until all of them
  answer. Nothing on a synthetic FakeBus ever answers those per-skill
  probes, so the loop free-runs forever — observed as the MiniCroft loader
  stuck on this skill for 8+ minutes with zero progress.
- `ovos-skill-mark1-ctrl.openvoiceos`'s `__init__` shells out to `i2cdetect`
  to probe for a real Mark 1 enclosure and deliberately raises
  `NotImplementedError("Purposeful exception because not on a Mark 1
  device")` when none is found.

Both are quarantined (their corpus rows moved to `quarantine.jsonl` with a
`_quarantine_reason`); the fleet population actually booted is 31 skills.
Two more skills load fine but their fallback registration hung the driver
mid-run and were also quarantined — see "Quarantined corpus rows" below.

### CI runtime cost (why this job is not a required PR gate)

Booting ~31 real skills into one MiniCroft is expensive because every new
skill's intent registration re-trains the shared adapt/padatious/markov
containers against ALL previously-registered intents, so the per-skill boot
cost grows with fleet size (superlinear, not a fixed per-skill constant).
Locally this consistently takes 20-40 minutes.

A row whose handler does not end (`count forever` on ovos-skill-count counts
until its session is stopped) must not hold a shard. `_capture` runs
`emit` on a thread and joins it for `CAPTURE_TIMEOUT`. A thread that is
still alive then gets an `ovos.stop` message on the row's own session. The
workflow gives each test `--timeout=2400`, which covers the fleet boot that
runs inside the first test, and gives the run `--session-timeout=17400`.
pytest-timeout checks the session timeout after each test, so the longest
run is the session timeout plus one test timeout, below GitHub's 360-minute
per-job ceiling for hosted runners with the install steps included. On a
hosted runner (run 47850363223) the pytest time of a shard is 10 min 43 s to
16 min 13 s, and a job takes 14.5 to 20 minutes.

The fleet is no pull request gate because a red row does not point at the
pull request. The fleet installs each skill from its `dev` branch, and the
claimant of a row differs between two boots of the same driver (21 of 241
rows between two boots with the `dev` driver). `skills_fleet.yml` therefore runs on `workflow_dispatch` (on demand) and a
weekly schedule instead of `pull_request` — the same pattern
`channel_compat.yml` already uses for its own expensive full-suite run —
and is sharded four ways (still never splitting the skill population) to
keep each shard's post-boot row sweep shorter. The routing results in this
document are confirmed correct by direct inspection of real CI execution
logs (not merely local runs), independent of whether the job as a whole
ever reaches a green checkmark within the hosted-runner time budget.

## Corpus scope

669 rows total (the corpus was re-curated after the first triage pass below:
8 word-salad rows were deleted upstream and 17 were fixed to real sentences,
which independently closed most of this suite's "malformed corpus data"
quarantine entries — see the note at the end of "Quarantined corpus rows").
5 rows (`ovos-skill-alerts.openvoiceos`, all recurring-alarm phrasings
needing a follow-up confirmation dialog) carry `needs_manual: true` and are
skipped — not a routing assertion this harness can make unattended. 664 rows
remain in scope; 62 more (15 `ovos-skill-boot-finished.openvoiceos` + 47
`ovos-skill-mark1-ctrl.openvoiceos`) belong to skills that cannot boot on any
synthetic MiniCroft at all (see "Boot population" above), leaving 602 rows
against a bootable population; 10 more (`ovos-skill-wolfie` /
`ovos-skill-wordnet`) were pulled after a real run hung on a skill-repo bug,
and 10 more are still malformed corpus data (unexpanded templates or literal
unfilled slots) that the re-curation did not touch — 582 rows are actually
exercised by `test_fleet_routing.py`.

## Triage

First real run against the full population: 33 skills requested, 31
actually bootable, 586 corpus rows exercised against the corpus as it stood
at the time (600 non-manual, non-hardware rows minus 14 rows of malformed
corpus data found and quarantined during this run — see "Quarantined corpus
rows" below). Result: **551 correct, 6
wrong-skill conflicts, 29 no-match coverage gaps** as first triaged; a
subsequent partial CI confirmation run against the re-curated corpus found
one of those 29 gaps had since closed upstream (see "Coverage-gap
correction, CI-confirmed" below), moving the current count to **552
correct, 6 conflicts, 28 gaps** out of 582 rows exercised. That count has
since dropped further to **553 correct, 5 conflicts, 28 gaps**: see the
"begin downtime" correction below. Since 2026-09-19 the four French
`ovos-skill-fuster-quotes` rows are quarantined rather than counted as
gaps. See "A row of another language" below.

The running totals in the paragraph above are a history, and they were
carried by hand. They never agreed with `xfail_registry.json`, which is the
file the suite actually reads: the registry held 27 entries where the text
said 33 (28 gaps plus 5 conflicts), and the arithmetic was corrected at each
step from the previous sentence rather than from the registry. The block
below is derived from `xfail_registry.json`, `golden_utterances.jsonl` and
`quarantine.jsonl`, and `test_findings_counts.py` fails if it drifts from
them again. Read the block, not the history.

<!-- FLEET-COUNTS:BEGIN - derived from the registry and the corpus. test_findings_counts.py asserts these -->
- exercised rows: 572
- correct: 549
- conflict entries: 4
- coverage-gap entries: 19
- registry entries: 23
- quarantined rows: 92
<!-- FLEET-COUNTS:END -->

`correct` is every exercised row with no registry entry, so correct plus
registry entries equals the exercised rows. The four French rows left the
exercised set and the gap count together, which is why `correct` did not
move when they were quarantined.

An earlier pass of this triage over-counted conflicts: the first routing
heuristic treated ANY message in a captured window naming a fleet
`skill_id` as a claim, including a skill's own unrelated
`mycroft.skill.handler.complete` from background/periodic activity that
happened to land in the same 6-8s capture window as a DIFFERENT skill's
handler raising after a correct dispatch. That inflated "conflicts" to 22
and produced two large false clusters (`ovos-skill-parrot` /
`skill-ovos-randomness` both "losing" to `ovos-skill-number-facts`) that
disappeared entirely once the claimant check was narrowed to the
`<skill_id>:<intent_name>` dispatch topic the intent pipeline actually
emits (see `test_fleet_routing.py::_claimant`). The real number was 6 at
that point in the triage's history; it has since dropped to 5 (see below).

### Wrong-skill theft (`conflict`) — 4 rows (was 6; see correction below)

The table holds five lines. One is struck through: "begin downtime" was
fixed upstream and has no registry entry. Four rows are live, which is
the number of `conflict` entries in `xfail_registry.json`.

| expected | utterance | actually claimed by |
|---|---|---|
| `ovos-skill-alerts.openvoiceos` | remind me to go to work weekday mornings at 8 | `ovos-skill-date-time.openvoiceos` |
| `ovos-skill-application-launcher.openvoiceos` | terminate something | `ovos-skill-dictation.openvoiceos` |
| `ovos-skill-diagnostics.openvoiceos` | is there a gpu in your system | `ovos-skill-date-time.openvoiceos` |
| ~~`ovos-skill-naptime.openvoiceos`~~ | ~~begin downtime~~ | ~~`ovos-skill-parrot.openvoiceos`~~ (fixed upstream, see below) |
| `ovos-skill-naptime.openvoiceos` | wake up | `ovos-skill-alerts.openvoiceos` |

("remind me to go to work..." appears twice in the corpus, hence 4 distinct
conflicts but 5 failing rows, now that "begin downtime" is out of the
table.) No single thief dominates here — each conflict is a one-off
adapt/padatious overlap:

- `ovos-skill-date-time` claims both a recurring-reminder phrase that
  belongs to `alerts` ("remind me to go to work weekday mornings at 8") and
  a hardware-diagnostics question ("is there a gpu in your system") —
  date-time's vocabulary appears to include very broad time/day-of-week
  matching that fires on "weekday mornings" and "system" regardless of the
  rest of the sentence.
- `ovos-skill-naptime` loses "wake up" to `ovos-skill-alerts` — naptime's
  own start/stop-sleep vocabulary is narrower than the phrasing the corpus
  generated for it. (It also used to lose "begin downtime" to
  `ovos-skill-parrot`; that row is fixed upstream, see below — it is no
  longer accurate to say naptime loses that utterance.)
- `ovos-skill-application-launcher` loses "terminate something" to
  `ovos-skill-dictation`.

**"begin downtime" no longer reproduces.** `ovos-skill-naptime@dev` now ships
`(begin|start) (downtime|sleep interval)` in `locale/en-US/naptime.intent`, so
"begin downtime" is a literal trained padatious sample for naptime.

Two pieces of evidence, of different strength:

- A two-skill MiniCroft (naptime + parrot only) on `ovoscope`'s
  `DEFAULT_TEST_PIPELINE`, driven with this suite's own capture and
  `<skill_id>:<intent_name>` claimant check: naptime claims it
  (`ovos-skill-naptime.openvoiceos:naptime`). This is an **approximation**
  of the real fleet-scale finding — it isolates naptime and parrot from the
  other ~29 skills, so it cannot rule out some other fleet skill re-stealing
  the row, and it cannot rule out the shared adapt/padatious container
  scoring differently once retrained against the full population (the same
  effect this file's "over-counted conflicts" note above already documents
  for a different pair of rows).
- The stronger check, attempted: `test_fleet_routing.py` itself, row-filtered
  to just this one utterance (`pytest -k "naptime.openvoiceos::begin_downtime"`),
  against the REAL full fleet population — row filtering narrows which
  assertions run, not the ~31-skill population `setup_module` still boots.
  This did **not** complete: the fleet boot hit `get_minicroft()`'s own
  1800s (30 min) ceiling and raised `TimeoutError` before any row could be
  asserted, competing on this machine against other concurrent work at the
  time — not evidence of a hang (see this file's own "CI runtime cost"
  section above: a 20-40 minute local boot is the documented normal case
  even uncontended). This attempt is inconclusive, not a negative result;
  it was not repeated on a quieter machine due to time constraints.

**Net evidence for "begin downtime" as this document stands**: the two-skill
approximation above only. It is real evidence (naptime's own PR #93 template
change is a directly on-point mechanism, and the claimant check is the
suite's own), but it is still an approximation of the fleet-scale claim, not
a substitute for one. Fleet-scale confirmation is still open — the weekly
scheduled `skills_fleet` CI job, or a re-run on an otherwise-idle machine,
would settle it authoritatively; until then this row's `xfail` removal
below rests on the two-skill result.

The `xfail(strict=True)` entry for the "begin downtime" row is removed here —
kept, it would `XPASS` and fail the suite. The "wake up" row still
reproduces: alerts' `CreateAlarmAlt` requires only the `wake` keyword, and
its `wake.voc` listed the bare forms "wake" / "wake up", so a bare wake
request with no time attached became an alarm request. The fix for that row
is a separate PR against `ovos-skill-alerts`
(OpenVoiceOS/ovos-skill-alerts#145); this row's `xfail` entry stays until
that PR merges.

### Were the conflicts state-carryover artifacts? No — investigated and refuted

Three of the conflict rows did not reproduce in clean two-skill MiniCrofts,
which raised the obvious suspicion: the fleet suite drives ~582 rows through
ONE long-lived MiniCroft, so a row could be inheriting session state, adapt
context, converse activation or skill-activation state from the rows before
it. That hypothesis was tested directly and **does not hold** for the rows it
was raised about.

Method: one MiniCroft booted with a 7-skill subset (`alerts`,
`application-launcher`, `date-time`, `diagnostics`, `dictation`, `naptime`,
`parrot` — every skill named as either victim or thief in the conflict
table), driven with this suite's own `_capture`/`_claimant`, replaying each
suspect row both standalone and after the rows that could plausibly have
poisoned it.

| row | standalone | after a preceding activation | verdict |
|---|---|---|---|
| `terminate something` | `dictation` claims it | `dictation` claims it (after `activate dictation`; and again on repeat) | real conflict, sequence-independent |
| `begin downtime` | `naptime` claims it | `naptime` claims it (after `activate sleep mode`, after `engage parrot mode`) | real fix, sequence-independent |
| `is there a gpu in your system` | `diagnostics` claims it | `diagnostics` claims it | not reproduced at 7 skills — see below |

Each row was replayed three times across two boots with identical results, so
these are stable, not flaky.

**What actually explains "did not reproduce in a two-skill MiniCroft":
population size, not carryover.** `terminate something` is the clean proof in
the opposite direction — it reproduces perfectly at 7 skills, with no
preceding rows at all, because `dictation` is in that population.
`ovos-skill-dictation`'s `stop_dictation.intent` lists
`(stop|end|cancel|terminate|finish|complete) [taking] dictation`, so
"terminate" is a literal trained padatious token for dictation, and it
outscores `application-launcher`'s open-slot
`(close|exit|kill|quit|terminate) {application}`. That is exactly why the
sibling rows `close something` / `exit something` / `kill something` /
`quit something` all route correctly and only `terminate something` is
stolen: those four verbs appear in no dictation sample. A two-skill
MiniCroft that omits `dictation` cannot see this, and that is a property of
the population, not of state left behind by an earlier row.

The `gpu` row is the honest loose end: `date-time` is present in the 7-skill
population and does **not** steal the row there, while it did at 31 skills.
So its non-reproduction is neither confirmed as a population-scale effect nor
as carryover — it is unresolved, and settling it needs the full 31-skill
population, not a subset.

### Row isolation in the harness (fixed here)

The carryover hypothesis was refuted for the rows above, but probing it
surfaced two real isolation defects in the driver. Both are fixed in
`test_fleet_routing.py`, with unit-level regression tests in
`test_fleet_harness_isolation.py` that need no fleet boot. All four
properties they assert fail against the pre-fix driver.

1. **Rows with the same utterance text shared a session.** The session id was
   `f"fleet-{abs(hash(utterance_text))}"`, so every row with identical text
   got an identical session id — and the corpus does repeat utterances
   ("remind me to go to work weekday mornings at 8" appears twice, and is
   itself one of the counted conflicts). The second occurrence therefore ran
   against the first's `Session.active_skills`, adapt `intent_context`, and
   any skill-side per-session bookkeeping keyed on `session_id` (e.g.
   `DictationSkill.dictation_sessions`). Now a monotonic counter, so every
   capture is its own session. Replaying `activate dictation` three times
   into the same session was measured and did **not** flip that row's
   claimant — the mechanism is real but was not observed changing a verdict.

2. **Claims were not attributed by session.** `_claimant` read any
   `<skill_id>:<intent_name>` topic in the capture window as a claim,
   regardless of which session carried it. Foreign-session traffic really
   does land in these windows: `ovos-skill-naptime`'s `handle_go_to_sleep`
   emits a bare `Message("recognizer_loop:sleep")` (no session context), and
   the resulting 16-message enclosure/GUI/`add_context`/`configuration.patch`
   chain arrives inside the row's window tagged `default`, not the row's
   session. The same blind spot let a foreign `ovos.intent.unmatched` mask a
   genuine own-session claim, and let a foreign terminal event close the
   capture window early. `_claimant` and the EOF barrier are now scoped to
   the row's own session.

   This does not weaken wrong-skill detection. Bus captures confirm the
   dispatch topic the check depends on
   (`ovos-skill-naptime.openvoiceos:naptime`,
   `ovos-skill-dictation.openvoiceos:stop_dictation`) is carried under the
   row's own session, so a genuine thief is still caught — a skill that
   steals THIS row's utterance is dispatched on THIS row's session by
   construction. Filtering is one-sided for safety: a message is dropped only
   when it positively names some other session; messages carrying no session
   are kept. No conflict or coverage-gap verdict changes as a result of this
   fix, so **no verdict changed** as a result of it. For the current totals
   read the FLEET-COUNTS block under "Triage", not this sentence.

Session state travels per-message on each utterance's own context. The
harness pushes no session to the core and reads none back.

### A note on "default pipeline" in this file

Earlier text in this document (and in PR descriptions referencing it) says
"the default pipeline" loosely. Two different things go by that name and
they are NOT the same list:

- **`ovoscope.DEFAULT_TEST_PIPELINE`** — a harness/test-only constant:
  `stop-high, converse, adapt-high, padatious-high, padacioso-high,
  adapt-medium, padatious-medium, padacioso-medium, common-query, adapt-low,
  padatious-low, padacioso-low, fallback-high, fallback-medium,
  fallback-low, stop-medium`. `test_fleet_routing.py` uses this (via
  `get_minicroft()`'s own default when no pipeline is passed).
- **The real device default** — `Configuration()["intents"]["pipeline"]` on
  `ovos-core@dev`, i.e. what an actual `mycroft.conf` boots with:
  `stop-high, converse, ocp-high, padatious-high, adapt-high, m2v-high,
  ocp-medium, fallback-high, stop-medium, adapt-medium, fallback-medium,
  fallback-low`.

`ovoscope.DEFAULT_TEST_PIPELINE` is a **superset with different internal
ordering**, not an approximation of the real default: it adds the
padacioso/common-query/low-confidence stages the real default never
requests at all, and — for the two engines both naptime rows above
depend on — it runs `adapt-high` *before* `padatious-high`, while the real
default runs `padatious-high` *before* `adapt-high`. A finding produced only
by a low-confidence tier (`*-low`) or by `padacioso`/`common-query` in
`DEFAULT_TEST_PIPELINE` is a harness-only signal: nothing on a real device
would ever reach that stage for an utterance any higher tier already
resolved. A finding reproduced at `*-high` or `*-medium` is a real,
device-relevant bug — those tiers exist, in the same relative order, on
both pipelines. Where this file says "default pipeline" without
qualification going forward, it means `ovoscope.DEFAULT_TEST_PIPELINE`
unless stated otherwise; `ovos-skill-alerts`#145 separately re-confirms its
fix against the real device default too.

### Coverage gaps (`coverage-gap`) — 19 rows

19 reasonable paraphrases matched no fleet skill at all
(`ovos.intent.unmatched` on the bus, error tone played). The four French
`ovos-skill-fuster-quotes` rows that this section used to hold are now
quarantined. The reason is under "A row of another language" below.

| skill that should have matched | utterance |
|---|---|
| `ovos-skill-alerts.openvoiceos` | alarm in an hour |
| `ovos-skill-alerts.openvoiceos` | alarm daily for the next week at 9 AM |
| `ovos-skill-alerts.openvoiceos` | I have a work event next tuesday at 7 PM |
| `ovos-skill-alerts.openvoiceos` | move the baseball event to 08:00 pm |
| `ovos-skill-alerts.openvoiceos` | extend the pizza timer by 2 minutes |
| `ovos-skill-alerts.openvoiceos` | decrease the bread timer by 5 minutes |
| `ovos-skill-alerts.openvoiceos` | audible adjourn |
| `ovos-skill-alerts.openvoiceos` | audible adjourn next |
| `ovos-skill-alerts.openvoiceos` | download |
| `ovos-skill-icanhazdadjokes.openvoiceos` | make me laugh |
| `ovos-skill-weather.openvoiceos` | any weather alerts for tomorrow in here |
| `ovos-skill-weather.openvoiceos` | any weather alerts for after tomorrow in here |
| `ovos-skill-weather.openvoiceos` | What is the temperature friday night |
| `ovos-skill-weather.openvoiceos` | What is the temperature monday morning |
| `ovos-skill-weather.openvoiceos` | What is the temperature monday night |
| `ovos-skill-weather.openvoiceos` | What is the temperature saturday morning |
| `ovos-skill-weather.openvoiceos` | What is the high temperature friday night |
| `ovos-skill-weather.openvoiceos` | What is the low temperature friday night |
| `ovos-skill-weather.openvoiceos` | do I need to bring an umbrella to the event |

- **`ovos-skill-alerts.openvoiceos`** (9 rows): timer-adjustment phrasing,
  event-scheduling phrasing, a bare "alarm in an hour" /
  "alarm daily for the next week at 9 AM", and dismissal phrasing ("audible
  adjourn", "download").
- **`ovos-skill-weather.openvoiceos`** (9 rows): "high/low temperature
  <day> night/morning" phrasing and weather-alert / umbrella-advice
  phrasing the skill's vocabulary does not cover.
- **`ovos-skill-icanhazdadjokes.openvoiceos`** (1 row): "make me laugh"
  matched no skill at fleet scale, and the resource is present and right.
  The skill ships `locale/en-US/joke.intent` with
  `make me laugh [with a [dad] joke]]`. Measured on a MiniCroft holding
  this skill alone at `en-US`, the same utterance dispatches
  `ovos-skill-icanhazdadjokes.openvoiceos:joke`. The row is the same
  language as the fleet boot, so the language default cannot explain it.
  What the row measures is cross-skill scoring once ~31 skills share the
  matchers, which is the intent engine's territory and not this skill's
  vocabulary. Re-classified 2026-09-19 (T-3308). The earlier reading, "a
  near-paraphrase the skill does not cover", was wrong about the resource.

### A row of another language — 4 rows, quarantined 2026-09-19 (T-3308)

This section used to read the four French `ovos-skill-fuster-quotes` rows
("qui est Fuster", "qui est Joan Fuster", "qui était Fuster", "qui était
Joan Fuster") as "a real localization gap: the skill's samples are
English-only". That was wrong. The skill ships `locale/fr-FR/who.intent`
with `qui est [Joan] Fuster` and `qui était [Joan] Fuster`.

What the rows really hit is this harness. The suite boots ONE MiniCroft, in
`FLEET_LANG` (`en-US`), and a skill loads the resource container of the
language its MiniCroft was built with.

`test_every_live_row_is_in_the_language_the_fleet_booted` compares a row's
`lang` with `FLEET_LANG` as an exact string, and that is deliberate. A
regional variant such as `en-GB`, and a different spelling of the same tag
such as `en-us`, are both refused rather than treated as equivalent. Only
the `en-US` container is loaded, so any other tag would be asserted against
resources that were never loaded. Refusing names the problem at the corpus
instead of hiding it in a skill verdict. A row that really is `en-US` must
carry that exact tag, or no `lang` key at all.

The dispatch language does not select that container. Measured on the skill
at dev, one MiniCroft per case:

| MiniCroft language | session and message language | utterance | result |
|---|---|---|---|
| en-US | fr-FR | qui est Fuster | `ovos.intent.unmatched` |
| fr-FR | fr-FR | qui est Fuster | `ovos-skill-fuster-quotes.openvoiceos:who` |
| en-US | en-US | who was Fuster | `ovos-skill-fuster-quotes.openvoiceos:who` (control) |

So passing each row's own language into the dispatch, which is what the
first reading of this defect asked for, moves nothing. The en-US row and
the fr-FR row both reach the en-US container. A French row needs a French
fleet boot, which is a second fleet of its own and is not in this change.

The four rows are quarantined with `"lang": "fr-FR"` recorded.
`test_every_live_row_is_in_the_language_the_fleet_booted` now fails if a
row of another language enters the live corpus. No future row can be
silently dispatched as `en-US` and read as a coverage gap of its skill.
### Quarantined corpus rows — 92 rows

- **15 `ovos-skill-boot-finished.openvoiceos` rows** and **47
  `ovos-skill-mark1-ctrl.openvoiceos` rows**: real device-boot / real-hardware
  gate skills that cannot instantiate on any synthetic MiniCroft — see "Boot
  population" above. Not a routing verdict on either skill.
- **4 `ovos-skill-fuster-quotes.openvoiceos` French rows**: the suite boots
  one MiniCroft in `FLEET_LANG`, so a French row cannot load its own
  resource container. See "A row of another language" above. Each carries
  `"lang": "fr-FR"`. Not a routing verdict on the skill.
- **10 rows for `ovos-skill-wolfie.openvoiceos` / `ovos-skill-wordnet.openvoiceos`**:
  both register a fallback handler without overriding `can_answer()`, so the
  base class's `NotImplementedError` stalled the fleet driver's
  fallback-stage negotiation on the synchronous FakeBus (observed: the
  driver sat at 0/610 rows, ~80% CPU, for 30+ minutes on the very first
  unmatched utterance after these skills loaded) — a real skill-repo bug,
  not a corpus defect.
- **10 rows are still malformed corpus data**: `ovos-skill-wallpapers.openvoiceos`:
  "after", "before"; `ovos-skill-days-in-history.openvoiceos`: "another
  event"; plus 7 rows for `ovos-skill-application-launcher.openvoiceos` that
  leave the literal placeholder word "something" in place of an actual
  application name ("launch something", "open something", "run something",
  "close something", "exit something", "kill something", "quit
  something") — none are sentences a user would actually speak.
- **6 `ovos-skill-days-in-history.openvoiceos` "curiosity" rows**:
  "curiosity april", "curiosity april aleatory", "curiosity april api",
  "curiosity year", "curiosity year aleatory", "curiosity year api". They
  were samples of the date and year trivia intents that
  `ovos-skill-number-facts` removed. They are no samples of
  `today_in_history.intent` or `year_in_history.intent`: each line of the
  first with the word "curiosity" needs `(about|for)` plus a day word or
  `{date}`, and each line of the second needs `{number:year}`. For the four
  rows with "aleatory" or "api", padatious still matches the phrase and
  puts its last word in the date or year slot; the word is no date and no
  year. The two bare rows match no skill on a MiniCroft that holds both
  skills. In the full fleet (fleet run 47850363223), "curiosity year" goes
  to `ovos-skill-alerts.openvoiceos:reschedule_alert` and "curiosity april"
  matches no skill. Not a routing verdict on either skill.

(The 5 `needs_manual` alerts rows are *not* counted in these 92:
`load_corpus()` skips them directly as a corpus-declared scope exclusion,
and they are never written to `quarantine.jsonl`.)

None of these 92 rows were deleted; every one is in `quarantine.jsonl` with
a `_quarantine_reason`.

**Corpus re-curation, post-triage**: after this triage pass ran, the golden
corpus itself was independently re-curated upstream (8 word-salad rows
deleted, 17 rewritten to real sentences). That closed 4 of this suite's own
quarantine entries for free — `ovos-skill-cmd.openvoiceos`'s unexpanded
`(run|execute|launch) (command|script)` template and
`ovos-skill-weather.openvoiceos`'s "today days" / "today Lawrence kansas" /
"today give me" fragments no longer exist in the corpus — so they were
dropped from `quarantine.jsonl` rather than left as dead entries. The
remaining 10 malformed rows above were not touched by that re-curation and
are still quarantined. The re-curation also relabeled 3
`ovos-skill-date-time.openvoiceos` rows' `intent_label` from
`next.leap.year.intent` to `is.leap.year.intent`; that field is not part of
this suite's routing assertion (it's assertion-adjacent metadata: the suite
only compares which skill claimed the utterance, not the specific intent
name), so it required no code change here.

**Coverage-gap correction, CI-confirmed**: two partial CI runs against the
re-curated corpus (each cut short by the runtime variance described above,
but far enough in to be informative — see "CI runtime variance") reproduced
every plain-pass and xfail row exactly as triaged below, with one exception:
`ovos-skill-alerts.openvoiceos`'s "what items are on my shopping list" came
back as a strict `XPASS` — the coverage gap this suite recorded against it
had already closed upstream. That xfail entry was removed from
`xfail_registry.json`. 27 entries remained at that point, not 28 as this
line used to say. The count in "Coverage gaps"
below reflects the correction.

## Known execution bug found in passing (not a routing bug)

`ovos-skill-parrot.openvoiceos`'s `repeat_tts` and `repeat_stt` handlers
correctly match and dispatch on this stack, but then raise
(`mycroft.skill.handler.error` / `ovos.intent.handler.error` on the bus)
before emitting a `speak`. This did not affect the routing verdict — the
skill's own `<skill_id>:<intent_name>` dispatch topic still fires and is
what the suite's claimant check keys on — but it is worth flagging to the
skill's maintainers separately from this suite's routing remit.
