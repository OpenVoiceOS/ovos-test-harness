# Testing branch combinations
<!-- agent-hint
covers: how to test unmerged branches together with a pull request
source: requirements.txt, .github/workflows/integration.yml, .github/workflows/channel_compat.yml, .github/workflows/backcompat_matrix.yml, test/conformance/test_audio_out_conformance.py
generated: no
verify: python3 docs/check_examples.py
see: ci.md
-->

This page shows how to test unmerged branches of several repositories together before any of them merges.

## Why a change needs this

A spec clause is often a contract between two repositories.
For example, a skill must register on the topic that the orchestrator consumes.
The CI of one repository installs its own package and whatever the resolver selects for the rest.
The harness installs the refs that you name.

## Steps

The example closes the AUDIO-1 §4.4 gap. The spec field is `listen`, and `ovos-audio` reads `expect_response` on
`ovos.utterance.speak`. Suppose a branch of `ovos-audio` reads the spec field.

1. In `requirements.txt`, change the ref of the repository to your branch:

   ```diff
   -git+https://github.com/OpenVoiceOS/ovos-audio@dev
   +git+https://github.com/OpenVoiceOS/ovos-audio@<your-branch>
   ```

2. Open a pull request against `dev`.
3. Read the `integration` check. If the branch meets the clause,
   `TestSec44ListenFlag::test_mic_listen_after_listen_true` fails with `[XPASS(strict)]`.
4. Delete its `xfail` mark, set its line in the coverage map of the module docstring to `green`, and set the line
   for this clause in [coverage.md](coverage.md) and [known-gaps.md](known-gaps.md) to match.
5. After the branch merges, set the ref back to `@dev`.

## Which checks read your refs

| Check | Reads `requirements.txt` |
|-------|--------------------------|
| `integration` | Yes. It installs the file |
| `channel compat` | Only for packages that the channel constraints file does not name |
| `mixed-version back-compat matrix` | No. It builds its own environments, and it runs on a pull request only for changes under `test/backcompat/` or to its workflow |

So the `integration` check is the verdict for your combination.

## Version caps

A branch can have a version cap that another package in the stack cannot meet. The install then fails.
Point a `requirements.txt` line at a branch of that package that lifts the cap.

## One ref per repository

pip installs one version of each package name, so `requirements.txt` holds one ref for each repository.
To test two branches of one repository together, merge them into one branch and name that branch.
To compare two branches of one repository, open two pull requests and compare their results.

The block below is **illustrative**. `ovos-bus-client` is a version floor in the file.
To test a branch of it, replace that floor line with a git line:

```
git+https://github.com/OpenVoiceOS/ovos-bus-client@<your-branch>
```

---
[← How it works](how-it-works.md) · [Home](index.md) · [Writing conformance tests →](writing-conformance-tests.md)
