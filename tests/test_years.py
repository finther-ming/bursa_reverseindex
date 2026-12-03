import unittest

from bursa_reverseindex.resolution.years import YearLookup, calibrate


class YearsTest(unittest.TestCase):
    def test_calibration_never_goes_back_in_time(self):
        samples = [(500, 2004), (600, 2004), (1500, 2003), (2500, 2006), (2600, 2006), (3500, 2007)]
        calibration = calibrate(samples)
        years = [calibration[bucket] for bucket in sorted(calibration)]
        self.assertEqual(years, sorted(years))
        self.assertEqual(calibration[3], 2007)

    def test_lookup_uses_nearest_earlier_bucket(self):
        lookup = YearLookup({0: 2004, 5: 2008})
        self.assertEqual(lookup.year(3200), 2004)
        self.assertEqual(lookup.year(5100), 2008)
        self.assertIsNone(lookup.year(None))


if __name__ == "__main__":
    unittest.main()
