"""Saved AI Mode answers must reach validation, 31 Dec 2026.

Purpose: on the 31 December 2026 board the census recorded 467
queried, 33 answered, 434 pending and 0 consumed, with no answer
accepted. The saved verbatim answers lived in
aimode_owner_answers.json, but validation ran before the caller
merged that file at ingest, so validation saw empty evidence and
produced no accepted or unavailable verdict for answered tasks.

Inputs: a one-task pack whose saved answer is a validator-shaped
unavailable referee record, plus conflict and malformed variants.

Outputs: the saved answer is validated and named unavailable with
zero pending, a conflicting saved answer refuses by name, and a
malformed saved answers file refuses by name. Nothing is invented;
unavailable stays Not publicly available at zero weight.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_enrichment_owner import run_enrichment_owner  # noqa: E402


def pack():
    """One referee task for one fixture."""
    return {"tiers": [{"tier": "referee_injuries_shared", "entries": [
        {"eventId": "sr:match:1", "home": "Team A", "away": "Team B",
         "league": "League", "kickoff_utc": "2026-12-31T19:30:00Z",
         "query": "q ref", "field": "referee"}]}]}


UNAVAILABLE = json.dumps({
    "status": "unavailable", "season": "2026/27", "referee": None,
    "referee_yellow_cards_per_match": None, "home_unavailable": None,
    "away_unavailable": None, "as_of": "2026-12-30",
    "source_urls": []})


def write_saved(run_dir, saved):
    """Persist saved verbatim answers as a prior ingest left them."""
    with open(os.path.join(run_dir, "aimode_owner_answers.json"),
              "w", encoding="utf-8") as handle:
        json.dump(saved, handle)


class SavedAnswersValidateTest(unittest.TestCase):
    """Validation sees saved answers, conflicts refuse by name."""

    def test_saved_unavailable_answer_is_validated(self):
        """Saved answer gets an unavailable verdict, not pending."""
        with tempfile.TemporaryDirectory() as run_dir:
            write_saved(run_dir, {"q ref": UNAVAILABLE,
                                  "unknown query": "ignored"})
            with open(os.path.join(run_dir, "events.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"events": [{
                    "eventId": "sr:match:1", "home": "Team A",
                    "away": "Team B", "league": "League"}]}, handle)
            result = run_enrichment_owner(
                run_dir, "2026-12-31", "gen1", pack(), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(result["census"]["answered"], 1)
            self.assertEqual(result["census"]["unavailable"], 1)
            self.assertEqual(result["census"]["pending"], 0)
            self.assertEqual(result["census"]["consumed"], 0)
            with open(os.path.join(
                    run_dir, "aimode_owner_evidence.json"),
                    encoding="utf-8") as handle:
                self.assertEqual(json.load(handle),
                                 {"q ref": UNAVAILABLE})

    def test_conflicting_saved_answer_refuses_by_name(self):
        """Supplied evidence disagreeing with saved refuses."""
        with tempfile.TemporaryDirectory() as run_dir:
            write_saved(run_dir, {"q ref": UNAVAILABLE})
            result = run_enrichment_owner(
                run_dir, "2026-12-31", "gen1", pack(), "agent-x",
                evidence={"q ref": "different verbatim reply"},
                now=1000.0)
            self.assertEqual(result["exit_code"], 5)
            self.assertIn("conflicting saved evidence",
                          result["census"]["stop_reason"])

    def run_saved(self, run_dir, saved):
        """Write saved answers and run the owner once."""
        write_saved(run_dir, saved)
        return run_enrichment_owner(
            run_dir, "2026-12-31", "gen1", pack(), "agent-x",
            evidence={}, now=1000.0)

    def test_saved_dict_answer_serialises_and_validates(self):
        """Recorded-object saved answer must not crash the owner."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = self.run_saved(
                run_dir, {"q ref": json.loads(UNAVAILABLE)})
            self.assertEqual(result["census"]["answered"], 1)
            self.assertEqual(result["census"]["unavailable"], 1)
            self.assertEqual(result["census"]["pending"], 0)

    def test_saved_list_answer_serialises_without_crash(self):
        """Recorded-list saved answer serialises as recorded."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = self.run_saved(run_dir, {"q ref": ["recorded"]})
            self.assertNotEqual(result["exit_code"], 5)
            with open(os.path.join(
                    run_dir, "aimode_owner_evidence.json"),
                    encoding="utf-8") as handle:
                self.assertEqual(json.load(handle),
                                 {"q ref": '["recorded"]'})

    def test_saved_integer_and_null_refuse_by_name(self):
        """Non-text scalar saved answers refuse, never pend silently."""
        for value in (7, None):
            with self.subTest(value=value), \
                    tempfile.TemporaryDirectory() as run_dir:
                result = self.run_saved(run_dir, {"q ref": value})
                self.assertEqual(result["exit_code"], 5)
                self.assertIn("saved answers",
                              result["census"]["stop_reason"])

    def test_invalid_json_saved_answers_refuse_by_name(self):
        """Unparseable saved file names malformed saved answers."""
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "aimode_owner_answers.json"),
                    "w", encoding="utf-8") as handle:
                handle.write("{not json")
            result = run_enrichment_owner(
                run_dir, "2026-12-31", "gen1", pack(), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 5)
            self.assertIn("malformed saved answers",
                          result["census"]["stop_reason"])

    def test_malformed_saved_answers_refuse_by_name(self):
        """A saved answers file with no answers map refuses."""
        with tempfile.TemporaryDirectory() as run_dir:
            write_saved(run_dir, ["not", "a", "map"])
            result = run_enrichment_owner(
                run_dir, "2026-12-31", "gen1", pack(), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 5)
            self.assertIn("malformed saved answers",
                          result["census"]["stop_reason"])


if __name__ == "__main__":
    unittest.main()
