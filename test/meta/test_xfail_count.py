"""Meta-test: tools/xfail_count.py counts the strict xfails right."""
import json
import os
import pathlib
import subprocess
import sys

import pytest
from _pytest.skipping import evaluate_xfail_marks

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "xfail_count.py"

PLAIN = '''\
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

NO_XFAIL = '''\
def test_green():
    pass
'''

# pytest takes `condition=` over a positional condition
KEYWORD_CONDITION = '''\
import pytest

@pytest.mark.xfail(True, condition=False, strict=True, reason="keyword wins")
def test_keyword_false():
    pass

@pytest.mark.xfail(False, condition=True, strict=True, reason="keyword wins")
def test_keyword_true():
    pass
'''

# the mark nearest the test decides, and only if it applies
CLASS_AND_METHOD = '''\
import pytest

@pytest.mark.xfail(strict=True, reason="class")
class TestMarks:
    @pytest.mark.xfail(strict=False, reason="method, lax")
    def test_method_lax_wins(self):
        pass

    @pytest.mark.xfail(False, strict=False, reason="method, does not apply")
    def test_class_mark_applies(self):
        pass
'''

INI_DEFAULT = '''\
import pytest

@pytest.mark.xfail(strict=None, reason="strict None")
def test_strict_none():
    pass

@pytest.mark.xfail(reason="no strict argument")
def test_no_strict_argument():
    pass
'''

RUNTIME_FORMS = '''\
import pytest
import pytest as pt
from pytest import xfail as bail

def _gap(msg):
    pytest.xfail(msg)

def test_wrapper():
    _gap("wrapper")

def test_alias():
    bail("alias")

def test_module_alias():
    pt.xfail("module alias")

def test_add_marker(request):
    request.node.add_marker(pytest.mark.xfail(strict=True, reason="rt"))

def test_applymarker(request):
    request.applymarker(pytest.mark.xfail(strict=True, reason="rt"))
