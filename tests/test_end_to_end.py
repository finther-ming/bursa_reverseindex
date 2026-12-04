import json
import os
import tempfile
import unittest
from pathlib import Path

from bursa_reverseindex.arrangement.builder import arrange
from bursa_reverseindex.config import Settings
from bursa_reverseindex.manifest import read_manifest
from bursa_reverseindex.resolution.pipeline import build_index, resolve
from bursa_reverseindex.resolution.review import review

PAGES = {
    1001: """<h3>EGM</h3><table><tr><td>ALPHA HOLDINGS BERHAD</td></tr></table><p>dated 5 January 2010</p>
<a href="https://x/FileAccess/apbursaweb/download/?name=EA_GA_Attachments&amp;id=10">Notice.pdf</a>""",
    1002: """<h3>Quarterly</h3><table><tbody><tr><td class="company_name">BETA TECHNOLOGY BHD</td></tr></tbody></table>
<p>31 March 2010</p><a href='/FileAccess/apbursaweb/download?id=20&name=EA_FR_ATTACHMENTS'> Q1 Report.pdf </a>""",
    1003: """<h3>Listing</h3><table><tr><td>GAMMA-C1: CW GAMMA BERHAD (KIBB)</td></tr></table><p>1 June 2010</p>
<a href="/FileAccess/apbursaweb/download?id=30&amp;name=EA_DS_ATTACHMENTS">Term Sheet.pdf</a>""",
    1004: """<h3>Change in Boardroom</h3><table><tr><td>ALPHA HOLDINGS BERHAD</td></tr></table><p>2 June 2010</p>
<a href="/FileAccess/apbursaweb/download?id=50&amp;name=EA_DS_ATTACHMENTS">Profile.pdf</a>""",
    1005: """<h3>Quarterly</h3><table><tr><td>BETA TECHNOLOGY BHD</td></tr></table><p>30 June 2010</p>
<a href="/FileAccess/apbursaweb/download?id=80&amp;name=EA_FR_ATTACHMENTS">Results.xls</a>""",
}

DOCUMENTS = {
    "0-29999/10/GA/Notice.pdf": "notice of meeting",
    "0-29999/20/FR/Q1 Report.pdf": "quarterly report",
    "0-29999/30/DS/Term Sheet.pdf": "term sheet",
    "0-29999/40/DS/Annexure PN21-C.txt": "Letter of undertaking to ALPHA HOLDINGS BERHAD by a director of "
    "ALPHA HOLDINGS BERHAD",
    "0-29999/50/DS/Profile.pdf": "director profile",
    "0-29999/60/_UNCATEGORISED/scan.txt": "nothing readable",
    "0-29999/70/_UNCATEGORISED/letter.txt": "BETA TECHNOLOGY BHD writes about ALPHA HOLDINGS BERHAD",
    "0-29999/80/FR/Results.xls.bin": "figures",
    "0-29999/20/FR/Undertaking.txt": "undertaking by a director",
}


class EndToEndTest(unittest.TestCase):
    def test_index_resolve_and_arrange(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = Settings(source=root / "source", work=root / "work", output=root / "out", workers=1)
            bucket = settings.html / "000001"
            bucket.mkdir(parents=True)
            for ann_id, body in PAGES.items():
                (bucket / f"{ann_id}.html").write_text(body, encoding="utf-8")
            for relpath, text in DOCUMENTS.items():
                path = settings.mirror / relpath
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

            build_index(settings)
            resolve(settings, use_ocr=False)
            rows = {row.source_relpath: row for row in read_manifest(settings.manifest_tsv)}

            self.assertEqual(rows["0-29999/10/GA/Notice.pdf"].target_relpath,
                             "companies/ALPHA HOLDINGS BERHAD/GA/2010/1001_10_Notice.pdf")
            self.assertEqual(rows["0-29999/20/FR/Q1 Report.pdf"].entity, "BETA TECHNOLOGY BHD")
            self.assertTrue(rows["0-29999/20/FR/Q1 Report.pdf"].target_relpath.startswith(
                "companies/BETA TECHNOLOGY BERHAD/FR/"))
            self.assertTrue(rows["0-29999/30/DS/Term Sheet.pdf"].target_relpath.startswith(
                "structured_warrants/KIBB/GAMMA-C1/DS/"))
            pn21 = rows["0-29999/40/DS/Annexure PN21-C.txt"]
            self.assertEqual((pn21.entity, pn21.method), ("ALPHA HOLDINGS BERHAD", "text_in_time_window"))
            self.assertEqual(rows["0-29999/60/_UNCATEGORISED/scan.txt"].kind, "unknown")
            self.assertEqual(rows["0-29999/70/_UNCATEGORISED/letter.txt"].kind, "unknown")
            crawled = rows["0-29999/80/FR/Results.xls.bin"]
            self.assertEqual((crawled.entity, crawled.method), ("BETA TECHNOLOGY BHD", "exact_link"))
            same_id = rows["0-29999/20/FR/Undertaking.txt"]
            self.assertEqual((same_id.kind, same_id.method), ("unknown", "unresolved"))

            asked = []

            def ask(messages, schema):
                asked.append(schema["properties"]["company"]["enum"])
                return json.dumps({"evidence": "BETA TECHNOLOGY BHD", "company": "BETA TECHNOLOGY BHD",
                                   "confidence": "high"})

            review(settings, use_ocr=False, ask=ask, model="test-model")
            self.assertEqual(asked, [["ALPHA HOLDINGS BERHAD", "BETA TECHNOLOGY BHD", "NONE"]])
            resolve(settings, use_ocr=False)
            rows = {row.source_relpath: row for row in read_manifest(settings.manifest_tsv)}
            letter = rows["0-29999/70/_UNCATEGORISED/letter.txt"]
            self.assertEqual((letter.entity, letter.method, letter.confidence),
                             ("BETA TECHNOLOGY BHD", "llm_read", "medium"))
            review(settings, use_ocr=False, ask=ask, model="test-model")
            self.assertEqual(len(asked), 1)

            stats = arrange(settings.manifest_tsv, settings.mirror, settings.output)
            self.assertEqual(stats.linked, len(DOCUMENTS))
            target = settings.output / rows["0-29999/10/GA/Notice.pdf"].target_relpath
            self.assertTrue(os.path.samefile(target, settings.mirror / "0-29999/10/GA/Notice.pdf"))

            stale = settings.output / "companies" / "OLD NAME BERHAD" / "GA" / "2009" / "x.pdf"
            stale.parent.mkdir(parents=True)
            stale.write_text("old", encoding="utf-8")
            again = arrange(settings.manifest_tsv, settings.mirror, settings.output)
            self.assertEqual((again.unchanged, again.linked, again.removed), (len(DOCUMENTS), 0, 1))
            self.assertFalse(stale.parent.exists())


if __name__ == "__main__":
    unittest.main()
