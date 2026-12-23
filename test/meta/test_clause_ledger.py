"""Meta-test: tools/clause_ledger.py keeps the ledger in step with the clauses."""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "clause_ledger.py"
MUST_CLAUSES = ROOT / "tools" / "must_clauses.py"
LEDGER = ROOT / "test" / "meta" / "clause_ledger.tsv"
HEADER = "spec\tsection\thash\tid\tstatus\ttests\tnote"
EXISTING_TEST = "test/conformance/test_stop1_conformance.py::test_x"
skip_on_channel = pytest.mark.skipif(
    "OVOS_CHANNEL" in os.environ,
    reason="a channel stack cannot collect the suites")

# A passing test and a strict xfail, in a suite file of the same name as a
# real one so that the ids also pass the file check.
SYNTHETIC_SUITE = (
    "import pytest\n\n\n"
    "def test_passes():\n    assert True\n\n\n"
    "@pytest.mark.xfail(strict=True, reason='gap')\n"
    "def test_gap():\n    assert False\n")


def _corpus(tmp_path, documents):
    """Write a corpus of `{spec_id: markdown}`; `OVOS-A-1` is `a-1.md`."""
    corpus = tmp_path / "corpus"
    corpus.mkdir(parents=True)
    rows = [f"| {sid} | [Doc]({sid.lower()[5:]}.md) | 1 | Draft |"
            for sid in documents]
    (corpus / "README.md").write_text("\n".join(rows) + "\n")
    for sid, text in documents.items():
        (corpus / f"{sid.lower()[5:]}.md").write_text(text)
    return corpus


def _run(*args):
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True)


def _sync(ledger, corpus):
    done = _run("sync", "--ledger", str(ledger), "--corpus", str(corpus))
    assert done.returncode == 0, done.stderr
    return done


def _check(ledger, corpus, *extra):
    return _run("check", "--ledger", str(ledger), "--corpus", str(corpus), *extra)


def _collect(ledger=None):
    """`check --collect` on the pinned corpus. Skips only when the stack cannot collect."""
    args = ["check", "--collect"]
    if ledger is not None:
        args += ["--ledger", str(ledger)]
    done = _run(*args)
    if done.returncode and "collection failed" in done.stderr:
        pytest.skip("the installed stack cannot collect the conformance suites")
    return done


def _read(ledger):
    """`(header, rows)`; each row is a dict keyed by column name."""
    lines = ledger.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == ""
    columns = lines[0].split("\t")
    rows = []
    for line in lines[1:-1]:
        fields = line.split("\t")
        fields += [""] * (len(columns) - len(fields))
        rows.append(dict(zip(columns, fields)))
    return lines[0], rows


def _write(ledger, rows):
    columns = HEADER.split("\t")
    lines = [HEADER] + ["\t".join(row[c] for c in columns) for row in rows]
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _key(row):
    return f"{row['spec']}/{row['section']}/{row['hash']}"


def _has_line(text, key, message):
    return f"{key}: {message}" in text.splitlines()


FIVE_CLAUSES = {"OVOS-A-1": (
    "## 4. Four\n\nOne MUST hold. Two MUST hold.\n\n"
    "## 5. Five\n\nThree MUST NOT stop.\n\nFour MUST send.\n\n"
    "## 6. Six\n\nFive MUST hold.\n")}


def _base(tmp_path):
    """A ledger synced from the five-clause corpus, with its rows and corpus."""
    corpus = _corpus(tmp_path, FIVE_CLAUSES)
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    return ledger, corpus, _read(ledger)[1]


def _real_copy(tmp_path):
    """The rows of the committed ledger, each reset to `todo`."""
    ledger = tmp_path / "ledger.tsv"
    shutil.copy(LEDGER, ledger)
    rows = _read(ledger)[1]
    for row in rows:
        row.update(status="todo", tests="", note="")
    return ledger, rows


