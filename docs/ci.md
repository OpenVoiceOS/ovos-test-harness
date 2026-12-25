# CI
<!-- agent-hint
covers: the four workflows, how to run them locally, how to read their results, the known-gap baselines
source: .github/workflows/integration.yml, .github/workflows/backcompat_matrix.yml, .github/workflows/channel_compat.yml, .github/workflows/skills_fleet.yml, test/channel_compat, test/backcompat/build_venvs.sh, test/backcompat/findings.py, test/skills_fleet
generated: no
verify: python3 docs/check_examples.py
see: known-gaps.md, matrix-design.md
-->

This page describes the four workflows, how to run their suites on your machine, and how to read the results.

| Workflow | File | Question | Runs on |
|----------|------|----------|---------|
| `integration` | [`integration.yml`](../.github/workflows/integration.yml) | Does the `dev` stack meet the specs? | each pull request, push to `dev`, manual |
| `mixed-version back-compat matrix` | [`backcompat_matrix.yml`](../.github/workflows/backcompat_matrix.yml) | Where does an old part break against a new part? | pull requests that change `test/backcompat/` or the workflow file, push to `dev`, nightly, weekly, manual |
| `channel compat` | [`channel_compat.yml`](../.github/workflows/channel_compat.yml) | Does the suite hold on the release channels? | each pull request, push to `dev`, weekly, manual |
| `skills fleet routing` | [`skills_fleet.yml`](../.github/workflows/skills_fleet.yml) | Does one skill take the utterances of another? | weekly, manual |

## The `integration` workflow

The workflow installs [`requirements.txt`](../requirements.txt) (see [how-it-works.md](how-it-works.md))
on Python 3.11. It does not use the shared `gh-automations` workflows. Its steps are:

1. Install the system packages `swig` and `libfann-dev`, which `padatious` needs to build.
2. `pip install --pre -r requirements.txt`, then `pytest-timeout`, `ovos-media>=2.0.1a1` and `ovos-messagebus`.
   `--pre` lets pip take the prereleases of each package in the stack.
3. Clone `base/files` of `ovos-docker`, for a docker producer cell of OVOS-MSG-1.
4. Build the `venv_wire_twin_old` virtual environment of the back-compat suite.
5. Upload `pip freeze` as `stack-freeze`.
6. Run `pytest test/ -v --tb=short -rxX --ignore=test/skills_fleet --timeout=180 --timeout-method=thread`.
7. Run `test_findings_counts.py`, `test_retired_intents_not_in_corpus.py` and `test_fleet_harness_isolation.py`
   of `test/skills_fleet`. These files do not need the fleet install. The step runs even when step 6 fails.

The job has a limit of 60 minutes. It sets these variables, so that no cell skips on a stack that is complete:

| Variable | Effect |
|----------|--------|
| `OVOS_CONFORMANCE_EXPECT_FULL=1` | A conformance module that collects no test fails the run |
| `OCP_WIRE_CELLS=1` | Runs the `ovos.common_play.*` wire cells on `ovos-media` |
| `FALLBACK_TWIN_CELLS=1` | Runs the fallback topic twin cells on a real `ovos-messagebus` |
| `MSG1_PRODUCER_CELLS=1` | Runs the MSG-1 §3.3 producer cells |
| `BACKCOMPAT_WIRE_TWIN_PYTHON` | The Python of `venv_wire_twin_old` |
| `OVOS_DOCKER_HC` | The healthcheck script of `ovos-docker` |

## Run the suite on your machine

```bash
sudo apt-get install -y swig libfann-dev
uv venv --python 3.11
uv pip install --python .venv/bin/python --prerelease=allow -r requirements.txt \
  pytest-timeout "ovos-media>=2.0.1a1" ovos-messagebus
.venv/bin/pytest test/ -v --tb=short -rxX --ignore=test/skills_fleet --timeout=180
```

`--prerelease=allow` is necessary because packages in the stack depend on prereleases of other packages, and uv
does not take those by default.

To run one spec suite:

```bash
.venv/bin/pytest test/conformance/test_pipeline1_conformance.py -v
```

The meta-tests in `test/meta/` fetch the pinned architecture repository, so they need network access
the first time.

