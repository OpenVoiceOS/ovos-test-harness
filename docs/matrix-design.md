# Matrix design
<!-- agent-hint
covers: the axes of the mixed-version matrix, the pins, the pruning rules, the audio simulator, how to add a cell
source: test/backcompat/build_venvs.sh, test/backcompat/cells.py, test/backcompat/conftest.py, test/backcompat/audio_process.py, test/backcompat/findings.py
generated: no
verify: python3 docs/check_examples.py
see: ci.md
-->

This page gives the design of `test/backcompat/`, which runs a skill side and a core side of different vintages
together. Code and tests cite section numbers of this design, so keep the numbers when you change the matrix.
The citations of §2.3, Part 1, Part 4.1 and Part 4.2 have no section on this page.

## §1.1 — a pin marks a behaviour boundary

The pins of [`build_venvs.sh`](../test/backcompat/build_venvs.sh) mark releases where the behaviour on the bus
changes. The comments of the script give the reason for each pin, and this page does not copy them.
When you move a boundary, find the first release that holds the commit, and change the pin and the comment together.

## §1.2 — components that cannot drift apart

The `converse`, `fallback` and `stop` pipelines are inside `ovos-core`, as `opm.pipeline` entry points.
pip installs a distribution as a unit, so no cell can hold a new core with an old stop pipeline.
This is why the matrix has one core axis and not one axis for each pipeline.

## §1.3 — floors are lower bounds, so the old side is pinned

Packages declare `ovos-bus-client` as a floor. A rebuild of an old skill container therefore installs a current
bus client, and only a constraints file of the distribution gives an old one. The channel cells (§2.5) cover
that case. A floating dependency in a boundary venv can change the axis that the venv holds, so each old venv
pins its cohort:

| Venv | Pins |
|------|------|
| `venv_skill_old` | `ovos-workshop==9.3.1a2`, `ovos-bus-client==2.7.1a1`, `ovos-spec-tools==1.10.0a1`, `ovos-config==2.3.11a2`, `ovos-plugin-manager==2.11.6a1`, `ovos-utils==0.14.0a1` |
| `venv_core_old` | `ovos-core==2.5.5a2`, `ovos-padatious==2.0.0a1`, `ovos-workshop==9.2.3a1`, `ovos-bus-client==2.7.0a1`, `ovos-spec-tools==1.10.0a1`, `ovos-config==2.3.11a2`, `ovos-plugin-manager==2.11.6a1`, `ovos-utils==0.14.0a1` |

Other transitive dependencies float. The new venvs follow `@dev` and floor pins.

## §2.1 — the four axes

The matrix crosses four axes. It drops the product of all components by three rules:

- **R1, coherent stacks.** What installs as one distribution is on one axis (§1.2).
- **R2, inert components.** `ovos-messagebus` does not depend on `ovos-spec-tools` and only changes transport,
  so the matrix does not cross it.
- **R3, inert pairs.** A scenario is crossed only against an axis that can change its result (§2.4).

| Axis | `old` | `new` |
|------|-------|-------|
| **S**, skill container | `ovos-workshop==9.3.1a2` | `ovos-workshop` at `dev` |
| **C**, core with the in-core pipelines and its bus client | `ovos-core==2.5.5a2` | `ovos-core` at `dev` |
| **M**, matcher plugins | `ovos-padatious==2.0.0a1` | `ovos-padatious>=2.0.1a2`, and `ovos-adapt-parser>=1.4.0a1` where the venv installs it |
| **A**, audio side | the `speak` and `recognizer_loop:audio_output_*` topics | the AUDIO-1 topics |

`ovos-core` does not declare `ovos-padatious` or `ovos-adapt-parser` as a runtime dependency, so a deployer can
install an old matcher on a new core, or a new matcher on an old core.
`ovos-adapt-parser==1.3.4a1` caps `ovos-spec-tools` below both core floors, so the old side of M holds
`padatious` only. `adapt` is in the skew cells and in the two
`old-core-new-matchers` cells. `venv_core_new` installs none.

The axes give 16 cell ids. The matrix builds 10 boundary cells: the 8 S×C×M combinations with A at `new`,
and 2 skew cells. A skew cell has the same id as a cell without the skew. The 4 channel cells (§2.5) pin one
side from a constraints file and are outside the ids.

## §2.2 — reachable mixes

| Mix | Can a real install give it? | Verdict |
|-----|------------------------------|---------|
| old S, new C | yes, an old skill image on an upgraded host | in |
| new S, old C | yes, a new skill on an old host | in |
| new C, old M | yes, a deployer installs the matchers | in |
| old C, new M | yes, `ovos-padatious` has no upper core bound | in |
| `padatious` old, `adapt` new (skew) | yes | in |
| `padatious` new, `adapt` old (skew) | no, it does not resolve with either core pin | out |
| old S with an old bus client | only through a constraints file | covered by the channel cells |
| any mix with an old `ovos-messagebus` | yes, but it has no effect (R2) | out |
| new core with an old in-core pipeline | no, one distribution (§1.2) | out |

