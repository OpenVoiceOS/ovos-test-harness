#!/usr/bin/env python3
"""Count the strict xfails of the conformance suites.

Prints one JSON line: the collected conformance test items that carry an
applicable strict xfail mark, split by spec. No test runs; the items come from
pytest's own collection and its own xfail evaluation. Exit code 1 when a suite
file maps to no spec in docs/coverage.md.

    python tools/xfail_count.py [--pretty] [--suite-dir DIR] [--coverage FILE]
"""
import argparse
import ast
import collections
import importlib.metadata
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest
from _pytest.skipping import evaluate_xfail_marks

TOOL_VERSION = "2.0.0"
REPO_SLUG = "OpenVoiceOS/ovos-test-harness"
ROOT = pathlib.Path(__file__).resolve().parent.parent

# Files in the suite directory that test the suites' helpers, not a spec.
NON_SUITE_FILES = {"test__conformance_helpers.py"}

STACK = ("ovos-core", "ovos-workshop", "ovos-utils", "ovos-bus-client",
         "ovos-messagebus", "ovos-plugin-manager", "ovos-spec-tools")

_SUITE = re.compile(r"`(test_\w+\.py)`")
_SPEC = re.compile(r"OVOS-[A-Z0-9-]+")
_RUNTIME_MARKING = {"add_marker", "applymarker"}


def suite_specs(coverage):
    """`{suite file name: [spec id]}` read off docs/coverage.md.

    A top-level matrix row (`| name | OVOS-X | `suite` | status |`) names the
    spec of its suites. A suite the matrix omits takes the spec of every
    `## OVOS-X` section that names it.
    """
    matrix = collections.defaultdict(set)
    sections = collections.defaultdict(set)
    heading_ids = []
    for line in coverage.read_text().split("\n"):
        cells = [c.strip() for c in line.split("|")]
        if len(cells) >= 5 and cells[2].startswith("OVOS-"):
            for name in _SUITE.findall(cells[3]):
                matrix[name].add(cells[2])
        if line.startswith("## "):
            heading_ids = _SPEC.findall(line)
        for name in _SUITE.findall(line):
            sections[name].update(heading_ids)
    out = {name: ids for name, ids in sections.items() if ids}
    out.update(matrix)
    return {name: sorted(ids) for name, ids in out.items()}


class Collector:
    """Counts, per suite file, the items whose applicable xfail is strict."""

    def __init__(self):
        self.strict = collections.Counter()
        self.non_strict = []

    def pytest_collection_modifyitems(self, items):
        for item in items:
            xfailed = evaluate_xfail_marks(item)
            if xfailed is None:
                continue
            if xfailed.strict:
                self.strict[pathlib.Path(str(item.path)).name] += 1
            else:
                self.non_strict.append(item.nodeid)


def runtime_xfail_calls(suite_dir):
    """Call sites that xfail or mark a test while it runs.

    These are `pytest.xfail(...)` (also through an import alias) and
    `add_marker` / `applymarker`. Collection cannot see them, so they are
    not part of `value`.
    """
    count = 0
    for path in sorted(suite_dir.glob("*.py")):
        tree = ast.parse(path.read_text())
        pytest_names = {"pytest"}
        xfail_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                pytest_names.update(a.asname or a.name for a in node.names
                                    if a.name == "pytest")
            elif isinstance(node, ast.ImportFrom) and node.module == "pytest":
                xfail_names.update(a.asname or a.name for a in node.names
                                   if a.name == "xfail")
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                if func.attr in _RUNTIME_MARKING:
                    count += 1
                elif (func.attr == "xfail" and isinstance(func.value, ast.Name)
                        and func.value.id in pytest_names):
                    count += 1
            elif isinstance(func, ast.Name) and func.id in xfail_names:
                count += 1
    return count


def repo_state():
    """`(commit, dirty)` of the checkout, or `(None, None)` outside it."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True)
    try:
        top = git("rev-parse", "--show-toplevel")
    except OSError:  # no git binary
        return None, None
    if top.returncode or pathlib.Path(top.stdout.strip()).resolve() != ROOT:
        return None, None
    commit = git("rev-parse", "HEAD").stdout.strip()
    return commit, bool(git("status", "--porcelain").stdout.strip())


def stack_versions():
    out = {}
    for name in STACK:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


def count(suite_dir, coverage):
    # The root conftest reads OVOS_CHANNEL at import and adds a strict xfail
    # per known channel gap. Those are not suite marks.
    os.environ.pop("OVOS_CHANNEL", None)
    collector = Collector()
    code = pytest.main([str(suite_dir), "--collect-only", "-q", "-p",
                        "no:cacheprovider"], plugins=[collector])
    if code not in (0, pytest.ExitCode.NO_TESTS_COLLECTED):
        raise SystemExit(f"collection failed with exit code {int(code)}")
    mapping = suite_specs(coverage)
    by_spec = collections.Counter()
    for name, n in collector.strict.items():
        by_spec["+".join(mapping[name]) if name in mapping else "unmapped"] += n
    suites = {p.name for p in suite_dir.glob("test_*.py")} - NON_SUITE_FILES
    commit, dirty = repo_state()
    return {
        "metric": "conformance_strict_xfails",
        "value": sum(collector.strict.values()),
        "repo": REPO_SLUG,
        "commit": commit,
        "dirty": dirty,
        "tool_version": TOOL_VERSION,
        "stack": stack_versions(),
        "by_spec": dict(sorted(by_spec.items())),
        "unmapped_files": sorted(suites - mapping.keys()),
        "non_strict": len(collector.non_strict),
        "non_strict_items": collector.non_strict,
        "runtime_xfail_calls": runtime_xfail_calls(suite_dir),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pretty", action="store_true",
                        help="print an indented table")
    parser.add_argument("--suite-dir", type=pathlib.Path,
                        default=ROOT / "test" / "conformance")
    parser.add_argument("--coverage", type=pathlib.Path,
                        default=ROOT / "docs" / "coverage.md")
    args = parser.parse_args()
    # pytest writes its own report to stdout; keep stdout for the result
    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        result = count(args.suite_dir.resolve(), args.coverage)
    finally:
        sys.stdout = real_stdout
    if args.pretty:
        commit = (result["commit"] or "no commit")[:12]
        print(f"{result['metric']}: {result['value']}  "
              f"({result['repo']} @ {commit}, dirty={result['dirty']}, "
              f"tool {result['tool_version']})")
        for spec, n in result["by_spec"].items():
            print(f"  {spec:<45} {n:>4}")
        print(f"non_strict: {result['non_strict']}  "
              f"runtime_xfail_calls: {result['runtime_xfail_calls']}")
        for name, version in result["stack"].items():
            print(f"  {name:<20} {version}")
        if result["unmapped_files"]:
            print("unmapped suites:", ", ".join(result["unmapped_files"]))
    else:
        print(json.dumps(result))
    unmapped = "unmapped" in result["by_spec"] or result["unmapped_files"]
    return 1 if unmapped else 0


if __name__ == "__main__":
    sys.exit(main())
