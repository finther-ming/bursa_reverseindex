import unittest

from bursa_reverseindex.resolution.years import YearLookup, calibrate


class YearsTest(unittest.TestCase):
    def test_each_bucket_keeps_its_own_median_even_when_ids_jump_back_in_time(self):
        samples = [(500, 2013), (600, 2013), (700, 2002), (1500, 2003), (2500, 2012), (2600, 2012)]
        self.assertEqual(calibrate(samples), {0: 2013, 1: 2003, 2: 2012})

    def test_lookup_falls_back_to_nearest_bucket(self):
        lookup = YearLookup({0: 2004, 5: 2008})
        self.assertEqual(lookup.year(1200), 2004)
        self.assertEqual(lookup.year(4100), 2008)
        self.assertEqual(lookup.year(9100), 2008)
        self.assertIsNone(lookup.year(None))


if __name__ == "__main__":
    unittest.main()