def test_sync_on_an_empty_ledger_writes_one_todo_line_per_clause(tmp_path):
    # The tool lists a-1.md (OVOS-Z-1) before z-1.md (OVOS-A-1); the ledger
    # sorts by spec, so OVOS-A-1 comes first.
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "README.md").write_text(
        "| OVOS-Z-1 | [Doc](a-1.md) | 1 | Draft |\n"
        "| OVOS-A-1 | [Doc](z-1.md) | 1 | Draft |\n")
    (corpus / "a-1.md").write_text("Zeta MUST hold.\n")
    (corpus / "z-1.md").write_text("Alpha MUST hold. Beta SHALL NOT wait.\n")
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    header, rows = _read(ledger)
    assert header == HEADER
    assert [(r["spec"], r["id"], r["status"], r["tests"], r["note"])
            for r in rows] == [
        ("OVOS-A-1", "OVOS-A-1§#1", "todo", "", ""),
        ("OVOS-A-1", "OVOS-A-1§#2", "todo", "", ""),
        ("OVOS-Z-1", "OVOS-Z-1§#1", "todo", "", ""),
    ]
    first = ledger.read_bytes()
    _sync(ledger, corpus)
    assert ledger.read_bytes() == first


def test_sync_keeps_status_tests_and_note_and_refreshes_the_id(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-A-1": "## 4. Four\n\nTwo MUST hold.\n"})
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    assert rows[0]["id"] == "OVOS-A-1§4#1"
    rows[0].update(status="tested", tests=EXISTING_TEST, note="see the spec")
    _write(ledger, rows)

    corpus = _corpus(tmp_path / "v2", {
        "OVOS-A-1": "## 4. Four\n\nOne MUST hold. Two MUST hold.\n"})
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    kept = {r["id"]: r for r in rows}
    assert kept["OVOS-A-1§4#2"]["status"] == "tested"
    assert kept["OVOS-A-1§4#2"]["tests"] == EXISTING_TEST
    assert kept["OVOS-A-1§4#2"]["note"] == "see the spec"
    assert kept["OVOS-A-1§4#1"]["status"] == "todo"


def test_sync_removes_a_line_whose_key_is_gone_and_prints_the_whole_line(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-A-1": "## 4. Four\n\nOne MUST hold. "
                                            "Two MUST hold. Three MUST hold.\n"})
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    rows[0].update(status="tested", tests=EXISTING_TEST)
    rows[1].update(status="gap", note="no test yet")
    _write(ledger, rows)

    corpus = _corpus(tmp_path / "v2", {"OVOS-A-1": "## 4. Four\n\nThree MUST hold.\n"})
    done = _sync(ledger, corpus)
    _, after = _read(ledger)
    assert [_key(r) for r in after] == [_key(rows[2])]
    removed = [line for line in done.stderr.splitlines()
               if line.startswith("removed\t")]
    assert removed == [
        "removed\t" + "\t".join(rows[0][c] for c in HEADER.split("\t")),
        "removed\t" + "\t".join(rows[1][c] for c in HEADER.split("\t")),
    ]
    assert f"\t{EXISTING_TEST}\t" in removed[0]
    assert "\tno test yet" in removed[1]


def test_sync_adds_a_todo_line_for_a_new_clause(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-A-1": "## 4. Four\n\nOne MUST hold.\n"})
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    corpus = _corpus(tmp_path / "v2", {
        "OVOS-A-1": "## 4. Four\n\nOne MUST hold.\n\nNew MUST hold.\n"})
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    assert [(r["id"], r["status"]) for r in rows] == [
        ("OVOS-A-1§4#1", "todo"), ("OVOS-A-1§4#2", "todo")]


# --- FIX 4: identical clauses form a group that keeps no mapping on a change

SHARED_V1 = "## 4. Four\n\nSame MUST hold. Same MUST hold.\n"


def _shared_ledger(tmp_path):
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, _corpus(tmp_path / "v1", {"OVOS-A-1": SHARED_V1}))
    _, rows = _read(ledger)
    rows[0].update(status="tested", tests=EXISTING_TEST)
    rows[1].update(status="gap", note="no test yet")
    _write(ledger, rows)
    return ledger, rows


