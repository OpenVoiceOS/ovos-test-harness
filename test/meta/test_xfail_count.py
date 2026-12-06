"""Meta-test: tools/xfail_count.py counts the strict xfails right."""
import json
import pathlib
import subprocess
import sys

import pytest
from _pytest.skipping import evaluate_xfail_marks

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "xfail_count.py"

SYNTHETIC = '''\
import pytest

@pytest.mark.xfail(strict=True, reason="plain")
def test_plain():
    assert False

@pytest.mark.parametrize("n", [
    1,
    pytest.param(2, marks=pytest.mark.xfail(strict=True, reason="param")),
])
def test_param(n):
    assert n == 1

@pytest.mark.xfail(False, strict=True, reason="condition is false")
def test_false_condition():
    pass

@pytest.mark.xfail("sys.version_info < (3,)", strict=True, reason="string")
def test_false_string_condition():
    pass

@pytest.mark.xfail(strict=False, reason="lax")
def test_non_strict():
    pass

def test_runtime():
    pytest.xfail("runtime")
'''

MODULE_LEVEL = '''\
import pytest

pytestmark = pytest.mark.xfail(strict=True, reason="whole module")

def test_one():
    assert False

def test_two():
    assert False
'''

COVERAGE = '''\
| Architecture spec | Spec ID | Suite | Status |
|---|---|---|---|
| A | OVOS-A-1 | `test_a_conformance.py` | implemented |
| B | OVOS-B-1 | `test_b_conformance.py` | implemented |
'''


def _run(suite_dir, coverage):
    return subprocess.run(
        [sys.executable, str(TOOL), "--suite-dir", str(suite_dir),
         "--coverage", str(coverage)],
        capture_output=True, text=True)


@pytest.fixture
def synthetic(tmp_path):
    suites = tmp_path / "suites"
    suites.mkdir()
    (suites / "test_a_conformance.py").write_text(SYNTHETIC)
    (suites / "test_b_conformance.py").write_text(MODULE_LEVEL)
    coverage = tmp_path / "coverage.md"
    coverage.write_text(COVERAGE)
    return suites, coverage


def test_synthetic_suites(synthetic):
    done = _run(*synthetic)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    # plain + parametrized + two module-level; the false conditions are not
    # counted and the lax mark is reported apart
    assert out["value"] == 4
    assert out["by_spec"] == {"OVOS-A-1": 2, "OVOS-B-1": 2}
    assert out["non_strict"] == 1
    assert out["runtime_xfail_calls"] == 1
    assert out["metric"] == "conformance_strict_xfails"
    assert len(out["commit"]) == 40


def test_unmapped_suite_fails(synthetic):
    suites, coverage = synthetic
    (suites / "test_c_conformance.py").write_text(MODULE_LEVEL)
    done = _run(suites, coverage)
    assert done.returncode == 1
    assert json.loads(done.stdout)["by_spec"]["unmapped"] == 2


class _Reference:
    """Counts strict applicable xfails with pytest's own evaluator."""

    def __init__(self):
        self.value = 0

    def pytest_collection_modifyitems(self, items):
        for item in items:
            xfailed = evaluate_xfail_marks(item)
            if xfailed is not None and xfailed.strict:
                self.value += 1


def test_real_repo_count():
    reference = _Reference()
    pytest.main([str(ROOT / "test" / "conformance"), "--collect-only", "-q",
                 "-p", "no:cacheprovider"], plugins=[reference])
    done = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                          text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["value"] == reference.value
    assert sum(out["by_spec"].values()) == out["value"]
    assert "unmapped" not in out["by_spec"]