If `padatious` does not build or import, install `swig` and `libfann-dev`. The `padacioso` matcher drives
most of the intent tests and needs no native build.

## Interpreting results

Read a run clause by clause.

| pytest outcome | Meaning |
|----------------|---------|
| passed | The stack meets the clause |
| xfailed | A known gap. See [known-gaps.md](known-gaps.md) |
| xpassed | A test with a non-strict `xfail` mark passes on this stack |
| failed | A regression or a broken combination. With `[XPASS(strict)]`, a gap closed and the mark must go |
| skipped | A component is missing, the clause cannot be seen on the bus, or a suite needs a package that is not installed |

A healthy run has no failure. A pull request that closes a gap fails with `[XPASS(strict)]` until it removes
the marks. Every other failure is a defect.

With `OVOS_CONFORMANCE_EXPECT_FULL=1`, `test/test_install_floor.py` also fails when `ovos_media.player` or
`ovos_gui.namespace` does not import, or when an INTENT-4 plugin case is a placeholder for a missing package.

`pytest-json-report` is in the requirements, so `pytest test/ --json-report` writes a JSON report.

## The `mixed-version back-compat matrix` workflow

`integration.yml` installs one stack, so it cannot see a break between two stacks.
This workflow builds separate virtual environments for the skill side and the core side of each cell,
and runs `test/backcompat/` with an `ovos-messagebus` between them.
[matrix-design.md](matrix-design.md) gives the axes and the pins.

### Cells

The workflow has 14 cells.

| Cells | Names |
|-------|-------|
| Boundary, 4 skill and core pairs | `old-skill/old-core`, `old-skill/new-core`, `new-skill/old-core`, `new-skill/new-core` |
| Boundary, 4 matcher pairs | `old-skill/new-core-old-matchers`, `new-skill/new-core-old-matchers`, `old-skill/old-core-new-matchers`, `new-skill/old-core-new-matchers` |
| Boundary, 2 skew cells | `old-skill/new-core-padatious-old-adapt-new`, `new-skill/new-core-padatious-old-adapt-new` |
| Channel, 4 cells | `stable-skill/dev-core`, `dev-skill/stable-core`, `testing-skill/dev-core`, `dev-skill/testing-core` |

A boundary cell pins the releases on each side of a behaviour boundary. A channel cell pins one side from a live
`constraints-stable.txt` or `constraints-testing.txt` of the OVOS distribution, so a pin change there can turn the
cell red.

| Trigger | Cells that run |
|---------|----------------|
| `pull_request` | 6: the 4 skill and core pairs, `new-skill/new-core-old-matchers` and `old-skill/old-core-new-matchers` |
| Nightly, `0 3 * * *` | the 10 boundary cells |
| Weekly, `0 4 * * 0` | all 14 cells |
| Push to `dev`, manual | all 14 cells |

Channel cells do not run on pull requests, so a pin change in the distribution does not turn an unrelated pull
request red. The job of each cell has a limit of 45 minutes. `strategy.fail-fast` is off.

### Run a cell

```bash
test/backcompat/build_venvs.sh /tmp/venvs venv_skill_old venv_core_new

BACKCOMPAT_COMBO=old-skill/new-core \
BACKCOMPAT_SKILL_PYTHON=/tmp/venvs/venv_skill_old/bin/python \
  /tmp/venvs/venv_core_new/bin/pytest test/backcompat/ -v -rxX
```

With no venv names, `build_venvs.sh` builds them all. The boundary cells also set `BACKCOMPAT_AUDIO_PYTHON`
to the Python of `venv_audio`. Without `BACKCOMPAT_COMBO`, the mixed-version tests skip.

Three test files need a client that is older than `ovos-spec-tools`:

| Variable | Virtual environment | Test file |
|----------|---------------------|-----------|
| `BACKCOMPAT_WIRE_TWIN_PYTHON` | `venv_wire_twin_old`: `ovos-bus-client==1.5.0` | `test_wire_twin_old_listener.py`, `test_fallback_twin_quadrants.py` (Q1 cells) |
| `BACKCOMPAT_SKILL_TWIN_PYTHON` | `venv_skill_twin_old`: the same client with `ovos-workshop==7.0.9a1` | `test_fallback_poll_two_vintages.py` |