'''

COVERAGE = '''\
| Architecture spec | Spec ID | Suite | Status |
|---|---|---|---|
| A | OVOS-A-1 | `test_a_conformance.py` | implemented |
| B | OVOS-B-1 | `test_b_conformance.py` | implemented |
'''


def _run(tmp_path, files, ini=None, coverage=COVERAGE):
    suites = tmp_path / "suites"
    suites.mkdir()
    for name, text in files.items():
        (suites / name).write_text(text)
    if ini:
        (suites / "pytest.ini").write_text(ini)
    cov = tmp_path / "coverage.md"
    cov.write_text(coverage)
    done = subprocess.run(
        [sys.executable, str(TOOL), "--suite-dir", str(suites),
         "--coverage", str(cov)], capture_output=True, text=True)
    return done, json.loads(done.stdout)


def test_synthetic_suites(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": PLAIN,
                                "test_b_conformance.py": MODULE_LEVEL})
    assert done.returncode == 0, done.stderr
    # plain + parametrized + two module-level; the false conditions are not
    # counted and the lax mark is reported apart
    assert out["value"] == 4
    assert out["by_spec"] == {"OVOS-A-1": 2, "OVOS-B-1": 2}
    assert out["non_strict"] == 1
    assert out["runtime_xfail_calls"] == 1
    assert out["metric"] == "conformance_strict_xfails"
    assert out["commit"] is None or len(out["commit"]) == 40
    assert out["dirty"] in (True, False, None)
    assert set(out["stack"]) >= {"ovos-core", "ovos-bus-client"}


def test_by_spec_keys(tmp_path):
    coverage = (
        "| Architecture spec | Spec ID | Suite | Status |\n"
        "|---|---|---|---|\n"
        "| A | OVOS-A-1 | `test_shared_conformance.py` | implemented |\n"
        "| A2 | OVOS-A-2 | `test_shared_conformance.py` | implemented |\n"
        "\n## OVOS-Z-1\n\nNothing here names a suite.\n"
        "\n## OVOS-B-1\n\nAlso proven by `test_b_plugins_conformance.py`.\n"
        "\n## OVOS-C-1\n\nNothing here names a suite.\n")
    done, out = _run(tmp_path, {"test_shared_conformance.py": MODULE_LEVEL,
                                "test_b_plugins_conformance.py": PLAIN},
                     coverage=coverage)
    assert done.returncode == 0, done.stderr
    # two matrix rows for one suite join their ids; a suite named only under
    # a heading takes the id of that heading and of no later one
    assert out["by_spec"] == {"OVOS-A-1+OVOS-A-2": 2, "OVOS-B-1": 2}


def test_keyword_condition_beats_positional(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": KEYWORD_CONDITION})
    assert out["value"] == 1


def test_nearest_applicable_mark_decides_strictness(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": CLASS_AND_METHOD})
    assert (out["value"], out["non_strict"]) == (1, 1)


def test_strict_none_follows_ini_xfail_strict(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": INI_DEFAULT},
                     ini="[pytest]\nxfail_strict = true\n")
    assert (out["value"], out["non_strict"]) == (2, 0)


def test_strict_none_without_ini_is_non_strict(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": INI_DEFAULT})
    assert (out["value"], out["non_strict"]) == (0, 2)


@pytest.mark.skipif(pytest.version_tuple < (9,),
                    reason="the `strict` ini option exists from pytest 9")
def test_strict_ini_makes_xfail_strict(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": INI_DEFAULT},
                     ini="[pytest]\nstrict = true\n")
    assert (out["value"], out["non_strict"]) == (2, 0)


def test_runtime_forms(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": RUNTIME_FORMS})
    assert out["runtime_xfail_calls"] == 5


def test_suite_without_xfail_needs_a_mapping(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": PLAIN,
                                "test_c_conformance.py": NO_XFAIL})
    assert done.returncode == 1
    assert out["unmapped_files"] == ["test_c_conformance.py"]


def test_helper_tests_need_no_mapping(tmp_path):
    done, out = _run(tmp_path, {"test_a_conformance.py": PLAIN,
                                "test__conformance_helpers.py": NO_XFAIL})
    assert done.returncode == 0, done.stderr
    assert out["unmapped_files"] == []


def test_unmapped_xfails_are_counted_under_unmapped(tmp_path):
    done, out = _run(tmp_path, {"test_c_conformance.py": MODULE_LEVEL})
    assert done.returncode == 1
    assert out["by_spec"] == {"unmapped": 2}


class _SecondWalk:
    """Counts strict applicable xfails over the collected items."""

    def __init__(self):
        self.value = 0

    def pytest_collection_modifyitems(self, session, items):
        for item in session.items:
            if not list(item.iter_markers("xfail")):
                continue
            xfailed = evaluate_xfail_marks(item)
            if xfailed is not None and xfailed.strict:
                self.value += 1


@pytest.mark.skipif("OVOS_CHANNEL" in os.environ,
                    reason="a channel stack cannot collect the suites")
def test_real_repo_count():
    walk = _SecondWalk()
    collected = pytest.main([str(ROOT / "test" / "conformance"),
                             "--collect-only", "-q", "-p", "no:cacheprovider"],
                            plugins=[walk])
    if collected != 0:
        pytest.skip("the installed stack cannot collect the suites")
    done = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                          text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["value"] == walk.value
    assert sum(out["by_spec"].values()) == out["value"]
    assert "unmapped" not in out["by_spec"]
    assert out["unmapped_files"] == []
    assert out["runtime_xfail_calls"] == 0
    # channel gap marks of the root conftest do not count
    channel = subprocess.run(
        [sys.executable, str(TOOL)], capture_output=True, text=True, cwd=ROOT,
        env={**os.environ, "OVOS_CHANNEL": "stable"})
    assert json.loads(channel.stdout)["value"] == out["value"]
