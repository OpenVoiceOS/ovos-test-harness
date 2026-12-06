#!/usr/bin/env python3
"""List the normative clauses of the specification corpus.

A clause is one sentence that holds MUST, MUST NOT, SHALL, SHALL NOT or
REQUIRED, one list item under a heading or colon intro that holds one, or one
table cell sentence. Sentences with an advisory keyword (SHOULD, MAY,
RECOMMENDED, OPTIONAL) are counted per spec. Blocks labelled Note, Informative,
Non-normative or Example are listed with `non_normative` true when they hold a
MUST-class keyword and are not counted.

    python tools/must_clauses.py [--corpus DIR] [--spec ID ...] [--pretty]
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "test" / "meta"))
import spec_corpus  # noqa: E402

TOOL_VERSION = "2.0.0"
MUST_CLASS = re.compile(r"\b(MUST NOT|SHALL NOT|MUST|SHALL|REQUIRED)\b")
ADVISORY = re.compile(r"\b(SHOULD NOT|SHOULD|RECOMMENDED|MAY|OPTIONAL)\b")
EMPHASIS = re.compile(r"\*+(MUST NOT|SHALL NOT|MUST|SHALL|REQUIRED)\*+")
BOILERPLATE = re.compile(r"RFC 2119|key words", re.IGNORECASE)
HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*$")
NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.?\s+(.*)")
LIST_ITEM = re.compile(r"(\s*)(?:[-*+]|\d+[.)])\s+")
FENCE = re.compile(r"\s*(`{3,}|~{3,})")
HRULE = re.compile(r"(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}")
TABLE_DELIMITER = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?")
SENTENCE_END = re.compile(r"[.!?:][\"'*`)\]]*$")
LABEL = re.compile(
    r"(?:\*\*)?(?:Note|Informative|Non-normative|Example)(?:\*\*)?"
    r"(?::|\.|\s\(|\s—)")
METADATA = re.compile(r"\*\*[^*]{1,60}:\*\*")
ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|etc)\.$")
ORDERED_MARKER = re.compile(r"\s*\d+")
CLOSING_MARKS = re.compile(r"([*_`\"')\]]*)\s+(\S)")


def _unwrap_quotes(lines):
    """Strip the `>` of block quotes. Mark every line of a non-normative quote."""
    out = []
    i = 0
    while i < len(lines):
        number, text = lines[i]
        if not text.lstrip().startswith(">"):
            out.append((number, text, False))
            i += 1
            continue
        end = i
        while end < len(lines) and lines[end][1].lstrip().startswith(">"):
            end += 1
        quoted = [(n, re.sub(r"^(?:\s*>)+\s?", "", t)) for n, t in lines[i:end]]
        first = next((t.strip() for _, t in quoted if t.strip()), "")
        skipped = bool(LABEL.match(first))
        out.extend((n, t, skipped) for n, t in quoted)
        i = end
    return out


def _cells(stripped):
    """Split a table row on unescaped pipes outside code spans."""
    body = stripped[1:] if stripped.startswith("|") else stripped
    body = body.rstrip()
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    cells = []
    cur = []
    in_code = False
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and body[i + 1:i + 2] == "|":
            cur.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def _joinable(block):
    """True when a paragraph may continue after a blank line."""
    if block["kind"] != "para" or block["skip"] or not block["pieces"]:
        return False
    first = block["pieces"][0][1]
    last = block["pieces"][-1][1]
    return (not METADATA.match(first) and not SENTENCE_END.search(last)
            and bool(re.search(r"\b[a-z]+$", last)))


def _blocks(lines):
    """Split the lines into headings, paragraphs, list items, table cells and breaks.

    A break is a fence, a rule or a comment. It ends a colon intro.
    """
    out = []
    cur = None
    blank = False
    fence = ""
    comment = False

    def close():
        nonlocal cur
        if cur is not None:
            out.append(cur)
        cur = None

    def brk(number):
        out.append({"kind": "break", "no": number, "end": number,
                    "skip": False, "pieces": []})

    for idx, (number, text, qskip) in enumerate(lines):
        stripped = text.strip()
        if fence:
            if set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = ""
            continue
        if comment:
            if "-->" not in text:
                continue
            comment = False
            text = stripped = text.split("-->", 1)[1].strip()
            if not stripped:
                continue
        elif stripped.startswith("<!--"):
            close()
            brk(number)
            if "-->" not in stripped:
                comment = True
                continue
            text = stripped = stripped.split("-->", 1)[1].strip()
            if not stripped:
                continue
        fenced = FENCE.match(text)
        if fenced:
            close()
            brk(number)
            fence = fenced.group(1)
            continue
        if not stripped:
            blank = True
            if cur is not None and cur["kind"] == "para" and not _joinable(cur):
                close()
            continue
        blank_before, blank = blank, False
        if HRULE.fullmatch(stripped):
            close()
            brk(number)
            continue
        title = HEADING.match(stripped)
        if title:
            close()
            out.append({"kind": "heading", "no": number, "end": number,
                        "skip": False, "pieces": [], "title": title.group(2)})
            continue
        if stripped.startswith("|"):
            close()
            if TABLE_DELIMITER.fullmatch(stripped):
                continue
            nxt = lines[idx + 1][1].strip() if idx + 1 < len(lines) else ""
            if "|" in nxt and TABLE_DELIMITER.fullmatch(nxt):
                continue
            cells = _cells(stripped)
            for col, cell in enumerate(cells):
                out.append({"kind": "cell", "no": number, "end": number,
                            "skip": qskip, "col": col, "first": cells[0],
                            "pieces": [(number, cell)]})
            continue
        item = LIST_ITEM.match(text)
        if item:
            close()
            body = text[item.end():].strip()
            cur = {"kind": "item", "no": number, "end": number,
                   "indent": len(item.group(1)),
                   "skip": qskip or bool(LABEL.match(body)),
                   "para_start": 0,
                   "pieces": [(number, body)] if body else []}
            continue
        indent = len(text) - len(text.lstrip())
        if cur is not None and cur["kind"] == "item":
            if qskip == cur["skip"] and not (blank_before and indent <= cur["indent"]):
                if blank_before:
                    cur["para_start"] = len(cur["pieces"])
                cur["pieces"].append((number, stripped))
                cur["end"] = number
                continue
            close()
        elif cur is not None and cur["kind"] == "para":
            if qskip == cur["skip"] and (not blank_before or (
                    _joinable(cur) and not LABEL.match(stripped)
                    and not METADATA.match(stripped))):
                cur["pieces"].append((number, stripped))
                cur["end"] = number
                continue
            close()
        cur = {"kind": "para", "no": number, "end": number,
               "skip": qskip or bool(LABEL.match(stripped)),
               "pieces": [(number, stripped)]}
    close()
    return out


def _cuts(text):
    """Indexes of the `.`, `!` and `?` that end a sentence in `text`.

    Code spans and parentheses hide a cut only when the unit balances them.
    """
    track_code = text.count("`") % 2 == 0
    track_depth = text.count("(") == text.count(")")
    cuts = []
    depth = 0
    in_code = False
    for i, ch in enumerate(text):
        if ch == "`" and track_code:
            in_code = not in_code
            continue
        if in_code:
            continue
        if ch == "(" and track_depth:
            depth += 1
        elif ch == ")" and track_depth:
            depth = max(depth - 1, 0)
        elif ch in ".!?" and depth == 0:
            following = CLOSING_MARKS.match(text[i + 1:])
            if not following or not _starts_sentence(following.group(2)):
                continue
            if ch == "." and (ABBREVIATION.search(text[:i + 1])
                              or ORDERED_MARKER.fullmatch(text[:i])):
                continue
            cuts.append(i + len(following.group(1)))
    return cuts


def _starts_sentence(char):
    return char.isupper() or char in "`*\\\"“(["


def _line_at(starts, offset):
    return [number for start, number in starts if start <= offset][-1]


def _sentences(pieces):
    """Yield `(line, end line, sentence)` for each sentence of one unit."""
    text = ""
    starts = []
    for number, piece in pieces:
        starts.append((len(text), number))
        text += piece + " "
    bounds = [0, *(cut + 1 for cut in _cuts(text)), len(text)]
    for begin, end in zip(bounds, bounds[1:]):
        segment = text[begin:end]
        sentence = " ".join(segment.split())
        if not sentence:
            continue
        first = begin + len(segment) - len(segment.lstrip())
        last = begin + len(segment.rstrip()) - 1
        yield _line_at(starts, first), _line_at(starts, last), sentence


def _hash(text):
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:8]


def _ends_with_colon(sentence):
    return bool(re.search(r":[*_]*$", sentence))


def _is_intro(sentence):
    """A sentence that introduces a list: it ends with a colon and holds a keyword."""
    return (_ends_with_colon(sentence) and not BOILERPLATE.search(sentence)
            and bool(MUST_CLASS.search(sentence) or ADVISORY.search(sentence)))


def _intro_of(found, indent=None):
    line, end, sentence = found
    keyword = MUST_CLASS.search(sentence)
    return {"line": line, "end": end, "sentence": sentence,
            "keyword": keyword.group(1) if keyword else None, "indent": indent}


def _plain(text):
    """The words of a heading or intro without its emphasis marks."""
    return re.sub(r"\*+([^*\n]+?)\*+", r"\1", text)


def _intro_text(sentence):
    """The intro without its colon and without bold marks around it."""
    return re.sub(r"^[*_\s]+|[:*_\s]+$", "", _plain(sentence))


class _Scanner:
    """Reads the blocks of one spec document in order and collects its clauses."""

    def __init__(self, spec_id, file_name):
        self.spec_id = spec_id
        self.file_name = file_name
        self.clauses = []
        self.advisory = 0
        self.seen = collections.Counter()
        self.section = ""
        self.heading = ""
        self.heading_must = None
        self.heading_advisory = False
        self.heading_text = ""
        self.pending = None
        self.intro = None
        self.list_mode = None
        self.top = None

    def add(self, line, end, text, keyword, skip):
        self.seen[self.section] += 1
        self.clauses.append({
            "id": f"{self.spec_id}§{self.section}#{self.seen[self.section]}",
            "spec": self.spec_id,
            "file": self.file_name,
            "line": line,
            "end_line": end,
            "section": self.section,
            "heading": self.heading,
            "keyword": keyword,
            "text": text,
            "non_normative": skip,
            "hash": _hash(text),
        })

    def flush_pending(self):
        if self.pending is not None:
            intro = self.pending
            self.pending = None
            if intro["keyword"] is None:
                self.advisory += 1
                return
            self.add(intro["line"], intro["end"],
                     EMPHASIS.sub(r"\1", intro["sentence"]),
                     intro["keyword"], False)

    def finish_top(self):
        top = self.top
        self.top = None
        if top is None:
            return
        body = EMPHASIS.sub(r"\1", " ".join(
            p for _, p in top["pieces"]))
        if BOILERPLATE.search(body):
            return
        own = MUST_CLASS.search(body)
        if self.list_mode == "check":
            if own:
                keyword = own.group(1)
            elif self.heading_must:
                keyword = self.heading_must
            else:
                self.advisory += 1
                return
            prefix = self.heading_text
        else:
            if own:
                keyword = own.group(1)
            elif top["intro_keyword"]:
                keyword = top["intro_keyword"]
            else:
                self.advisory += 1
                return
            prefix = top["intro"]
        self.add(top["line"], top["end"], f"{prefix}: {body}", keyword,
                 top["skip"])

    def heading_block(self, block):
        title = block["title"].strip()
        numbered = NUMBERED.match(title)
        if numbered:
            self.section = numbered.group(1)
            self.heading = numbered.group(2)
        else:
            self.heading = title
        must = MUST_CLASS.search(title)
        self.heading_must = must.group(1) if must else None
        self.heading_advisory = bool(ADVISORY.search(title)) and not must
        text = numbered.group(2) if numbered else title
        self.heading_text = _plain(text).rstrip(":").strip()

    def item(self, block):
        if self.list_mode == "colon" and self.intro.get("indent") is not None \
                and block["indent"] <= self.intro["indent"]:
            self.finish_top()
            self.list_mode = None
            self.intro = None
        if self.pending is not None and self.pending.get("indent") is not None \
                and block["indent"] <= self.pending["indent"]:
            self.flush_pending()
        if self.list_mode is None:
            if self.pending is not None:
                self.list_mode = "colon"
                self.intro = self.pending
                self.pending = None
            elif self.heading_must or self.heading_advisory:
                self.list_mode = "check"
            else:
                self.list_mode = "normal"
        if self.list_mode == "normal":
            self.item_unit(block)
            return
        if self.top is None or block["indent"] <= self.top["indent"]:
            self.finish_top()
            if self.list_mode == "colon":
                intro = self.intro
                self.top = {"indent": block["indent"], "line": intro["line"],
                            "intro": _intro_text(intro["sentence"]),
                            "intro_keyword": intro["keyword"], "pieces": [],
                            "skip": block["skip"], "end": block["end"]}
            else:
                self.top = {"indent": block["indent"], "line": block["no"],
                            "pieces": [], "skip": block["skip"],
                            "end": block["end"]}
        self.top["pieces"].extend(block["pieces"])
        self.top["end"] = block["end"]

    def item_unit(self, block):
        """A list item outside a checklist. Its last paragraph may introduce its children."""
        start = block["para_start"]
        head = list(_sentences(block["pieces"][:start]))
        tail = list(_sentences(block["pieces"][start:]))
        last = tail[-1] if tail else None
        if last and not block["skip"] and _is_intro(last[2]):
            self.sentences_from(head + tail[:-1], block["skip"])
            self.pending = _intro_of(last, block["indent"])
            self.list_mode = None
            return
        self.sentences_from(head + tail, block["skip"])

    def paragraph(self, block):
        found = list(_sentences(block["pieces"]))
        last = found[-1] if found else None
        if last and not block["skip"] and _is_intro(last[2]):
            self.sentences_from(found[:-1], block["skip"])
            self.pending = _intro_of(last)
            return
        self.sentences_from(found, block["skip"])

    def sentences_from(self, found, skip, prefix=None):
        for line, end, sentence in found:
            if BOILERPLATE.search(sentence):
                continue
            keyword = MUST_CLASS.search(sentence)
            if keyword:
                text = EMPHASIS.sub(r"\1", sentence)
                if prefix:
                    text = f"{prefix}: {text}"
                self.add(line, end, text, keyword.group(1), skip)
            elif ADVISORY.search(sentence) and not skip:
                self.advisory += 1

    def cell(self, block):
        prefix = block["first"] if block["col"] > 0 and block["first"] else None
        self.sentences_from(list(_sentences(block["pieces"])), block["skip"], prefix)

    def run(self, blocks):
        for block in blocks:
            if block["kind"] == "item":
                self.item(block)
                continue
            self.finish_top()
            self.list_mode = None
            self.flush_pending()
            if block["kind"] == "heading":
                self.heading_block(block)
            elif block["kind"] == "para":
                self.paragraph(block)
            elif block["kind"] == "cell":
                self.cell(block)
        self.finish_top()
        self.flush_pending()
        return self.clauses, self.advisory


def _clauses_of(path, spec_id):
    """`(clauses, advisory sentence count)` of one spec document."""
    lines = _unwrap_quotes(list(enumerate(path.read_text().split("\n"), 1)))
    scanner = _Scanner(spec_id, path.name)
    return scanner.run(_blocks(lines))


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
    advisory = {}
    for spec_id, path in sorted(selected.items(), key=lambda kv: kv[1].name):
        found, advisory[spec_id] = _clauses_of(path, spec_id)
        clauses.extend(sorted(found, key=lambda c: c["line"]))

    by_spec = {spec_id: 0 for spec_id in selected}
    flagged_by_spec = {spec_id: 0 for spec_id in selected}
    for clause in clauses:
        counter = flagged_by_spec if clause["non_normative"] else by_spec
        counter[clause["spec"]] += 1

    if args.pretty:
        print(f"{'spec':<22} {'section':<8} {'keyword':<10} text")
        for clause in clauses:
            mark = " [non-normative]" if clause["non_normative"] else ""
            print(f"{clause['spec']:<22} {clause['section']:<8} "
                  f"{clause['keyword']:<10} {clause['text'][:100]}{mark}")
        return 0
    result = {
        "corpus_commit": spec_corpus.SHA if args.corpus is None else None,
        "tool_version": TOOL_VERSION,
        "count": sum(by_spec.values()),
        "by_spec": dict(sorted(by_spec.items())),
        "flagged_by_spec": dict(sorted(flagged_by_spec.items())),
        "advisory_by_spec": dict(sorted(advisory.items())),
        "clauses": clauses,
    }
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
