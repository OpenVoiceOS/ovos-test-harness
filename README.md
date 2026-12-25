# ovos-test-harness
<!-- agent-hint
covers: what the harness is, how to install and run it, links to the docs pages
source: requirements.txt, pytest.ini, .github/workflows/integration.yml, docs/coverage.md, test/conformance
generated: no
verify: python3 docs/check_examples.py
see: docs/index.md
-->

Conformance tests for the [OpenVoiceOS architecture specifications](https://github.com/OpenVoiceOS/architecture).
The harness installs a stack of OVOS repositories, runs it, and checks the behaviour that the specifications require.

The pinned specification corpus has 23 specs. 21 of them have a test suite in `test/conformance/`.
OVOS-INSTALL-1 and OVOS-TOOLS-1 have none.

The harness is not a Python package. [`requirements.txt`](requirements.txt) lists the stack under test.
To test a set of unmerged branches, edit that file and open a pull request.

## Install and run

The CI workflow uses Python 3.11. Padatious needs `swig` and `libfann` to build.

```bash
git clone https://github.com/OpenVoiceOS/ovos-test-harness
cd ovos-test-harness
sudo apt-get install -y swig libfann-dev
uv venv --python 3.11
source .venv/bin/activate
uv pip install --prerelease=allow -r requirements.txt pytest-timeout "ovos-media>=2.0.1a1" ovos-messagebus
pytest test/ -v --tb=short -rxX --ignore=test/skills_fleet --timeout=180
```

The `--prerelease=allow` option is necessary because some version floors, such as `ovoscope>=1.6.23a1`,
match only prereleases. Some tests need environment variables or a second virtual environment.
They skip without them. [docs/ci.md](docs/ci.md) describes that setup.

Run one suite while you work on it:

```bash
pytest test/conformance/test_pipeline1_conformance.py -v
```

A failed test is a regression or a closed gap. An `xfail` test is a known gap between a spec and the stack.
[docs/ci.md](docs/ci.md#interpreting-results) explains each outcome.

## Other suites

| Suite | What it checks | Workflow |
|-------|----------------|----------|
| `test/backcompat/` | Old and new package versions on one message bus | `backcompat_matrix.yml` |
| `test/channel_compat/` with `test/channel_gaps/` | The versions that the stable, testing and alpha channels pin | `channel_compat.yml` |
| `test/skills_fleet/` | Intent routing with many skills loaded at the same time | `skills_fleet.yml` |

## Documentation

| Page | Content |
|------|---------|
| [Overview](docs/overview.md) | The specs, the spec vocabulary and the harness |
| [How it works](docs/how-it-works.md) | The stack that `requirements.txt` installs |
| [Testing branch combinations](docs/testing-combos.md) | A test of unmerged branches together |
| [Writing conformance tests](docs/writing-conformance-tests.md) | Rules and helpers for a new test |
| [Coverage](docs/coverage.md) | Each spec, its suite and the status of each clause |
| [Adoption](docs/adoption.md) | Which repositories use the topics of each spec |
| [Known gaps](docs/known-gaps.md) | The clauses that the stack does not meet |
| [CI](docs/ci.md) | The workflows and how to read their results |
| [Matrix design](docs/matrix-design.md) | The axes and cells of the mixed-version matrix |
| [OVOS technical manual: test harness](https://openvoiceos.github.io/beta-technical-manual/spec-test-harness/) | The harness inside the OVOS stack |

See [CONTRIBUTING.md](CONTRIBUTING.md) for the rules of a pull request.

## License

Apache License 2.0. See [LICENSE](LICENSE).
