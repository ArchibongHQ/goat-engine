"""Synthetic tests for Arbiter producers.

Doctrine under test: Arbiter live must pick GOAT or Oracle, never
reject both, never invent, never swap. Both producers always emit
a pick from the same frozen bucket, even when the GOAT verdict
label says No bet or the pick is not slip eligible.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card as ac
import arbiter_producers as prod

NOW = 1797762000  # 2026-12-20 09:00 WAT
CREATED = "2026-12-20T08:00:00+01:00"


def event(**over):
    row = {
        "eventId": "sr:match:1",
        "home": "Home FC", "away": "Away FC",
        "kickoff_wat": "2026-12-20T15:00:00+01:00",
        "league": "Test League",
        "odds": {"markets": [
            {"name": "1X2", "specifier": "",
             "outcomes": [{"desc": "Home", "odds": "1.90"},
                          {"desc": "Draw", "odds": "3.40"},
                          {"desc": "Away", "odds": "4.20"}]},
            {"name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over": 2.10, "Under": 1.70}},
            {"name": "Over/Under", "specifier": "total=1.5",
             "outcomes": {"Over": 1.35, "Under": 3.10}},
            {"name": "GG/NG", "specifier": "",
             "outcomes": {"Yes": 1.85, "No": 1.90}},
            {"name": "Handicap", "specifier": "hcp=-0.5",
             "outcomes": {"Home": 1.95, "Away": 1.85}},
            {"name": "Double Chance", "specifier": "",
             "outcomes": {"1X": 1.25, "12": 1.32, "X2": 1.95}},
            {"name": "Mystery Market", "specifier": "x=1",
             "outcomes": {"Yes": 2.00, "No": 1.80}},
            {"name": "Broken Market", "specifier": "",
             "outcomes": {"Yes": "bad"}},
        ]},
        "stats": {
            "home": {"goals_for_home": 2.1, "goals_against_home": 0.9},
            "away": {"goals_for_away": 1.0, "goals_against_away": 1.8},
            "league_home_goals": 1.45, "league_away_goals": 1.15,
            "api_key": "must-not-travel",
        },
    }
    row.update(over)
    return row


def verdict(**over):
    row = {
        "eventId": "sr:match:1",
        "story": "GOALS_HIGH",
        "story_scores": {"GOALS_HIGH": {"score": 0.82}},
        "central": {"mu_total": 3.1, "mu_home": 1.9, "mu_away": 1.2},
        "selection": {"market": "Over/Under", "outcome": "Over 2.5",
                      "line": 2.5, "odds": 2.10, "p_stats": 0.60,
                      "p_fair": 0.45, "final_p": 0.55, "ev": 0.10,
                      "eligible": True},
        "legs": [{"market": "GG/NG", "outcome": "Yes", "specifier": ""}],
        "rationale": "Both teams score and concede at a high rate.",
        "one_engine": {"coverage": {"present": {"xg": True,
                                                "stats": True,
                                                "elo": False}}},
        "slip_eligible": True,
    }
    row.update(over)
    return row


def bucket(events=None, verdicts=None):
    return prod.build_bucket(events or [event()],
                             verdicts or [verdict()], CREATED)


class BucketBuilder(unittest.TestCase):
    def test_bucket_freezes_and_strips_secrets(self):
        packet = bucket()
        ac.verify_bucket_packet(packet)
        self.assertEqual(packet["fixture_ids"], ["sr:match:1"])
        self.assertNotIn("must-not-travel", str(packet))
        fixture = packet["fixtures"][0]
        self.assertTrue(fixture["evidence_ids"])
        self.assertEqual(fixture["invalid_markets"][0]["market_name"],
                         "Broken Market")
        tampered = copy.deepcopy(packet)
        tampered["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.9
        with self.assertRaises(ac.CardError):
            ac.verify_bucket_packet(tampered)

    def test_bucket_streams_generators_and_names_missing_verdict(self):
        packet = prod.build_bucket(iter([event()]), iter([verdict()]),
                                   CREATED)
        self.assertEqual(packet["producer_meta"]["fixtures"], 1)
        with self.assertRaisesRegex(prod.ProducerError, "no GOAT verdict"):
            prod.build_bucket([event()], [], CREATED)
        skipped = prod.build_bucket([event(), event(eventId="sr:match:2")],
                                    [verdict()], CREATED,
                                    require_verdict=False)
        self.assertEqual(skipped["producer_meta"]["skipped_event_ids"],
                         ["sr:match:2"])


class GoatProducer(unittest.TestCase):
    def test_analysis_pick_always_even_no_bet_label_ineligible(self):
        packet = bucket(verdicts=[verdict(
            no_bet=True, no_bet_reason_code="thin_data",
            slip_eligible=False)])
        card = prod.produce_goat_card(packet, "sr:match:1", NOW)
        self.assertEqual(card["decision"], "pick")
        self.assertEqual(card["leg"], {
            "market_name": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over"})
        self.assertEqual(card["odds"], 2.10)
        self.assertEqual(card["probability"], 0.55)
        self.assertTrue(card["core"]["no_bet_label"])
        self.assertFalse(card["core"]["slip_eligible"])
        self.assertIn("No bet", card["rationale"])
        ac.validate_card(card, packet, "goat")

    def test_manifest_covers_every_raw_market(self):
        packet = bucket()
        card = prod.produce_goat_card(packet, "sr:match:1", NOW)
        raw = {(m["market_name"], m["specifier"])
               for m in packet["fixtures"][0]["raw_markets"]}
        seen = {(r["market_name"], r["specifier"])
                for r in card["market_manifest"]}
        self.assertEqual(seen, raw)
        self.assertEqual(card["core"]["invalid_markets"][0]["market_name"],
                         "Broken Market")

    def test_missing_or_ambiguous_pick_raises_never_swaps(self):
        bad = verdict(selection={"market": "Corners", "outcome": "Over 9.5",
                                 "line": 9.5, "final_p": 0.6})
        with self.assertRaisesRegex(prod.ProducerError, "no swap"):
            prod.produce_goat_card(bucket(verdicts=[bad]),
                                   "sr:match:1", NOW)
        vague = verdict(selection={"market": "Over/Under",
                                   "outcome": "Over", "final_p": 0.6})
        with self.assertRaisesRegex(prod.ProducerError, "no guess"):
            prod.produce_goat_card(bucket(verdicts=[vague]),
                                   "sr:match:1", NOW)

    def test_banned_goat_read_pivots_to_offered_allowed_leg(self):
        banned = verdict(selection={"market": "Over/Under",
                                    "outcome": "Under 2.5", "line": 2.5,
                                    "final_p": 0.65})
        card = prod.produce_goat_card(bucket(verdicts=[banned]),
                                      "sr:match:1", NOW)
        self.assertFalse(prod.is_banned(card["leg"]))
        self.assertEqual(card["pivot_from"]["outcome"], "Under")
        self.assertIn("pivoted", card["core"]["pivot_record"])


class OracleProducer(unittest.TestCase):
    def test_oracle_pick_from_bucket_stats_grid(self):
        packet = bucket()
        card = prod.produce_oracle_card(packet, "sr:match:1", NOW)
        self.assertEqual(card["decision"], "pick")
        self.assertEqual(card["core"]["engine_version"],
                         prod.ORACLE_VERSION)
        self.assertEqual(card["core"]["lambda_source"],
                         "venue_split_rates_shrunk_to_league")
        self.assertGreater(card["core"]["lambda_home"],
                           card["core"]["lambda_away"])
        self.assertFalse(prod.is_banned(card["leg"]))
        ac.validate_card(card, packet, "oracle")
        raw = {(m["market_name"], m["specifier"])
               for m in packet["fixtures"][0]["raw_markets"]}
        seen = {(r["market_name"], r["specifier"])
                for r in card["market_manifest"]}
        self.assertEqual(seen, raw)
        unmodeled = [r for r in card["market_manifest"]
                     if r["disposition"] == "market_unmodeled"]
        self.assertTrue(any(r["market_name"] == "Mystery Market"
                            for r in unmodeled))

    def test_oracle_never_reads_goat_verdict(self):
        first = prod.produce_oracle_card(bucket(), "sr:match:1", NOW)
        other = verdict(selection={"market": "1X2", "outcome": "Away",
                                   "final_p": 0.9})
        second = prod.produce_oracle_card(bucket(verdicts=[other]),
                                          "sr:match:1", NOW)
        self.assertEqual(first["leg"], second["leg"])
        self.assertEqual(first["probability"], second["probability"])

    def test_oracle_low_goals_pivots_off_under_and_gg_no(self):
        low = event(stats={
            "home": {"goals_for_home": 0.6, "goals_against_home": 0.5},
            "away": {"goals_for_away": 0.5, "goals_against_away": 0.6},
            "league_home_goals": 1.0, "league_away_goals": 0.8})
        card = prod.produce_oracle_card(bucket(events=[low]),
                                        "sr:match:1", NOW)
        self.assertFalse(prod.is_banned(card["leg"]))
        self.assertIsNotNone(card["pivot_from"])
        self.assertTrue(prod.is_banned(card["pivot_from"]))

    def test_oracle_market_implied_fallback_is_named(self):
        bare = event(stats={})
        card = prod.produce_oracle_card(bucket(events=[bare]),
                                        "sr:match:1", NOW)
        self.assertEqual(card["decision"], "pick")
        self.assertIn("fallback", card["core"]["lambda_source"])
        self.assertEqual(card["coverage"]["stats_rates"], 0.0)
        self.assertIn("fallback is named", card["rationale"])


class AuditStampAndPair(unittest.TestCase):
    def test_fresh_stamp_supported_only_when_rederived(self):
        packet = bucket()
        pair = prod.produce_pair(packet, "sr:match:1", NOW)
        self.assertTrue(pair["must_pick_one"])
        self.assertFalse(pair["reject_both_allowed"])
        for card in (pair["goat_card"], pair["oracle_card"]):
            self.assertEqual(card["decision"], "pick")
            self.assertEqual(card["core"]["audit"]["status"], "SUPPORTED")
            check = prod.verify_audit_stamp(packet, "sr:match:1", card, NOW)
            self.assertEqual(check["status"], "SUPPORTED")

    def test_stale_and_mismatch_stamps_are_named(self):
        packet = bucket()
        card = prod.produce_goat_card(packet, "sr:match:1", NOW)
        stale = prod.verify_audit_stamp(
            packet, "sr:match:1", card, NOW + prod.AUDIT_MAX_AGE_S + 1)
        self.assertEqual(stale["status"], "STALE")
        self.assertIn("audit_stale", stale["reasons"])
        forged = copy.deepcopy(card)
        forged["core"]["audit"]["odds"] = 9.99
        check = prod.verify_audit_stamp(packet, "sr:match:1", forged, NOW)
        self.assertEqual(check["status"], "MISMATCH")
        self.assertIn("odds_mismatch", check["reasons"])
        invented = copy.deepcopy(card)
        invented["core"]["audit"]["leg"] = {
            "market": "Corners", "market_name": "Corners",
            "specifier": "total=9.5", "outcome": "Over"}
        check = prod.verify_audit_stamp(packet, "sr:match:1", invented, NOW)
        self.assertNotEqual(check["status"], "SUPPORTED")
        self.assertIn("leg_not_in_bucket", check["reasons"])

    def test_board_pairs_every_fixture(self):
        second_event = event(eventId="sr:match:2", home="C FC", away="D FC")
        second_verdict = verdict(eventId="sr:match:2")
        packet = prod.build_bucket([event(), second_event],
                                   [verdict(), second_verdict], CREATED)
        board = prod.produce_board(packet, NOW)
        self.assertEqual(len(board), 2)
        for pair in board:
            self.assertEqual(pair["goat_card"]["decision"], "pick")
            self.assertEqual(pair["oracle_card"]["decision"], "pick")
            self.assertEqual(pair["bucket_hash"], packet["bucket_hash"])


if __name__ == "__main__":
    unittest.main()


class LiveBundle(unittest.TestCase):
    def test_bundle_feeds_live_runner_must_pick_one(self):
        import arbiter_live
        bundle = prod.build_live_bundle(bucket(), NOW)
        self.assertEqual(bundle["mode"], "live")
        self.assertTrue(bundle["must_pick_one"])
        self.assertFalse(bundle["reject_both_allowed"])
        result = arbiter_live.run_live(bundle)
        self.assertEqual(result["summary"]["fixtures"], 1)
        self.assertEqual(result["summary"]["chosen"], 1)
        self.assertEqual(result["summary"]["reject_both"], 0)
        self.assertIn(result["fixtures"][0]["record"]["chosen_engine"],
                      ("goat", "oracle"))


class OracleSecondBrainAdapter(unittest.TestCase):
    def test_enrichment_features_row_feeds_oracle_tier_one(self):
        bare = event(stats={})
        enrichment = {
            "eventId": "sr:match:1",
            "goal_timing": {
                "home": {"matches_with_data": 10,
                         "goals_scored_total": 21,
                         "goals_conceded_total": 9},
                "away": {"matches_with_data": 10,
                         "goals_scored_total": 10,
                         "goals_conceded_total": 18}},
            "non_goal_rates": {
                "home": {"corners": {"for_avg": 5.5,
                                     "against_avg": 4.0}},
                "away": {"corners": {"for_avg": 4.5,
                                     "against_avg": 6.0}}},
        }
        packet = prod.build_bucket([bare], [verdict()], CREATED,
                                   enrichments=[enrichment])
        fixture = packet["fixtures"][0]
        self.assertTrue(fixture["oracle_features"]
                        ["scoring_rates_present"])
        self.assertEqual(fixture["oracle_features"]["home"]
                         ["goals_for_home"], 2.1)
        card = prod.produce_oracle_card(packet, "sr:match:1", NOW)
        self.assertEqual(card["core"]["forced_pick_tier"],
                         "tier_1_stats_grid")
        self.assertTrue(card["core"]["oracle_adapter"]
                        ["enrichment_present"])
        self.assertFalse(card["core"]["oracle_adapter"]
                         ["live_hp_oracle_ran"])
        self.assertIn("Forced pick tier", card["rationale"])

    def test_fence_before_ranking_and_tier_named(self):
        card = prod.produce_oracle_card(bucket(), "sr:match:1", NOW)
        fence = card["core"]["direction_fence"]
        self.assertTrue(fence["applied_before_ranking"])
        self.assertGreater(fence["banned_legs_excluded"], 0)
        self.assertEqual(
            fence["allowed_legs_ranked"]
            + fence["banned_legs_excluded"],
            card["core"]["oracle_adapter"]["all_outcomes"])
        self.assertFalse(prod.is_banned(card["leg"]))
        self.assertIn(card["core"]["forced_pick_tier"],
                      ("tier_1_stats_grid",
                       "tier_2_market_implied_grid",
                       "tier_3_league_prior_grid",
                       "tier_4_fair_price_pivot"))

    def test_market_implied_tier_two_named(self):
        card = prod.produce_oracle_card(
            bucket(events=[event(stats={})]), "sr:match:1", NOW)
        self.assertEqual(card["core"]["forced_pick_tier"],
                         "tier_2_market_implied_grid")
        self.assertEqual(card["core"]["oracle_adapter"]
                         ["features_missing"],
                         ["home.goals_for", "home.goals_against",
                          "away.goals_for", "away.goals_against"])
