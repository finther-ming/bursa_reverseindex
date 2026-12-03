import unittest

from bursa_reverseindex.resolution.documents import Document
from bursa_reverseindex.resolution.linking import Evidence, LinkIndex, Window


def document(file_id, filename, types, folder="DS", masked=False):
    return Document(f"0-29999/{file_id}/{folder}/{filename}", file_id, folder, types, filename, 1, masked)


class LinkingTest(unittest.TestCase):
    def setUp(self):
        self.index = LinkIndex()
        self.index.add_link(100, 7, "EA_DS", "noticepdf")
        self.index.add_link(200, 7, "EA_GA", "circularpdf")
        self.index.add_link(150, 5, "EA_DS", "apdf")
        self.index.add_link(300, 9, "EA_DS", "bpdf")
        self.index.add_listing(400, 8, "EA_DS")
        self.index.finish()

    def test_exact_link_in_same_type(self):
        evidence = self.index.evidence(document(7, "Notice.pdf", ("EA_DS",)))
        self.assertEqual(evidence.same_type, Evidence("EA_DS", frozenset({100})))

    def test_exact_link_found_under_other_type(self):
        evidence = self.index.evidence(document(7, "Circular.pdf", ("EA_DS",)))
        self.assertIsNone(evidence.same_type)
        self.assertEqual(evidence.other_type, Evidence("EA_GA", frozenset({200})))
        self.assertEqual(evidence.listing, Evidence("EA_DS", frozenset({100})))

    def test_listing_only_when_filename_unknown(self):
        evidence = self.index.evidence(document(8, "scan.pdf", ("EA_DS",)))
        self.assertEqual(evidence.listing, Evidence("EA_DS", frozenset({400})))

    def test_window_spans_neighbour_announcements(self):
        expected = Window(90, 310, frozenset({100, 300}))
        self.assertEqual(self.index.window("EA_DS", 8, margin=10, max_span=1000), expected)
        self.assertIsNone(self.index.window("EA_DS", 8, margin=10, max_span=50))

    def test_window_skips_excluded_announcements(self):
        window = self.index.window("EA_DS", 8, margin=0, max_span=1000, excluded=frozenset({300}))
        self.assertIsNone(window)


if __name__ == "__main__":
    unittest.main()