## §2.4 — the pruning rules

A test can state the axes it depends on with `@pytest.mark.axes(...)`. A test with no such mark runs in each cell.
`conftest.py` deselects a marked test when each of those axes is at `new` in the cell. The main scenarios are:

| Scenario | S | C | M | A |
|----------|---|---|---|---|
| Register and dispatch | X | X | X | |
| Converse | X | X | | |
| get_response with an answer | X | X | | |
| get_response with a timeout | X | X | | X |
| speak with wait | X | | | X |
| Session and CONTEXT-1 round trip | X | X | | |
| common_query fan-out | X | X | | |
| Fallback | X | X | | |
| Stop | X | X | | |

`cells.is_redundant` has two guards:

- The all-`new` cell is never redundant. It is the positive control (Part 4 rule 5).
- An axis in `UNPROBED_AXES` never counts as `new`. Axis A is there, because the audio probe sees a value only
  while the audio simulator runs.

## §2.5 — cell identity and how to add a cell

A cell id holds one vintage for each axis, `S{old|new}-C{old|new}-M{old|new}-A{old|new}`.
`cells.py` owns cell identity: `cell_id()` builds an id, `axis_values()` reads one and `is_redundant()` decides.
The combo names are aliases in `cells.BOUNDARY_ALIASES`. For example:

```python
"old-skill/old-core": cell_id("old", "old", "old", "new"),
```

M is `old` here because `venv_core_old` also pins `ovos-padatious==2.0.0a1`.

Channel cells are a separate tier. `cells.resolve_cell()` returns `None` for them, and axis pruning does not
apply to them.

To add a cell:

1. Pick the axis values, and check in §2.2 that a real install gives that mix.
2. Add a venv to `build_venvs.sh` if none has the combination: an `==` pin on an old side, a floor or `@dev`
   on a new side. Add its name to `ALL_BOUNDARY_VENVS` or `ALL_CHANNEL_VENVS`, and record the reason in the
   header comment of the script.
3. Add the combo to `COMBOS` in `test_mixed_version_matrix.py`. Read the expected values from real symbols, such
   as `skill.bound_topics`, and not from a version string.
4. Add the alias to `cells.BOUNDARY_ALIASES`, or to `cells.CHANNEL_CELLS`. For a matcher skew, add the `adapt`
   vintage to `cells.MATCHER_SKEW`.
5. Add the cell to `ALL_CELLS` in [`backcompat_matrix.yml`](../.github/workflows/backcompat_matrix.yml).
6. Give each expected failure an `xfail` whose reason names the boundary that blocks it (Part 4 rule 5).
7. Run `pytest test/backcompat/ --collect-only` and `test_cells.py`.

A probe that decides whether a check runs, such as a `hasattr` gate, also needs a cell that asserts the probe is
`True`. Without that assertion, a renamed symbol turns each guarded test into a skip.

## §2.6 — the audio axis uses a simulator

`test/backcompat/audio_process.py` runs as a third process in `venv_audio`, which pins no version of
`ovos-bus-client`. It implements the output lifecycle of AUDIO-1 at the vintage that `BACKCOMPAT_AUDIO_VINTAGE`
names:

- `old`: it subscribes to `speak` and emits `recognizer_loop:audio_output_start` and
  `recognizer_loop:audio_output_end`.
- `new`: it subscribes to `SpecMessage.SPEAK` and emits `AUDIO_OUTPUT_STARTED` and `AUDIO_OUTPUT_ENDED`. It also
  emits `MIC_LISTEN` when the data of the message has a true `expect_response`.

## §3.1 / §3.2 — build budget and triggers

`build_venvs.sh <target> [venv-name ...]` builds only the venvs that you name, so a job builds only those of its
cell. Do not cache the channel venvs: each run must resolve the live constraints again.
[ci.md](ci.md#cells) gives the cells that each trigger runs.

## Part 2 / Part 4 rule 5 — a positive control for each cell

A red result has meaning only if a green result was possible. Each cell needs a positive control next to its
`xfail` tests, such as `test_core_dispatches_the_topic_this_combo_expects` and
`test_pins_are_the_intended_vintage`. Without one, a broken fixture reads as a compatibility finding.

## §4.2 — the findings feed

The `pytest_terminal_summary` hook of `test/backcompat/conftest.py` calls `findings.py`, which writes one record
for each test that xfailed or xpassed:

```json
{
  "cell": "Sold-Cold-Mnew-Anew",
  "scenario": "test/backcompat/test_mixed_version_matrix.py::test_the_skill_handler_runs",
  "axes": ["S", "C", "M"],
  "boundary": "<from the xfail reason>",
  "blocked_on": "ovos-bus-client#271",
  "owner": "ovos-bus-client",
  "outcome": "xfail"
}
```

Each job uploads its file as `backcompat-findings-<job-index>`. A `summarize` job groups the records by boundary
and renders `FINDINGS/SPRINT.md`. See [ci.md](ci.md#the-findings-feed-and-findingssprintmd).

---
[← CI](ci.md) · [Home](index.md)
