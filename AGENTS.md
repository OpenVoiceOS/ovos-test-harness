# ovos-test-harness

Conformance tests for the OpenVoiceOS architecture specs. It is not a Python package.
`requirements.txt` is the stack under test. Start at [docs/index.md](docs/index.md).

## Map

| Path | Content |
|------|---------|
| `requirements.txt` | The stack under test: git refs and version floors |
| `conftest.py` | Channel known-gap marks and the zero-test floor for conformance modules |
| `pytest.ini` | Test paths and the `axes` and `known_red_tripwire` marks |
| `test/conformance/` | One suite for each spec, shared helpers in `_conformance.py` |
| `test/backcompat/` | Mixed-version matrix: `build_venvs.sh`, `cells.py`, `driver.py`, `findings.py` |
| `test/channel_compat/`, `test/channel_gaps/` | Channel install scripts and known-gap files |
| `test/skills_fleet/` | Routing of golden utterances with a fleet of skills |
| `test/migration/` | Legacy and spec topic pairs during the migration window |
| `test/meta/` | Checks against the pinned architecture repository (`architecture.sha`) |
| `test/test_*.py` | Checks of the documentation and of the install |
| `tools/` | `xfail_count.py`, `must_clauses.py`, `clause_ledger.py` |

## Commands

Install in the `.venv` of the clone, on Python 3.11:

```bash
uv venv --python 3.11
uv pip install --python .venv/bin/python --prerelease=allow -r requirements.txt \
  pytest-timeout "ovos-media>=2.0.1a1" ovos-messagebus
```

Tests, as the workflows in `.github/workflows/` run them:

```bash
# integration.yml
.venv/bin/pytest test/ -v --tb=short -rxX --ignore=test/skills_fleet --timeout=180 --timeout-method=thread
# backcompat_matrix.yml, in the core venv that build_venvs.sh makes
pytest test/backcompat/ -v --tb=short -rxX --timeout=300 --timeout-method=thread
# backcompat_matrix.yml, the two-vintages job
pytest test/backcompat/test_two_skill_vintages.py -v --tb=short -rxX --timeout=300 --timeout-method=thread
# channel_compat.yml, with OVOS_CHANNEL=stable, testing or alpha
pytest test/ -v --tb=short -rsxX --timeout=180 --timeout-method=thread --ignore=test/backcompat --ignore=test/skills_fleet
# integration.yml, second step
pytest -v --tb=short test/skills_fleet/test_findings_counts.py test/skills_fleet/test_retired_intents_not_in_corpus.py test/skills_fleet/test_fleet_harness_isolation.py
# skills_fleet.yml
pytest test/skills_fleet/test_fleet_routing.py -v --tb=short -rxX --timeout=2400 --timeout-method=thread --session-timeout=17400 --splits 4 --group <n> --splitting-algorithm least_duration
```

No workflow runs a linter.

## Rules that tests enforce

- The `xfail` lines of a module docstring equal its `xfail` marks (`test_docstring_xfail_sync.py`).
- `docs/coverage.md` has a `## OVOS-...` section for each spec, names each `xfail` test in the section of its spec,
  and states the spec count. `docs/known-gaps.md` has a section for each spec with an `xfail`
  (`test_docs_tracker_sync.py`, `test/meta/`).
- Each numbered spec section is cited with `§` by its suite or by `docs/known-gaps.md`, or is in
  `test/meta/uncited-sections.txt`. That list only shrinks.
- The marker table in `docs/ci.md` matches the back-compat code (`test_docs_backcompat_markers.py`).
- Evidence links in `docs/adoption.md` pin a commit, and the line holds the first code span of the row
  (`test_adoption_matrix_sync.py`).
- A `git+https://github.com/...` URL in a code block of `README.md` or `docs/` names a repository that
  `requirements.txt` installs from git, or the text before the block says "illustrative" (`test_doc_url_drift.py`).
- With `OVOS_CONFORMANCE_EXPECT_FULL=1`, a conformance module that collects no test fails (`conftest.py`).
- `test/meta/` fetches the architecture repository, so it needs network access the first time.

## Docs

Run `python3 docs/check_examples.py` after you change a table that mirrors the code.
