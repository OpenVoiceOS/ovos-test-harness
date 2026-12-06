#!/usr/bin/env python3
"""List the normative clauses of the specification corpus.

A clause is one sentence that holds MUST, MUST NOT, SHALL, SHALL NOT or
REQUIRED. Sentences with an advisory keyword (SHOULD, MAY, RECOMMENDED,
OPTIONAL) are counted per spec. Code fences, HTML comments and blocks labelled
Note, Informative, Example or Non-normative are skipped.

    python tools/must_clauses.py [--corpus DIR] [--spec ID ...] [--pretty]
"""
import argparse
import collections
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "test" / "meta"))
import spec_corpus  # noqa: E402

TOOL_VERSION = "1.0.0"
MUST_CLASS = re.compile(r"\b(MUST NOT|SHALL NOT|MUST|SHALL|REQUIRED)\b")
ADVISORY = re.compile(r"\b(SHOULD NOT|SHOULD|RECOMMENDED|MAY|OPTIONAL)\b")
EMPHASIS = re.compile(r"\*+(MUST NOT|SHALL NOT|MUST|SHALL|REQUIRED)\*+")
HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*$")
NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.?\s+(.*)")
LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
FENCE = re.compile(r"\s*(`{3,}|~{3,})")
TABLE_RULE = re.compile(r":?-+:?")
SENTENCE_END = re.compile(r"[.!?:][\"'*`)\]]*$")
HRULE = re.compile(r"(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}")
NON_NORMATIVE = re.compile(
    r"(?:\*\*(?:Note|Informative|Example|Non-normative)"
    r"|(?:Note|Example)\s*[:(])")
# A period that ends an abbreviation, a section reference or a number.
NOT_A_SENTENCE_END = re.compile(
    r"(?:\be\.g|\bi\.e|\betc|§[\d.]*\d|(?<![\w.])\d+)\.$")


def _unwrap_quotes(lines):
    """Strip the `>` of block quotes. Blank the non-normative ones."""
    out = []
    i = 0
    while i < len(lines):
        number, text = lines[i]
        if not text.lstrip().startswith(">"):
            out.append((number, text))
            i += 1
            continue
        end = i
        while end < len(lines) and lines[end][1].lstrip().startswith(">"):
            end += 1
        quoted = [(n, re.sub(r"^\s*>\s?", "", t)) for n, t in lines[i:end]]
        first = next((t.strip() for _, t in quoted if t.strip()), "")
        if NON_NORMATIVE.match(first):
            quoted = [(n, "") for n, _ in quoted]
        out.extend(quoted)
        i = end
    return out


def _units(lines):
    """Yield `(section, heading, pieces)` for each paragraph, item or cell.

    `pieces` holds one `(line number, text)` for each source line of the unit.
    """
    section = heading = ""
    fence = ""
    in_comment = False
    unit = None
    found = []

    def close():
        nonlocal unit
        if unit and not unit["skip"]:
            found.append((unit["at"][0], unit["at"][1], unit["pieces"]))
        unit = None

    for number, text in lines:
        stripped = text.strip()
        if fence:
            if set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = ""
            continue
        if in_comment:
            in_comment = "-->" not in text
            continue
        if stripped.startswith("<!--"):
            close()
            in_comment = "-->" not in stripped
            continue
        fenced = FENCE.match(text)
        if fenced:
            close()
            fence = fenced.group(1)
            continue
        if not stripped:
            # An unfinished paragraph may continue after a blank line.
            if unit is None or unit["list"] or not unit["pieces"] or (
                    SENTENCE_END.search(unit["pieces"][-1][1])):
                close()
            continue
        if HRULE.fullmatch(stripped):
            close()
            continue
        if stripped.startswith("|"):
            close()
            for cell in stripped.strip("|").split("|"):
                cell = cell.strip()
                if cell and not TABLE_RULE.fullmatch(cell):
                    found.append((section, heading, [(number, cell)]))
            continue
        title_match = HEADING.match(stripped)
        if title_match:
            close()
            title = title_match.group(2)
            numbered = NUMBERED.match(title)
            if numbered:
                section, heading = numbered.group(1), numbered.group(2)
            else:
                section, heading = "", title
            continue
        item = LIST_ITEM.match(text)
        if item or unit is None:
            close()
            body = text[item.end():].strip() if item else stripped
            unit = {"at": (section, heading), "pieces": [], "list": bool(item),
                    "skip": bool(NON_NORMATIVE.match(body))}
        else:
            body = stripped
        if body:
            unit["pieces"].append((number, body))
    close()
    return found


