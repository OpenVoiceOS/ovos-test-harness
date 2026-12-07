"""The corpus names no intent that a skill folded away or handed to another skill.

The fleet installs every skill from its dev branch. A row filed under an
intent that no longer exists asserts a claim the skill cannot make. Each name
below was removed by the merged skill PR in the comment above it. The
"curiosity" phrases of the removed number-facts intents are no samples of the
days-in-history intents that took over, so they sit in the quarantine.

The test reads files only.
"""
import json
import unittest

from ._fleet import QUARANTINE_PATH, load_corpus

#: (skill_id, retired intent label as the corpus spells it)
RETIRED = {
    # ovos-skill-number-facts#136: date and year trivia moved to ovos-skill-days-in-history
    ("ovos-skill-number-facts.openvoiceos", "date_trivia"),
    ("ovos-skill-number-facts.openvoiceos", "year_trivia"),
    # ovos-skill-icanhazdadjokes#186: search_joke folded into joke
    ("ovos-skill-icanhazdadjokes.openvoiceos", "search_joke.intent"),
    # ovos-skill-date-time#476: the weekday intents folded into weekday_for_date
    ("ovos-skill-date-time.openvoiceos", "what_weekday_is_it.intent"),
    ("ovos-skill-date-time.openvoiceos", "weekday_matches_date.intent"),
    # ovos-skill-hello-world#167: hello_world_intent folded into greetings
    ("ovos-skill-hello-world.openvoiceos", "hello_world_intent.intent"),
}

DAYS = "ovos-skill-days-in-history.openvoiceos"
CURIOSITY_PHRASES = (
    "curiosity april", "curiosity april aleatory", "curiosity april api",
    "curiosity year", "curiosity year aleatory", "curiosity year api")


class TestCorpusNamesNoRetiredIntent(unittest.TestCase):

    def test_no_row_is_filed_under_a_retired_intent(self):
        filed = [(r["skill_id"], r["intent_label"], r["utterance"])
                 for r in load_corpus()
                 if (r["skill_id"], r["intent_label"]) in RETIRED]
        self.assertEqual(filed, [])

    def test_the_curiosity_phrases_are_quarantined_not_live(self):
        with open(QUARANTINE_PATH, encoding="utf-8") as f:
            quarantined = {(r["skill_id"], r["utterance"])
                           for r in map(json.loads, filter(str.strip, f))}
        live = {(r["skill_id"], r["utterance"]) for r in load_corpus()}
        for utterance in CURIOSITY_PHRASES:
            row = (DAYS, utterance)
            self.assertIn(row, quarantined)
            self.assertNotIn(row, live)
