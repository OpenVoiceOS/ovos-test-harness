"""Meta-test: the back-compat docs must name the cells that carry an xfail marker.

`docs/ci.md` holds one table, "Back-compat cells that carry an `xfail`
marker", with a `Cell` column and two marker columns. This test compares
that table with the tree:

* the cells with a strict marker are `_STILL_XFAIL_COMBOS` in
  `test/backcompat/test_mixed_version_matrix.py`;
* the cells with a non-strict marker are the boundary cells that
  `cells.known_red_reason` reports (`KNOWN_RED_CELLS`, which `conftest.py`
  turns into `xfail(strict=False)`).

A cell that the tree marks and the table omits, or that the table names and
the tree leaves unmarked, fails the test. No venv and no network is needed.
"""
import ast
import pathlib
import re

from .backcompat.cells import BOUNDARY_ALIASES, known_red_reason

ROOT = pathlib.Path(__file__).parent.parent
CI_DOC = ROOT / "docs" / "ci.md"
MATRIX_TEST = ROOT / "test" / "backcompat" / "test_mixed_version_matrix.py"

HEADING = "Back-compat cells with a cell-dependent `xfail` marker"
ROW = re.compile(r"^\|\s*`(?P<cell>[^`]+)`\s*\|\s*(?P<strict>\w+)\s*\|"
                 r"\s*(?P<loose>\w+)\s*\|\s*$")


def _documented():
    """(strict cells, non-strict cells) named by the table in docs/ci.md."""
    text = CI_DOC.read_text(encoding="utf-8")
    assert HEADING in text, f"docs/ci.md has no {HEADING!r} heading"
    section = text.split(HEADING, 1)[1].split("\n#", 1)[0]
    strict, loose = set(), set()
    for line in section.splitlines():
        row = ROW.match(line)
        if row is None:
            continue
        if row["strict"] == "yes":
            strict.add(row["cell"])
        if row["loose"] == "yes":
            loose.add(row["cell"])
    return strict, loose


def _tree_strict_cells():
    for node in ast.parse(MATRIX_TEST.read_text(encoding="utf-8")).body:
        if (isinstance(node, ast.Assign)
                and any(getattr(t, "id", "") == "_STILL_XFAIL_COMBOS"
                        for t in node.targets)):
            return set(ast.literal_eval(node.value))
    raise AssertionError("_STILL_XFAIL_COMBOS not found")


def _tree_known_red_cells():
    return {combo for combo, cell in BOUNDARY_ALIASES.items()
            if known_red_reason(cell) is not None}


def test_the_docs_name_the_strict_xfail_cells_of_the_tree():
    strict, _ = _documented()
    assert strict == _tree_strict_cells()


def test_the_docs_name_the_known_red_cells_of_the_tree():
    _, loose = _documented()
    assert loose == _tree_known_red_cells()
