# How it works
<!-- agent-hint
covers: the requirements.txt install model, the installed stack, the freeze artifacts
source: requirements.txt, .github/workflows/integration.yml, .github/workflows/backcompat_matrix.yml, .github/workflows/channel_compat.yml, .github/workflows/skills_fleet.yml, test/channel_compat/install_channel.sh
generated: no
verify: python3 docs/check_examples.py
see: ci.md
-->

This page explains how the harness installs the stack that it tests.

## A flat requirements file

The harness has no `setup.py` and no `pyproject.toml`. You do not install it with `pip install .`.
You install [`requirements.txt`](../requirements.txt), and that file is the list of what a run tests.

A flat list keeps the resolver from changing the stack. Suppose the harness were a package with a `test` extra.
A package in the stack could cap another package below the version of the branch under test.
pip would then install an older published release, and the run would test a different stack.
With a direct git ref for a package, the run installs the code of that ref.

Most lines are git refs that follow the `dev` branch of a repository. Some lines are version floors on a published package.
Both kinds move, and transitive dependencies also move. Two runs on two days can install different commits.

## What the file installs

| Requirement | Role in the test |
|-------------|------------------|
| `ovos-core` | The orchestrator: the utterance pipeline and the stop, converse and fallback pipelines |
| `ovos-workshop` | Skill base classes |
| `ovos-bus-client` | `Message`, `Session` and the reference scheduler |
| `ovos-adapt-pipeline-plugin` | Keyword intent engine |
| `ovos-padatious-pipeline-plugin` | Template intent engine |
| `nebulento` | Template intent engine |
| `palavreado` | Keyword intent engine |
| `ovos-m2v-pipeline` | Template intent engine |
| `linha-fina` | Template intent engine |
| `ovos-markov-pipeline-plugin` | Template intent engine |
| `padacioso` | The template matcher that drives most intent tests |
| `ovos-skill-parrot` | Test skill for the converse round trip |
| `ovos-skill-fallback-unknown` | Test skill for the fallback pipeline |
| `ovos-skill-count` | Test skill |
| `ovos-skill-hello-world` | Test skill |
| `ovos-common-query-pipeline-plugin` | The common query pipeline under test |
| `ovos-persona` | The persona pipeline under test |
| `ovos-utterance-plugin-cancel` | Utterance transformer under test |
| `ahocorasick-ner` | Intent transformer under test |
| `kw-template-matcher` | Intent transformer under test |
| `ovos-solver-failure-plugin` | The solver that backs a test persona |
| `ovos-ocp-pipeline-plugin` | Media discovery pipeline under test |
| `ovoscope` | The test driver that boots a minicroft and captures the bus |
| `ovos-gui` | The GUI service under test |
| `ovos-spec-tools` | Topic names and shared types of the specifications |
| `ovos-plugin-manager` | The transformer services under test |
| `ovos-dinkum-listener` | The audio input service under test |
| `ovos-audio` | The audio output service under test |
| `pytest` | Test runner |
| `pytest-json-report` | JSON report of a run |

The workflows install more packages on top of this file.
The [`integration` workflow](../.github/workflows/integration.yml) adds `pytest-timeout`, `ovos-media>=2.0.1a1` and `ovos-messagebus`.
The OCP-1 suite needs `ovos-media`.

The channel job does not install this file as it is.
`test/channel_compat/install_channel.sh` installs the versions that a release channel pins and fills in the rest.
The mixed-version matrix builds its own virtual environments with `test/backcompat/build_venvs.sh`.
[ci.md](ci.md) describes both.

## Record of a run

Each workflow saves what it installed as an artifact:

| Workflow | Artifact |
|----------|----------|
| `integration.yml` | `stack-freeze` |
| `channel_compat.yml` | `stack-freeze-<channel>`, `constraints-<channel>` |
| `backcompat_matrix.yml` | `venv-freeze-<job>`, `constraints-<job>` for the channel cells |
| `skills_fleet.yml` | `fleet-stack-freeze-<group>` |

To run the same stack again, install the versions and commits in the freeze file.
For a test that must not move, put a commit hash after `@` in place of a branch name.

## One ref per repository

pip installs one version of each package name. You cannot install two branches of one repository in the same run.
[Testing branch combinations](testing-combos.md#one-ref-per-repository) gives the way around that.

---
[← Overview](overview.md) · [Home](index.md) · [Testing branch combinations →](testing-combos.md)
