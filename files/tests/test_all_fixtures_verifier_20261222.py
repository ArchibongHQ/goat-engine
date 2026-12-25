"""22 Dec 2026 all fixtures verification contract drift.

The builder and verifier disagreed on the generated time format,
the corners label dash, where an odds source name may appear,
the full data size doctrine, and the inline design script.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation  # noqa: E402
import verify_fixtures_file as verify  # noqa: E402


class AllFixturesVerifier20261222Test(unittest.TestCase):
    def test_generated_time_reads_current_format(self):
        html = "<p>Generated 2026-12-22 11:44 WAT. Data file.</p>"
        now = verify._generated_now(html, board_presentation)
        self.assertIsNotNone(now)
        self.assertEqual(now.hour, 11)
        self.assertEqual(now.minute, 44)
        # The builder now prints the plain Nigerian time label.
        # The verifier must read that exact shipped format too,
        # or the presentation order check compares against no
        # build time and fails every current board.
        html = ("<p>Generated 2026-12-25 09:08 Nigerian time. "
                "Data file.</p>")
        now = verify._generated_now(html, board_presentation)
        self.assertIsNotNone(now)
        self.assertEqual((now.hour, now.minute), (9, 8))

    def test_section_card_allows_style_attribute(self):
        html = ("<section class='card' style='--i:1' "
                "id='sr:match:1'>body</section>")
        blocks = verify.section_blocks(html)
        self.assertEqual([eid for eid, _ in blocks],
                         ["sr:match:1"])

    def test_corners_label_accepts_hyphen(self):
        self.assertTrue(verify.corners_label_present(
            "<tr><td>Corners - Home (last 5)</td><td>x</td></tr>"))
        self.assertFalse(verify.corners_label_present(
            "<tr><td>Shots - Home (last 5)</td><td>x</td></tr>"))


if __name__ == "__main__":
    unittest.main()