def test_a_third_identical_clause_resets_the_group(tmp_path):
    ledger, old = _shared_ledger(tmp_path)
    corpus = _corpus(tmp_path / "v2", {
        "OVOS-A-1": "## 4. Four\n\nSame MUST hold. Same MUST hold. Same MUST hold.\n"})
    done = _sync(ledger, corpus)
    _, rows = _read(ledger)
    assert [r["status"] for r in rows] == ["todo", "todo", "todo"]
    assert [r["tests"] for r in rows] == ["", "", ""]
    assert [line for line in done.stderr.splitlines() if line.startswith("removed\t")] == [
        "removed\t" + "\t".join(r[c] for c in HEADER.split("\t")) for r in old]


def test_a_deleted_identical_clause_resets_the_group(tmp_path):
    ledger, old = _shared_ledger(tmp_path)
    corpus = _corpus(tmp_path / "v2", {"OVOS-A-1": "## 4. Four\n\nSame MUST hold.\n"})
    done = _sync(ledger, corpus)
    _, rows = _read(ledger)
    assert [r["status"] for r in rows] == ["todo"]
    assert [line for line in done.stderr.splitlines() if line.startswith("removed\t")] == [
        "removed\t" + "\t".join(r[c] for c in HEADER.split("\t")) for r in old]


def test_an_unchanged_identical_group_keeps_its_mappings(tmp_path):
    ledger, _ = _shared_ledger(tmp_path)
    done = _sync(ledger, _corpus(tmp_path / "v2", {"OVOS-A-1": SHARED_V1}))
    _, rows = _read(ledger)
    assert [(r["status"], r["tests"], r["note"]) for r in rows] == [
        ("tested", EXISTING_TEST, ""), ("gap", "", "no test yet")]
    assert not any(line.startswith("removed\t") for line in done.stderr.splitlines())


# --- FIX 7: rows may stop early; sync writes no trailing tabs

@pytest.mark.parametrize("width", [5, 6])
def test_a_short_row_reads_as_todo_with_empty_tests_and_note(tmp_path, width):
    ledger, corpus, rows = _base(tmp_path)
    lines = ledger.read_text().split("\n")
    short = [line.split("\t")[:width] for line in lines[1:-1]]
    ledger.write_text("\n".join(
        [HEADER] + ["\t".join(fields) for fields in short]) + "\n")
    done = _check(ledger, corpus)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["by_status"]["todo"] == 5


def test_sync_writes_no_trailing_tab_and_is_byte_equal_on_rerun(tmp_path):
    ledger, corpus, _ = _base(tmp_path)
    first = ledger.read_bytes()
    text = first.decode()
    assert not any(line.endswith("\t") for line in text.splitlines())
    assert text.splitlines()[0] == HEADER
    _sync(ledger, corpus)
    assert ledger.read_bytes() == first


def test_a_row_with_too_few_or_too_many_columns_is_an_error(tmp_path):
    ledger, corpus, _ = _base(tmp_path)
    lines = ledger.read_text().splitlines()
    for fields in (4, 8):
        bad = lines[:1] + ["\t".join(["x"] * fields)] + lines[2:]
        ledger.write_text("\n".join(bad) + "\n")
        done = _check(ledger, corpus)
        assert done.returncode == 1
        assert f"{fields} columns, need 5 to 7" in done.stderr


def test_a_wrong_header_is_an_error(tmp_path):
    ledger, corpus, _ = _base(tmp_path)
    lines = ledger.read_text().splitlines()
    lines[0] = "spec\tsection\thash\tid\tstatus\ttests"
    ledger.write_text("\n".join(lines) + "\n")
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert "first line is not the ledger header" in done.stderr


# --- check: required shape of each row

