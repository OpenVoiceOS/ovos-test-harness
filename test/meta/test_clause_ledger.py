"""Meta-test: tools/clause_ledger.py keeps the ledger in step with the clauses."""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "clause_ledger.py"
MUST_CLAUSES = ROOT / "tools" / "must_clauses.py"
HEADER = "spec\tsection\thash\tid\tstatus\ttests\tnote"
EXISTING_TEST = "test/conformance/test_stop1_conformance.py::test_x"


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


def _read(ledger):
    """`(header, rows)`; each row is a dict keyed by column name."""
    lines = ledger.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == ""
    columns = lines[0].split("\t")
    rows = [dict(zip(columns, line.split("\t"))) for line in lines[1:-1]]
    return lines[0], rows


def _write(ledger, rows):
    columns = HEADER.split("\t")
    lines = [HEADER] + ["\t".join(row[c] for c in columns) for row in rows]
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _key(row):
    return f"{row['spec']}/{row['section']}/{row['hash']}"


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
    rows[0].update(status="tested", tests=EXISTING_TEST, note="")
    _write(ledger, rows)

    corpus = _corpus(tmp_path / "v2", {
        "OVOS-A-1": "## 4. Four\n\nOne MUST hold. Two MUST hold.\n"})
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    kept = {r["id"]: r for r in rows}
    assert kept["OVOS-A-1§4#2"]["status"] == "tested"
    assert kept["OVOS-A-1§4#2"]["tests"] == EXISTING_TEST
    assert kept["OVOS-A-1§4#1"]["status"] == "todo"


def test_sync_removes_a_line_whose_key_is_gone_and_names_it_on_stderr(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-A-1": "## 4. Four\n\nOne MUST hold. "
                                            "Two MUST hold.\n"})
    ledger = tmp_path / "ledger.tsv"
    _sync(ledger, corpus)
    _, rows = _read(ledger)
    rows[1].update(status="gap", note="no test yet")
    _write(ledger, rows)
    gone = _key(rows[0])

    corpus = _corpus(tmp_path / "v2", {"OVOS-A-1": "## 4. Four\n\nTwo MUST hold.\n"})
    done = _sync(ledger, corpus)
    _, after = _read(ledger)
    assert [_key(r) for r in after] == [_key(rows[1])]
    assert after[0]["status"] == "gap"
    removed = [line for line in done.stderr.splitlines()
               if line.startswith("removed ")]
    assert len(removed) == 1
    assert gone in removed[0]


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


def test_check_passes_on_a_ledger_straight_from_sync(tmp_path):
    ledger, corpus, _ = _base(tmp_path)
    done = _check(ledger, corpus)
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    assert json.loads(done.stdout)["total"] == 5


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
            "test file not found: test/conformance/no_such_file.py",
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
        first.update(status="tested",
                     tests="test/conformance/no_such_file.py::test_x")
    _write(ledger, rows)

    done = _check(ledger, corpus)
    assert done.returncode == 1
    assert f"{key}: {expected}" in done.stderr.splitlines()


def test_check_counts_one_row_of_each_status(tmp_path):
    ledger, corpus, rows = _base(tmp_path)
    rows[1].update(status="tested", tests=EXISTING_TEST)
    rows[2].update(status="gap", note="no test")
    rows[3].update(status="not-observable", note="bus only")
    rows[4].update(status="not-a-clause", note="a keyword only")
    _write(ledger, rows)
    done = _check(ledger, corpus)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["total"] == 5
    assert out["by_status"] == {"todo": 1, "tested": 1, "gap": 1,
                                "not-observable": 1, "not-a-clause": 1}
    assert out["by_spec"] == {"OVOS-A-1": out["by_status"]}


def test_real_ledger_checks_clean_and_matches_the_clause_count():
    done = subprocess.run([sys.executable, str(TOOL), "check"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    clauses = json.loads(subprocess.run(
        [sys.executable, str(MUST_CLAUSES)], capture_output=True, text=True).stdout)
    assert out["total"] == clauses["count"]
    assert out["total"] == sum(out["by_status"].values())
