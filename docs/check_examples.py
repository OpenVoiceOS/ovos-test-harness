"""Compare the tables and names in the docs pages with the sources they mirror.

Reads text files only and imports no part of the stack. Exits 1 on a difference.
"""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFORMANCE = ROOT / "test" / "conformance"

failures = []


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def compare(label, documented, code):
    print(f"{label}: {len(documented)} in docs, {len(code)} in code")
    if documented != code:
        failures.append(f"{label}: only in docs {sorted(documented - code)}, "
                        f"only in code {sorted(code - documented)}")


def table(text, first_header):
    """Body rows of the first table whose first header cell is ``first_header``."""
    rows, state = [], "seek"
    for line in text.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if state == "seek" and line.startswith("|") and cells[0] == first_header:
            state = "rule"
        elif state == "rule":
            state = "body"
        elif state == "body":
            if not line.startswith("|"):
                break
            rows.append(cells)
    return rows


def ticked(text):
    return re.findall(r"`([^`]+)`", text)


# how-it-works.md: the requirements table
names = set()
for line in read("requirements.txt").split("\n"):
    line = line.split("#", 1)[0].strip()
    if not line:
        continue
    if line.startswith("git+"):
        names.add(line.rsplit("/", 1)[-1].split("@")[0].removesuffix(".git"))
    else:
        names.add(re.split(r"[<>=!~\[; ]", line)[0])
compare("requirements", {ticked(r[0])[0] for r in table(read("docs/how-it-works.md"), "Requirement")}, names)

# coverage.md, README.md, index.md: suites and spec counts
coverage = read("docs/coverage.md")
matrix = table(coverage, "Architecture spec")
matrix_suites = {name for row in matrix for name in ticked(row[2])}
suites = {p.name for p in CONFORMANCE.glob("test_*.py") if p.name != "test__conformance_helpers.py"}
named = set(re.findall(r"test_\w+\.py", coverage)) & suites
compare("conformance suite files", named, suites)
print(f"matrix suites: {len(matrix_suites)}, {len(matrix_suites & suites)} exist")
if matrix_suites - suites:
    failures.append(f"the matrix names missing suites {sorted(matrix_suites - suites)}")
with_suite = sum(1 for row in matrix if ticked(row[2]))
for page, pattern in (("README.md", rf"{len(matrix)} specs\. {with_suite} of them"),
                      ("docs/coverage.md", rf"{len(matrix)} specs\. {with_suite} of them"),
                      ("docs/index.md", rf"{with_suite} of the {len(matrix)} specs")):
    found = re.search(pattern, read(page)) is not None
    print(f"spec counts in {page}: {with_suite} of {len(matrix)}, found={found}")
    if not found:
        failures.append(f"{page} does not state {with_suite} of {len(matrix)} specs")

# every test class that the pages name exists, and every xfail class is named
classes, xfail_classes = set(), set()
for path in (ROOT / "test").rglob("test_*.py"):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        classes.add(node.name)
        decorators = list(node.decorator_list)
        for item in node.body:
            decorators += getattr(item, "decorator_list", [])
        if path.parent == CONFORMANCE and any(
                isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "xfail"
                for d in decorators):
            xfail_classes.add(node.name)
for page in ("docs/coverage.md", "docs/known-gaps.md"):
    text = read(page)
    named = set(re.findall(r"\b(Test[A-Z]\w+)", text))
    print(f"test classes named in {page}: {len(named)}")
    if named - classes:
        failures.append(f"{page} names unknown classes {sorted(named - classes)}")
    missing = xfail_classes - named
    print(f"classes with an xfail named in {page}: "
          f"{len(xfail_classes) - len(missing)} of {len(xfail_classes)}")
    if missing:
        failures.append(f"{page} omits xfail classes {sorted(missing)}")

# writing-conformance-tests.md: the helper table
helpers = ast.parse(read("test/conformance/_conformance.py"))
defined = {n.name for n in helpers.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
for node in helpers.body:
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        defined |= {t.id for t in targets if isinstance(t, ast.Name)}
documented = {ticked(r[0])[0] for r in table(read("docs/writing-conformance-tests.md"), "Helper")}
print(f"helpers: {len(documented)} in docs, {len(documented & defined)} defined")
if documented - defined:
    failures.append(f"unknown helpers {sorted(documented - defined)}")

# ci.md: cells, environment variables, channels
ci = read("docs/ci.md")
workflow = read(".github/workflows/backcompat_matrix.yml")
cells = set(re.findall(r'"combo": "([^"]+)"', workflow))
compare("matrix cells", {n for r in table(ci, "Cells") for n in ticked(r[1])}, cells)

run_step = read(".github/workflows/integration.yml").split("name: Run conformance suite")[1]
env = set(re.findall(r"^          ([A-Z][A-Z0-9_]+):", run_step, re.M))
compare("integration variables",
        {ticked(r[0])[0].split("=")[0] for r in table(ci, "Variable")
         if not ticked(r[0])[0].startswith("BACKCOMPAT_SKILL")}, env)

channels = re.search(r"channel: \[([^\]]+)\]", read(".github/workflows/channel_compat.yml"))
compare("channels", set(ticked(re.search(r"A channel is [^\n]*", ci).group(0))),
        {c.strip() for c in channels.group(1).split(",")})

# matrix-design.md: the old-vintage pins
script = read("test/backcompat/build_venvs.sh")
for row in table(read("docs/matrix-design.md"), "Venv"):
    venv = ticked(row[0])[0]
    line = re.search(rf"^wants {venv} +&& mkvenv {venv} (.*)$", script, re.M).group(1)
    compare(f"pins of {venv}", set(ticked(row[1])),
            {p for p in re.findall(r'"([^"]+)"', line) if "==" in p})

# AGENTS.md: the map table
paths = [p for r in table(read("AGENTS.md"), "Path") for p in ticked(r[0]) if "*" not in p]
missing = [p for p in paths if "/" in p or "." in p if not (ROOT / p).exists()]
print(f"AGENTS.md paths: {len(paths)} named, {len(missing)} missing")
if missing:
    failures.append(f"AGENTS.md names missing paths {missing}")

for failure in failures:
    print("FAIL:", failure)
sys.exit(1 if failures else 0)
