"""Reports are dashboard view only (Peter, 18 Dec 2026).

No public publishing step, no report links in WhatsApp text, even if
a stale publish record sits in the run folder.
"""
import json
import os
import tempfile
import unittest

import create_whatsapp_jobs as cw


class NoPublicReportLinksTest(unittest.TestCase):
    def test_no_publish_link_helper(self):
        self.assertFalse(hasattr(cw, "publish_links_text"))

    def test_fixtures_text_has_no_report_link(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "cloudflare_publish.json"), "w") as f:
                json.dump({"report_url": "https://example.pages.dev/report",
                           "all_fixtures_url":
                           "https://example.pages.dev/all-fixtures"}, f)
            payload = cw.build_fixtures_payload(run, "2026-12-18")
            self.assertNotIn("pages.dev", payload["delivery_text"])


if __name__ == "__main__":
    unittest.main()