`backcompat_matrix.yml` sets both only in the `old-skill/new-core` and `new-skill/new-core` cells. In those
cells the test process is the core side, which sends the legacy wire twin. `integration.yml` sets
`BACKCOMPAT_WIRE_TWIN_PYTHON`.

### The channel cells with an old skill side

The cells `stable-skill/dev-core` and `testing-skill/dev-core` have no fixed `xfail` mark. The distribution pins an
`ovos-workshop` below the binding boundary, but the bus client of the `dev` core sends a `.intent`-suffixed
twin frame for each canonical intent topic, and the skill hears it.
`test_the_channel_cells_ride_the_emitter_side_twin` fails when that reason stops being true.
The cells `dev-skill/stable-core` and `dev-skill/testing-core` are passing controls.

### Back-compat cells with a fixed `xfail` marker

| Cell | Strict `xfail` | Non-strict `xfail` |
|------|----------------|--------------------|
| `old-skill/old-core-new-matchers` | yes | yes |
| `new-skill/old-core-new-matchers` | no | yes |

Both cells run an old core with current matchers (`KNOWN_RED_CELLS` in `test/backcompat/cells.py`).
`conftest.py` marks each scenario of such a cell `xfail(strict=False)`, except the tripwire test.
In `old-skill/old-core-new-matchers`, the two handler tests also carry `xfail(strict=True)`
(`_STILL_XFAIL_COMBOS`). No other cell has a fixed mark, and a test keeps this table equal to the code.

Other tests carry their own marks. A mark with a condition, or one that a test adds at run time, follows a probe
of the virtual environments of the cell, so the cells where it applies change when a pin moves. A mark with no
condition applies in each cell where the test runs. Each mark states its reason. Read an unexpected pass from it:

- A scenario with a non-strict mark that passes shows as `xpassed`. The job stays green.
- A handler test with a strict mark that passes fails the job with `[XPASS(strict)]`. Find the cause and remove
  the mark.
- The tripwire test fails when an old core can run current matchers. Remove the `KNOWN_RED_CELLS` entry.
- A test with no mark that fails is a regression.

### The `two-vintages` job

Each matrix cell attaches one skill container to the bus. This job attaches two, `venv_skill_twin_old` and
`venv_skill_new`, to one `ovos-messagebus` and runs `test/backcompat/test_two_skill_vintages.py`.
It checks that a dispatch reaches the container that it addresses and no other. The job has a limit of
20 minutes, runs on each trigger of the workflow, and reads no distribution constraints.

### The findings feed and `FINDINGS/SPRINT.md`

Each matrix job writes `backcompat-findings-<cell>.json`, with one record for each test that xfailed or
xpassed. A record holds `cell`, `scenario`, `axes`, `boundary`, `blocked_on`, `owner` and `outcome`.
`test/backcompat/findings.py` reads `boundary`, `blocked_on` and `owner` from the `xfail` reason, and
`outcome` from the test report. `blocked_on` and `owner` come from the first `owner#123` token of the reason, and
`boundary` is the reason text. A reason that holds the literal text `boundary_xfail(...)` gives the three fields
from its keywords. The `boundary_xfail` helper of `test/backcompat/driver.py` renders `boundary=... | axes=...`,
which does not hold that text.

The job uploads the file as `backcompat-findings-<job-index>`. A `summarize` job downloads all of them and
renders `FINDINGS/SPRINT.md` with the sections "Cells red", "Cells that did not complete",
"XPASS — a fix shipped, drop the marker" and "Red boundaries". It adds the text to the job summary, uploads it as
`backcompat-sprint-findings`, and writes nothing to GitHub.

Each matrix job also uploads the installed versions (`venv-freeze-<job-index>`) and, for channel cells, the
constraints file (`constraints-<job-index>`).

## The `channel compat` workflow

