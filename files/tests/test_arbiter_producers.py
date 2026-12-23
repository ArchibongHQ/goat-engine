"""Synthetic tests for Arbiter producers.

Doctrine under test: Oracle works exactly as imported, through
the adapter, with no modifications. The Arbiter fact-checks and
verifies both cards and chooses whichever pick aligns best with
the data, at whatever odds GOAT or Oracle chose. It never rejects
both, never invents, and never swaps. Oracle may honestly return
no pick, and that decision travels unchanged while the GOAT
analysis pick stands.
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
    def test_oracle_without_native_stats_returns_honest_no_pick(self):
        packet = bucket()
        card = prod.produce_oracle_card(packet, "sr:match:1", NOW)
        self.assertEqual(card["decision"], "no_bet")
        self.assertIsNone(card["leg"])
        self.assertIn("insufficient stats",
                      card["core"]["oracle_no_bet_reason"])
        self.assertTrue(card["core"]["oracle_missing_features"])
        self.assertEqual(card["core"]["oracle_imported_revision"],
                         "40ddf8a")
        ac.validate_card(card, packet, "oracle")
        raw = {(m["market_name"], m["specifier"])
               for m in packet["fixtures"][0]["raw_markets"]}
        seen = {(r["market_name"], r["specifier"])
                for r in card["market_manifest"]}
        self.assertEqual(seen, raw)

    def test_oracle_never_reads_goat_verdict(self):
        first = prod.produce_oracle_card(bucket(), "sr:match:1", NOW)
        other = verdict(selection={"market": "1X2", "outcome": "Away",
                                   "final_p": 0.9})
        second = prod.produce_oracle_card(bucket(verdicts=[other]),
                                          "sr:match:1", NOW)
        self.assertEqual(first["decision"], second["decision"])
        self.assertEqual(first["no_bet_reason"],
                         second["no_bet_reason"])


class AuditStampAndPair(unittest.TestCase):
    def test_fresh_stamp_supported_only_when_rederived(self):
        packet = bucket()
        pair = prod.produce_pair(packet, "sr:match:1", NOW)
        self.assertTrue(pair["must_pick_one"])
        self.assertFalse(pair["reject_both_allowed"])
        goat = pair["goat_card"]
        self.assertEqual(goat["decision"], "pick")
        self.assertEqual(goat["core"]["audit"]["status"], "SUPPORTED")
        check = prod.verify_audit_stamp(packet, "sr:match:1", goat, NOW)
        self.assertEqual(check["status"], "SUPPORTED")
        # Oracle had no native statistics in this bucket, so its
        # honest no pick stands and nothing was invented for it.
        self.assertEqual(pair["oracle_card"]["decision"], "no_bet")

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
            self.assertIn(pair["oracle_card"]["decision"],
                          ("pick", "no_bet"))
            self.assertEqual(pair["bucket_hash"], packet["bucket_hash"])


def _no_pick_results(fixtures):
    return [{"chosen": None, "status": "no_pick",
             "reason": "Oracle returned no pick for this fixture.",
             "no_bet_reason": "oracle_no_pick",
             "coverage": {}, "priced_market_keys": []}
            for _ in fixtures]


def _board_packet(count=3):
    events = [event(eventId="sr:match:%d" % i,
                    home="Home %d FC" % i, away="Away %d FC" % i)
              for i in range(1, count + 1)]
    verdicts = [verdict(eventId="sr:match:%d" % i)
                for i in range(1, count + 1)]
    return prod.build_bucket(events, verdicts, CREATED)


class VerifyOncePerBoard(unittest.TestCase):
    """The whole packet is hashed at the start and end of one
    produce run, never once per fixture per card. A tampered
    packet refuses exactly as before, tampering with the original
    after the first verify cannot change the picks, and mutation
    inside the run still refuses before anything is returned."""

    def _run_board(self, packet, oracle_many):
        original = prod.oracle_adapter.run_oracle_many
        prod.oracle_adapter.run_oracle_many = oracle_many
        try:
            return prod.produce_board(packet, NOW)
        finally:
            prod.oracle_adapter.run_oracle_many = original

    def test_board_hashes_packet_twice_not_per_fixture(self):
        packet = _board_packet(3)
        calls = []
        original = ac.verify_bucket_packet

        def counting(pkt):
            calls.append(pkt["bucket_hash"])
            return original(pkt)

        ac.verify_bucket_packet = counting
        try:
            board = self._run_board(
                packet,
                lambda fixtures, now_ts: _no_pick_results(fixtures))
        finally:
            ac.verify_bucket_packet = original
        self.assertEqual(len(board), 3)
        self.assertEqual(len(calls), 2)
        for pair in board:
            self.assertEqual(pair["goat_card"]["decision"], "pick")
            self.assertEqual(pair["oracle_card"]["decision"], "no_bet")

    def test_tampered_packet_refuses_before_any_card(self):
        packet = _board_packet(2)
        packet["fixtures"][0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.9
        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            self._run_board(
                packet,
                lambda fixtures, now_ts: _no_pick_results(fixtures))

    def test_tamper_after_first_verify_cannot_change_picks(self):
        packet = _board_packet(2)
        clean = self._run_board(
            copy.deepcopy(packet),
            lambda fixtures, now_ts: _no_pick_results(fixtures))

        def tamper_original(fixtures, now_ts):
            # This runs after the snapshot verify. Mutating the
            # caller's packet here must not reach the picks.
            packet["fixtures"][0]["raw_markets"][0]["outcomes"][0][
                "odds"] = 9.9
            packet["fixtures"][0]["home"] = "Tampered FC"
            return _no_pick_results(fixtures)

        board = self._run_board(packet, tamper_original)
        self.assertEqual(board, clean)

    def test_mutation_inside_run_refuses_and_returns_nothing(self):
        packet = _board_packet(2)

        def mutate_snapshot(fixtures, now_ts):
            fixtures[0]["raw_markets"][0]["outcomes"][0]["odds"] = 9.9
            return _no_pick_results(fixtures)

        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            self._run_board(packet, mutate_snapshot)

    def test_wrong_digest_missing_fields_and_empty_board(self):
        packet = _board_packet(1)
        wrong = copy.deepcopy(packet)
        wrong["bucket_hash"] = "0" * 64
        with self.assertRaisesRegex(ac.CardError,
                                    "bucket hash mismatch"):
            self._run_board(
                wrong,
                lambda fixtures, now_ts: _no_pick_results(fixtures))
        with self.assertRaises(ac.CardError):
            prod.produce_board({}, NOW)
        body = {"schema": ac.SCHEMA, "universe": ac.UNIVERSE,
                "created_at": CREATED, "fixtures": []}
        empty = dict(body, bucket_hash=ac.bucket_hash(body),
                     fixture_ids=[])
        self.assertEqual(
            self._run_board(
                empty,
                lambda fixtures, now_ts: _no_pick_results(fixtures)),
            [])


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
