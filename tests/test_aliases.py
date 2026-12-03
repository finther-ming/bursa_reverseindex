import unittest
from collections import Counter

from bursa_reverseindex.resolution.aliases import alias_hits, filename_tokens, learn_aliases


class AliasesTest(unittest.TestCase):
    def test_tokens_drop_digits_and_short_words(self):
        self.assertEqual(filename_tokens("GHLSYS_AR 2015.pdf"), {"GHLSYS", "GHLSYS AR"})

    def test_learns_only_tokens_tied_to_one_company(self):
        labelled = [
            ("Tropicana_Notice.pdf", "TROPICANA CORPORATION"),
            ("Tropicana_Circular.pdf", "TROPICANA CORPORATION"),
            ("Notice of AGM.pdf", "SUNWAY"),
            ("Eurplus annexure.pdf", "EUROSPAN HOLDINGS"),
        ]
        aliases = learn_aliases(labelled)
        self.assertEqual(aliases.get("TROPICANA"), "TROPICANA CORPORATION")
        self.assertNotIn("NOTICE", aliases)
        self.assertNotIn("EURPLUS", aliases)

    def test_hits_count_per_company(self):
        aliases = {"TROPICANA": "TROPICANA CORPORATION", "TROPICANA ANNEX": "TROPICANA CORPORATION"}
        self.assertEqual(alias_hits("tropicana-annex.pdf", aliases), Counter({"TROPICANA CORPORATION": 2}))


if __name__ == "__main__":
    unittest.main()