@pytest.mark.parametrize("case", [
    "missing row", "extra row", "bad status", "tested without a test id",
    "gap without a note", "todo with a test id", "test id without the prefix",
    "test id whose file is missing",
])
def test_check_fails_for_each_broken_rule_with_the_row_key(tmp_path, case):
    ledger, corpus, rows = _base(tmp_path)
    first = rows[0]
    key = _key(first)
    expected = {
        "missing row": "missing row: no ledger line for this clause",
        "extra row": "extra row: no clause has this key",
        "bad status": "bad status 'maybe'",
        "tested without a test id": "status tested needs a test id",
        "gap without a note": "status gap needs a note",
        "todo with a test id": "status todo must not name a test id",
        "test id without the prefix": "bad test id tests/x.py::test_x: "
                                      "must start with test/conformance/ and contain ::",
        "test id whose file is missing":
            "test file not found: test/conformance/test_no_such_file_conformance.py",
    }[case]
    if case == "missing row":
        rows = rows[1:]
    elif case == "extra row":
        rows = rows + [dict(first, section="9", hash="deadbeef")]
        key = "OVOS-A-1/9/deadbeef"
    elif case == "bad status":
        first.update(status="maybe")
    elif case == "tested without a test id":
        first.update(status="tested")
    elif case == "gap without a note":
        first.update(status="gap")
    elif case == "todo with a test id":
        first.update(tests=EXISTING_TEST)
    elif case == "test id without the prefix":
        first.update(status="tested", tests="tests/x.py::test_x")
    else:
        first.update(status="tested", tests=(
            "test/conformance/test_no_such_file_conformance.py::test_x"))
    _write(ledger, rows)

    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, key, expected)


@pytest.mark.parametrize("tests, message", [
    ("test/conformance/test_stop1_conformance.py::",
     "bad test id test/conformance/test_stop1_conformance.py::: empty test name"),
    ("test/conformance/../conformance/test_stop1_conformance.py::test_x",
     "bad test id test/conformance/../conformance/test_stop1_conformance.py::test_x: "
     ".. in the path"),
    ("test/conformance/test_stop1_conformance.py::test_x[a,b]",
     "bad test id test/conformance/test_stop1_conformance.py::test_x[a,b]: "
     "comma in the id"),
    ("test/conformance/_conformance.py::x",
     "bad test id test/conformance/_conformance.py::x: "
     "test/conformance/_conformance.py is not a conformance suite file"),
    ("test/conformance/test__conformance_helpers.py::test_x",
     "bad test id test/conformance/test__conformance_helpers.py::test_x: "
     "test/conformance/test__conformance_helpers.py is not a conformance suite file"),
    ("test/conformance/test_stop1_conformance.py",
     "bad test id test/conformance/test_stop1_conformance.py: "
     "must start with test/conformance/ and contain ::"),
    (f"{EXISTING_TEST} {EXISTING_TEST}",
     f"test id listed twice: {EXISTING_TEST}"),
    (f" {EXISTING_TEST}", "tests field has leading, trailing or double spaces"),
    (f"{EXISTING_TEST} ", "tests field has leading, trailing or double spaces"),
    (f"{EXISTING_TEST}  {EXISTING_TEST}",
     "tests field has leading, trailing or double spaces"),
])
def test_check_refuses_a_malformed_test_id_or_tests_field(tmp_path, tests, message):
    ledger, corpus, rows = _base(tmp_path)
    rows[0].update(status="tested", tests=tests)
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]), message)


@pytest.mark.parametrize("new_id", ["OVOS-A-1§9#9", ""])
def test_check_refuses_a_stale_id(tmp_path, new_id):
    ledger, corpus, rows = _base(tmp_path)
    real_id = rows[0]["id"]
    rows[0]["id"] = new_id
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]),
                     f"stale id: ledger has {new_id!r}, clause list has {real_id!r}")


def test_check_reports_rows_out_of_order_once(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows[0], rows[1] = rows[1], rows[0]
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert [line for line in done.stderr.splitlines() if "rows out of order" in line] == [
        f"{_key(rows[0])}: rows out of order: sync writes this row elsewhere"]


@pytest.mark.parametrize("status", ["not-observable", "not-a-clause"])
def test_check_needs_a_note_for_each_status_that_has_one(tmp_path, status):
    ledger, corpus, rows = _base(tmp_path)
    rows[0].update(status=status, note="")
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]), f"status {status} needs a note")


