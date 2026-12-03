import unittest

from bursa_reverseindex.resolution.names import classify, core, display_name, safe_filename


class NamesTest(unittest.TestCase):
    def test_core_drops_legal_suffix_and_unifies_bhd(self):
        self.assertEqual(core("ENG TEKNOLOGI HOLDINGS BHD"), "ENG TEKNOLOGI HOLDINGS")
        self.assertEqual(core("Eng Teknologi Holdings Berhad"), "ENG TEKNOLOGI HOLDINGS")
        self.assertEqual(core("AEON CO. (M) BHD."), "AEON CO M")

    def test_display_name_spells_out_berhad_and_strips_slashes(self):
        self.assertEqual(display_name("aeon co. (m) bhd"), "AEON CO. (M) BERHAD")
        self.assertEqual(display_name("A/S HOLDINGS BERHAD"), "A-S HOLDINGS BERHAD")

    def test_structured_warrant_goes_under_issuer_and_code(self):
        entity = classify("MRCB-C47: CW MALAYSIAN RESOURCES CORPORATION BERHAD (MIBB)")
        self.assertEqual(entity.kind, "warrant")
        self.assertEqual(entity.folders, ("structured_warrants", "MIBB", "MRCB-C47"))
        self.assertEqual(classify("ZA-RHB: BASKET CW (RHB)").folders, ("structured_warrants", "RHB", "ZA-RHB"))

    def test_warrant_code_without_hyphen(self):
        entity = classify("MAYBANKC55: CW MALAYAN BANKING BERHAD (KIBB)")
        self.assertEqual(entity.folders, ("structured_warrants", "KIBB", "MAYBANKC55"))

    def test_company_with_brackets_is_not_a_warrant(self):
        entity = classify("AEON CO. (M) BHD")
        self.assertEqual(entity.kind, "company")
        self.assertEqual(entity.folders, ("companies", "AEON CO. (M) BERHAD"))

    def test_safe_filename_keeps_extension_within_byte_limit(self):
        name = safe_filename("x" * 400 + ".pdf", limit=50)
        self.assertTrue(name.endswith(".pdf"))
        self.assertLessEqual(len(name.encode("utf-8")), 50)


if __name__ == "__main__":
    unittest.main()
