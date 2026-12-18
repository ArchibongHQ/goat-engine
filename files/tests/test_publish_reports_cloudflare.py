import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import publish_reports_cloudflare as pub
import create_whatsapp_jobs as wa


class PublishReportsTest(unittest.TestCase):
    def test_asset_hash_is_32_hex_and_content_bound(self):
        h1 = pub.asset_hash(b"<html>a</html>")
        h2 = pub.asset_hash(b"<html>b</html>")
        self.assertEqual(len(h1), 32)
        self.assertNotEqual(h1, h2)
        int(h1, 16)

    def test_collect_assets_requires_both_files(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "report.html"), "w") as f:
                f.write("<html>report</html>")
            with self.assertRaises(FileNotFoundError):
                pub.collect_assets(d, "2026-12-18")
            with open(os.path.join(d, "all_fixtures_2026-12-18.html"), "w") as f:
                f.write("<html>fixtures</html>")
            assets = pub.collect_assets(d, "2026-12-18")
            self.assertEqual(
                sorted(assets),
                ["/all-fixtures.html", "/index.html", "/report.html"])

    def test_whatsapp_links_only_when_publish_record_exists(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wa.publish_links_text(d), "")
            with open(os.path.join(d, "cloudflare_publish.json"), "w") as f:
                json.dump({
                    "report_url": "https://example.pages.dev/report",
                    "all_fixtures_url": "https://example.pages.dev/all-fixtures",
                }, f)
            text = wa.publish_links_text(d)
            self.assertIn("https://example.pages.dev/report", text)
            self.assertIn("https://example.pages.dev/all-fixtures", text)


if __name__ == "__main__":
    unittest.main()