def _cuts(text):
    """Indexes of the `.`, `!` and `?` that end a sentence in `text`."""
    cuts = []
    depth = 0
    in_code = False
    for i, ch in enumerate(text):
        if ch == "`":
            in_code = not in_code
        elif in_code:
            continue
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif ch in ".!?" and depth == 0:
            following = re.match(r"\s+(\S)", text[i + 1:])
            if following and following.group(1).isupper() and not (
                    ch == "." and NOT_A_SENTENCE_END.search(text[:i + 1])):
                cuts.append(i)
    return cuts


def _sentences(pieces):
    """Yield `(line number, sentence)` for each sentence of one unit."""
    text = ""
    starts = []
    for number, piece in pieces:
        starts.append((len(text), number))
        text += piece + " "
    bounds = [0, *(cut + 1 for cut in _cuts(text)), len(text)]
    for begin, end in zip(bounds, bounds[1:]):
        segment = text[begin:end]
        sentence = " ".join(segment.split())
        if sentence:
            first = begin + len(segment) - len(segment.lstrip())
            line = [number for offset, number in starts if offset <= first][-1]
            yield line, sentence


def _clauses_of(path, spec_id):
    """`(clauses, advisory sentence count)` of one spec document."""
    lines = _unwrap_quotes(list(enumerate(path.read_text().split("\n"), 1)))
    clauses = []
    advisory = 0
    seen = collections.Counter()
    for section, heading, pieces in _units(lines):
        for line, sentence in _sentences(pieces):
            keyword = MUST_CLASS.search(sentence)
            if keyword:
                seen[section] += 1
                clauses.append({
                    "id": f"{spec_id}§{section}#{seen[section]}",
                    "spec": spec_id,
                    "file": path.name,
                    "line": line,
                    "section": section,
                    "heading": heading,
                    "keyword": keyword.group(1),
                    "text": EMPHASIS.sub(r"\1", sentence),
                })
            elif ADVISORY.search(sentence):
                advisory += 1
    return clauses, advisory


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--corpus", type=pathlib.Path,
                        help="corpus directory (default: the pinned checkout)")
    parser.add_argument("--spec", action="append", default=[],
                        help="only this spec id (repeatable)")
    parser.add_argument("--pretty", action="store_true",
                        help="print a table instead of JSON")
    args = parser.parse_args()

    root = args.corpus or spec_corpus.corpus_dir()
    try:
        index = spec_corpus.specs(root)
    except OSError:
        index = {}
    if not index or not all(path.is_file() for path in index.values()):
        print(f"no spec file in {root}", file=sys.stderr)
        return 1
    unknown = sorted(set(args.spec) - set(index))
    if unknown:
        print("unknown spec id: " + ", ".join(unknown), file=sys.stderr)
        return 1

    selected = {spec_id: path for spec_id, path in index.items()
                if not args.spec or spec_id in args.spec}
    clauses = []
    by_spec = {}
    advisory = {}
    for spec_id, path in sorted(selected.items(), key=lambda kv: kv[1].name):
        found, advisory[spec_id] = _clauses_of(path, spec_id)
        by_spec[spec_id] = len(found)
        clauses.extend(found)

    if args.pretty:
        print(f"{'spec':<22} {'section':<8} {'keyword':<10} text")
        for clause in clauses:
            print(f"{clause['spec']:<22} {clause['section']:<8} "
                  f"{clause['keyword']:<10} {clause['text'][:100]}")
        return 0
    result = {
        "corpus_commit": spec_corpus.SHA if args.corpus is None else None,
        "tool_version": TOOL_VERSION,
        "count": len(clauses),
        "by_spec": dict(sorted(by_spec.items())),
        "advisory_by_spec": dict(sorted(advisory.items())),
        "clauses": clauses,
    }
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
