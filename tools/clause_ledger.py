#!/usr/bin/env python3
"""Keep the clause ledger in step with the normative clause list.

The ledger maps each clause of the specification corpus to its status and to
the conformance tests that test it. `sync` rewrites the ledger to one line per
clause. `check` verifies the ledger and prints a JSON summary.

    python tools/clause_ledger.py sync  [--ledger PATH] [--corpus DIR]
    python tools/clause_ledger.py check [--ledger PATH] [--corpus DIR]
        [--collect] [--suite-dir DIR]

The clause list comes from `tools/must_clauses.py`, run as a subprocess.
"""
import argparse
import collections
import json
import os
import pathlib
import subprocess
import sys

import pytest
from _pytest.skipping import evaluate_xfail_marks

ROOT = pathlib.Path(__file__).resolve().parent.parent
MUST_CLAUSES = ROOT / "tools" / "must_clauses.py"
LEDGER = ROOT / "test" / "meta" / "clause_ledger.tsv"
SUITE_DIR = ROOT / "test" / "conformance"
COLUMNS = ("spec", "section", "hash", "id", "status", "tests", "note")
STATUSES = ("todo", "tested", "gap", "not-observable", "not-a-clause")
NEEDS_NOTE = ("gap", "not-observable", "not-a-clause")
TEST_PREFIX = "test/conformance/"
# Helpers of the suites. They test the suite code, not a spec.
NON_SUITE_FILES = {"test__conformance_helpers.py"}


def clause_rows(corpus):
    """The normative clauses in file order, each with its ledger key.

    A key that two clauses share gets `#2`, `#3` after its hash, in file order.
    """
    cmd = [sys.executable, str(MUST_CLAUSES)]
    if corpus is not None:
        cmd += ["--corpus", str(corpus)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"must_clauses failed: {done.stderr.strip()}")
    seen = collections.Counter()
    rows = []
    for clause in json.loads(done.stdout)["clauses"]:
        if clause["non_normative"]:
            continue
        base = (clause["spec"], clause["section"], clause["hash"])
        seen[base] += 1
        hash_ = clause["hash"] if seen[base] == 1 else f"{clause['hash']}#{seen[base]}"
        rows.append({"spec": clause["spec"], "section": clause["section"],
                     "hash": hash_, "id": clause["id"], "status": "todo",
                     "tests": "", "note": ""})
    return rows


def read_ledger(path):
    """The data rows of a ledger file. A missing file is an empty ledger.

    A row may stop after its `status` or after its `tests`; the missing fields
    read as empty.
    """
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].split("\t") != list(COLUMNS):
        raise ValueError(f"{path}: first line is not the ledger header")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        fields = line.split("\t")
        if not 5 <= len(fields) <= len(COLUMNS):
            raise ValueError(f"{path}:{number}: {len(fields)} columns, "
                             f"need 5 to {len(COLUMNS)}")
        fields += [""] * (len(COLUMNS) - len(fields))
        rows.append(dict(zip(COLUMNS, fields)))
    return rows


def _line(row):
    """A row without its trailing empty fields, so no line ends in a tab."""
    fields = [row[column] for column in COLUMNS]
    while len(fields) > 5 and not fields[-1]:
        fields.pop()
    return "\t".join(fields)


