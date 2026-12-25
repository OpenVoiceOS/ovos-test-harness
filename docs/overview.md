# Overview
<!-- agent-hint
covers: the role of the specs, ovos-spec-tools and the harness, and the verdicts of a test
source: requirements.txt, test/meta/architecture.sha, test/meta/spec_corpus.py, test/conformance/_conformance.py
generated: no
verify: python3 docs/check_examples.py
see: how-it-works.md
-->

This page shows how the harness connects the OpenVoiceOS specifications to the code that implements them.

## Three repositories

```mermaid
flowchart TD
    A["OpenVoiceOS/architecture<br/>the specifications"] --> B["ovos-spec-tools<br/>topic names and shared types"]
    A --> C["ovos-test-harness<br/>tests of the clauses"]
    B --> C
    D["requirements.txt<br/>the stack under test"] --> C
```

- [OpenVoiceOS/architecture](https://github.com/OpenVoiceOS/architecture) holds the specifications.
  They describe the message bus with topic names, message shapes and ordering rules, in MUST and SHOULD terms.
  The harness tests the revision that `test/meta/architecture.sha` records.
  `test/meta/spec_corpus.py` fetches that revision into a cache directory.
- [ovos-spec-tools](https://github.com/OpenVoiceOS/ovos-spec-tools) holds Python forms of the spec nouns,
  such as the `SpecMessage` topic enum. The suites use it for topic names, for example:

  ```python
  ENTRY_TOPIC = SpecMessage.UTTERANCE.value  # "ovos.utterance.handle"
  ```

  Some suites write the topic string of the spec in the test.
- `ovos-test-harness` installs the stack that [`requirements.txt`](../requirements.txt) lists
  and runs the tests against it.

## Verdicts

| Result | Meaning |
|--------|---------|
| pass | The stack meets the clause that the test checks |
| xfail | A known gap. The test asserts the spec behaviour and the stack does not meet it |
| skip | A component is missing, or the clause cannot be seen on the bus |
| fail | A regression, or a gap that closed while the test still has its strict `xfail` mark |

A clause with no test gets no verdict. The [clause ledger](coverage.md#clause-ledger) lists the status of each clause.

## Why the tests are in their own repository

A spec clause often needs two or more repositories to agree.
The CI of one repository installs its own package and whatever the resolver selects for the others.
The harness installs the listed refs of all of them in one environment.

---
[Home](index.md) · [How it works →](how-it-works.md)