def test_check_treats_a_whitespace_note_as_empty(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows[0].update(status="gap", note="   ")
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]), "status gap needs a note")


def test_check_refuses_an_escaped_quote_in_a_note(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows[0].update(status="gap", note='No test sends `lang: "x"`.')
    _write(ledger, rows)
    assert "escaped quote" not in _check(ledger, corpus).stderr
    rows[0]["note"] = rows[0]["note"].replace('"', '\\"')
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]),
                     'note has an escaped quote: write " without a backslash')


def test_check_names_both_lines_of_a_duplicated_key(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows = rows + [dict(rows[0])]
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert done.stderr.splitlines().count(
        f"{_key(rows[0])}: duplicate row") == 2


def test_sync_reports_a_hand_duplicated_line_as_removed(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows = rows + [dict(rows[0])]
    _write(ledger, rows)
    done = _sync(ledger, corpus)
    _, after = _read(ledger)
    assert len(after) == 5
    removed = [line for line in done.stderr.splitlines() if line.startswith("removed\t")]
    assert len(removed) == 2
    assert all(line.split("\t")[4] == rows[0]["id"] for line in removed)


# --- FIX 1: collection

@skip_on_channel
def test_real_ledger_names_only_collected_tests():
    done = _collect()
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert 0 <= out["tested_xfail"] <= out["by_status"]["tested"]


@skip_on_channel
def test_a_test_id_that_is_not_collected_fails(tmp_path):
    ledger, rows = _real_copy(tmp_path)
    test = "test/conformance/test_stop1_conformance.py::test_no_such_test_zzz"
    rows[0].update(status="tested", tests=test)
    _write(ledger, rows)
    done = _collect(ledger)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]), f"test id not collected: {test}")


@skip_on_channel
def test_a_class_level_test_id_is_not_collected(tmp_path):
    ledger, rows = _real_copy(tmp_path)
    test = "test/conformance/test_audio_in_conformance.py::TestSec5UtteranceEmission"
    rows[0].update(status="tested", tests=test)
    _write(ledger, rows)
    done = _collect(ledger)
    assert done.returncode == 1
    assert _has_line(done.stderr, _key(rows[0]), f"test id not collected: {test}")


# --- FIX 8: tested_xfail, with a synthetic suite

def test_tested_xfail_counts_rows_whose_test_is_a_strict_xfail(tmp_path):
    suite = tmp_path / "test" / "conformance"
    suite.mkdir(parents=True)
    (suite / "test_stop1_conformance.py").write_text(SYNTHETIC_SUITE)
    ledger, rows = _real_copy(tmp_path)
    rows[0].update(status="tested",
                   tests="test/conformance/test_stop1_conformance.py::test_passes")
    rows[1].update(status="tested",
                   tests="test/conformance/test_stop1_conformance.py::test_gap")
    _write(ledger, rows)
    done = _run("check", "--ledger", str(ledger), "--collect",
                "--suite-dir", str(suite))
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["tested_xfail"] == 1
    assert out["by_spec"][rows[0]["spec"]]["tested_xfail"] == 1
    assert out["by_status"]["tested"] == 2


def test_tested_xfail_is_absent_without_collect(tmp_path):
    ledger, corpus, _ = _base(tmp_path)
    out = json.loads(_check(ledger, corpus).stdout)
    assert "tested_xfail" not in out
    assert all("tested_xfail" not in c for c in out["by_spec"].values())


# --- the committed ledger

def test_real_ledger_checks_clean_and_matches_the_clause_count():
    done = subprocess.run([sys.executable, str(TOOL), "check"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    clauses = json.loads(subprocess.run(
        [sys.executable, str(MUST_CLAUSES)], capture_output=True, text=True).stdout)
    assert out["total"] == clauses["count"]
    assert out["total"] == sum(out["by_status"].values())
