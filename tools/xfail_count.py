#!/usr/bin/env python3
"""Count the strict xfails of the conformance suites.

Prints one JSON line: the number of collected conformance test items that
carry an applicable strict xfail mark, split by spec. No test runs; the items
come from pytest's own collection. Exit code 1 when a suite file maps to no
spec in docs/coverage.md.

    python tools/xfail_count.py [--pretty] [--suite-dir DIR] [--coverage FILE]
"""
import argparse
import ast
import collections
import json
import os
import pathlib
import platform
import re
import subprocess
import sys

import pytest

TOOL_VERSION = "1.0.0"
REPO_SLUG = "OpenVoiceOS/ovos-test-harness"
ROOT = pathlib.Path(__file__).resolve().parent.parent

_SUITE = re.compile(r"`(test_\w+\.py)`")
_SPEC = re.compile(r"OVOS-[A-Z0-9-]+")


def suite_specs(coverage):
    """`{suite file name: [spec id]}` read off docs/coverage.md.

    The top-level matrix rows (`| name | OVOS-X | `suite` | status |`) come
    first, as in test/meta; a suite the matrix omits takes the spec of the
    `## OVOS-X` section that names it.
    """
    out = collections.defaultdict(list)
    section_ids = {}
    heading_ids = []
    for line in coverage.read_text().split("\n"):
        cells = [c.strip() for c in line.split("|")]
        if len(cells) >= 5 and cells[2].startswith("OVOS-"):
            for name in _SUITE.findall(cells[3]):
                out[name].append(cells[2])
        if line.startswith("## "):
            heading_ids = _SPEC.findall(line)
        for name in _SUITE.findall(line):
            section_ids.setdefault(name, heading_ids)
    for name, ids in section_ids.items():
        if name not in out and ids:
            out[name] = list(ids)
    return {name: sorted(set(ids)) for name, ids in out.items()}


def _applies(mark, item):
    """Whether one xfail mark is active, as pytest evaluates it.

    No condition, or a bool, is taken as given. A string condition is
    evaluated with `os`, `sys`, `platform`, `config` and the test module's
    globals in scope, like pytest does. Any other object, a callable
    included, is truthy, as in pytest.
    """
    conditions = mark.args
    if not conditions and "condition" in mark.kwargs:
        conditions = (mark.kwargs["condition"],)
    if not conditions:
        return True
    namespace = {"os": os, "sys": sys, "platform": platform,
                 "config": item.config}
    namespace.update(item.module.__dict__)
    for condition in conditions:
        if isinstance(condition, str):
            condition = eval(compile(condition, "<xfail condition>", "eval"),
                             namespace)
        if condition:
            return True
    return False


def _is_strict(mark, item):
    if "strict" in mark.kwargs:
        return bool(mark.kwargs["strict"])
    return bool(item.config.getini("xfail_strict"))


class Collector:
    """Records, per collected item, its suite file and its applicable xfails."""

    def __init__(self):
        self.strict = collections.Counter()
        self.non_strict = 0
        self.total = 0

    def pytest_collection_modifyitems(self, items):
        for item in items:
            self.total += 1
            marks = [m for m in item.iter_markers("xfail") if _applies(m, item)]
            if not marks:
                continue
            if any(_is_strict(m, item) for m in marks):
                self.strict[pathlib.Path(str(item.path)).name] += 1
            else:
                self.non_strict += 1


def runtime_xfail_calls(suite_dir):
    """`pytest.xfail(...)` call sites; they cannot be seen at collection."""
    count = 0
    for path in sorted(suite_dir.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "xfail"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "pytest"):
                count += 1
            elif isinstance(func, ast.Name) and func.id == "xfail":
                count += 1
    return count


def head_commit():
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def count(suite_dir, coverage):
    collector = Collector()
    code = pytest.main([str(suite_dir), "--collect-only", "-q", "-p",
                        "no:cacheprovider"], plugins=[collector])
    if code not in (0, pytest.ExitCode.NO_TESTS_COLLECTED):
        raise SystemExit(f"collection failed with exit code {int(code)}")
    mapping = suite_specs(coverage)
    by_spec = collections.Counter()
    for name, n in collector.strict.items():
        by_spec["+".join(mapping[name]) if mapping.get(name) else "unmapped"] += n
    return {
        "metric": "conformance_strict_xfails",
        "value": sum(collector.strict.values()),
        "repo": REPO_SLUG,
        "commit": head_commit(),
        "tool_version": TOOL_VERSION,
        "by_spec": dict(sorted(by_spec.items())),
        "non_strict": collector.non_strict,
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
        print(f"{result['metric']}: {result['value']}  "
              f"({result['repo']} @ {result['commit'][:12]}, "
              f"tool {result['tool_version']})")
        for spec, n in result["by_spec"].items():
            print(f"  {spec:<45} {n:>4}")
        print(f"non_strict: {result['non_strict']}  "
              f"runtime_xfail_calls: {result['runtime_xfail_calls']}")
    else:
        print(json.dumps(result))
    return 1 if "unmapped" in result["by_spec"] else 0


if __name__ == "__main__":
    sys.exit(main())
