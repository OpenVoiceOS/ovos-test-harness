"""Meta-test: tools/must_clauses.py lists the normative clauses."""
import json
import pathlib
import subprocess
import sys

from .spec_corpus import specs

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "tools" / "must_clauses.py"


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
    assert [(c["keyword"], c["text"]) for c in out["clauses"]] == [
        ("MUST NOT", "The skill MUST NOT block, and it SHALL reply."),
        ("SHALL NOT", "The bus SHALL NOT wait, and MUSTARD is fine."),
        ("REQUIRED", "The `REQUIRED` field MUST be set."),
    ]


def test_rule2_emphasis_counts_and_is_dropped_around_the_keyword(tmp_path):
    out = _tool(tmp_path,
                "The bus **MUST** send it. A `MUST` value is kept. "
                "The *SHALL NOT* rule holds. The **MUST NOT** reply.\n")
    assert [(c["keyword"], c["text"]) for c in out["clauses"]] == [
        ("MUST", "The bus MUST send it."),
        ("MUST", "A `MUST` value is kept."),
        ("SHALL NOT", "The SHALL NOT rule holds."),
        ("MUST NOT", "The MUST NOT reply."),
    ]


def test_rule3_lines_of_a_paragraph_join_before_the_split(tmp_path):
    out = _tool(tmp_path,
                "The bus MUST\nsend it. The\nskill MUST NOT block.\n")
    assert [(c["line"], c["text"]) for c in out["clauses"]] == [
        (1, "The bus MUST send it."),
        (2, "The skill MUST NOT block."),
    ]


def test_rule3_a_cut_is_not_made_inside_code_brackets_abbreviations_or_numbers(
        tmp_path):
    body = ("The `x. Y` value MUST hold.\n\n"
            "The field (see a. B) MUST hold.\n\n"
            "Use tools, e.g. The Bus, and it MUST stop.\n\n"
            "Tools, etc. The bus MUST send.\n\n"
            "Use i.e. The bus MUST send.\n\n"
            "See §4.1. The bus MUST send.\n\n"
            "- 1. The bus MUST send.\n")
    out = _tool(tmp_path, body)
    assert [c["text"] for c in out["clauses"]] == [
        "The `x. Y` value MUST hold.",
        "The field (see a. B) MUST hold.",
        "Use tools, e.g. The Bus, and it MUST stop.",
        "Tools, etc. The bus MUST send.",
        "Use i.e. The bus MUST send.",
        "See §4.1. The bus MUST send.",
        "1. The bus MUST send.",
    ]


def test_rule3_a_paragraph_without_a_closing_mark_continues_after_a_blank_line(
        tmp_path):
    body = ("The bus MUST forward as\n\n`ovos.x` is used.\n\n"
            "---\n\n"
            "The bus MUST send.\n\n"
            "The bus MUST stop.\n")
    out = _tool(tmp_path, body)
    assert [c["text"] for c in out["clauses"]] == [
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
    assert [c["text"] for c in out["clauses"]] == [
        "The quoted rule MUST hold.",
        "The item MUST count.",
        "The cell MUST count.",
    ]


def test_rule5_section_and_heading_come_from_the_nearest_heading(tmp_path):
    body = ("# Title Here\n\nIntro MUST hold.\n\n"
            "## 4. Four\n\nUnder four MUST hold.\n\n"
            "### 4.1 Sub Title\n\nUnder four one MUST hold.\n\n"
            "## Appendix\n\nPlain MUST hold.\n")
    out = _tool(tmp_path, body)
    found = [(c["section"], c["heading"], c["text"]) for c in out["clauses"]]
    assert found == [
        ("", "Title Here", "Intro MUST hold."),
        ("4", "Four", "Under four MUST hold."),
        ("4.1", "Sub Title", "Under four one MUST hold."),
        ("", "Appendix", "Plain MUST hold."),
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
    assert [c["keyword"] for c in out["clauses"]] == ["MUST", "MUST"]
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


def test_real_corpus_is_consistent():
    done = subprocess.run([sys.executable, str(TOOL)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    clauses = out["clauses"]
    assert out["count"] == len(clauses) == sum(out["by_spec"].values())
    ids = [c["id"] for c in clauses]
    assert len(ids) == len(set(ids))
    assert set(out["by_spec"]) == set(specs())
    assert set(out["advisory_by_spec"]) == set(specs())
    for c in clauses:
        assert c["spec"] in specs()
        assert 0 < len(c["text"]) <= 1500
        assert "```" not in c["text"]
