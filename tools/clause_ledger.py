#!/usr/bin/env python3
"""Keep the clause ledger in step with the normative clause list.

The ledger maps each clause of the specification corpus to its status and to
the conformance tests that prove it. `sync` rewrites the ledger to one line per
clause. `check` verifies the ledger and prints a JSON summary.

    python tools/clause_ledger.py sync  [--ledger PATH] [--corpus DIR]
    python tools/clause_ledger.py check [--ledger PATH] [--corpus DIR] [--collect]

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

ROOT = pathlib.Path(__file__).resolve().parent.parent
MUST_CLAUSES = ROOT / "tools" / "must_clauses.py"
LEDGER = ROOT / "test" / "meta" / "clause_ledger.tsv"
COLUMNS = ("spec", "section", "hash", "id", "status", "tests", "note")
STATUSES = ("todo", "tested", "gap", "not-observable", "not-a-clause")
NEEDS_NOTE = ("gap", "not-observable", "not-a-clause")
TEST_PREFIX = "test/conformance/"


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
    """The data rows of a ledger file. A missing file is an empty ledger."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].split("\t") != list(COLUMNS):
        raise ValueError(f"{path}: first line is not the ledger header")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        fields = line.split("\t")
        if len(fields) != len(COLUMNS):
            raise ValueError(f"{path}:{number}: {len(fields)} columns, "
                             f"need {len(COLUMNS)}")
        rows.append(dict(zip(COLUMNS, fields)))
    return rows


def write_ledger(path, rows):
    lines = ["\t".join(COLUMNS)]
    lines += ["\t".join(row[column] for column in COLUMNS) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def key_of(row):
    return (row["spec"], row["section"], row["hash"])


def key_text(row):
    return f"{row['spec']}/{row['section']}/{row['hash']}"


def sync(ledger, corpus):
    old = read_ledger(ledger)
    new = clause_rows(corpus)
    new_keys = {key_of(row) for row in new}
    previous = {}
    removed = []
    for row in old:
        key = key_of(row)
        if key in new_keys and key not in previous:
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
        print(f"removed {key_text(row)} status={row['status']} "
              f"tests={row['tests']!r} note={row['note']!r}", file=sys.stderr)
    print(f"sync: {len(rows)} clauses, {len(previous)} kept, "
          f"{len(rows) - len(previous)} new, {len(removed)} removed", file=sys.stderr)
    return 0


class _Collector:
    """Records the node ids of the conformance tests, without running them."""

    def __init__(self):
        self.ids = set()

    def pytest_collection_modifyitems(self, items):
        self.ids = {item.nodeid for item in items}


def collected_test_ids():
    os.environ.pop("OVOS_CHANNEL", None)
    collector = _Collector()
    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        code = pytest.main([str(ROOT / "test" / "conformance"), "--collect-only",
                            "-q", "-p", "no:cacheprovider"], plugins=[collector])
    finally:
        sys.stdout = real_stdout
    if code not in (0, pytest.ExitCode.NO_TESTS_COLLECTED):
        raise SystemExit(f"collection failed with exit code {int(code)}")
    return collector.ids


def row_problems(row):
    """Problems of one row that need no clause list and no collection."""
    status, tests, note = row["status"], row["tests"].split(), row["note"]
    problems = []
    if status not in STATUSES:
        problems.append(f"bad status {status!r}")
    if status == "tested" and not tests:
        problems.append("status tested needs a test id")
    if status != "tested" and tests:
        problems.append(f"status {status} must not name a test id")
    if status in NEEDS_NOTE and not note.strip():
        problems.append(f"status {status} needs a note")
    for test in tests:
        if not test.startswith(TEST_PREFIX) or "::" not in test:
            problems.append(f"bad test id {test}: must start with "
                            f"{TEST_PREFIX} and contain ::")
        elif not (ROOT / test.split("::", 1)[0]).is_file():
            problems.append(f"test file not found: {test.split('::', 1)[0]}")
    return problems


def check(ledger, corpus, collect):
    rows = read_ledger(ledger)
    clauses = clause_rows(corpus)
    problems = []
    ledger_keys = collections.Counter(key_of(row) for row in rows)
    clause_keys = {key_of(row) for row in clauses}
    for row in rows:
        key = key_of(row)
        if ledger_keys[key] > 1:
            problems.append((row, "duplicate row"))
        for message in row_problems(row):
            problems.append((row, message))
    for row in clauses:
        if key_of(row) not in ledger_keys:
            problems.append((row, "missing row: no ledger line for this clause"))
    for row in rows:
        if key_of(row) not in clause_keys:
            problems.append((row, "extra row: no clause has this key"))
    if collect:
        collected = collected_test_ids()
        for row in rows:
            for test in row["tests"].split():
                if test not in collected:
                    problems.append((row, f"test id not collected: {test}"))

    for row, message in problems:
        print(f"{key_text(row)}: {message}", file=sys.stderr)
    by_status = {status: 0 for status in STATUSES}
    by_spec = {}
    for row in rows:
        if row["status"] in STATUSES:
            by_status[row["status"]] += 1
            counts = by_spec.setdefault(
                row["spec"], {status: 0 for status in STATUSES})
            counts[row["status"]] += 1
    print(json.dumps({"metric": "clause_ledger", "total": len(rows),
                      "by_status": by_status,
                      "by_spec": dict(sorted(by_spec.items()))}))
    return 1 if problems else 0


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
    args = parser.parse_args()
    try:
        if args.command == "sync":
            return sync(args.ledger, args.corpus)
        return check(args.ledger, args.corpus, args.collect)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
