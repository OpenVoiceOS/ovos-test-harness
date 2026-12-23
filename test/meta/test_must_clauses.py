"""Meta-test: tools/must_clauses.py lists the normative clauses."""
import json
import pathlib
import re
import subprocess
import sys

import pytest

from .spec_corpus import corpus_dir, specs

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "must_clauses.py"

# Update these when test/meta/architecture.sha moves or a rule changes.
EXPECTED_BY_SPEC = {
    "OVOS-AUDIO-1": 25,
    "OVOS-AUDIO-IN-1": 23,
    "OVOS-BRIDGE-1": 29,
    "OVOS-COMMON-QUERY-1": 60,
    "OVOS-CONTEXT-1": 36,
    "OVOS-CONVERSE-1": 51,
    "OVOS-FALLBACK-1": 23,
    "OVOS-GUI-1": 81,
    "OVOS-INSTALL-1": 20,
    "OVOS-INTENT-1": 40,
    "OVOS-INTENT-2": 26,
    "OVOS-INTENT-3": 30,
    "OVOS-INTENT-4": 67,
    "OVOS-MSG-1": 40,
    "OVOS-OCP-1": 51,
    "OVOS-PERSONA-1": 31,
    "OVOS-PIPELINE-1": 107,
    "OVOS-SCHEDULER-1": 55,
    "OVOS-SESSION-1": 66,
    "OVOS-SESSION-2": 30,
    "OVOS-STOP-1": 53,
    "OVOS-TOOLS-1": 8,
    "OVOS-TRANSFORM-1": 81,
}
EXPECTED_FLAGGED_BY_SPEC = {
    "OVOS-AUDIO-1": 0,
    "OVOS-AUDIO-IN-1": 0,
    "OVOS-BRIDGE-1": 0,
    "OVOS-COMMON-QUERY-1": 0,
    "OVOS-CONTEXT-1": 0,
    "OVOS-CONVERSE-1": 0,
    "OVOS-FALLBACK-1": 0,
    "OVOS-GUI-1": 0,
    "OVOS-INSTALL-1": 0,
    "OVOS-INTENT-1": 0,
    "OVOS-INTENT-2": 0,
    "OVOS-INTENT-3": 0,
    "OVOS-INTENT-4": 0,
    "OVOS-MSG-1": 0,
    "OVOS-OCP-1": 0,
    "OVOS-PERSONA-1": 0,
    "OVOS-PIPELINE-1": 0,
    "OVOS-SCHEDULER-1": 0,
    "OVOS-SESSION-1": 0,
    "OVOS-SESSION-2": 0,
    "OVOS-STOP-1": 0,
    "OVOS-TOOLS-1": 0,
    "OVOS-TRANSFORM-1": 0,
}

KEYWORD = re.compile(r"\b(MUST NOT|SHALL NOT|MUST|SHALL|REQUIRED)\b")


