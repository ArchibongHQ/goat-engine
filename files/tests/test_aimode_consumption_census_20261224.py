#!/usr/bin/env python3
"""AI Mode consumption census proof, 24 Dec 2026.

Peter rule: accepted backfill values are used as data, with no
source tag and no confidence penalty downstream. The census must
prove gap, query, answer, parse, accept, join, consume and
affected selection per field, with fixture and team denominators.
Attachment never counts. Answered but consumed zero alarms.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as acc  # noqa: E402
import release_gates  # noqa: E402


def record(field, unit, event, value, **over):
    row = {
        "field": field,
        "unit_id": unit,
        "eventId": event,
        "value": value,
        "gap_before": True,
        "queried": True,
        "answered": True,
        "parsed": True,
        "accepted": True,
        "provenance": {"query": "exact query for " + unit,
                       "cache": "google_ai_mode/cache.json"},
    }
    row.update(over)
    return row


class CensusChainTest(unittest.TestCase):
    def test_full_chain_counts_and_denominators(self):
        records = [
            record("expected_goals", "Home FC", "sr:1", 1.62,
                   denominator_type="teams", generation_id="g1",
                   joined_bucket=True, consumed_verdict=True),
            record("expected_goals", "Away FC", "sr:1", 1.08,
                   denominator_type="teams", generation_id="g1",
                   joined_bucket=True, consumed_arbiter=True),
            record("referee", "sr:1", "sr:1", "A Referee",
                   denominator_type="fixtures",
                   joined_bucket=True, consumed_verdict=True),
            record("injuries", "sr:2", "sr:2", None,
                   denominator_type="fixtures",
                   answered=False, parsed=False, accepted=False,
                   still_missing_reason="not publicly available"),
        ]
        verdicts = [
            {"eventId": "sr:1", "home": "Home FC",
             "away": "Away FC", "verdict": "SELECTION",
             "generation_id": "g1", "xg_kind": "proxy",
             "xg_src": "google_ai", "xg_home_source": "google_ai",
             "xg_away_source": "google_ai",
             "xg_w_home": 0.5, "xg_w_away": 0.5},
            {"eventId": "sr:2", "home": "Third FC",
             "away": "Fourth FC", "verdict": "NO_BET"},
        ]
        slips = {"slips": [{"category": "steady_5", "legs": [
            {"eventId": "sr:1"}]}]}
        census = acc.build_aimode_consumption_census(
            records=records, verdicts=verdicts, slips=slips)
        by_field = {f["field"]: f for f in census["fields"]}
        xg = by_field["expected_goals"]
        self.assertEqual(xg["denominator"], 2)
        self.assertEqual(xg["denominator_type"], "teams")
        self.assertEqual(
            (xg["gap_before"], xg["queried"], xg["answered"],
             xg["parsed"], xg["accepted"], xg["joined_bucket"],
             xg["consumed"], xg["affected_selections"]),
            (2, 2, 2, 2, 2, 2, 2, 2))
        self.assertEqual(xg["consumed_verdict"], 1)
        self.assertEqual(xg["consumed_arbiter"], 1)
        referee = by_field["referee"]
        self.assertEqual(referee["denominator"], 1)
        self.assertEqual(referee["denominator_type"], "fixtures")
        injuries = by_field["injuries"]
        self.assertEqual(injuries["still_missing"], 1)
        self.assertEqual(injuries["still_missing_reasons"],
                         {"not publicly available": 1})
        self.assertTrue(census["passed"], census["alarms"])

    def test_attachment_never_counts_as_joined_or_consumed(self):
        records = [record("referee", "sr:1", "sr:1", "A Referee")]
        events = [{"eventId": "sr:1", "home": "H", "away": "A",
                   "referee": {"name": "Different Referee"},
                   "aimode_block": {"attached": True}}]
        verdicts = [{"eventId": "sr:1", "home": "H", "away": "A",
                     "referee": {"name": "Different Referee"}}]
        census = acc.build_aimode_consumption_census(
            records=records, verdicts=verdicts, events=events)
        field = census["fields"][0]
        self.assertEqual(field["joined_bucket"], 0)
        self.assertEqual(field["consumed"], 0)
        self.assertFalse(census["passed"])
        self.assertEqual(census["alarms"][0]["code"],
                         "aimode_answered_not_consumed")

    def test_matching_bucket_and_verdict_values_prove_chain(self):
        records = [record("expected_goals", "Home FC", "sr:1",
                          1.62, denominator_type="teams",
                          generation_id="g1")]
        events = [{"eventId": "sr:1", "home": "Home FC",
                   "away": "Away FC",
                   "bucket": {"expected_goals": 1.62}}]
        verdicts = [{"eventId": "sr:1", "home": "Home FC",
                     "away": "Away FC",
                     "generation_id": "g1", "xg_kind": "proxy",
                     "xg_src": "google_ai",
                     "xg_home_source": "google_ai",
                     "xg_w_home": 0.5,
                     "expected_goals_split": {
                         "kind": "proxy", "total": 1.62}}]
        slips = [{"category": "goal_rush",
                  "legs": [{"eventId": "sr:1"}]}]
        census = acc.build_aimode_consumption_census(
            records=records, verdicts=verdicts, events=events,
            slips=slips)
        field = census["fields"][0]
        self.assertEqual(field["joined_bucket"], 1)
        self.assertEqual(field["consumed"], 1)
        self.assertEqual(field["affected_selections"], 1)
        self.assertTrue(census["passed"])

    def test_constant_consumed_values_alarm(self):
        records = [
            record("expected_goals", "Home FC", "sr:1", 1.30,
                   joined_bucket=True, consumed_verdict=True),
            record("expected_goals", "Away FC", "sr:1", 1.30,
                   joined_bucket=True, consumed_verdict=True),
        ]
        census = acc.build_aimode_consumption_census(
            records=records)
        self.assertFalse(census["passed"])
        self.assertIn("aimode_consumed_constant",
                      [a["code"] for a in census["alarms"]])

    def test_summary_shape_without_consumption_alarms(self):
        summary = {"census": {
            "aimode_xg_teams": {"present": 40, "of": 112,
                                "residual": 112},
            "aimode_referee": {"present": 5, "of": 55},
        }, "xg": {"teams": 112, "residual": 112,
                  "queried": 40, "answered": 40, "parsed": 40,
                  "accepted": 40, "joined": 40}}
        census = acc.build_aimode_consumption_census(
            summary=summary)
        codes = [a["code"] for a in census["alarms"]]
        self.assertIn("aimode_answered_not_consumed", codes)
        xg = [f for f in census["fields"]
              if f["field"] == "expected_goals"][0]
        self.assertEqual(xg["denominator"], 112)
        self.assertEqual(xg["denominator_type"], "teams")
        self.assertEqual(xg["consumed"], 0)

    def test_no_source_tag_or_confidence_wording_on_board_face(self):
        records = [record(
            "expected_goals", "Home FC", "sr:1", 1.62,
            joined_bucket=True, consumed_verdict=True)]
        census = acc.build_aimode_consumption_census(
            records=records)
        board_face = "\n".join(
            acc.format_aimode_consumption_census(census))
        board_face += acc.render_aimode_consumption_html(census)
        self.assertNotIn("google_ai", board_face)
        self.assertNotIn("low confidence", board_face.lower())
        self.assertNotIn("penalty points", board_face.lower())
        self.assertIn("used as data", board_face)
        appendix = acc.render_provenance_appendix_html(census)
        self.assertIn("audit only", appendix)
        self.assertIn("exact query for Home FC", appendix)
        self.assertNotIn("exact query", board_face)

    def test_html_table_scrolls_inside_wrapper_on_phone(self):
        records = [record(
            "referee", "sr:1", "sr:1", "A Referee",
            joined_bucket=True, consumed_verdict=True)]
        census = acc.build_aimode_consumption_census(
            records=records)
        page = acc.render_aimode_consumption_html(census)
        self.assertIn("overflow-x:auto", page)
        self.assertIn("max-width:100%", page)
        self.assertIn("scrolls sideways inside its", page)
        self.assertIn("scope='col'", page)
        self.assertIn("of 1 fixtures", page)

    def test_release_gate_fails_answered_not_consumed(self):
        board = {
            "cards": [{"eventId": "sr:1", "home": "H",
                       "away": "A", "verdict": "NO_BET"}],
            "slips": [],
            "google_ai_mode": {"xg": {
                "teams": 2, "residual": 2, "queried": 2,
                "answered": 2, "parsed": 2, "accepted": 2,
                "joined": 2, "consumed": 0}},
        }
        result = release_gates.release_gate(board)
        check = result["checks"]["aimode_consumption_census"]
        self.assertFalse(check["passed"])
        self.assertIn("aimode_answered_not_consumed",
                      check["failures"][0])
        report = result["diagnostics"][
            "aimode_consumption_report"]
        self.assertIn("consumed by analysis 0", report[1])

    def test_no_record_claims_no_count(self):
        census = acc.build_aimode_consumption_census()
        self.assertEqual(census["fields"], [])
        self.assertTrue(census["passed"])
        lines = acc.format_aimode_consumption_census(census)
        self.assertIn("no consumption count is claimed", lines[0])

    def test_xg_48_answered_40_quarantined_8_unparsed(self):
        # Lane 185 replay of 25 December 2026. Forty parsed
        # answers were quarantined by the validator with named
        # reasons in the joined records. Eight answers produced
        # no parseable record and carry parser reasons from the
        # producer. None was accepted and Google consumed zero,
        # stated plainly. That is lawful accounting, not a
        # defect count of forty-eight.
        quarantined = ["Team %02d FC" % i for i in range(40)]
        unparsed = ["Unparsed %02d FC" % i for i in range(8)]
        reasons = [
            "competition_missing",
            "prose_xg_no_sample_source_as_of",
            "sample_size_missing",
            "source_url_missing",
            "team_missing",
            "wrong_team",
            "xg_against_missing",
        ]
        summary = {
            "xg": {
                "teams": 48, "gap": 48, "queried": 48,
                "answered": 48, "parsed": 40, "accepted": 0,
                "matched": 0, "joined": 0, "consumed": 0,
                "quarantined": quarantined,
                "quarantine_reasons": {
                    team: [reasons[i % len(reasons)]]
                    for i, team in enumerate(quarantined)},
                "lawful_quarantined_count": 40,
                "lawful_quarantined_reasons": {
                    team: [reasons[i % len(reasons)]]
                    for i, team in enumerate(quarantined)},
                "unparsed": unparsed,
                "unparsed_reasons": {
                    team: ["no_json_object_in_answer"]
                    for team in unparsed},
                "unparsed_count": 8,
                "explicit_unavailable": [],
                "explicit_unavailable_reasons": {},
                "explicit_unavailable_count": 0,
            },
            "xg_quarantined": [
                {"eventId": "sr:match:%d" % i,
                 "side": "home" if i % 2 == 0 else "away",
                 "team": team,
                 "reasons": [reasons[i % len(reasons)]]}
                for i, team in enumerate(quarantined)],
            "joined": {"xg_teams": 0},
            "consumed": {"xg_teams": 0},
        }
        census = acc.build_aimode_consumption_census(
            summary=summary)
        xg = [f for f in census["fields"]
              if f["field"] == "expected_goals"][0]
        self.assertEqual(
            (xg["answered"], xg["parsed"], xg["accepted"],
             xg["joined_bucket"], xg["consumed"]),
            (48, 40, 0, 0, 0))
        self.assertEqual(xg["lawful_quarantined"], 40)
        self.assertEqual(xg["unparsed_quarantined"], 8)
        self.assertEqual(xg["explicit_unavailable"], 0)
        self.assertEqual(xg["defect_missing"], 0)
        self.assertTrue(census["passed"], census["alarms"])
        self.assertIn("competition_missing",
                      xg["still_missing_reasons"])
        self.assertIn("no_json_object_in_answer",
                      xg["still_missing_reasons"])

    def test_quarantine_count_without_reason_evidence_is_defect(self):
        summary = {"xg": {
            "teams": 2, "gap": 2, "queried": 2,
            "answered": 2, "parsed": 2, "accepted": 0,
            "matched": 0, "joined": 0, "consumed": 0,
            "quarantined": ["Alpha FC", "Beta FC"],
            "lawful_quarantined_count": 2,
        }}
        census = acc.build_aimode_consumption_census(
            summary=summary)
        xg = census["fields"][0]
        self.assertEqual(xg["lawful_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 2)
        self.assertFalse(census["passed"])

    def _xg_field(self, summary):
        census = acc.build_aimode_consumption_census(
            summary=summary)
        return census, [f for f in census["fields"]
                        if f["field"] == "expected_goals"][0]

    def test_bare_count_with_generic_token_is_defect(self):
        # Lane 187, lane 186 finding 4: a stamped count beside
        # one generic word is not per-unit reason evidence.
        census, xg = self._xg_field({"xg": {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 2, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "lawful_quarantined_count": 2,
            "lawful_quarantined_reasons": ["quarantine"],
        }})
        self.assertEqual(xg["lawful_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 2)
        self.assertFalse(census["passed"])

    def test_generic_or_missing_reasons_per_unit_are_defect(self):
        census, xg = self._xg_field({"xg": {
            "teams": 3, "gap": 3, "queried": 3, "answered": 3,
            "parsed": 3, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "quarantined": ["Alpha FC", "Beta FC", "Gamma FC"],
            "quarantine_reasons": {
                "Alpha FC": ["quarantine"],
                "Beta FC": ["parser"],
                "Gamma FC": ["validator_reason_missing"]},
            "lawful_quarantined_count": 3,
        }})
        self.assertEqual(xg["lawful_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 3)
        self.assertFalse(census["passed"])

    def test_reason_tally_counts_only_when_count_bound(self):
        census, xg = self._xg_field({"xg": {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 2, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "lawful_quarantined_count": 2,
            "lawful_quarantined_reasons": {
                "sample_size_missing": 2},
        }})
        self.assertEqual(xg["lawful_quarantined"], 2)
        self.assertEqual(xg["defect_missing"], 0)
        self.assertTrue(census["passed"], census["alarms"])
        # The stamped count cannot outrun the named tally.
        census, xg = self._xg_field({"xg": {
            "teams": 3, "gap": 3, "queried": 3, "answered": 3,
            "parsed": 3, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "lawful_quarantined_count": 3,
            "lawful_quarantined_reasons": {
                "sample_size_missing": 2},
        }})
        self.assertEqual(xg["lawful_quarantined"], 2)
        self.assertEqual(xg["defect_missing"], 1)
        # A generic tally name is not a named validator reason.
        census, xg = self._xg_field({"xg": {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 2, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "lawful_quarantined_count": 2,
            "lawful_quarantined_reasons": {"quarantine": 2},
        }})
        self.assertEqual(xg["lawful_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 2)

    def test_same_unit_in_two_classes_counts_once_and_conflicts(self):
        census, xg = self._xg_field({"xg": {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 1, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "quarantined": ["Alpha FC"],
            "quarantine_reasons": {
                "Alpha FC": ["sample_size_missing"]},
            "lawful_quarantined_count": 1,
            "unparsed": ["Alpha FC"],
            "unparsed_reasons": {
                "Alpha FC": ["no_json_object_in_answer"]},
            "unparsed_count": 1,
        }})
        self.assertEqual(xg["lawful_quarantined"], 1)
        self.assertEqual(xg["unparsed_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 1)
        self.assertTrue(any(
            "classification_conflict" in reason
            for reason in xg["still_missing_reasons"]),
            xg["still_missing_reasons"])
        self.assertFalse(census["passed"])

    def test_old_summary_48_40_joined_8_unstamped_is_defect_8(self):
        quarantined = ["Team %02d FC" % i for i in range(40)]
        census, xg = self._xg_field({
            "xg": {
                "teams": 48, "gap": 48, "queried": 48,
                "answered": 48, "parsed": 40, "accepted": 0,
                "matched": 0, "joined": 0, "consumed": 0,
                "quarantined": quarantined,
            },
            "xg_quarantined": [
                {"eventId": "sr:match:%d" % i, "side": "home",
                 "team": team,
                 "reasons": ["sample_size_missing"]}
                for i, team in enumerate(quarantined)],
        })
        self.assertEqual(xg["lawful_quarantined"], 40)
        self.assertEqual(xg["unparsed_quarantined"], 0)
        self.assertEqual(xg["explicit_unavailable"], 0)
        self.assertEqual(xg["defect_missing"], 8)
        self.assertFalse(census["passed"])

    def test_reason_must_match_its_class(self):
        census, xg = self._xg_field({"xg": {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 0, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "unparsed": ["Alpha FC"],
            "unparsed_reasons": {
                "Alpha FC": ["sample_size_missing"]},
            "unparsed_count": 1,
            "explicit_unavailable": ["Beta FC"],
            "explicit_unavailable_reasons": {
                "Beta FC": ["unavailable"]},
            "explicit_unavailable_count": 1,
        }})
        self.assertEqual(xg["unparsed_quarantined"], 0)
        self.assertEqual(xg["explicit_unavailable"], 0)
        self.assertEqual(xg["defect_missing"], 2)
        self.assertFalse(census["passed"])

    def test_sole_parser_phrase_classifies_unparsed_once(self):
        # Lane 189, lane 188 finding A: collect_xg stamps a
        # JSON answer that fails parse_answer, yields no prose
        # figures and carries no unavailable wording as
        # unparsed with the parser reasons. Every exact phrase
        # parse_answer can return on that path must classify
        # its unit once with defect zero. The unavailable
        # phrase is not in this list because the producer
        # routes it to explicit unavailable, never unparsed.
        phrases = [
            "no JSON object in answer",
            "identity_quarantine: source slug names another team",
            "xg_basis 'goals' is not expected_goals; goals "
            "figures never enter as xG",
            "wrong_team: answer named 'Beta FC', listing says "
            "'Alpha FC'",
            "xg_for_per_match missing",
            "xg_against_per_match missing",
            "xg_for_per_match 9.000 outside plausible 0.10 "
            "to 4.50",
            "xg_against_per_match 9.000 outside plausible "
            "0.10 to 4.50",
            "matches_sample None below minimum 5",
            "matches_sample 2 below minimum 5",
            "xg_for_total/sample 1.234 disagrees with rate "
            "2.000",
            "xg_against_total/sample 1.234 disagrees with "
            "rate 2.000",
            "no source url; unsourced figures never enter",
            "competition missing",
            "parser_exception:ValueError",
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                census, xg = self._xg_field({"xg": {
                    "teams": 1, "gap": 1, "queried": 1,
                    "answered": 1, "parsed": 0, "accepted": 0,
                    "matched": 0, "joined": 0, "consumed": 0,
                    "unparsed": ["Alpha FC"],
                    "unparsed_reasons": {"Alpha FC": [phrase]},
                    "unparsed_count": 1,
                }})
                self.assertEqual(xg["unparsed_quarantined"], 1)
                self.assertEqual(xg["lawful_quarantined"], 0)
                self.assertEqual(xg["explicit_unavailable"], 0)
                self.assertEqual(xg["defect_missing"], 0)
                self.assertTrue(census["passed"], census["alarms"])

    def test_validator_codes_and_generic_words_stay_defect(self):
        # Class separation holds after lane 189: validator
        # codes and generic class words never classify an
        # unparsed unit, and a bare unparsed count with no
        # per-unit reason is still a defect.
        for reason in ("sample_size_missing",
                       "competition_missing", "wrong_team",
                       "source_url_missing", "unparsed",
                       "parser"):
            with self.subTest(reason=reason):
                census, xg = self._xg_field({"xg": {
                    "teams": 1, "gap": 1, "queried": 1,
                    "answered": 1, "parsed": 0, "accepted": 0,
                    "matched": 0, "joined": 0, "consumed": 0,
                    "unparsed": ["Alpha FC"],
                    "unparsed_reasons": {"Alpha FC": [reason]},
                    "unparsed_count": 1,
                }})
                self.assertEqual(xg["unparsed_quarantined"], 0)
                self.assertEqual(xg["defect_missing"], 1)
                self.assertFalse(census["passed"])
        census, xg = self._xg_field({"xg": {
            "teams": 1, "gap": 1, "queried": 1, "answered": 1,
            "parsed": 0, "accepted": 0, "matched": 0,
            "joined": 0, "consumed": 0,
            "unparsed_count": 1,
        }})
        self.assertEqual(xg["unparsed_quarantined"], 0)
        self.assertEqual(xg["defect_missing"], 1)
        self.assertFalse(census["passed"])

    def test_real_rerun_shape_40_6_2_classifies_clean(self):
        # Lane 188 producer rerun shape: forty-eight answered,
        # forty lawful quarantined, six unparsed carrying the
        # no JSON parser reason, two explicit unavailable.
        quarantined = ["Team %02d FC" % i for i in range(40)]
        unparsed = ["Unparsed %02d FC" % i for i in range(6)]
        unavailable = ["Unavailable %02d FC" % i
                       for i in range(2)]
        census, xg = self._xg_field({"xg": {
            "teams": 48, "gap": 48, "queried": 48,
            "answered": 48, "parsed": 40, "accepted": 0,
            "matched": 0, "joined": 0, "consumed": 0,
            "quarantined": quarantined,
            "quarantine_reasons": {
                team: ["sample_size_missing"]
                for team in quarantined},
            "lawful_quarantined_count": 40,
            "lawful_quarantined_reasons": {
                team: ["sample_size_missing"]
                for team in quarantined},
            "unparsed": unparsed,
            "unparsed_reasons": {
                team: ["no JSON object in answer"]
                for team in unparsed},
            "unparsed_count": 6,
            "explicit_unavailable": unavailable,
            "explicit_unavailable_reasons": {
                team: ["explicit_unavailable:"
                       "not_publicly_available"]
                for team in unavailable},
            "explicit_unavailable_count": 2,
        }})
        self.assertEqual(xg["lawful_quarantined"], 40)
        self.assertEqual(xg["unparsed_quarantined"], 6)
        self.assertEqual(xg["explicit_unavailable"], 2)
        self.assertEqual(xg["defect_missing"], 0)
        self.assertTrue(census["passed"], census["alarms"])

    def test_explicit_unavailable_is_not_quarantine_or_defect(self):
        summary = {"xg": {
            "teams": 1, "gap": 1, "queried": 1,
            "answered": 1, "parsed": 0, "accepted": 0,
            "matched": 0, "joined": 0, "consumed": 0,
            "explicit_unavailable": ["Alpha FC"],
            "explicit_unavailable_reasons": {
                "Alpha FC": [
                    "unavailable: answer states no expected "
                    "goals data exists for this team"]},
            "explicit_unavailable_count": 1,
        }}
        census = acc.build_aimode_consumption_census(
            summary=summary)
        xg = census["fields"][0]
        self.assertEqual(xg["lawful_quarantined"], 0)
        self.assertEqual(xg["explicit_unavailable"], 1)
        self.assertEqual(xg["defect_missing"], 0)
        self.assertTrue(census["passed"], census["alarms"])


if __name__ == "__main__":
    unittest.main()
