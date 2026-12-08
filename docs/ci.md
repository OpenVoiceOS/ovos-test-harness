# CI — running the conformance suite

The harness runs the full spec conformance suite against the exact pinned
stack in [`requirements.txt`](../requirements.txt). This page covers the
workflow, how to run it locally, and how to read the result.

## The `integration` workflow

The single workflow is [`.github/workflows/integration.yml`](../.github/workflows/integration.yml).
It deliberately does not use the shared `gh-automations` reusable workflow.
The whole point is to install this repo's own explicit, fully-pinned stack
so pip never re-resolves it (see [how-it-works.md](how-it-works.md)).

### Triggers

| Trigger | When it runs |
|---------|--------------|
| `pull_request` | Every PR. This is the conformance gate for a proposed stack combination (see [testing-combos.md](testing-combos.md)). |
| `push` to `dev` | Re-certifies trunk after a merge. |
| `workflow_dispatch` | Manual re-run. |

### Steps

1. `actions/checkout@v4`.
2. **Python 3.11** via `actions/setup-python@v5`.
3. **System deps**: `sudo apt-get install -y swig libfann-dev`. Padatious
   needs `swig` and `libfann` to build.
4. **Install the stack under test**: `pip install --upgrade pip` then
   `pip install -r requirements.txt`. This is the only install: no package,
   no `.[test]`.
5. **Run the suite**: `pytest test/ -v --tb=short`.
6. **Run the fleet corpus tests that need no fleet install**:
   `test_findings_counts.py`, `test_retired_intents_not_in_corpus.py` and
   `test_fleet_harness_isolation.py` of `test/skills_fleet`. Step 5 ignores
   that directory. These three files read the corpus, the quarantine and the
   harness helpers, so the installed stack is enough. The step runs even when
   step 5 fails. `test_fleet_routing.py` boots the fleet and runs in
   `skills_fleet.yml`.

### The 60-minute timeout

The job sets `timeout-minutes: 60`. The cost is up front. `pip install -r
requirements.txt` builds a dozen repos from git refs, including the native
padatious/libfann path, and each conformance test stands up a live
`minicroft` orchestrator and waits on real bus timeouts (`capture(...,
timeout)` sleeps for several seconds per assertion so the full ordered bus
sequence is observed). 60 minutes is the headroom for this end-to-end,
real-stack model. These are not mocked unit tests.

## Running locally

```bash
# system deps (padatious needs swig + libfann)
sudo apt-get install -y swig libfann-dev

pip install -r requirements.txt
pytest test/ -v --tb=short
```

Run a single spec suite while iterating:

```bash
pytest test/conformance/test_pipeline1_conformance.py -v
pytest test/conformance/test_stop1_conformance.py -v
```

If padatious fails to build or import locally, install `swig` first and
make sure `libfann` is discoverable. `libfann-dev` provides the headers. On
some systems you may need `LD_LIBRARY_PATH` to point at the built library.
The pure-python `padacioso` matcher drives most of the basic flows and does
not need the native build.

## Interpreting results

A conformance run is read per clause, not just pass or fail overall.

| pytest outcome | Meaning for conformance |
|----------------|-------------------------|
| **passed** | The pinned stack satisfies that spec clause. |
| **xfailed** | A documented conformance gap: the test asserts the spec behavior, the implementation still does the legacy thing. Expected, not a failure. Catalogued in [known-gaps.md](known-gaps.md). |
| **xpassed** | A clause with an `xfail(strict=False)` marker passes on this stack. Only a marker that is not strict gives this outcome. |
| **failed** | One of two things, and both fail the gate. The first is an undocumented violation: a regression of a clause that the stack satisfied, or a broken combination. The second is a closed gap: a clause with a strict `xfail` marker passes, and pytest reports `[XPASS(strict)]`. For a closed gap, remove the marker. |
| **skipped** | The clause needs a component that the stack under test does not hold (a bridge, a render adapter), or a suite needs a package that is not installed. On the full-stack run, `test/test_install_floor.py` fails when `ovos_media.player` or `ovos_gui.namespace` does not import, or when an INTENT-4 plugin case is a placeholder for a package that is not installed. The suites of the solver, TRANSFORM-1 and OCP-1 plugins have no such floor. |