A channel is a release channel of the OVOS distribution: `stable`, `testing` or `alpha`. The distribution
publishes a constraints file for each one:
[`constraints-stable.txt`](https://raw.githubusercontent.com/OpenVoiceOS/OpenVoiceOS/main/constraints-stable.txt),
[`constraints-testing.txt`](https://raw.githubusercontent.com/OpenVoiceOS/OpenVoiceOS/main/constraints-testing.txt)
and [`constraints-alpha.txt`](https://raw.githubusercontent.com/OpenVoiceOS/OpenVoiceOS/main/constraints-alpha.txt).
The workflow fetches the file on each run, installs the stack at those versions, and runs the suite.

### Install order

The constraints file wins for each package that it names. `requirements.txt` supplies the rest.
`pip install -c` cannot do this alone, because pip applies no constraint to a git URL.
[`install_channel.sh`](../test/channel_compat/install_channel.sh) splits the install:

1. Each package that the file names, by name, with `-c`.
2. The other published packages, with `-c`.
3. The other git requirements, with `--no-deps`.
4. `ovos-media` with `--no-deps`, and the packages that it imports.
5. `ovoscope`, only when the channel does not pin it.

To run a channel on your machine, use a virtual environment that has pip:

```bash
uv venv --seed --python 3.11
source .venv/bin/activate
test/channel_compat/install_channel.sh stable /tmp/channel-compat
OVOS_CHANNEL=stable pytest test/ -rsxX --timeout=180 \
  --ignore=test/backcompat --ignore=test/skills_fleet
```

### Known-gap baselines

The `stable` and `testing` channels lag behind `dev`, so many tests fail there. A file for each channel lists the
known failures. A file with empty sections, such as the one of `alpha`, means that the channel has no known
failure:
[`stable.txt`](../test/channel_gaps/stable.txt), [`testing.txt`](../test/channel_gaps/testing.txt) and
[`alpha.txt`](../test/channel_gaps/alpha.txt). The variable `OVOS_CHANNEL` turns the file on.

| Section | Meaning | What the harness does |
|---------|---------|-----------------------|
| `[modules]` | The suite does not import on the channel | It does not collect the suite, and `test/test_channel_gaps.py` checks that it still fails to import |
| `[tests]` | The test collects and fails | `xfail(strict=True)` |
| `[xpass]` | The suite marks the test strict for a reason that does not hold on this channel | The mark becomes non-strict |

With a channel on:

- A failure that no file lists turns the job red.
- A listed failure that passes turns the job red. Delete the line.
- A listed test id that does not exist turns the job red.
- A suite that stops importing, and that `[modules]` does not list, turns the job red.

The job summary lists the suites that the channel did not measure.

To make a new baseline after a pin change in the distribution:

```bash
test/channel_compat/install_channel.sh stable /tmp/channel-compat
pytest test/ -q --tb=short --ignore=test/backcompat --ignore=test/skills_fleet \
  --continue-on-collection-errors --timeout=180 \
  --json-report --json-report-file=/tmp/report.json
python3 test/channel_compat/seed_gaps.py stable /tmp/report.json
```

Read the difference before you commit it. A new line claims that the channel does not implement a clause, so it
must not come from a flaky test or a broken install. The workflow also makes this file on each run and uploads it
as `regenerated-gaps-<channel>`, with `constraints-<channel>` and `stack-freeze-<channel>`.

## The `skills fleet routing` workflow

This suite boots all the skills of the corpus in one minicroft and checks that each golden utterance reaches the
skill that wrote it. A test of one skill cannot find a skill that takes the utterances of another.

It runs on Python 3.12 in 4 shards, which split the corpus rows, and each shard boots the whole fleet.
It installs `requirements.txt`, then the fleet skills from `requirements-fleet.txt` with `--no-deps` and their
dependencies from `requirements-fleet-extra.txt`. The corpus is `test/skills_fleet/golden_utterances.jsonl`.
Rows in `quarantine.jsonl` and rows with `needs_manual` do not run, and `xfail_registry.json` holds the strict
`xfail` rows. The fleet language is `en-US`.

The workflow is not a required check on pull requests, because the skill that claims a row can differ between two
boots. A red row does not show that a pull request caused it.

## See also

- [how-it-works.md](how-it-works.md): why the workflow installs a flat requirements file.
- [testing-combos.md](testing-combos.md): how to test a combination of branches.
- [known-gaps.md](known-gaps.md): the gaps that you can expect.
- [matrix-design.md](matrix-design.md): the axes, the pruning rules and how to add a cell.

---
[← Known gaps](known-gaps.md) · [Home](index.md) · [Matrix design →](matrix-design.md)
