import unittest

from bursa_reverseindex.resolution.pages import PageLink, filename_key, parse_page

OLD_LAYOUT = """<h3>EGM NOTICE</h3>
<table border="1"><tr><td>ENG TEKNOLOGI HOLDINGS BHD</td></tr></table>
<p>dated 28 January 2005 and 3 February 2005</p>
<!--remove <tr><td class="footnote">23/10/2002 05:10:06 PM</td></tr>-->
<h4>Attachments</h4>
<a href="https://x/FileAccess/apbursaweb/download/?name=EA_GA_Attachments&amp;id=1">EGM Notice.doc</a>
"""

NEW_LAYOUT = """<h3>
Quarterly rpt on consolidated results for the financial period ended 31 Mar 2026
</h3>
<table>
    <tbody>
        <tr><td class="company_name">KEY ALLIANCE GROUP BERHAD</td></tr>
    </tbody>
</table>
<p class='att_download_pdf'>
<a href='/FileAccess/apbursaweb/download?id=238916&name=EA_FR_ATTACHMENTS'>
    KAG- Q4 FY 2026.pdf
</a>
"""

ANNOUNCED_CELL = """<h3>Quarterly rpt for the financial period ended 31 Jul 2027</h3>
<table><tr><td class="company_name">JOHAN HOLDINGS BERHAD</td></tr></table>
<p>31 Jul 2027, 31 Jul 2027, 31 Jul 2027</p>
<tr valign="top">
    <td class="formContentLabelH" width="31%">Date Announced</td>
    <td class="formContentDataH" width="69%">24 Sep 2026</td>
</tr>
"""

TABLE_AFTER_TITLE = """<h3>Final Dividend </h3>
<table border="1" cellpadding="3" cellspacing="0">
<tr>
<td>WILLOWGLEN MSC BERHAD</td>
</tr>
</table>
<table><tr><td>EX-date</td><td>16 May 2019</td></tr></table>
"""


class PagesTest(unittest.TestCase):
    def test_old_layout_reads_company_reversed_link_and_timestamp(self):
        page = parse_page(117152, OLD_LAYOUT)
        self.assertEqual(page.company, "ENG TEKNOLOGI HOLDINGS BHD")
        self.assertEqual(page.links, (PageLink(1, "EA_GA", "egmnoticedoc"),))
        self.assertEqual(page.year, 2005)
        self.assertEqual(page.stamp_year, 2002)

    def test_new_layout_reads_company_cell_and_single_quoted_link(self):
        page = parse_page(3672223, NEW_LAYOUT)
        self.assertEqual(page.company, "KEY ALLIANCE GROUP BERHAD")
        self.assertEqual(page.links, (PageLink(238916, "EA_FR", filename_key("KAG- Q4 FY 2026.pdf")),))

    def test_date_announced_cell_beats_most_common_year(self):
        page = parse_page(3708412, ANNOUNCED_CELL)
        self.assertEqual(page.year, 2027)
        self.assertEqual(page.stamp_year, 2026)

    def test_company_table_with_line_breaks(self):
        page = parse_page(2941682, TABLE_AFTER_TITLE)
        self.assertEqual(page.company, "WILLOWGLEN MSC BERHAD")
        self.assertEqual(page.links, ())

    def test_filename_key_ignores_case_spacing_and_entities(self):
        self.assertEqual(filename_key("A &amp; B - Notice (1).PDF"), "abnotice1pdf")


if __name__ == "__main__":
    unittest.main()
