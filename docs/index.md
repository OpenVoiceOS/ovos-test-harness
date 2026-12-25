# ovos-test-harness documentation
<!-- agent-hint
covers: the page list in reading order
source: docs, docs/coverage.md, test/conformance
generated: no
verify: python3 docs/check_examples.py
see: README.md
-->

The harness tests 21 of the 23 specs of the pinned OpenVoiceOS architecture corpus against a running stack.

To install and run it, see the [README](../README.md#install-and-run).

| Page | What you get |
|------|--------------|
| [Overview](overview.md) | The three repositories that the tests connect |
| [How it works](how-it-works.md) | What `requirements.txt` installs and why it is a flat list |
| [Testing branch combinations](testing-combos.md) | The steps to test unmerged branches together |
| [Writing conformance tests](writing-conformance-tests.md) | The rules for a test and the shared helpers |
| [Coverage](coverage.md) | The clause-by-clause status of each suite, and the counting tools |
| [Adoption](adoption.md) | The repositories that emit or consume each spec topic |
| [Known gaps](known-gaps.md) | The clauses that the stack does not meet |
| [CI](ci.md) | The four workflows and the result of each test outcome |
| [Matrix design](matrix-design.md) | The axes, the pruning rules and how to add a cell |
