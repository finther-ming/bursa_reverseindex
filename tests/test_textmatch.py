import unittest

from bursa_reverseindex.resolution.textmatch import (
    GLOBAL_RULE,
    WINDOW_RULE,
    CompanyDictionary,
    Mention,
    pick,
    rank,
)


class TextMatchTest(unittest.TestCase):
    def setUp(self):
        self.dictionary = CompanyDictionary(["SUNWAY", "SUNWAY CONSTRUCTION GROUP", "ASTRAL SUPREME", "AB"])

    def test_longest_name_wins_and_suffix_marks_strong_mention(self):
        text = "Sunway Construction Group Berhad and SUNWAY BERHAD, Sunway Construction Group"
        mentions = self.dictionary.mentions(text)
        self.assertEqual(mentions["SUNWAY CONSTRUCTION GROUP"], Mention(strong=1, plain=1))
        self.assertEqual(mentions["SUNWAY"], Mention(strong=1, plain=0))

    def test_filename_match_ignores_spacing(self):
        self.assertEqual(self.dictionary.filename_matches("AstralSupreme-EGM Notice.pdf"), {"ASTRAL SUPREME"})

    def test_short_name_only_counts_with_berhad(self):
        ranked = rank(self.dictionary.mentions("AB AB AB AB"), set())
        self.assertEqual(ranked, [])
        ranked = rank(self.dictionary.mentions("AB Berhad"), set())
        self.assertEqual(ranked, [(3.0, "AB")])

    def test_pick_needs_clear_lead(self):
        self.assertEqual(pick([(9.0, "A"), (3.0, "B")], GLOBAL_RULE), "A")
        self.assertIsNone(pick([(9.0, "A"), (4.0, "B")], GLOBAL_RULE))
        self.assertIsNone(pick([(2.0, "A")], WINDOW_RULE))

    def test_rank_respects_allowed_candidates(self):
        mentions = {"SUNWAY": Mention(3, 0), "ASTRAL SUPREME": Mention(1, 0)}
        self.assertEqual(rank(mentions, set(), {"ASTRAL SUPREME"}), [(3.0, "ASTRAL SUPREME")])


if __name__ == "__main__":
    unittest.main()
