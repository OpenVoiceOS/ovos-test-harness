# Writing conformance tests
<!-- agent-hint
covers: rules for a conformance test, the shared helpers, the xfail rules, the checks that enforce them
source: test/conformance/_conformance.py, test/conformance/test_pipeline1_conformance.py, test/conformance/test_stop1_conformance.py, test/test_docstring_xfail_sync.py, test/test_docs_tracker_sync.py, test/meta/test_spec_corpus_coverage.py
generated: no
verify: python3 docs/check_examples.py
see: coverage.md
-->

A conformance test asserts one behaviour that a spec clause requires. Follow these rules when you add a clause or a suite.

## One spec section per test class

Each test class maps to one section of a spec, and its docstring says which.
Each method checks one MUST or SHOULD clause, and its docstring quotes the clause with its section number.
This example is from the PIPELINE-1 suite:

```python
class TestSec95EndMarker(TestCase):
    """§9.5: a conformant orchestrator MUST emit exactly one
    ``ovos.utterance.handled`` per entry-topic Message, on every terminal path."""

    def test_exactly_one_handled_on_no_match(self):
        """No-match path terminates with exactly one end-marker (§6.4, §9.5)."""
        recs = capture(_MC, utterance("zxqw blah blah", "p1-eof-nm", [PADACIOSO_HIGH]), 4.0, eof_types=None)
        self.assertEqual(types(recs).count("ovos.utterance.handled"), 1)
```

The module docstring holds a coverage map with one line per clause, marked `green`, `xfail` or `skip`.
`test/test_docstring_xfail_sync.py` fails when the number of `xfail` lines differs from the number of `xfail` marks.

## Shared helpers

The suites share `test/conformance/_conformance.py`. The leading underscore keeps pytest from collecting it.

| Helper | What it does |
|--------|--------------|
| `ENTRY_TOPIC` | The spec entry topic, `ovos.utterance.handle` |
| `PADACIOSO_HIGH` | Pipeline stage id of the padacioso high confidence matcher |
| `STOP_HIGH` | Pipeline stage id of the stop plugin |
| `use_spec_namespace` | `use_spec_namespace(dual_emit=True)` sets the bus flags `websocket.modernize` and `websocket.emit_legacy` |
| `reset_namespace` | Restores those flags |
| `wait_ready` | `wait_ready(mc, settle, timeout)` waits for the minicroft to be ready, then sleeps `settle` seconds |
| `utterance` | `utterance(text, session_id, pipeline, lang="en-US", **session_fields)` builds an entry Message |
| `capture` | `capture(mc, message, timeout=5.0, eof_types=..., settle=0.5)` emits and returns every Message |
| `capture_emissions` | `capture_emissions(bus, action, settle=0.2, prefix=None)` records what `action` emits |
| `record_into` | Attaches a recorder to a bus |
| `assert_absent` | Asserts that a topic did not appear, and that the turn did run |
| `deserialize_errors` | Returns the records of messages that did not deserialize |
| `types` | The list of topic names of the captured Messages |
| `first` | The first captured Message of a topic, or `None` |

`capture` returns shortly after an end marker arrives (`ovos.utterance.handled`, `ovos.utterance.cancelled`,
`mycroft.skill.handler.complete` or `complete_intent_failure`). Pass `eof_types=None` to wait for the full `timeout`,
for example when a test counts messages that arrive late.

`assert_absent` needs a positive control. A plain `assertNotIn` passes when nothing ran at all.

Two environment variables tune the start of a minicroft: `OVOS_CONFORMANCE_BOOT_SETTLE` (default 2.0 seconds)
and `OVOS_CONFORMANCE_READY_TIMEOUT` (default 30 seconds).

## Namespaces

`ovos-core` subscribes `ovos.utterance.handle` in every mode, so a test sends its utterance there.
`use_spec_namespace()` controls the bridge between legacy and spec topic names.

With `dual_emit=True`, a spec topic on the bus can come from the bridge.
With `dual_emit=False`, a spec topic can only come from code that emits it.
`test_stop1_dual_emit_off_conformance.py` uses the second mode.
Call the function in `setUpModule`, before `get_minicroft()`, because the bus client reads the flags once.

## Topic names

Take topic names from `SpecMessage` of `ovos-spec-tools`:

```python
from ovos_spec_tools import SpecMessage
ENTRY_TOPIC = SpecMessage.UTTERANCE.value
```

If `SpecMessage` has no member for a topic, write the topic string of the spec and cite the section.

## The xfail rules

A test asserts the topic name and shape that the spec requires. When the stack does not do that yet, mark the test:

```python
@pytest.mark.xfail(strict=True,
                   reason="ovos-core does not reject registrations naming the "
                          "reserved 'stop'; STOP-1 §2 / INTENT-4 §5.3 MUST")
def test_reserved_stop_registration_not_dispatched(self):
```

1. **Assert the spec behaviour.** Never assert the legacy behaviour as correct.
2. **Name both sides in `reason`.** Say what the stack does and which clause it must meet.
3. **Use `strict=True`.** When the stack meets the clause, the test fails with `[XPASS(strict)]`.
   Remove the mark then.
4. **Use `strict=False` only for a result that depends on the installed stack,** and say why in `reason`.
5. **Do not mark a clause that passes.**

Do not guard a clause with `skipif` on a feature probe, such as a `hasattr` on a class.
A probe on an internal name can go stale, and then the test skips on every run.
A strict `xfail` cannot hide in this way.

## Drivers

Use drivers that give the same result on each run on a `FakeBus`.

- **Intent dispatch:** the `padacioso` matcher, with intents registered by `ovoscope.register_padatious_intent`.
- **Stop:** the stop pipeline of `ovos-core`.
- **Converse and fallback:** the test skills `ovos-skill-parrot` and `ovos-skill-fallback-unknown`.

## Checklist for a new clause

- [ ] The class names the spec section.
- [ ] The method quotes the clause and cites the section with `§`.
- [ ] Topic names come from `SpecMessage`, where it has them.
- [ ] A missing behaviour is a strict `xfail` with a `reason`.
- [ ] The module coverage map has a line for the clause.
- [ ] [coverage.md](coverage.md) names the test class or test.
- [ ] [known-gaps.md](known-gaps.md) has a section for the spec of a new `xfail`.
- [ ] `test/meta/clause_ledger.tsv` has the status of the clause.

`test/test_docs_tracker_sync.py` and `test/meta/test_spec_corpus_coverage.py` check the two documentation pages.

---
[← Testing branch combinations](testing-combos.md) · [Home](index.md) · [Coverage →](coverage.md)