So the healthy steady state of a run is all green except the known
`xfail`s. A pull request that closes a gap gives **failed** with
`[XPASS(strict)]` on the clauses that it closes, until it removes their
markers. Each other **failed** is a defect.

`pytest-json-report` is installed so a machine-readable `report.json` can be
produced (`pytest test/ --json-report`) for downstream tooling.

## The `mixed-version back-compat matrix` workflow

`integration.yml` installs one stack, so it cannot see a break between two
different stacks. `backcompat_matrix.yml` covers that: eight jobs, each
building **two** venvs and running the suite in `test/backcompat/` with a real
`ovos-messagebus` between them.

Each job selects its combo by environment, so all eight share one script:

```bash
test/backcompat/build_venvs.sh /tmp/venvs

BACKCOMPAT_COMBO=old-skill/new-core \
BACKCOMPAT_SKILL_PYTHON=/tmp/venvs/venv_skill_old/bin/python \
  /tmp/venvs/venv_core_new/bin/pytest test/backcompat/ -v -rxX
```

Two of the boundary cells' files need a third venv, one that is older than
`ovos-spec-tools` itself. `venv_wire_twin_old` is a bare
`ovos-bus-client==1.5.0` client, exported as `BACKCOMPAT_WIRE_TWIN_PYTHON`,
and `test_wire_twin_old_listener.py` reads it. `venv_skill_twin_old` is that
same client with `ovos-workshop==7.0.9a1` on top, exported as
`BACKCOMPAT_SKILL_TWIN_PYTHON`, and `test_fallback_poll_two_vintages.py` reads
it. The two names are separate because one file spawns a bare listener and the
other spawns a real fallback skill: a skill needs `ovos_workshop`, and the
listener venv does not carry it.

Both names are exported in the two `new-core` cells only. The pytest process is
the core venv, so the core venv is the emitter, and both files assert that a
modern emitter's send-side legacy twin reaches a pre-spec-tools consumer.
`venv_core_old` pins an `ovos-bus-client` with no send-side twin, so that
quadrant does not exist on the old-core axis and the cells skip there.

Four cells pin the exact releases either side of a known behavior boundary
(`old-*` / `new-*`). The other four — `stable-skill/dev-core`,
`dev-skill/stable-core`, `testing-skill/dev-core`, `dev-skill/testing-core` —
build the constrained side straight from the OVOS distro's own
`constraints-stable.txt` / `constraints-testing.txt`, fetched fresh in
`build_venvs.sh` rather than vendored. Those track the fleet: **when the
distro bumps a pin past a behavior boundary, the affected cell goes red at
that exact moment**, which is the alarm this design exists for.

