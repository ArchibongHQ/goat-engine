"""Board gates 31 Dec 2026: early finals reach slips with proof.

Purpose: pin the exact-final coverage, grading family, projection
proof, snapshot stamp, phantom stamp and checklist missing-slips
fixes from the 1 Jan 2027 early withheld board.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class BoardGatesTest(unittest.TestCase):
    def test_half_double_chance_grades_as_halves_not_goal_bounds(self):
        import grading
        pick = {"market": "1st Half - Double Chance",
                "outcome": "Draw or Away",
                "market_family": "goal_bounds", "odds": 1.4}
        self.assertEqual(grading._resolve_family(pick), "halves")

    def test_projection_carries_proof_and_identity(self):
        import arbiter_producer as ap
        final = {"eventId": "sr:match:1", "home": "A", "away": "B",
                 "market": "Handicap", "specifier": "hcp=1.5",
                 "outcome": "Home (+1.5)", "odds": 1.14,
                 "confidence": 84.9, "c_hat": 84.9,
                 "confidence_calibrated": 84.9, "ev_value": -3.2,
                 "lb_ev": -0.1325, "lb_chance": 0.761,
                 "odds_snapshot_id": "acquisition:x",
                 "odds_retrieved_at": "2026-12-31T21:17:45Z",
                 "odds_check": {"checked_at": "2026-12-31T21:17:45Z",
                                "snapshot_id": "acquisition:x",
                                "market": "Handicap",
                                "outcome": "Home (+1.5)",
                                "book_odds": 1.14}}
        leg = dict(final)
        out = ap._repository_leg_projection(leg, {"sr:match:1": final})
        for key in ("home", "away", "c_hat", "confidence_calibrated",
                    "lb_ev", "lb_chance", "odds_check"):
            self.assertEqual(out.get(key), final[key], key)

    def test_provenance_stamps_early_snapshot_and_age(self):
        from datetime import datetime, timezone
        import arbiter_producer as ap
        rows = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "market": "Handicap", "outcome": "Home (+1.5)",
             "odds": 1.14, "odds_retrieved_at": "2026-12-31T21:17:45Z"},
            {"eventId": "sr:match:2", "verdict": "SELECTION",
             "market": "1st Half - Double Chance",
             "outcome": "Draw or Away", "odds": 1.4,
             "odds_retrieved_at": "2026-12-31T21:17:47Z"}]
        ap.stamp_board_provenance(
            rows, now=datetime(2026, 12, 31, 21, 45,
                               tzinfo=timezone.utc), early=True)
        self.assertTrue(all(r["early_pass_done"] for r in rows))
        self.assertEqual(rows[0]["odds_snapshot_id"],
                         rows[1]["odds_snapshot_id"])
        self.assertTrue(rows[1]["odds_check"]["checked_at"])
        self.assertIsNotNone(rows[1]["odds_age_hours"])

    def test_phantom_bindable_nested_event_stamps_true(self):
        # Test-change-reason: refusal is unconditional from
        # 2 Jan 2027 R11. A nested event naming the fixture
        # keeps the factual count, but the bind stamp is
        # always False. A nested event that does not name the
        # row fixture, missing eventId included, mints no
        # count either (security review 1 Jan 2027).
        import arbiter_producer as ap
        market = {"name": "1X2", "outcomes": {"Home": 2.0}}
        rows = [{"eventId": "sr:match:111111114846458",
                 "verdict": "NO_BET",
                 "event": {"odds": {"markets": [market, market]}}}]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])
        self.assertEqual(rows[0]["placeholder_bindable_markets"], 0)
        rows[0]["event"]["eventId"] = rows[0]["eventId"]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])
        self.assertEqual(rows[0]["placeholder_bindable_markets"], 2)
        self.assertEqual(len(rows), 1)

    def test_phantom_unbindable_stamps_false_and_stays(self):
        import arbiter_producer as ap
        rows = [{"eventId": "sr:match:111111110000001",
                 "verdict": "NO_BET", "event": {"odds": {}}}]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])
        self.assertEqual(len(rows), 1)

    def test_phantom_forged_stamp_without_markets_fails(self):
        import arbiter_producer as ap
        rows = [{"eventId": "sr:match:111111110000002",
                 "verdict": "NO_BET",
                 "placeholder_markets_bind": True,
                 "event": {"odds": {"markets": []}}}]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])

    def test_snapshot_future_and_mixed_refused(self):
        from datetime import datetime, timezone
        import arbiter_producer as ap
        now = datetime(2026, 12, 31, 21, 45, tzinfo=timezone.utc)
        rows = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                 "market": "Handicap", "outcome": "Home (+1.5)",
                 "odds": 1.14,
                 "odds_retrieved_at": "2027-01-05T21:17:45Z"}]
        ap.stamp_board_provenance(rows, now=now, early=True)
        self.assertNotIn("odds_snapshot_id", rows[0])

    def test_phantom_nested_other_fixture_refused(self):
        import arbiter_producer as ap
        market = {"name": "1X2", "outcomes": {"Home": 2.0}}
        rows = [{"eventId": "sr:match:111111110000001",
                 "verdict": "NO_BET",
                 "event": {"eventId": "sr:match:111111119999999",
                           "odds": {"markets": [market]}}}]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])

    def test_snapshot_now_none_future_refused_and_mixed(self):
        import arbiter_producer as ap
        rows = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                 "odds_retrieved_at": "2999-01-05T21:17:45Z"}]
        ap.stamp_board_provenance(rows, now=None, early=True)
        self.assertNotIn("odds_snapshot_id", rows[0])
        rows = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "odds_snapshot_id": "snap-A",
             "odds_retrieved_at": "2026-12-31T21:17:45Z",
             "arbiter": {"final_pick": {
                 "odds_snapshot_id": "snap-A"}}},
            {"eventId": "sr:match:2", "verdict": "SELECTION",
             "odds_retrieved_at": "2026-12-31T21:17:47Z",
             "arbiter": {"final_pick": {
                 "odds_snapshot_id": "snap-B"}}}]
        from datetime import datetime, timezone
        ap.stamp_board_provenance(
            rows, now=datetime(2026, 12, 31, 21, 45,
                               tzinfo=timezone.utc))
        self.assertNotIn("odds_snapshot_id", rows[1])

    def test_phantom_forged_count_no_event_refused(self):
        import arbiter_producer as ap
        rows = [{"eventId": "sr:match:111111110000001",
                 "verdict": "NO_BET",
                 "placeholder_markets_bind": True,
                 "placeholder_bindable_markets": 5}]
        ap.stamp_board_provenance(rows)
        self.assertFalse(rows[0]["placeholder_markets_bind"])

    def test_mixed_refresh_surface_clears_tops(self):
        import arbiter_producer as ap
        from datetime import datetime, timezone
        rows = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "odds_snapshot_id": "snap-A",
             "odds_check": {"snapshot_id": "snap-A"},
             "odds_retrieved_at": "2026-12-31T21:17:45Z"},
            {"eventId": "sr:match:2", "verdict": "SELECTION",
             "odds_snapshot_id": "snap-A",
             "odds_check": {"snapshot_id": "snap-A"},
             "arbiter_odds_refresh": {"snapshot_id": "snap-B"},
             "odds_retrieved_at": "2026-12-31T21:17:47Z"}]
        ap.stamp_board_provenance(
            rows, now=datetime(2026, 12, 31, 21, 45,
                               tzinfo=timezone.utc))
        self.assertNotIn("odds_snapshot_id", rows[0])
        self.assertNotIn("snapshot_id", rows[0]["odds_check"])

    def test_stamp_success_with_arbiter_and_malformed_refused(self):
        import arbiter_producer as ap
        from datetime import datetime, timezone
        now = datetime(2026, 12, 31, 21, 45, tzinfo=timezone.utc)
        rows = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                 "market": "Handicap", "outcome": "Home",
                 "odds": 1.14,
                 "odds_retrieved_at": "2026-12-31T21:17:45Z",
                 "arbiter": {"final_pick": {},
                             "arbiter_odds_refresh": {}}}]
        ap.stamp_board_provenance(rows, now=now)
        self.assertTrue(rows[0]["odds_snapshot_id"].startswith(
            "acquisition:"))
        self.assertEqual(
            rows[0]["arbiter"]["arbiter_odds_refresh"][
                "snapshot_id"], rows[0]["odds_snapshot_id"])
        rows[0]["odds_snapshot_id"] = ["forged"]
        ap.stamp_board_provenance(rows, now=now)
        self.assertNotIn("odds_snapshot_id", rows[0])


    def test_forged_single_snapshot_discarded_not_restamped(self):
        import arbiter_producer as ap
        from datetime import datetime, timezone
        rows = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                 "market": "Handicap", "outcome": "Home",
                 "odds": 1.14, "odds_snapshot_id": "FORGED-OLD",
                 "odds_retrieved_at": "2026-12-31T21:17:45Z"}]
        ap.stamp_board_provenance(
            rows, now=datetime(2026, 12, 31, 21, 45,
                               tzinfo=timezone.utc))
        self.assertEqual(
            rows[0]["odds_snapshot_id"],
            "acquisition:2026-12-31T21:17:45Z")
        self.assertEqual(rows[0]["odds_check"]["snapshot_id"],
                         rows[0]["odds_snapshot_id"])

    def test_nested_snapshot_surfaces_mixed_refuse_and_clear(self):
        import arbiter_producer as ap
        from datetime import datetime, timezone
        now = datetime(2026, 12, 31, 21, 45, tzinfo=timezone.utc)
        rows = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                 "market": "Handicap", "outcome": "Home",
                 "odds": 1.14,
                 "odds_retrieved_at": "2026-12-31T21:17:45Z",
                 "event": {"eventId": "sr:match:1",
                           "odds_snapshot_id": "snap-B"},
                 "final_pick": {"odds_check": {
                     "snapshot_id": "snap-D"}},
                 "arbiter": {"final_pick": {"odds_check": {
                     "snapshot_id": "snap-C"}}}}]
        ap.stamp_board_provenance(rows, now=now)
        self.assertNotIn("odds_snapshot_id", rows[0])
        self.assertNotIn("odds_snapshot_id", rows[0]["event"])
        self.assertNotIn(
            "snapshot_id", rows[0]["final_pick"]["odds_check"])
        self.assertNotIn(
            "snapshot_id",
            rows[0]["arbiter"]["final_pick"]["odds_check"])

    def test_projection_stale_checked_at_drops_odds_check(self):
        import arbiter_producer as ap
        final = {"eventId": "sr:match:1", "market": "Handicap",
                 "specifier": "", "outcome": "Home", "odds": 1.14,
                 "odds_snapshot_id": "acquisition:x",
                 "odds_retrieved_at": "2026-12-31T21:17:45Z",
                 "odds_check": {"checked_at": "2020-01-01T00:00:00Z",
                                "snapshot_id": "acquisition:x",
                                "market": "Handicap",
                                "outcome": "Home",
                                "book_odds": 1.14}}
        out = ap._repository_leg_projection(
            dict(final), {"sr:match:1": final})
        self.assertIsNone(out["odds_check"])

    def test_checklist_sha_missing_path_is_none(self):
        import tempfile
        import run_checklist
        with tempfile.TemporaryDirectory() as tmp:
            doc = run_checklist.write_validator_result(
                tmp, generation_id=None, val_exit=1, complete=True,
                by_rule={}, verdicts_path=None,
                slips_path=None, date_label="2027-01-01")
        self.assertIsNone(doc["slips_sha256"])
        self.assertIsNone(doc["verdicts_sha256"])


if __name__ == "__main__":
    unittest.main()


class VariantSnapshotSurfacesTest(unittest.TestCase):
    """Variant spellings on listed holders join collection, stamp and clearing.

    Each variant key must behave exactly like its canonical
    sibling: a lone forged label is discarded and rewritten to
    the derived identity, a mixed or malformed label refuses
    and clears, a refusal clears it, and an absent variant is
    never created on an honest row.
    """

    SURFACES = (
        ("event odds check",
         lambda r: r["event"]["odds_check"], "snapshot_id"),
        ("double chance cover",
         lambda r: r["double_chance_cover"], "odds_snapshot_id"),
        ("arbiter", lambda r: r["arbiter"], "snapshot_id"),
        ("arbiter final pick",
         lambda r: r["arbiter"]["final_pick"], "snapshot_id"),
        ("odds binding",
         lambda r: r["odds_binding"], "snapshot_id"),
        ("row final pick",
         lambda r: r["final_pick"], "snapshot_id"),
        ("row arbiter final pick",
         lambda r: r["arbiter_final_pick"], "snapshot_id"),
        ("dc cover stamp",
         lambda r: r["dc_cover_stamp"], "odds_snapshot_id"),
        ("row odds check",
         lambda r: r["odds_check"], "odds_snapshot_id"),
        ("arbiter odds check",
         lambda r: r["arbiter"]["odds_check"],
         "odds_snapshot_id"),
        ("arbiter final pick odds check",
         lambda r: r["arbiter"]["final_pick"]["odds_check"],
         "odds_snapshot_id"),
        ("row final pick odds check",
         lambda r: r["final_pick"]["odds_check"],
         "odds_snapshot_id"),
        ("row arbiter final pick odds check",
         lambda r: r["arbiter_final_pick"]["odds_check"],
         "odds_snapshot_id"),
        ("event odds check variant",
         lambda r: r["event"]["odds_check"],
         "odds_snapshot_id"),
        ("row arbiter odds refresh",
         lambda r: r["arbiter_odds_refresh"],
         "odds_snapshot_id"),
        ("arbiter odds refresh",
         lambda r: r["arbiter"]["arbiter_odds_refresh"],
         "odds_snapshot_id"),
        ("row claimed probability",
         lambda r: r["claimed_probability"], "snapshot_id"),
        ("arbiter claimed probability",
         lambda r: r["arbiter"]["claimed_probability"],
         "snapshot_id"),
        ("arbiter final pick claimed probability",
         lambda r: r["arbiter"]["final_pick"]
         ["claimed_probability"], "snapshot_id"),
        ("row final pick claimed probability",
         lambda r: r["final_pick"]["claimed_probability"],
         "snapshot_id"),
        ("row arbiter final pick claimed probability",
         lambda r: r["arbiter_final_pick"]
         ["claimed_probability"], "snapshot_id"),
    )

    def _row(self, retrieved="2026-12-31T21:17:45Z"):
        return {"eventId": "sr:match:1", "verdict": "SELECTION",
                "market": "Handicap", "outcome": "Home",
                "odds": 1.14, "odds_retrieved_at": retrieved,
                "event": {"eventId": "sr:match:1",
                          "odds_check": {}},
                "double_chance_cover": {},
                "dc_cover_stamp": {},
                "odds_check": {},
                "arbiter_odds_refresh": {},
                "claimed_probability": {},
                "final_pick": {"odds_check": {},
                               "claimed_probability": {}},
                "arbiter_final_pick": {
                    "odds_check": {},
                    "claimed_probability": {}},
                "arbiter": {
                    "odds_check": {},
                    "arbiter_odds_refresh": {},
                    "claimed_probability": {},
                    "final_pick": {
                        "odds_check": {},
                        "claimed_probability": {}}},
                "odds_binding": {}}

    def _now(self):
        from datetime import datetime, timezone
        return datetime(2026, 12, 31, 21, 45,
                        tzinfo=timezone.utc)

    def test_forged_variant_rewritten_to_derived(self):
        import arbiter_producer as ap
        for name, holder, key in self.SURFACES:
            with self.subTest(surface=name):
                row = self._row()
                holder(row)[key] = "FORGED-VARIANT"
                ap.stamp_board_provenance([row], now=self._now())
                if name == "row odds check":
                    # Replaced wholesale on stamp, so the forged
                    # variant is gone rather than rewritten.
                    self.assertNotIn(key, holder(row))
                else:
                    self.assertEqual(holder(row)[key],
                                     row["odds_snapshot_id"])
                    self.assertTrue(
                        holder(row)[key].startswith(
                            "acquisition:"))

    def test_mixed_variant_refuses_and_clears(self):
        import arbiter_producer as ap
        for name, holder, key in self.SURFACES:
            with self.subTest(surface=name):
                row = self._row()
                row["odds_snapshot_id"] = "snap-A"
                holder(row)[key] = "snap-B"
                ap.stamp_board_provenance([row], now=self._now())
                self.assertNotIn("odds_snapshot_id", row)
                self.assertNotIn(key, holder(row))

    def test_refusal_clears_variant(self):
        import arbiter_producer as ap
        for name, holder, key in self.SURFACES:
            with self.subTest(surface=name):
                # Retrieval far outside the four hour window.
                row = self._row("2026-12-30T21:17:45Z")
                holder(row)[key] = "snap-A"
                ap.stamp_board_provenance([row], now=self._now())
                self.assertNotIn(key, holder(row))

    def test_absent_variant_stays_absent(self):
        import arbiter_producer as ap
        for name, holder, key in self.SURFACES:
            with self.subTest(surface=name):
                row = self._row()
                ap.stamp_board_provenance([row], now=self._now())
                self.assertIn("odds_snapshot_id", row)
                self.assertNotIn(key, holder(row))

    def test_malformed_variant_refuses_and_clears(self):
        import arbiter_producer as ap
        for name, holder, key in self.SURFACES:
            with self.subTest(surface=name):
                row = self._row()
                holder(row)[key] = ["forged"]
                ap.stamp_board_provenance([row], now=self._now())
                self.assertNotIn("odds_snapshot_id", row)
                self.assertNotIn(key, holder(row))