def _corpus(tmp_path, documents):
    """Write a corpus of `{spec_id: markdown}`; `OVOS-A-1` is `a-1.md`."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    rows = [f"| {sid} | [Doc]({sid.lower()[5:]}.md) | 1 | Draft |"
            for sid in documents]
    (corpus / "README.md").write_text("\n".join(rows) + "\n")
    for sid, text in documents.items():
        (corpus / f"{sid.lower()[5:]}.md").write_text(text)
    return corpus


def _run(corpus, *args):
    return subprocess.run(
        [sys.executable, str(TOOL), "--corpus", str(corpus), *args],
        capture_output=True, text=True)


def _tool(tmp_path, body):
    done = _run(_corpus(tmp_path, {"OVOS-A-1": body}))
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _normal(out):
    return [c for c in out["clauses"] if not c["non_normative"]]


def _texts(out):
    return [c["text"] for c in _normal(out)]


def test_rule1_only_upper_case_words_are_keywords(tmp_path):
    out = _tool(tmp_path, "The bus MUST send it. The bus must not care. "
                          "The bus should try. The bus MAY stop.\n")
    assert out["count"] == 1
    assert (out["clauses"][0]["keyword"], out["clauses"][0]["text"]) == (
        "MUST", "The bus MUST send it.")
    assert out["advisory_by_spec"] == {"OVOS-A-1": 1}


def test_rule1_must_not_is_one_clause_with_the_first_keyword(tmp_path):
    out = _tool(tmp_path,
                "The skill MUST NOT block, and it SHALL reply. "
                "The bus SHALL NOT wait, and MUSTARD is fine. "
                "The `REQUIRED` field MUST be set.\n")
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST NOT", "The skill MUST NOT block, and it SHALL reply."),
        ("SHALL NOT", "The bus SHALL NOT wait, and MUSTARD is fine."),
        ("REQUIRED", "The `REQUIRED` field MUST be set."),
    ]


def test_rule1_a_keyword_inside_a_longer_word_is_not_a_keyword(tmp_path):
    out = _tool(tmp_path, "The bus sends MUSTARD.\n")
    assert out["count"] == 0
    assert out["clauses"] == []


def test_rule2_emphasis_counts_and_is_dropped_around_the_keyword(tmp_path):
    out = _tool(tmp_path,
                "The bus **MUST** send it. A `MUST` value is kept. "
                "The *SHALL NOT* rule holds. The **MUST NOT** reply.\n")
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST", "The bus MUST send it."),
        ("MUST", "A `MUST` value is kept."),
        ("SHALL NOT", "The SHALL NOT rule holds."),
        ("MUST NOT", "The MUST NOT reply."),
    ]


def test_rule3_lines_of_a_paragraph_join_before_the_split(tmp_path):
    out = _tool(tmp_path, "The bus MUST\nsend it. The\nskill MUST NOT block.\n")
    assert [(c["line"], c["text"]) for c in _normal(out)] == [
        (1, "The bus MUST send it."),
        (2, "The skill MUST NOT block."),
    ]


def test_rule3_no_cut_inside_code_brackets_abbreviations_or_ordered_markers(
        tmp_path):
    body = ("The `x. Y` value MUST hold.\n\n"
            "The field (see a. B) MUST hold.\n\n"
            "Use tools, e.g. The Bus, and it MUST stop.\n\n"
            "Tools, etc. The bus MUST send.\n\n"
            "Use i.e. The bus MUST send.\n\n"
            "- 1. The bus MUST send.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "The `x. Y` value MUST hold.",
        "The field (see a. B) MUST hold.",
        "Use tools, e.g. The Bus, and it MUST stop.",
        "Tools, etc. The bus MUST send.",
        "Use i.e. The bus MUST send.",
        "1. The bus MUST send.",
    ]


def test_rule3_a_period_after_a_section_reference_or_number_ends_a_sentence(
        tmp_path):
    body = ("See §4.1. The bus MUST send.\n\n"
            "The plugin proceeds to step 2. The plugin MUST return it.\n\n"
            "The rule is in §4.3. The bus MUST NOT wait.\n")
    out = _tool(tmp_path, body)
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST", "The bus MUST send."),
        ("MUST", "The plugin MUST return it."),
        ("MUST NOT", "The bus MUST NOT wait."),
    ]


def test_rule3_a_paragraph_without_a_closing_mark_continues_after_a_blank_line(
        tmp_path):
    body = ("The bus MUST forward as\n\n`ovos.x` is used.\n\n"
            "---\n\n"
            "The bus MUST send.\n\n"
            "The bus MUST stop.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "The bus MUST forward as `ovos.x` is used.",
        "The bus MUST send.",
        "The bus MUST stop.",
    ]


def test_rule4_non_normative_blocks_and_code_are_skipped(tmp_path):
    body = ("```\nThe fence MUST NOT count.\n```\n\n"
            "<!-- The comment MUST NOT count. -->\n\n"
            "> **Note (non-normative):** The note MUST NOT count.\n\n"
            "**Example:** The example MUST NOT count.\n\n"
            "> The quoted rule MUST hold.\n\n"
            "- The item MUST count.\n\n"
            "| Cell | The cell MUST count. |\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "The quoted rule MUST hold.",
        "The item MUST count.",
        "Cell: The cell MUST count.",
    ]
    assert [c["text"] for c in out["clauses"] if c["non_normative"]] == [
        "**Note (non-normative):** The note MUST NOT count.",
        "**Example:** The example MUST NOT count.",
    ]


def test_rule5_section_and_heading_come_from_the_nearest_heading(tmp_path):
    body = ("# Title Here\n\nIntro MUST hold.\n\n"
            "## 4. Four\n\nUnder four MUST hold.\n\n"
            "### 4.1 Sub Title\n\nUnder four one MUST hold.\n\n"
            "## Appendix\n\nPlain MUST hold.\n")
    out = _tool(tmp_path, body)
    assert [(c["section"], c["heading"], c["text"]) for c in _normal(out)] == [
        ("", "Title Here", "Intro MUST hold."),
        ("4", "Four", "Under four MUST hold."),
        ("4.1", "Sub Title", "Under four one MUST hold."),
        ("4.1", "Appendix", "Plain MUST hold."),
    ]


def test_rule6_ids_count_per_section_in_file_order(tmp_path):
    body = ("## 4. Four\n\nOne MUST hold. Two MUST hold.\n\n"
            "### 4.1 Sub\n\nThree MUST hold.\n\n"
            "## 5. Five\n\nFour MUST hold.\n")
    out = _tool(tmp_path, body)
    ids = [c["id"] for c in out["clauses"]]
    assert ids == ["OVOS-A-1§4#1", "OVOS-A-1§4#2", "OVOS-A-1§4.1#1",
                   "OVOS-A-1§5#1"]
    assert len(set(ids)) == len(ids)


def test_rule7_advisory_sentences_are_counted_not_listed(tmp_path):
    out = _tool(tmp_path,
                "The bus SHOULD wait. The bus MAY stop. It is RECOMMENDED. "
                "It is OPTIONAL. The bus MUST send. "
                "The bus SHOULD NOT and MUST send.\n")
    assert [c["keyword"] for c in _normal(out)] == ["MUST", "MUST"]
    assert out["advisory_by_spec"] == {"OVOS-A-1": 4}


def test_rule8_output_is_deterministic_and_ordered_by_file_then_line(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-B-1": "Line one MUST hold.\n\n"
                                            "Line two MUST hold.\n",
                                "OVOS-A-1": "Alpha MUST hold.\n"})
    first = _run(corpus)
    assert first.returncode == 0, first.stderr
    assert _run(corpus).stdout == first.stdout
    out = json.loads(first.stdout)
    assert [(c["spec"], c["line"]) for c in out["clauses"]] == [
        ("OVOS-A-1", 1), ("OVOS-B-1", 1), ("OVOS-B-1", 3)]
    assert out["by_spec"] == {"OVOS-A-1": 1, "OVOS-B-1": 2}


def test_spec_filter_and_pretty_table(tmp_path):
    corpus = _corpus(tmp_path, {"OVOS-A-1": "Alpha MUST hold.\n",
                                "OVOS-B-1": "Beta SHALL NOT pass.\n"})
    done = _run(corpus, "--spec", "OVOS-B-1")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["by_spec"] == {"OVOS-B-1": 1}
    done = _run(corpus, "--spec", "OVOS-B-1", "--pretty")
    assert done.stdout.splitlines()[1].split() == [
        "OVOS-B-1", "SHALL", "NOT", "Beta", "SHALL", "NOT", "pass."]


def test_no_spec_file_is_an_error(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    done = _run(empty)
    assert done.returncode == 1
    assert "no spec file" in done.stderr


# --- item 1: headings and colon intros that hold a checklist --------------

def test_checklist_heading_gives_one_clause_per_top_level_item(tmp_path):
    body = ("## 7. Conformance\n\n"
            "### A bridge **MUST**:\n\n"
            "- stamp the source;\n"
            "- keep the session;\n"
            "- drop a reply; it MUST NOT log.\n")
    out = _tool(tmp_path, body)
    assert [(c["line"], c["end_line"], c["section"], c["keyword"], c["text"])
            for c in _normal(out)] == [
        (5, 5, "7", "MUST", "A bridge MUST: stamp the source;"),
        (6, 6, "7", "MUST", "A bridge MUST: keep the session;"),
        (7, 7, "7", "MUST NOT", "A bridge MUST: drop a reply; it MUST NOT log."),
    ]


def test_checklist_child_items_join_their_parent(tmp_path):
    body = ("### A bridge **MUST**:\n\n"
            "- send the frame\n"
            "  - with the site id;\n"
            "- keep the session.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "A bridge MUST: send the frame with the site id;",
        "A bridge MUST: keep the session.",
    ]


def test_advisory_heading_counts_its_items_and_gives_no_clause(tmp_path):
    out = _tool(tmp_path, "### A bridge **SHOULD**:\n\n- log it.\n- keep it.\n")
    assert out["count"] == 0
    assert out["advisory_by_spec"] == {"OVOS-A-1": 2}


def test_colon_sentence_before_a_list_gives_one_clause_per_item(tmp_path):
    body = ("The stop handler MUST:\n\n"
            "- return the match;\n"
            "- log the stop.\n")
    out = _tool(tmp_path, body)
    assert [(c["line"], c["keyword"], c["text"]) for c in _normal(out)] == [
        (1, "MUST", "The stop handler MUST: return the match;"),
        (1, "MUST", "The stop handler MUST: log the stop."),
    ]


def test_colon_sentence_without_a_list_stays_one_clause(tmp_path):
    out = _tool(tmp_path, "The stop handler MUST:\n\nThe bus MUST send.\n")
    assert _texts(out) == ["The stop handler MUST:", "The bus MUST send."]


def test_list_item_that_ends_in_a_colon_introduces_its_children(tmp_path):
    out = _tool(tmp_path, "- The bus MUST:\n  - send a;\n  - send b.\n")
    assert _texts(out) == ["The bus MUST: send a;", "The bus MUST: send b."]


# --- item 2: skipped blocks ---------------------------------------------

@pytest.mark.parametrize("lead", [
    "**Note:** The note MUST NOT count.",
    "**Note (non-normative):** The note MUST NOT count.",
    "**Note — hub-side stack.** The note MUST NOT count.",
    "**Informative — mutations.** The note MUST NOT count.",
    "Informative: The note MUST NOT count.",
    "**Non-normative.** The note MUST NOT count.",
    "Example: The note MUST NOT count.",
    "**Example.** The note MUST NOT count.",
    "Note: The note MUST NOT count.",
])
def test_rule2_each_whole_label_skips_its_block(tmp_path, lead):
    out = _tool(tmp_path, lead + "\n\nThe bus MUST send.\n")
    assert _texts(out) == ["The bus MUST send."]
    assert out["flagged_by_spec"] == {"OVOS-A-1": 1}
    flagged = [c for c in out["clauses"] if c["non_normative"]]
    assert len(flagged) == 1
    assert flagged[0]["text"].endswith("The note MUST NOT count.")


def test_rule2_a_bare_prefix_is_not_a_label(tmp_path):
    body = ("**Notes for implementers.** The skill MUST NOT block.\n\n"
            "**Example-based engines** MUST train.\n\n"
            "**Informative references** MUST be listed.\n\n"
            "Note that the bus MUST stop.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "The skill MUST NOT block.",
        "**Example-based engines** MUST train.",
        "**Informative references** MUST be listed.",
        "Note that the bus MUST stop.",
    ]
    assert out["flagged_by_spec"] == {"OVOS-A-1": 0}


def test_rule2_a_skipped_block_without_a_keyword_is_dropped(tmp_path):
    out = _tool(tmp_path, "**Note:** no keyword here.\n\nThe bus MUST send.\n")
    assert out["clauses"][0]["non_normative"] is False
    assert out["flagged_by_spec"] == {"OVOS-A-1": 0}


# --- item 4: sentence start ---------------------------------------------

def test_rule4_a_backtick_starts_the_next_sentence(tmp_path):
    out = _tool(tmp_path, "The bus MUST send. `ovos.x` MUST NOT be dropped.\n")
    assert _texts(out) == ["The bus MUST send.",
                           "`ovos.x` MUST NOT be dropped."]


def test_rule4_a_quote_mark_starts_the_next_sentence(tmp_path):
    out = _tool(tmp_path, 'The bus MUST send. "x" MUST hold.\n')
    assert _texts(out) == ["The bus MUST send.", '"x" MUST hold.']


# --- item 5: boilerplate ------------------------------------------------

def test_rule5_the_key_word_sentence_is_dropped(tmp_path):
    body = ("The key words MUST, MUST NOT, SHOULD and MAY are used as in "
            "RFC 2119.\n\nThe bus MUST send.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == ["The bus MUST send."]
    assert out["advisory_by_spec"] == {"OVOS-A-1": 0}


# --- item 6: blank-line join --------------------------------------------

def test_rule6_a_note_does_not_join_the_next_paragraph(tmp_path):
    out = _tool(tmp_path,
                "**Note:** see the table below\n\nThe bus MUST send it.\n")
    assert _texts(out) == ["The bus MUST send it."]


def test_rule6_an_example_does_not_join_the_next_paragraph(tmp_path):
    out = _tool(tmp_path,
                "Example: a payload\n\n"
                "The bus MUST send it. The skill MUST NOT block.\n")
    assert _texts(out) == ["The bus MUST send it.",
                           "The skill MUST NOT block."]


def test_rule6_a_metadata_line_does_not_join_the_next_paragraph(tmp_path):
    out = _tool(tmp_path,
                "**Spec ID:** OVOS-A-1 · **Status:** Draft\n\n"
                "The bus MUST send it.\n")
    assert _texts(out) == ["The bus MUST send it."]


def test_rule6_a_lower_case_end_joins_the_next_paragraph(tmp_path):
    out = _tool(tmp_path,
                "The player MUST forward the verbs as\n\n"
                "`ovos.common_play` is used.\n")
    assert _texts(out) == [
        "The player MUST forward the verbs as `ovos.common_play` is used."]


def test_rule6_a_capital_end_does_not_join(tmp_path):
    body = ("The orchestrator composes the rule and **MUST NOT** compose "
            "it earlier. The\n\n"
            "**post-match window** is where it sits.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "The orchestrator composes the rule and MUST NOT compose it earlier."]


# --- item 7: table cells --------------------------------------------------

def test_rule7_a_cell_clause_takes_the_first_cell_as_prefix(tmp_path):
    body = ("| Field | REQUIRED | Meaning |\n"
            "|---|---|---|\n"
            "| `skill_id` | string | MUST equal `context.skill_id` of this "
            "Message. |\n"
            "| `b` | no | Matches `x|y` and MUST hold. |\n"
            "| The first MUST hold. | no | Other. |\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "`skill_id`: MUST equal `context.skill_id` of this Message.",
        "`b`: Matches `x|y` and MUST hold.",
        "The first MUST hold.",
    ]


# --- item 8: section of an unnumbered heading ---------------------------

def test_rule8_an_unnumbered_heading_keeps_the_last_section_number(tmp_path):
    body = ("Intro MUST hold.\n\n"
            "## 4. Four\n\nUnder MUST hold.\n\n"
            "### Unnumbered\n\nChild MUST hold.\n\n"
            "## 5. Five\n\nLast MUST hold.\n")
    out = _tool(tmp_path, body)
    assert [(c["section"], c["heading"], c["text"]) for c in _normal(out)] == [
        ("", "", "Intro MUST hold."),
        ("4", "Four", "Under MUST hold."),
        ("4", "Unnumbered", "Child MUST hold."),
        ("5", "Five", "Last MUST hold."),
    ]


# --- item 9: hash --------------------------------------------------------

def test_rule9_hash_is_the_digest_of_the_lower_cased_text(tmp_path):
    out = _tool(tmp_path, "The bus MUST send it.\n")
    assert out["clauses"][0]["hash"] == "8110447d"
    second = tmp_path / "second"
    second.mkdir()
    out = _tool(second, "The  bus MUST send it.\n")
    assert out["clauses"][0]["hash"] == "8110447d"


# --- item 10: the real corpus -------------------------------------------

def _recall_gaps(corpus, out):
    """Keyword lines that no clause span and no checklist heading covers."""
    row = re.compile(r"^\|\s*(OVOS-[A-Z0-9-]+)\s*\|\s*\[[^\]]+\]\(([a-z0-9-]+\.md)\)",
                     re.M)
    spans = {}
    for clause in out["clauses"]:
        spans.setdefault(clause["file"], []).append(
            (clause["line"], clause["end_line"]))
    gaps = []
    for _, name in row.findall((corpus / "README.md").read_text()):
        lines = (corpus / name).read_text().split("\n")
        fence = None
        for number, raw in enumerate(lines, 1):
            stripped = raw.strip()
            fenced = re.match(r"(`{3,}|~{3,})", stripped)
            if fence:
                if fenced and set(stripped) == {fence[0]}:
                    fence = None
                continue
            if fenced:
                fence = fenced.group(1)
                continue
            if not KEYWORD.search(raw) or re.search(r"RFC 2119|key words", raw, re.I):
                continue
            if raw.lstrip().startswith("#"):
                following = next((k + 1 for k in range(number, len(lines))
                                  if lines[k].startswith("#")), len(lines) + 1)
                if any(number < a < following for a, _ in spans.get(name, [])):
                    continue
            if any(a <= number <= b for a, b in spans.get(name, [])):
                continue
            gaps.append(f"{name}:{number}")
    return gaps


def test_real_corpus_is_consistent():
    done = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    clauses = out["clauses"]
    normal = _normal(out)
    assert out["count"] == len(normal) == sum(out["by_spec"].values())
    assert sum(out["flagged_by_spec"].values()) == len(clauses) - len(normal)
    ids = [c["id"] for c in clauses]
    assert len(ids) == len(set(ids))
    assert set(out["by_spec"]) == set(specs())
    assert set(out["flagged_by_spec"]) == set(specs())
    assert set(out["advisory_by_spec"]) == set(specs())
    for c in clauses:
        assert c["spec"] in specs()
        assert 0 < len(c["text"]) <= 1500
        assert "```" not in c["text"]
    assert out["by_spec"] == EXPECTED_BY_SPEC
    assert out["flagged_by_spec"] == EXPECTED_FLAGGED_BY_SPEC


def test_real_corpus_recall_has_no_gap():
    done = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stderr
    gaps = _recall_gaps(corpus_dir(), json.loads(done.stdout))
    assert gaps == []


# --- rework 2: intros, list rows and fence/comment edge cases --------------

def test_a_paragraph_intro_wins_over_the_heading(tmp_path):
    body = ("### A producer MUST:\n\n"
            "- set one;\n"
            "- set two.\n\n"
            "A producer **MUST NOT**:\n\n"
            "- emit null.\n\n"
            "A producer **SHOULD**:\n\n"
            "- send it.\n"
            "- send it too, it MUST hold.\n")
    out = _tool(tmp_path, body)
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST", "A producer MUST: set one;"),
        ("MUST", "A producer MUST: set two."),
        ("MUST NOT", "A producer MUST NOT: emit null."),
        ("MUST", "A producer SHOULD: send it too, it MUST hold."),
    ]
    assert out["advisory_by_spec"] == {"OVOS-A-1": 1}


def test_a_heading_applies_again_after_the_intro_list_ends(tmp_path):
    body = ("### A producer MUST:\n\n"
            "A producer **SHOULD**:\n\n"
            "- send it.\n\n"
            "Plain paragraph.\n\n"
            "- set one.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == ["A producer MUST: set one."]
    assert out["advisory_by_spec"] == {"OVOS-A-1": 1}


def test_a_bold_colon_intro_is_an_intro(tmp_path):
    body = ("**Before the match round, the orchestrator MUST:**\n\n"
            "- remove the entry;\n"
            "- keep the entry.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "Before the match round, the orchestrator MUST: remove the entry;",
        "Before the match round, the orchestrator MUST: keep the entry.",
    ]


def test_the_last_paragraph_of_a_list_item_introduces_its_nested_list(tmp_path):
    body = ("- Lead text for the item.\n\n"
            "  Consumers MUST resolve recency as follows:\n\n"
            "  1. first item here;\n"
            "  2. second item here.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == [
        "Consumers MUST resolve recency as follows: first item here;",
        "Consumers MUST resolve recency as follows: second item here.",
    ]


def test_an_escaped_asterisk_starts_a_sentence(tmp_path):
    out = _tool(tmp_path,
                "Exactly one of `uri` MUST be present. \\* `mime` is REQUIRED.\n")
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST", "Exactly one of `uri` MUST be present."),
        ("REQUIRED", "\\* `mime` is REQUIRED."),
    ]


def test_a_numbered_heading_keeps_its_number_out_of_the_prefix(tmp_path):
    out = _tool(tmp_path, "### 8.1 A conforming producer MUST:\n\n- set it.\n")
    assert [(c["section"], c["text"]) for c in _normal(out)] == [
        ("8.1", "A conforming producer MUST: set it.")]


def test_an_item_row_keeps_its_own_first_keyword(tmp_path):
    body = ("A plugin MUST return:\n\n"
            "- lang: the value MUST NOT be derived. It also MUST match.\n"
            "- plain item.\n")
    out = _tool(tmp_path, body)
    assert [(c["keyword"], c["text"]) for c in _normal(out)] == [
        ("MUST NOT", "A plugin MUST return: lang: the value MUST NOT be derived. "
                     "It also MUST match."),
        ("MUST", "A plugin MUST return: plain item."),
    ]


def test_a_block_quote_with_a_note_label_is_flagged_not_counted(tmp_path):
    body = ("> **Note:** The quoted note MUST NOT count.\n"
            "> More note MUST count.\n\n"
            "The bus MUST send.\n")
    out = _tool(tmp_path, body)
    assert _texts(out) == ["The bus MUST send."]
    assert [c["text"] for c in out["clauses"] if c["non_normative"]] == [
        "**Note:** The quoted note MUST NOT count.",
        "More note MUST count.",
    ]
    assert out["flagged_by_spec"] == {"OVOS-A-1": 2}


def test_a_multi_line_html_comment_hides_its_sentences(tmp_path):
    body = ("<!-- start\nThe hidden MUST NOT count.\n"
            "more MUST count.\nend -->\n\nThe bus MUST send.\n")
    assert _texts(_tool(tmp_path, body)) == ["The bus MUST send."]


def test_text_after_a_comment_close_on_the_same_line_is_kept(tmp_path):
    assert _texts(_tool(tmp_path, "<!-- note --> The bus MUST send.\n")) == [
        "The bus MUST send."]


def test_a_tilde_fence_hides_its_lines(tmp_path):
    body = "~~~\nThe fence MUST NOT count.\n~~~\n\nThe bus MUST send.\n"
    assert _texts(_tool(tmp_path, body)) == ["The bus MUST send."]


def test_a_longer_fence_keeps_a_shorter_fence_line_inside(tmp_path):
    body = ("````\n```\nThe inner MUST NOT count.\n```\n````\n\n"
            "The bus MUST send.\n")
    assert _texts(_tool(tmp_path, body)) == ["The bus MUST send."]


def test_an_advisory_sentence_is_counted_once(tmp_path):
    out = _tool(tmp_path, "The bus SHOULD and MAY wait. The bus MAY stop.\n")
    assert out["count"] == 0
    assert out["advisory_by_spec"] == {"OVOS-A-1": 2}


def test_an_escaped_pipe_is_part_of_the_cell(tmp_path):
    body = "| `a` | no | Escaped \\| pipe MUST hold. |\n"
    assert _texts(_tool(tmp_path, body)) == [
        "`a`: Escaped | pipe MUST hold."]


def test_output_is_ordered_by_file_name_then_line(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "README.md").write_text(
        "| OVOS-Z-1 | [Doc](a-1.md) | 1 | Draft |\n"
        "| OVOS-A-1 | [Doc](z-1.md) | 1 | Draft |\n")
    (corpus / "a-1.md").write_text("Alpha MUST hold.\n")
    (corpus / "z-1.md").write_text("Zeta MUST hold.\n")
    done = _run(corpus)
    assert done.returncode == 0, done.stderr
    assert [c["spec"] for c in json.loads(done.stdout)["clauses"]] == [
        "OVOS-Z-1", "OVOS-A-1"]