The two channel cells with a suffixed-only skill side, `stable-skill/dev-core`
and `testing-skill/dev-core`, have no fixed `xfail` marker. The distro pins an
`ovos-workshop` below the boundary in `test_mixed_version_matrix.py`, but the
bus client of the dev core (the emit-side rule of ovos-bus-client#271) sends a
marked suffixed twin frame for each canonical intent topic, and the
suffixed-only skill hears that frame. The handler tests pass.
`test_the_channel_cells_ride_the_emitter_side_twin` fails when that
reason stops being true. `dev-skill/stable-core` and `dev-skill/testing-core`
are passing controls, like `new-skill/old-core`.

The tree fixes an `xfail` marker on two cells: by the name of the cell
(`_STILL_XFAIL_COMBOS`, the intent-handler tests) or by its axis values
(`KNOWN_RED_CELLS`, each scenario). The table lists them, and a test keeps
the table equal to the tree.

#### Back-compat cells with a fixed `xfail` marker

| Cell | Strict `xfail` | Non-strict `xfail` |
|------|----------------|--------------------|
| `old-skill/old-core-new-matchers` | yes | yes |
| `new-skill/old-core-new-matchers` | no | yes |

Both cells run an old core with current matchers (`KNOWN_RED_CELLS` in
`cells.py`). `conftest.py` marks every scenario of such a cell
`xfail(strict=False)`, except the tripwire test, which runs plain. In
`old-skill/old-core-new-matchers`, the two handler tests also carry
`xfail(strict=True)`. No other cell has a fixed marker.

Other tests of the suite carry their own `xfail` markers, of two kinds. A
marker with a condition, or one that a test adds at run time, follows a
probe of the venvs of the cell (the skill side or the core side): it applies
only in the cells where the result of the probe meets the condition, so the
set of such cells changes when a pin moves. A marker with no condition applies in each cell where the test runs.
Each of these tests states its reason. Read a strict XPASS of such a test
from that reason.

How to read an XPASS depends on the marker:

- A scenario with a non-strict marker that passes is reported as
  `xpassed`. The job stays green, and the XPASS is not an alarm.
- A handler test with a strict marker that passes fails the job with
  `[XPASS(strict)]`. Either the core pin resolves another padatious vintage,
  or padatious changed the fold, or the core resolves a bus client that emits
  the twin frame. Find which, then remove the marker.
- The tripwire test fails when an old core can run current matchers. Remove
  the `KNOWN_RED_CELLS` entry.
- A failure of a test that carries no marker is a regression, in any cell.

Without `BACKCOMPAT_COMBO` the suite skips cleanly, so a plain `pytest test/`
is unaffected. `strategy.fail-fast` is off — one broken combination should not
hide the state of the others. Each job uploads the versions its venvs
actually resolved, plus the fetched constraints file for the channel cells, so
a surprising result can be reproduced and traced to exactly what was pinned
that day.

### Trigger tiers

The workflow's `generate-matrix` job picks which cells run from one
single-sourced list, filtered by what triggered the run:

| Trigger | Cells |
|---|---|
| `pull_request` (paths: `test/backcompat/**`, this workflow file) | 4 boundary cells (`old-skill/old-core`, `old-skill/new-core`, `new-skill/old-core`, `new-skill/new-core`) |
| `schedule` nightly (`0 3 * * *`) | 4 boundary cells (today, the same set as PR-time — there is no larger boundary tier to grow into yet) |
| `schedule` weekly (`0 4 * * 0`) | 4 boundary + 4 channel cells |
| `push: dev` / `workflow_dispatch` | 4 boundary + 4 channel cells (unchanged from before the trigger split) |

Channel cells stay off `pull_request` and the nightly run deliberately: they
fetch live distro constraints, so an unrelated PR (or an unrelated nightly
tick) should not go red because the fleet's own pins moved.

### The `two-vintages` job

The matrix cells attach one skill container to the bus at a time. The
`two-vintages` job of the same workflow attaches two, of different vintages,
to one real `ovos-messagebus`, and runs
`test/backcompat/test_two_skill_vintages.py` (5 tests). The test emits a
dispatch as a core does and asserts that exactly one container answers, the
one addressed, and that no second answer arrives within a 3-second window.

The job runs on every trigger of the workflow. On `pull_request` the path
filter still applies. It builds two skill venvs with `build_venvs.sh`:

- `venv_skill_twin_old`: `ovos-workshop==7.0.9a1` with
  `ovos-bus-client==1.5.0`, both pinned.
- `venv_skill_new`: `ovos-workshop` at the `dev` branch.

A third venv holds the driver: `ovos-messagebus`, `ovos-bus-client`, `pytest`
and `pytest-timeout`. Both skill venvs are boundary venvs, so the job reads no
live distro constraints and a pin bump in the distro cannot turn a pull
request red. The job logs the `ovos-workshop` version of each skill venv.

This tiering covers the *cell* dimension only. It does not yet also select
scenarios by which file a PR touched — [`matrix-design.md`](matrix-design.md)
§3.2 describes a fuller 16-boundary-cell / matcher-skew / transport-variant
matrix with per-scenario file splitting; today's suite is still one file
(`test_mixed_version_matrix.py`) covering every scenario, and standing up
the rest of that matrix needs new buildable cells in `build_venvs.sh` that
are out of scope here. Per-cell axis pruning
(`test/backcompat/conftest.py`'s `pytest_collection_modifyitems`, see its
module docstring) is what keeps each cell's actual run down to its
non-redundant scenarios today.

### The findings feed and `FINDINGS/SPRINT.md`

Every matrix job's `pytest test/backcompat/` run writes
`backcompat-findings-<cell>.json` (via `test/backcompat/conftest.py`'s
`pytest_terminal_summary` hook calling into `test/backcompat/findings.py`) —
one JSON record per `xfail`ed or `xpass`ed test in that cell:

```json
{
  "cell": "Sold-Cnew-Mnew-Anew",
  "scenario": "test/backcompat/test_mixed_version_matrix.py::test_the_skill_handler_runs",
  "axes": ["S", "C", "M"],
  "boundary": "<the reason text, or the boundary_xfail(...) boundary= field once that helper exists>",
  "blocked_on": "ovos-bus-client#271",
  "owner": "ovos-bus-client",
  "outcome": "xfail"
}
```

`boundary`/`blocked_on`/`owner` are parsed from the test's `xfail` reason
string: the structured `boundary_xfail(boundary=..., axes=..., blocked_on=...,
owner=..., note=...)` call form when a reason is written that way, or a
best-effort heuristic (an `owner#issue` token) over today's free-text
reasons otherwise — see `findings.py`'s module docstring for the exact rule
and why (`driver.py` does not define `boundary_xfail` as of this writing).

The workflow uploads each job's JSON as a `backcompat-findings-<job-index>`
artifact (`if: always()`, same shape as the `venv-freeze`/constraints
uploads above). A final `summarize` job (`needs: matrix`, `if: always()`)
downloads every findings artifact, groups the records **by boundary** (a
boundary is the unit of compat work; a cell is not), and renders
`FINDINGS/SPRINT.md`: an XPASS section first ("a fix shipped, drop the
marker"), then a table of red boundaries (`boundary | axes | cells red |
scenarios | blocked on | owner`). The same content is echoed into
`$GITHUB_STEP_SUMMARY` and uploaded as the `backcompat-sprint-findings`
artifact.

`summarize` makes **no GitHub writes** — no commits, no PR comments, no
issues. It is purely an artifact-and-step-summary report for whoever triages
the sprint backlog to read.

## The `channel compat` workflow

`integration.yml` and `backcompat_matrix.yml` both answer questions about the
dev edge. Neither answers the one the fleet cares about: **does the spec suite
hold on the versions people actually run?**

`channel_compat.yml` answers it. A *channel* is an OVOS distro release channel,
and the distro publishes one constraints file per channel:

| Channel | Constraints file | `ovos-workshop` | `ovos-core` | `ovos-bus-client` | `ovos-padatious` |
|---------|------------------|-----------------|-------------|-------------------|------------------|
| stable | [`constraints-stable.txt`](https://raw.githubusercontent.com/OpenVoiceOS/OpenVoiceOS/main/constraints-stable.txt) | `>=3.4.0,<3.5.0` | `>=1.3.1,<1.4.0` | `>=1.3.4,<1.4.0` | `>=1.4.2,<1.5.0` |
| testing | [`constraints-testing.txt`](https://raw.githubusercontent.com/OpenVoiceOS/OpenVoiceOS/main/constraints-testing.txt) | `>=7.0.6,<8.0.0` | `>=2.1.1,<3.0.0` | `>=1.3.7,<2.0.0` | `>=1.4.3,<2.0.0` |

(Read as of the run that seeded the baselines. The files move; the job fetches
them live, so the table is a snapshot and the job is not.)

### Install precedence

One rule: **the constraints file wins for every package it names, and
`requirements.txt` fills in only what the channel does not name.**

`pip install -c constraints.txt -r requirements.txt` does not implement that
rule. Almost every line of `requirements.txt` is a direct git URL, and pip does
not apply a version constraint to a direct URL, so the channel pin would
silently lose to the dev ref. [`install_channel.sh`](../test/channel_compat/install_channel.sh)
splits the install instead:

1. every constraint-named package, installed **by name** under `-c` — the
   channel decides the version;
2. plain leftovers (`ovos-spec-tools`, `pytest`, `setuptools<81`), still under
   `-c`, so their transitive deps cannot climb above the channel;
3. git leftovers (`padacioso`, `nebulento`, `palavreado`, `linha-fina`, the
   markov plugin, and on stable also `ovoscope` and `ovos-m2v-pipeline`),
   installed `--no-deps` — their metadata pins the dev stack and honouring it
   would undo step 1;
4. `ovos-media` `--no-deps` plus its leaf imports, exactly as `integration.yml`
   does it.

Locally:

```bash
test/channel_compat/install_channel.sh stable /tmp/channel-compat
OVOS_CHANNEL=stable pytest test/ -rsxX --timeout=180 --ignore=test/backcompat
```

### Known-gap baselines

The channels are years of spec behind dev, so they fail a lot. That is signal,
not noise, but only if the *set* of failures is pinned down. Each channel has a
checked-in baseline:

- [`test/channel_gaps/stable.txt`](../test/channel_gaps/stable.txt)
- [`test/channel_gaps/testing.txt`](../test/channel_gaps/testing.txt)
- [`test/channel_gaps/alpha.txt`](../test/channel_gaps/alpha.txt)
- [`test/channel_gaps/alpha-session-graft.txt`](../test/channel_gaps/alpha-session-graft.txt)
  — the baseline of the `session-graft` job, which runs ovos-spec-tools' own
  `test/test_session_manager.py` (spec-tools at `dev`, checked out inside the
  harness root) on the alpha channel stack with `ovos_bus_client.session`
  loaded, so that bus-client's graft onto `ovos_spec_tools.session.SessionManager`
  is the store under test. Neither upstream CI runs that combination.

Each file has three sections:

| Section | Meaning | What the harness does |
|---------|---------|-----------------------|
| `[modules]` | The suite does not import at all on this channel. | Not collected. `test/test_channel_gaps.py` asserts it still fails to import. |
| `[tests]` | The node id collects and fails. | `xfail(strict=True)`. |
| `[xpass]` | The suite already marks the node `xfail(strict)` for a dev-stack reason that does not hold on this channel, so it passes. | The marker is relaxed to non-strict. |

`OVOS_CHANNEL` switches this on; without it a normal dev run is unaffected. The
result:

- an unlisted failure turns the job **red** — a real regression;
- a listed failure that starts passing turns the job **red** via strict XPASS —
  the channel caught up, delete the line;
- a listed node id that no longer exists turns the job **red** — a rename cannot
  rot the baseline;
- a suite the baseline does not excuse that stops importing turns the job
  **red** — this is the channel-shaped replacement for
  `OVOS_CONFORMANCE_EXPECT_FULL`, which cannot be used here because a channel
  install is partial by construction.

A suite that the gap file lists under `[modules]` shows as a SKIPPED row with
the import error, and the step summary of the job lists these suites.

Regenerate a baseline after a distro pin bump:

```bash
test/channel_compat/install_channel.sh stable /tmp/channel-compat
pytest test/ -q --tb=no --ignore=test/backcompat \
  --json-report --json-report-file=/tmp/report.json
python3 test/channel_compat/seed_gaps.py stable /tmp/report.json
```

Read the diff before committing it. A line added there is a claim that the
channel does not implement a clause; it must not be a flaky test or a broken
install. The workflow runs this same regeneration on every run and uploads the
result as an artifact, so the diff is available without a local install.

### Artifacts

Every run uploads the `pip freeze` of the installed channel stack, the
constraints file as fetched that day, and the regenerated baseline. A channel
run that is red weeks later cannot be reproduced from the URL alone, because
the URL has moved on.

## See also

- [how-it-works.md](how-it-works.md) — why the workflow installs a flat
  `requirements.txt` instead of a package.
- [testing-combos.md](testing-combos.md) — using a PR run to certify a
  combination.
- [known-gaps.md](known-gaps.md) — the `xfail` clauses you should expect to
  see.
- [matrix-design.md](matrix-design.md) — the axis model, pruning rules, and
  how to add a cell to the mixed-version matrix.

---
[← Coverage](coverage.md) · [Home](../README.md) · [Known gaps →](known-gaps.md)
