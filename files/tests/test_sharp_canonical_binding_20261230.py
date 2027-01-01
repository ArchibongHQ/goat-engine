"""Canonical sharp record binding (Peter: max age 30 min, 30 Dec 2026).

Failing-first: bare odds lists, SportyBet as sharp, stale, wrong
event/market/specifier/outcome, incomplete partition, inactive and
ambiguous fixture matches must all refuse by name.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sharp_record as sr
import featured12_builder as f

KO = "2026-12-30T20:00:00+01:00"
CAP = "2026-12-30T19:45:00+01:00"  # 15 min before kickoff

def record(**kw):
    d = {"event_id": "sr:match:1", "provider": "oddspapi",
         "bookmaker": "pinnacle", "captured_at": CAP, "kickoff": KO,
         "market": "1X2", "specifier": "", "active": True,
         "outcomes": {"Home": 1.45, "Draw": 4.20, "Away": 6.50},
         "target_outcome": "Home"}
    d.update(kw); return d

def leg(**kw):
    d = {"event_id": "sr:match:1", "market": "1X2", "specifier": "",
         "outcome": "Home", "kickoff_iso": KO}
    d.update(kw); return d

class T(unittest.TestCase):
    def test_valid_pinnacle_1x2(self):
        ok, reason, norm = sr.validate_sharp_record(record(), leg())
        self.assertTrue(ok, reason)
        self.assertEqual(norm["target_odds"], 1.45)
        self.assertEqual(norm["source"], "oddspapi:pinnacle")

    def test_refusals_by_name(self):
        cases = [
            (record(bookmaker="SportyBet"), "SHARP_BOOKMAKER_NOT_APPROVED"),
            (record(bookmaker="named"), "SHARP_BOOKMAKER_NOT_APPROVED"),
            (record(provider=""), "SHARP_PROVIDER_MISSING"),
            (record(event_id="sr:match:2"), "SHARP_EVENT_MISMATCH"),
            (record(market="Over/Under"), "SHARP_MARKET_MISMATCH"),
            (record(specifier="total=2.5"), "SHARP_SPECIFIER_MISMATCH"),
            (record(target_outcome="Draw"), "SHARP_TARGET_MISMATCH"),
            (record(outcomes={"Home": 1.45, "Draw": 4.20}), "SHARP_PARTITION_INCOMPLETE"),
            (record(active=False), "SHARP_INACTIVE"),
            (record(captured_at="2026-12-30T19:29:00+01:00"), "SHARP_STALE"),
            (record(captured_at="2026-12-30T20:01:00+01:00"), "SHARP_AFTER_KICKOFF"),
            (record(captured_at=None), "SHARP_TIMESTAMP_MISSING"),
            (None, "SHARP_RECORD_MISSING"),
            ([1.45, 4.20, 6.50], "SHARP_RECORD_MISSING"),
        ]
        for rec, want in cases:
            ok, reason, _ = sr.validate_sharp_record(rec, leg())
            self.assertFalse(ok, rec)
            self.assertEqual(reason, want, rec)

    def test_boundary_30min_ok(self):
        ok, reason, _ = sr.validate_sharp_record(
            record(captured_at="2026-12-30T19:30:00+01:00"), leg())
        self.assertTrue(ok, reason)

    def test_adapter_only_pinnacle_1x2(self):
        close = {"odds": {"Home": 1.45, "Draw": 4.20, "Away": 6.50},
                 "changed_at": {"Home": CAP, "Draw": CAP, "Away": CAP},
                 "active": {"Home": True, "Draw": True, "Away": True},
                 "market": "1X2", "market_id": "101",
                 "bookmaker": "pinnacle", "provider": "oddspapi"}
        rec = sr.pinnacle_1x2_record(close, "sr:match:1", KO, "Home")
        ok, reason, _ = sr.validate_sharp_record(rec, leg())
        self.assertTrue(ok, reason)
        self.assertIsNone(sr.pinnacle_1x2_record(
            dict(close, market_id="102"), "sr:match:1", KO, "Home"))
        self.assertIsNone(sr.pinnacle_1x2_record(
            dict(close, bookmaker="sportybet"), "sr:match:1", KO, "Home"))

    def test_ambiguous_fixture_refused(self):
        fx = [{"fixtureId": "a", "participant1Name": "Arsenal",
               "participant2Name": "Chelsea", "trueStartTime": KO},
              {"fixtureId": "b", "participant1Name": "Arsenal",
               "participant2Name": "Chelsea", "trueStartTime": KO}]
        fid, reason = sr.match_fixture_unique(fx, "Arsenal", "Chelsea", KO)
        self.assertIsNone(fid); self.assertEqual(reason, "SHARP_FIXTURE_AMBIGUOUS")
        fid, reason = sr.match_fixture_unique(fx[:1], "Arsenal", "Chelsea", KO)
        self.assertEqual(fid, "a")

    def test_featured_bare_list_refused_canonical_admitted(self):
        base = {"event_id": "sr:match:1", "fixture": "A v B", "league": "L",
                "kickoff_iso": KO, "family": "1x2", "market": "1X2",
                "outcome": "Home", "bookie_odds": 1.80, "model_prob": .72,
                "data_tier": 1, "is_senior": True, "thin_data": False,
                "audit_status": "SUPPORTED", "is_signed_arbiter": True,
                "is_main_run": True}
        bare = f.normalize(dict(base, sharp_market_odds=[1.45, 4.20, 6.50],
                                sharp_odds=1.45, sharp_source="pinnacle"))
        self.assertFalse(bare["devig_valid"])
        self.assertEqual(bare["sharp_reason"], "SHARP_RECORD_MISSING")
        good = f.normalize(dict(base, sharp_record=record()))
        self.assertTrue(good["devig_valid"], good.get("sharp_reason"))
        self.assertEqual(good["sharp_source"], "oddspapi:pinnacle")
        self.assertEqual(good["sharp_captured_at"], CAP)

    def test_kickoff_binds_to_leg_not_record(self):
        # Stale against the leg kickoff, fresh against a record kickoff
        # the record carries itself: disagreement refuses by name.
        rec = record(captured_at="2026-12-30T19:20:00+01:00",
                     kickoff="2026-12-30T19:45:00+01:00")
        ok, reason, _ = sr.validate_sharp_record(rec, leg())
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_KICKOFF_MISMATCH")
        # Captured after the leg kickoff, before a later record kickoff.
        rec = record(captured_at="2026-12-30T20:10:00+01:00",
                     kickoff="2026-12-30T20:30:00+01:00")
        ok, reason, _ = sr.validate_sharp_record(rec, leg())
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_KICKOFF_MISMATCH")
        # Unparseable record kickoff is a disagreement, never ignored.
        ok, reason, _ = sr.validate_sharp_record(
            record(kickoff="soon"), leg())
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_KICKOFF_MISMATCH")
        # Same instant in another timezone agrees with the leg.
        ok, reason, _ = sr.validate_sharp_record(
            record(kickoff="2026-12-30T19:00:00Z"), leg())
        self.assertTrue(ok, reason)
        # Record kickoff may be absent; the leg kickoff binds age.
        rec = record(); del rec["kickoff"]
        ok, reason, _ = sr.validate_sharp_record(rec, leg())
        self.assertTrue(ok, reason)
        rec = record(captured_at="2026-12-30T19:15:00+01:00")
        del rec["kickoff"]
        ok, reason, _ = sr.validate_sharp_record(rec, leg())
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_STALE")
        # No leg kickoff: the record cannot supply its own binding.
        bare_leg = leg(); del bare_leg["kickoff_iso"]
        ok, reason, _ = sr.validate_sharp_record(record(), bare_leg)
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_KICKOFF_MISSING")

    def test_unknown_market_declaration_never_admits(self):
        # Flip list 1 Jan 2027: self-declared partition admission
        # retired. Old verdict: exact declaration admitted a two-way
        # Match Winner record. New verdict: SHARP_PARTITION_UNPROVEN
        # whatever declaration rides along.
        mw_leg = leg(market="Match Winner")
        mw = record(market="Match Winner",
                    outcomes={"Home": 1.45, "Away": 2.80})
        for declared in (None, ["Home", "Away"], ["Away", "Home"],
                         ["Home", "Draw", "Away"], "Home,Away",
                         ["Home"], ["Home", "home"], ["Home", ""]):
            rec = dict(mw)
            if declared is not None:
                rec["declared_partition"] = declared
            ok, reason, _ = sr.validate_sharp_record(rec, mw_leg)
            self.assertFalse(ok, declared)
            self.assertEqual(reason, "SHARP_PARTITION_UNPROVEN", declared)
        # Known market: declaration is evidence only. Agreeing serves,
        # malformed and disagreeing refuse by their own names.
        ok, reason, _ = sr.validate_sharp_record(
            record(declared_partition=["Home", "Draw", "Away"]), leg())
        self.assertTrue(ok, reason)
        ok, reason, _ = sr.validate_sharp_record(
            record(declared_partition=["Home", "Away"]), leg())
        self.assertFalse(ok)
        self.assertEqual(reason, "SHARP_DECLARED_PARTITION_MISMATCH")
        ok, reason, _ = sr.validate_sharp_record(
            record(declared_partition="Home,Draw,Away"), leg())
        self.assertFalse(ok)
        self.assertEqual(reason, "SHARP_DECLARED_PARTITION_MALFORMED")

    def test_booking_revalidates_sharp(self):
        # Captured 45 min before kickoff: stale at booking revalidation.
        stale = record(captured_at="2026-12-30T19:15:00+01:00")
        ok, reason = sr.revalidate_for_booking(stale, leg())
        self.assertFalse(ok); self.assertEqual(reason, "SHARP_STALE")
        ok, reason = sr.revalidate_for_booking(record(), leg())
        self.assertTrue(ok, reason)

if __name__ == "__main__":
    unittest.main()