def write_ledger(path, rows):
    lines = ["\t".join(COLUMNS)] + [_line(row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def key_of(row):
    return (row["spec"], row["section"], row["hash"])


def base_key(row):
    """The key without the `#n` that tells clauses of one key apart."""
    return (row["spec"], row["section"], row["hash"].split("#")[0])


def key_text(row):
    return f"{row['spec']}/{row['section']}/{row['hash']}"


def sync(ledger, corpus):
    old = read_ledger(ledger)
    new = clause_rows(corpus)
    # A group of clauses that share a base key keeps its mappings only when
    # its size is unchanged, because the order of identical clauses is not a
    # mapping that can be trusted after a change.
    old_groups = collections.Counter(base_key(row) for row in old)
    new_groups = collections.Counter(base_key(row) for row in new)
    changed = {group for group in old_groups.keys() | new_groups.keys()
               if old_groups[group] != new_groups[group]}
    new_keys = {key_of(row) for row in new}
    previous = {}
    removed = []
    for row in old:
        key = key_of(row)
        if base_key(row) not in changed and key in new_keys and key not in previous:
            previous[key] = row
        else:
            removed.append(row)
    rows = []
    for row in new:
        kept = previous.get(key_of(row))
        if kept is not None:
            row.update(status=kept["status"], tests=kept["tests"], note=kept["note"])
        rows.append(row)
    rows.sort(key=lambda row: row["spec"])
    write_ledger(ledger, rows)
    for row in removed:
        print("removed\t" + "\t".join(row[column] for column in COLUMNS),
              file=sys.stderr)
    print(f"sync: {len(rows)} clauses, {len(previous)} kept, "
          f"{len(rows) - len(previous)} new, {len(removed)} removed", file=sys.stderr)
    return 0


class _Collector:
    """Records the conformance test ids, and the ids with a strict applicable xfail."""

    def __init__(self, base):
        self.base = base
        self.ids = set()
        self.strict = set()

    def pytest_collection_modifyitems(self, items):
        for item in items:
            path = pathlib.Path(str(item.path)).resolve().relative_to(self.base)
            test = f"{path.as_posix()}::{item.nodeid.split('::', 1)[1]}"
            self.ids.add(test)
            if not list(item.iter_markers("xfail")):
                continue
            xfailed = evaluate_xfail_marks(item)
            if xfailed is not None and xfailed.strict:
                self.strict.add(test)


def collected_tests(suite_dir):
    """`(test ids, strict xfail test ids)` of the suites in `suite_dir`. No test runs.

    The ids are relative to the directory above `test/`, the repo root.
    """
    os.environ.pop("OVOS_CHANNEL", None)
    collector = _Collector(suite_dir.parent.parent)
    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        code = pytest.main([str(suite_dir), "--collect-only", "-q",
                            "-p", "no:cacheprovider"], plugins=[collector])
    finally:
        sys.stdout = real_stdout
    if code not in (0, pytest.ExitCode.NO_TESTS_COLLECTED):
        raise SystemExit(f"collection failed with exit code {int(code)}")
    return collector.ids, collector.strict


def id_problems(test):
    """Problems of one test id that need no collection."""
    if not test.startswith(TEST_PREFIX) or "::" not in test:
        return [f"bad test id {test}: must start with {TEST_PREFIX} and contain ::"]
    path = test.split("::")[0]
    name = path.rsplit("/", 1)[-1]
    problems = []
    if test.endswith("::"):
        problems.append(f"bad test id {test}: empty test name")
    if ".." in path:
        problems.append(f"bad test id {test}: .. in the path")
    if "," in test:
        problems.append(f"bad test id {test}: comma in the id")
    if (not name.startswith("test_") or not name.endswith("_conformance.py")
            or name in NON_SUITE_FILES):
        problems.append(f"bad test id {test}: {path} is not a conformance suite file")
    if not (ROOT / path).is_file():
        problems.append(f"test file not found: {path}")
    return problems


def row_problems(row):
    """Problems of one row that need no clause list and no collection."""
    status, note, field = row["status"], row["note"], row["tests"]
    tests = field.split()
    problems = []
    if status not in STATUSES:
        problems.append(f"bad status {status!r}")
    if status == "tested" and not tests:
        problems.append("status tested needs a test id")
    if status != "tested" and tests:
        problems.append(f"status {status} must not name a test id")
    if status in NEEDS_NOTE and not note.strip():
        problems.append(f"status {status} needs a note")
    if '\\"' in note:
        problems.append('note has an escaped quote: write " without a backslash')
    if field != field.strip() or "  " in field:
        problems.append("tests field has leading, trailing or double spaces")
    for test in sorted(set(tests), key=tests.index):
        if tests.count(test) > 1:
            problems.append(f"test id listed twice: {test}")
    for test in tests:
        problems.extend(id_problems(test))
    return problems


def check(ledger, corpus, collect, suite_dir):
    rows = read_ledger(ledger)
    clauses = clause_rows(corpus)
    clause_by_key = {key_of(clause): clause for clause in clauses}
    ledger_keys = collections.Counter(key_of(row) for row in rows)
    problems = []
    for row in rows:
        key = key_of(row)
        if ledger_keys[key] > 1:
            problems.append((row, "duplicate row"))
        clause = clause_by_key.get(key)
        if clause is None:
            problems.append((row, "extra row: no clause has this key"))
        elif row["id"] != clause["id"]:
            problems.append((row, f"stale id: ledger has {row['id']!r}, "
                                  f"clause list has {clause['id']!r}"))
        problems.extend((row, message) for message in row_problems(row))
    for clause in clauses:
        if key_of(clause) not in ledger_keys:
            problems.append((clause, "missing row: no ledger line for this clause"))

    # `sync` writes the rows in spec order, each spec in clause order.
    expected = [key_of(clause) for clause in sorted(clauses, key=lambda c: c["spec"])]
    have = list(dict.fromkeys(key_of(row) for row in rows if key_of(row) in clause_by_key))
    present = set(have)
    want = [key for key in expected if key in present]
    if have != want:
        index = next(i for i, (a, b) in enumerate(zip(have, want)) if a != b)
        row = next(row for row in rows if key_of(row) == have[index])
        problems.append((row, "rows out of order: sync writes this row elsewhere"))

    strict = set()
    if collect:
        ids, strict = collected_tests(suite_dir)
        for row in rows:
            for test in row["tests"].split():
                if test not in ids:
                    problems.append((row, f"test id not collected: {test}"))

    for row, message in problems:
        print(f"{key_text(row)}: {message}", file=sys.stderr)
    by_status = {status: 0 for status in STATUSES}
    by_spec = {}
    for row in rows:
        if row["status"] not in STATUSES:
            continue
        by_status[row["status"]] += 1
        counts = by_spec.setdefault(row["spec"], _zero_counts(collect))
        counts[row["status"]] += 1
        if collect and row["status"] == "tested" and strict.intersection(row["tests"].split()):
            counts["tested_xfail"] += 1
    result = {"metric": "clause_ledger", "total": len(rows),
              "by_status": by_status, "by_spec": dict(sorted(by_spec.items()))}
    if collect:
        result["tested_xfail"] = sum(c["tested_xfail"] for c in by_spec.values())
    print(json.dumps(result))
    return 1 if problems else 0


def _zero_counts(collect):
    counts = {status: 0 for status in STATUSES}
    if collect:
        counts["tested_xfail"] = 0
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("sync", "check"):
        command = sub.add_parser(name)
        command.add_argument("--ledger", type=pathlib.Path, default=LEDGER)
        command.add_argument("--corpus", type=pathlib.Path,
                             help="corpus directory (default: the pinned checkout)")
        if name == "check":
            command.add_argument("--collect", action="store_true",
                                 help="check that each test id is collected")
            command.add_argument("--suite-dir", type=pathlib.Path, default=SUITE_DIR,
                                 help="suite directory for --collect (test/conformance)")
    args = parser.parse_args()
    try:
        if args.command == "sync":
            return sync(args.ledger, args.corpus)
        return check(args.ledger, args.corpus, args.collect, args.suite_dir.resolve())
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
