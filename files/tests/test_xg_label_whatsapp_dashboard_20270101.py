"""WhatsApp consumer for the canonical expected-goals verdict label.

Purpose: pin that the WhatsApp board payload prints the identical
sentence the shared builder produces for each strongest pick, exactly
as Telegram strongest lines and the report already do. A forged stamp
in the verdict must never print; the builder sentence governs.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import create_whatsapp_jobs as cw
import xg_label as xl


def _run(tmp, verdicts, strongest):
    run = os.path.join(tmp, "2027-01-01")
    os.makedirs(run)
    with open(os.path.join(run, "codes.json"), "w") as f:
        json.dump({"codes": {"3 odds": "XYZ123"}, "slips": [
            {"category": "3 odds", "code": "XYZ123", "legs": 2,
             "combined_odds": 3.1}]}, f)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": verdicts, "strongest_5": strongest}, f)
    with open(os.path.join(run, "slips.json"), "w") as f:
        json.dump({"slips": []}, f)
    with open(os.path.join(run, "report.html"), "w") as f:
        f.write("<html/>\n")
    return run


class WhatsAppXgLabelTests(unittest.TestCase):
    def test_strongest_pick_label_exact_once(self):
        verdict = {
            "eventId": "sr:match:1", "verdict": "SELECTION",
            "home": "Alpha", "away": "Beta", "market": "Over 1.5",
            "outcome": "Yes", "odds": 1.8, "confidence": 70,
            "xg_kind": "real", "xg_source": "understat", "slip_eligible": True, "kickoff_wat": "2099-01-01 20:00:00+01:00",
            "xg_label": "FORGED measured claim",
        }
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, [verdict], ["sr:match:1"])
            text = cw.build_board_payload(
                run, "2027-01-01", False)["delivery_text"]
        sentence = xl.verdict_label(verdict)
        self.assertEqual(text.count(sentence), 1, text)
        self.assertNotIn("FORGED", text)
        self.assertIn("XYZ123", text)

    def test_google_label_never_measured_on_whatsapp(self):
        verdict = {
            "eventId": "sr:match:2", "verdict": "SELECTION",
            "home": "Gamma", "away": "Delta", "market": "Over 2.5",
            "outcome": "Yes", "odds": 2.1, "confidence": 65,
            "xg_kind": "google_ai", "xg_source": "google_ai", "slip_eligible": True, "kickoff_wat": "2099-01-01 20:00:00+01:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, [verdict], ["sr:match:2"])
            text = cw.build_board_payload(
                run, "2027-01-01", False)["delivery_text"]
        self.assertIn(xl.verdict_label(verdict), text)
        self.assertIn("not measured", text)
        self.assertNotIn("weight 1.00 measured", text)

    def test_no_strongest_list_refills_from_headline_pool(self):
        verdict = {
            "eventId": "sr:match:3", "verdict": "SELECTION",
            "home": "Epsilon", "away": "Zeta", "market": "Over 1.5",
            "outcome": "Yes", "odds": 1.7, "confidence": 72,
            "xg_kind": "real", "xg_source": "fotmob",
            "slip_eligible": True, "kickoff_wat": "2099-01-01 20:00:00+01:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, [verdict], [])
            text = cw.build_board_payload(
                run, "2027-01-01", False)["delivery_text"]
        self.assertIn(xl.verdict_label(verdict), text)

    def test_numbering_dedupe_thin_excluded_and_newline_collapsed(self):
        def pick(i, home, **extra):
            return {"eventId": "sr:match:%d" % i, "verdict": "SELECTION",
                    "home": home, "away": "Away%d" % i,
                    "market": "Over 1.5", "outcome": "Yes", "odds": 1.8,
                    "confidence": 70, "xg_kind": "real",
                    "xg_source": "understat", "slip_eligible": True, "kickoff_wat": "2099-01-01 20:00:00+01:00",
                    **extra}
        verdicts = [pick(1, "Alpha\nForged line"), pick(2, "Beta"),
                    pick(3, "Gamma", thin_data=True)]
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, verdicts,
                       ["sr:match:1", "sr:match:1", "sr:match:2",
                        "sr:match:3"])
            text = cw.build_board_payload(
                run, "2027-01-01", False)["delivery_text"]
        self.assertIn("1. Alpha Forged line v Away1", text)
        self.assertIn("2. Beta v Away2", text)
        self.assertNotIn("3. ", text)
        self.assertEqual(text.count("Alpha"), 1)
        self.assertNotIn("Gamma", text)

    def test_malformed_verdicts_never_crash_payload(self):
        verdicts = [
            {"eventId": ["unhashable"], "verdict": "SELECTION",
             "home": "A", "away": "B", "market": "Over 1.5",
             "outcome": 3, "odds": 1.8, "confidence": 70,
             "slip_eligible": True,
             "kickoff_wat": "2099-01-01 20:00:00+01:00"},
            {"eventId": "sr:match:8", "verdict": "SELECTION",
             "home": "C", "away": "D", "market": 5,
             "market_family": 7, "outcome": "Yes", "odds": 1.8,
             "confidence": 70, "slip_eligible": True,
             "kickoff_wat": "2099-01-01 20:00:00+01:00"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, verdicts, [["unhashable"], "sr:match:8"])
            text = cw.build_board_payload(
                run, "2027-01-01", False)["delivery_text"]
        self.assertIn("Slips", text)


if __name__ == "__main__":
    unittest.main()
