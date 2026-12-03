import unittest
from collections import Counter

from bursa_reverseindex.resolution.textmatch import (
    ALIAS_WEIGHT,
    EARLY_WEIGHT,
    GLOBAL_RULE,
    MAX_ALIASES_COUNTED,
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
        self.assertEqual(mentions["SUNWAY CONSTRUCTION GROUP"], Mention(strong=1, plain=1, first=0))
        self.assertEqual(mentions["SUNWAY"], Mention(strong=1, plain=0, first=5))

    def test_filename_match_ignores_spacing(self):
        self.assertEqual(self.dictionary.filename_matches("AstralSupreme-EGM Notice.pdf"), {"ASTRAL SUPREME"})

    def test_short_name_only_counts_with_berhad(self):
        ranked = rank(self.dictionary.mentions("AB AB AB AB"), set())
        self.assertEqual(ranked, [])
        ranked = rank(self.dictionary.mentions("AB Berhad"), set())
        self.assertEqual(ranked, [(3.0 + EARLY_WEIGHT, "AB")])

    def test_pick_needs_clear_lead(self):
        self.assertEqual(pick([(12.0, "A"), (3.0, "B")], GLOBAL_RULE), "A")
        self.assertIsNone(pick([(12.0, "A"), (4.0, "B")], GLOBAL_RULE))
        self.assertIsNone(pick([(2.0, "A")], WINDOW_RULE))

    def test_rank_respects_allowed_candidates(self):
        mentions = {"SUNWAY": Mention(3, 0, 900), "ASTRAL SUPREME": Mention(1, 0, 900)}
        self.assertEqual(rank(mentions, set(), {"ASTRAL SUPREME"}), [(3.0, "ASTRAL SUPREME")])

    def test_letterhead_mention_outranks_later_equal_mention(self):
        mentions = {"SUNWAY": Mention(1, 0, 900), "ASTRAL SUPREME": Mention(1, 0, 3)}
        self.assertEqual(rank(mentions, set())[0], (3.0 + EARLY_WEIGHT, "ASTRAL SUPREME"))

    def test_reit_is_spelled_out(self):
        dictionary = CompanyDictionary(["SUNWAY", "SUNWAY REAL ESTATE INVESTMENT TRUST"])
        mentions = dictionary.mentions("Sunway REIT annual report")
        self.assertEqual(set(mentions), {"SUNWAY REAL ESTATE INVESTMENT TRUST"})

    def test_alias_hits_add_capped_weight(self):
        ranked = rank({}, set(), None, Counter({"ASTRAL SUPREME": 5}))
        self.assertEqual(ranked, [(float(ALIAS_WEIGHT * MAX_ALIASES_COUNTED), "ASTRAL SUPREME")])


if __name__ == "__main__":
    unittest.main()
