"""Common Arbiter evidence measurements, 24 Dec 2026.

Both cards must be measured from the same frozen bucket with the
same denominators. Price closeness alone must not be called
evidence alignment.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card
import arbiter_core


def market(name, specifier, outcomes):
    return {"market_name": name, "specifier": specifier,
            "outcomes": [{"outcome": outcome, "odds": odds}
                         for outcome, odds in outcomes]}


def fixture():
    return {
        "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff": "2026-12-24T20:00:00+01:00",
        "raw_markets": [
            market("1X2", "", [("Home", 2.0), ("Draw", 3.4),
                                ("Away", 3.8)]),
            market("Double Chance", "", [("Home or Draw", 1.35),
                                          ("Home or Away", 1.30),
                                          ("Draw or Away", 1.80)]),
            market("Over/Under", "total=1.5",
                   [("Over 1.5", 1.30), ("Under 1.5", 3.40)]),
            market("Over/Under", "total=2.5",
                   [("Over 2.5", 1.90), ("Under 2.5", 1.90)]),
            market("Over/Under", "total=3.5",
                   [("Over 3.5", 3.20), ("Under 3.5", 1.35)]),
            market("Home O/U", "total=0.5",
                   [("Over 0.5", 1.25), ("Under 0.5", 3.80)]),
            market("Away O/U", "total=0.5",
                   [("Over 0.5", 1.45), ("Under 0.5", 2.70)]),
            market("Both Teams To Score", "",
                   [("Yes", 1.80), ("No", 2.00)]),
            market("Both Halves Under X.5", "total=1.5",
                   [("Yes", 2.20), ("No", 1.65)]),
        ],
        "stats": {"retrieved_at": "2026-12-24T05:00:00Z",
                  "source": "gismo"},
        "statscoverage": {"odds_present": True,
                          "match_info_present": True,
                          "xg_present": False,
                          "weather_present": True,
                          "elo_present": False},
        "oracle_stats": {
            "recentMatchDetails": {
                "home": [{"gf": 2, "ga": 1}] * 5,
                "away": [{"gf": 1, "ga": 1}] * 5},
            "scoringConceding": {"home": {"scored": 0.8},
                                  "away": {"scored": 0.6}},
            "overunder": {"home": {"over25": 0.6}},
            "standings": {"home": {"ppg": 1.8},
                          "away": {"ppg": 1.2}},
            "seasonHalves": {"home": {"first": 0.5}},
        },
        "oracle_xg": None,
        "verdict": {
            "story": "GOALS",
            "story_pick": {
                "market": "Over/Under", "specifier": "total=2.5",
                "outcome": "Over 2.5", "family": "totals",
                "story": "GOALS", "odds": 1.90,
                "confidence": 58.0, "arbitration_score": 80.0},
            "story_runner_up": {
                "market": "Both Teams To Score", "outcome": "Yes",
                "family": "btts", "story": "BTTS",
                "arbitration_score": 70.0},
            "odds_retrieved_at": "2026-12-24T05:30:00Z",
            "coverage": {"form": 0.8, "markets": 1.0, "xg": 0.0,
                         "weather": 1.0, "elo": 0.0, "news": 0.0},
        },
        "evidence": [
            {"id": "ev:sr:1:identity", "kind": "identity"},
            {"id": "ev:sr:1:markets", "kind": "markets"},
            {"id": "ev:sr:1:stats", "kind": "stats"},
            {"id": "ev:sr:1:oracle_stats", "kind": "oracle_stats"},
            {"id": "ev:sr:1:verdict", "kind": "verdict"},
        ],
        "evidence_ids": ["ev:sr:1:identity", "ev:sr:1:markets",
                         "ev:sr:1:stats", "ev:sr:1:oracle_stats",
                         "ev:sr:1:verdict"],
    }


def card(engine, leg, odds, probability, **over):
    row = {
        "engine": engine, "engine_version": "test-1",
        "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff_ts": 1798146000, "bucket_hash": "bucket-1",
        "verdict": "pick", "leg": leg, "odds": odds,
        "odds_age_s": 3600, "raw_probability": probability,
        "interim_probability": probability,
        "fair_probability": None, "story_code": "GOALS",
        "story_alignment": None, "coherence": None,
        "honesty_prior": None, "pick_stable": True,
        "coverage": {"unlike_" + engine: 1.0},
        "evidence_ids": ["ev:sr:1:markets", "ev:sr:1:stats"],
        "audit": {"status": "SUPPORTED", "leg": leg, "odds": odds,
                  "ts": 1798095600,
                  "evidence_ids": ["ev:sr:1:markets",
                                   "ev:sr:1:stats"]},
        "rationale": "%s chose %s %s %s at odds %.2f. Story: GOALS."
                     % (engine, leg["market"], leg["specifier"],
                        leg["outcome"], odds),
        "probability_source": "engine_claim",
        "market_family": None,
        "ev_pct": round((probability * odds - 1.0) * 100.0, 4),
    }
    row.update(over)
    return row


def pair(a_over=None, b_over=None):
    a = card("goat", {"market": "Over/Under",
                      "specifier": "total=2.5",
                      "outcome": "Over 2.5"}, 1.90, 0.58,
             market_family="totals")
    a.update(a_over or {})
    b = card("oracle", {"market": "Double Chance", "specifier": "",
                        "outcome": "Draw or Away"}, 1.80, 0.56,
             market_family="double_chance", story_code="RESULT_HANDICAP")
    b.update(b_over or {})
    return a, b


class CommonMeasurements(unittest.TestCase):
    def measure(self, a=None, b=None, fx=None):
        if a is None or b is None:
            a, b = pair()
        return arbiter_core.measure_common_evidence(
            fx or fixture(), a, b, now_ts=1798095600)

    def test_same_denominators_and_story_separates(self):
        measured = self.measure()
        self.assertEqual(measured["schema"],
                         "arbiter-common-evidence-v1")
        for key in ("a", "b"):
            self.assertEqual(
                measured[key]["denominators"],
                {"coverage": 8, "honesty": 8, "story": 1,
                 "coherence": 1, "price": 1, "freshness": 1})
            self.assertIn("support_label", measured[key])
            self.assertTrue(measured[key]["citations"])
        self.assertGreater(measured["a"]["values"]["story"],
                           measured["b"]["values"]["story"])
        self.assertEqual(measured["a"]["values"]["freshness"],
                         measured["b"]["values"]["freshness"])
        self.assertIn(measured["a"]["fair_proxy"]["method"],
                      ("partition_devig", "overlapping_implied_proxy",
                       "double_chance_from_1x2"))
        self.assertEqual(measured["b"]["fair_proxy"]["method"],
                         "double_chance_from_1x2")

    def test_missing_evidence_lowers_support_not_neutral(self):
        fx = fixture()
        fx["oracle_stats"] = {}
        fx["statscoverage"] = {"xg_present": False,
                               "weather_present": False,
                               "elo_present": False}
        fx["verdict"]["coverage"] = {}
        fx["verdict"].pop("story_pick")
        fx["verdict"].pop("story_runner_up")
        measured = self.measure(fx=fx)
        self.assertLess(measured["a"]["values"]["coverage"], 0.55)
        self.assertLess(measured["a"]["values"]["story"], 0.35)
        self.assertIn("story_record_missing",
                      measured["a"]["labels"])
        self.assertIn(measured["a"]["support_label"],
                      ("weakly_supported", "unverifiable"))

    def test_contradicted_and_unmeasured_premises_penalised(self):
        a, b = pair(
            a_over={"odds": 2.40, "probability_source": None,
                    "raw_probability": None, "ev_pct": 90.0,
                    "evidence_ids": ["ev:sr:1:not-in-bucket"]},
            b_over={})
        measured = self.measure(a, b)
        self.assertLess(measured["a"]["values"]["honesty"],
                        measured["b"]["values"]["honesty"])
        codes = {row["code"] for row in measured["a"]["hard_faults"]}
        self.assertIn("contradicted_premise", codes)
        self.assertIn("unsupported_premise", codes)
        self.assertTrue(any(
            row["status"] == "unmeasured"
            for row in measured["a"]["premises"]))

    def test_coherence_uses_related_market_bounds(self):
        a, b = pair(a_over={"raw_probability": 0.95,
                            "interim_probability": 0.95,
                            "ev_pct": 80.5})
        measured = self.measure(a, b)
        self.assertLess(measured["a"]["values"]["coherence"], 0.55)
        self.assertTrue(measured["a"]["coherence_references"])

    def test_both_halves_under_no_is_lawful(self):
        leg = {"market": "Both Halves Under X.5",
               "specifier": "total=1.5", "outcome": "No"}
        a, b = pair(a_over={"leg": leg, "odds": 1.65,
                            "raw_probability": 0.60,
                            "interim_probability": 0.60,
                            "market_family": "both_halves",
                            "audit": {"status": "SUPPORTED",
                                      "leg": leg, "odds": 1.65,
                                      "ts": 1798095600,
                                      "evidence_ids": [
                                          "ev:sr:1:markets"]},
                            "rationale": "GOAT chose Both Halves "
                                         "Under X.5 total=1.5 No "
                                         "at odds 1.65. Story: GOALS."})
        measured = self.measure(a, b)
        codes = {row["code"]
                 for row in measured["a"]["hard_faults"]}
        self.assertNotIn("pending_direction_adjudication", codes)
        self.assertNotIn("banned_direction", codes)
        self.assertFalse(arbiter_card.is_banned_leg(
            {"market_name": leg["market"],
             "specifier": leg["specifier"],
             "outcome": leg["outcome"]}))
        self.assertTrue(arbiter_card.is_banned_leg(
            {"market_name": leg["market"],
             "specifier": leg["specifier"],
             "outcome": "Yes"}))


class CheckerAndScorecard(unittest.TestCase):
    def packet(self, a_over=None, b_over=None):
        a, b = pair(a_over, b_over)
        fx = fixture()
        measured = arbiter_core.measure_common_evidence(
            fx, a, b, now_ts=1798095600)
        for card_row, key in ((a, "a"), (b, "b")):
            card_row["common_evidence"] = measured[key]
            card_row["fair_probability"] = (
                measured[key]["fair_proxy"]["probability"])
        bucket = {
            "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_ts": 1798146000, "bucket_hash": "bucket-1",
            "legs": [
                {"market": m["market_name"],
                 "specifier": m["specifier"],
                 "outcome": o["outcome"]}
                for m in fx["raw_markets"] for o in m["outcomes"]],
            "evidence_ids": fx["evidence_ids"],
            "fixture": fx,
        }
        packet, order = arbiter_core.build_factcheck_packet(
            bucket, a, b, seed="fixed-seed")
        return packet, order, a, b, bucket

    def test_checker_soft_evidence_decisive_without_hard_faults(self):
        packet, order, _a, _b, _bucket = self.packet()
        out = arbiter_core.deterministic_evidence_checker(packet)
        winner = order[0] if out["verdict"] == "A_stands" else order[1]
        self.assertEqual(winner, "a")
        self.assertTrue(out["killed_premises"] == [] or all(
            row["evidence_id"] in packet["evidence_ids"]
            for row in out["killed_premises"]))

    def test_checker_hard_fault_outweighs_soft_evidence(self):
        banned = {"market": "Over/Under",
                  "specifier": "total=2.5", "outcome": "Under 2.5"}
        packet, order, _a, _b, _bucket = self.packet(a_over={
            "leg": banned, "odds": 1.90,
            "audit": {"status": "SUPPORTED", "leg": banned,
                      "odds": 1.90, "ts": 1798095600,
                      "evidence_ids": ["ev:sr:1:markets"]},
            "rationale": "GOAT chose Over/Under total=2.5 "
                         "Under 2.5 at odds 1.90. Story: GOALS."})
        out = arbiter_core.deterministic_evidence_checker(packet)
        winner = order[0] if out["verdict"] == "A_stands" else order[1]
        self.assertEqual(winner, "b")

    def test_scorecard_uses_common_values_not_unlike_fields(self):
        _packet, _order, a, b, _bucket = self.packet()
        scores = {"a": arbiter_core.score_card(a),
                  "b": arbiter_core.score_card(b)}
        normalized = arbiter_core.normalize_like_for_like(a, b, scores)
        self.assertEqual(normalized, [])
        self.assertGreater(scores["a"]["components"]["story"],
                           scores["b"]["components"]["story"])
        self.assertEqual(scores["a"]["missing"], [])
        self.assertEqual(scores["b"]["missing"], [])

    def test_judge_invalid_and_unavailable_fall_back_to_evidence(self):
        _packet, _order, a, b, bucket = self.packet()
        invalid = arbiter_core.arbitrate(
            bucket, copy.deepcopy(a), copy.deepcopy(b),
            now_ts=1798095600, booking_ts=1798095600,
            checker=lambda packet, feedback=None, route=None: {
                "verdict": "invent_third_pick"})
        self.assertEqual(invalid["chosen_engine"], "goat")
        self.assertEqual(invalid["judge_fallback_cause"],
                         "invalid_twice")
        self.assertIn("evidence_measurements", invalid)

        def down(packet, feedback=None, route=None):
            raise RuntimeError("provider unavailable")

        unavailable = arbiter_core.arbitrate(
            bucket, copy.deepcopy(a), copy.deepcopy(b),
            now_ts=1798095600, booking_ts=1798095600, checker=down)
        self.assertEqual(unavailable["chosen_engine"], "goat")
        self.assertEqual(unavailable["judge_fallback_cause"],
                         "unavailable")

    def test_both_halves_no_only_pick_stands_lawfully(self):
        leg = {"market": "Both Halves Under X.5",
               "specifier": "total=1.5", "outcome": "No"}
        _packet, _order, a, b, bucket = self.packet(a_over={
            "leg": leg, "odds": 1.65,
            "raw_probability": 0.60,
            "interim_probability": 0.60,
            "market_family": "both_halves",
            "audit": {"status": "SUPPORTED", "leg": leg,
                      "odds": 1.65, "ts": 1798095600,
                      "evidence_ids": ["ev:sr:1:markets"]},
            "rationale": "GOAT chose Both Halves Under X.5 "
                         "total=1.5 No at odds 1.65. Story: GOALS."})
        b = dict(b, verdict="no_bet", leg=None, odds=None,
                 no_bet_reason="oracle_no_pick")
        b.pop("common_evidence", None)
        record = arbiter_core.arbitrate(
            bucket, a, b, now_ts=1798095600,
            booking_ts=1798095600)
        self.assertEqual(record["chosen_engine"], "goat")
        self.assertFalse(record["producer_fault"])
        self.assertNotIn("pending_direction_adjudication",
                         record["gate_failures"]["a"])
        self.assertNotIn("banned_direction",
                         record["gate_failures"]["a"])
        self.assertNotEqual(record["support_label"],
                            "not_supported")

    def test_oracle_no_pick_and_stale_odds_named(self):
        _packet, _order, a, b, bucket = self.packet(
            a_over={"odds_age_s": 999999})
        b = dict(b, verdict="no_bet", leg=None, odds=None,
                 no_bet_reason="oracle_no_pick")
        b.pop("common_evidence", None)
        record = arbiter_core.arbitrate(
            bucket, a, b, now_ts=1798095600,
            booking_ts=1798095600)
        self.assertEqual(record["chosen_engine"], "goat")
        self.assertIn("stale_input:odds_age",
                      record["gate_failures"]["a"])
        self.assertLess(
            record["evidence_measurements"]["a"]["values"]
            ["freshness"], 0.2)


if __name__ == "__main__":
    unittest.main()
