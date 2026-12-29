#!/usr/bin/env python3
"""NE27 regression tests: the regen report must never again show placeholder
codes for a slip that has a code (2 Dec 2026 incident).

Root causes fixed here:
  1. PLACEMENT — the regen driver wrote codes.json to the regen folder while
     build_report.py reads BASE/codes.json (the run root, holding the MORNING
     board's codes). The driver now archives the morning codes and places
     the regen codes at the run root.
  2. NO RE-RUN — the report was built 67 s before codes.json existed and
     never re-rendered. The driver now re-renders after booking and
     verifies the rendered table shows every booked code, failing loudly.
  3. NAME COLLISION — "Defensible 10" exists in both name sets, so the
     stale report showed the morning code RH3MBW under the regen slip.
     With (1) the builder reads only the current board's codes.
  4. OVERNIGHT GAP — the builder dropped empty-pool slips entirely, so the
     Overnight slip (pool empty, code KWTDBC already booked by the early
     pass) had no row. It now renders as a standing-code row.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py — this file is discovered with the rest)
No booking, no network, no live files: synthetic verdicts + temp dirs only.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
sys.path.insert(0, STAGE)
# Never insert STAGE/run-folder: it does not exist in this repo, but
# the live files dir carries a stale 11 Dec copy there whose
# regenerate_board.py predates apply_post_verify_gate. Putting it
# ahead of STAGE shadowed the real module in sys.modules for every
# later test in the shard (16 Dec suite: selfcheck swap gate ERROR
# and regen e2e step list missing the board gate). Everything this
# file imports lives in STAGE or beside it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import release_gates  # noqa: E402
import slip_builder  # noqa: E402
import regenerate_board as rb  # noqa: E402
from test_slip_structure import make_verdict  # noqa: E402

# build_report.py is loaded from the LIVE files dir (the canonical copy
# under fix), the same way test_build_report.py loads it from a run folder.
_spec = importlib.util.spec_from_file_location(
    "build_report_ne27", os.path.join(STAGE, "build_report.py"))
br = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(br)

CONFIG = os.path.join(STAGE, "slips_config.json")

# The 2 Dec regen codes (display-name map, as book_main_slips.py writes
# them) and the morning codes they must never be mixed with.
# Test-change-reason: strategy slips (17 Dec 2026) display names;
# Steady 2 legged but uncoded, Overnight standing code.
REGEN_CODES = {
    "Steady 2": "", "Steady 5": "XYSRAG",
    "Value Picks": "K85U8B", "Goal Rush": "GFBDCR",
    "Banker Treble": "J5FMKD", "Overnight": "KWTDBC",
}
MORNING_CODES = {
    "Strongest 5": "L5ZH56", "Top 3 treble": "L91HSQ",
    "3 odds slip": "JNKZWS", "Best value 5": "METSR6",
    "Defensible 10": "RH3MBW", "Value acca, max 10": "M9XBZV",
    "Top Best 20": "V3PK9L", "40 best": "Q4LFVK", "Goals": "LEJRWG",
    "Match result": "VFQQ9S", "Handicap & DNB": "XBCF54",
    "Halves": "HS6M69", "Team goals": "GSYH0D", "Corners": "WZR4ZU",
    "Morning": "GU63M3", "Afternoon": "VL0BV3", "Night": "QDCM8X",
    "High-odds acca": "W3RPPS",
}
STALE_WORDING = "updated before the 06:00 delivery"


def with_totals_line(v, odds=1.50, raw_prob=70.0, combined=60.0):
    """Attach the totals inputs: the verdict's evaluated totals best
    line (Over/Under Over 1.5, NE25) and the totals reason pricing
    Over 2.5 and Over 1.5 (W pool, 3 Dec 2026), plus a story pick that
    IS that same line, so the three_odds pool admits it."""
    line = {"market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "market_id": "18", "odds": odds,
            "raw_prob": raw_prob, "combined_score": combined,
            "confidence": 65}
    v["evaluated_families"] = {
        "totals": {
            "best_line": dict(line),
            "reason": (f"Priced: Over 1.5 @{odds} P {raw_prob}% imp "
                       f"66.7%; Over 2.5 @2.00 P 50.0% imp 45.0%."),
            "combined_score": combined}}
    v["goal_verifier"]["agreement"]["story_pick"] = {
        "market": "Over/Under", "outcome": "Over 1.5",
        "specifier": "total=1.5"}
    return v


def board_verdicts():
    """Six identical eligible goals legs: enough for the goals slips, none
    for the match-result / halves / corners / overnight pools (the
    Overnight pool is empty — no early verdicts — which is the (d) case).
    Each also carries the NE25 totals best line so the 3-odds slip builds.

    Test-change-reason: the DS19 slip contract and release gate judge
    every leg on coherent numbers and a fresh audit stamp on the exact
    final leg. The shared make_verdict defaults (confidence 92 against
    odds 1.50, value_edge 5.0, no audited_* stamp) are quarantined as
    implausible/stale, so every slip shipped empty and main() withheld
    the board. Restamp each card coherently on its own numbers
    (confidence = raw_prob = 70, edge and EV derived from the odds,
    audit stamped on market + specifier + outcome + odds). The card
    probability is not matched to the Tier 1 synthetic leg c_hat:
    that leg reconciles internally in the release gate, and faking
    the card to match it would hide the real-board defect."""
    verdicts = []
    for i in range(1, 7):
        v = with_totals_line(make_verdict(i, odds=1.50, raw_prob=70.0,
                                          combined=60.0, edge=5.0,
                                          kickoff="20:45"))
        conf, odds = 70.0, v["odds"]
        v.update(confidence=conf, c_hat=conf, raw_prob=conf,
                 value_edge=round(conf - 100.0 / odds, 2),
                 ev_value=round(conf * odds - 100.0, 2),
                 implied_prob=conf - 8.0, odds_age_hours=1.0,
                 lb_chance=round((v["lb_ev"] + 1.0) / odds, 4),
                 lb_basis="push_included", p_push=0.0,
                 data_tier="Standard", market_family="totals",
                 market_id="18")
        v["score_breakdown"].update(edge=v["value_edge"],
                                    confidence=conf)
        v["goal_verifier"]["evidence_audit"].update(
            audited_market=v["market"],
            audited_specifier=v["specifier"],
            audited_outcome=v["outcome"], audited_odds=odds,
            recomputed_prob=conf)
        verdicts.append(v)
    return verdicts


def events_for(verdicts):
    # The events inventory for the W pool: FT Over 1.5 offered at 1.50
    # (clean lb_ev for the Tier 1 legs, 15 Dec 2026)
    # (strict market id 18) on every fixture.
    return [{"eventId": v["eventId"], "home": v["home"], "away": v["away"],
             "stats": {}, "odds": {"markets": [
                 {"id": "18", "name": "Over/Under",
                  "outcomes": {"Over 1.5": 1.50, "Under 1.5": 3.50}}]}}
            for v in verdicts]


def _write_hard_gate_ready(folder):
    """Ready hard AI Mode enrichment gate record for fixtures.

    Test-change-reason lane 6009: board entry refuses without
    enrichment for all acquired fixtures, so report fixtures
    carry a named zero-fixture empty-pack provenance
    census and matching owner job identity.
    """
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-01",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {"board_date": "2026-12-01", "generation_id": "gen1",
              "queried": 0, "answered": 0, "accepted": 0,
              "joined": 0, "consumed": 0, "rejected": 0,
              "pending": 0, "unavailable": 0, "expired": 0,
              "stop_reason": None, "structured_present": [],
              "acquired_fixture_count": 0,
              "acquired_fixture_coverage": dict(provenance),
              "empty_pack_provenance": dict(provenance)}
    for name, payload in (
            ("aimode_enrichment_census.json", census),
            ("aimode_owner_job.json",
             {"board_date": "2026-12-01",
              "generation_id": "gen1", "tasks": []}),
            ("aimode_owner_answers.json", {})):
        with open(os.path.join(folder, name), "w") as handle:
            json.dump(payload, handle)
class BuildSlipsStandingCodeCase(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.verdicts = board_verdicts()
        self.data = {"verdicts": self.verdicts, "date": "2026-12-02"}

    def test_empty_pool_with_code_renders_standing_row(self):
        slips = br.build_slips(self.verdicts, self.data, codes=REGEN_CODES,
                               events=events_for(self.verdicts))
        by_name = {s["name"]: s for s in slips}
        self.assertIn("Overnight", by_name)
        row = by_name["Overnight"]
        self.assertEqual(row["legs"], [])
        self.assertTrue(row.get("standing_code"))
        self.assertIsNone(row["combined_odds"])
        self.assertIsNone(row["hit_rate"])
        self.assertIn("Standing code", row["note"])
        # The legged slips are untouched by the standing logic.
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Below-half suppression is gone, so
        # Bold 20 is no longer emptied for falling below half
        # its target. On this six-identical-leg board its leg
        # set is identical to the Lottery ticket, and exact
        # duplicate identity still empties it with that reason
        # named. The legged witness is the three-leg Three
        # Odds slip. Key by category, because achieved-odds
        # renaming changes display names.
        by_cat = {s["category"]: s for s in slips}
        self.assertEqual(len(by_cat["three_odds"]["legs"]), 3)
        self.assertEqual(by_cat["bold_20"]["legs"], [])
        self.assertIn("identical leg set",
                      by_cat["bold_20"]["empty_reason"])

    def test_empty_pool_without_code_produces_no_row(self):
        # 11 Dec 2026: an empty category renders a row carrying its
        # real empty reason, never silently dropped.
        codes = {k: v for k, v in REGEN_CODES.items() if k != "Overnight"}
        slips = br.build_slips(self.verdicts, self.data, codes=codes,
                               events=events_for(self.verdicts))
        row = {s["name"]: s for s in slips}["Overnight"]
        self.assertEqual(row["legs"], [])
        self.assertTrue(row["empty_reason"])

    def test_no_codes_arg_preserves_old_behaviour(self):
        slips = br.build_slips(self.verdicts, self.data,
                               events=events_for(self.verdicts))
        row = {s["name"]: s for s in slips}["Overnight"]
        self.assertEqual(row["legs"], [])
        self.assertTrue(row["empty_reason"])


class SlipTableCodeCellCase(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.slips = br.build_slips(board_verdicts(),
                                    {"verdicts": board_verdicts(),
                                     "date": "2026-12-02"},
                                    codes=REGEN_CODES,
                                    events=events_for(board_verdicts()))

    def test_coded_slips_show_their_code_not_a_placeholder(self):
        html_out = br.slip_table(self.slips, REGEN_CODES)
        for code in ("XYSRAG", "K85U8B", "KWTDBC"):
            self.assertIn(code, html_out)
        self.assertNotIn(STALE_WORDING, html_out)
        self.assertNotIn("RH3MBW", html_out)

    def test_legged_slip_without_code_uses_accurate_wording(self):
        html_out = br.slip_table(self.slips, REGEN_CODES)
        # Double Pick (steady_2) has legs but no code in REGEN_CODES.
        self.assertIn("Code not yet booked", html_out)
        self.assertNotIn(STALE_WORDING, html_out)

    def test_standing_row_labels_its_code(self):
        html_out = br.slip_table(self.slips, REGEN_CODES)
        self.assertIn("<b>KWTDBC</b>", html_out)
        self.assertIn("Standing code", html_out)

    def test_no_codes_at_all_says_so_plainly(self):
        html_out = br.slip_table(self.slips, None)
        self.assertIn("will be added to this table once booking completes",
                      html_out)
        self.assertNotIn(STALE_WORDING, html_out)
        self.assertNotIn("before the 06:00 WAT delivery", html_out)


class MainEndToEndCase(unittest.TestCase):
    """Run the fixed builder's main() in a temp dir: the regen codes file
    is what it reads, a stale morning codes file sitting next to it under
    its archived name must never leak in (the (c) collision regression)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ne27-main-")
        self._orig_base = br.BASE
        br.BASE = self.dir
        _write_hard_gate_ready(self.dir)
        verdicts = board_verdicts()
        # Test-change-reason: the 23 Dec 2026 release gate
        # withholds a canonical board that was never promoted by
        # the Arbiter producer. This fixture represents the
        # promoted regeneration board, so it carries the same
        # envelope flag and live card stamp the producer writes.
        # The archived morning codes are unchanged.
        for v in verdicts:
            # Test-change-reason: 24 Dec 2026 release identity
            # invariant compares each selection with its signed
            # Arbiter final, so the fake stamp must carry the
            # final_pick shape the producer writes.
            v["arbiter"] = {
                "mode": "live", "chosen_engine": "goat",
                "final_pick": (
                    {"market": v.get("market"),
                     "specifier": v.get("specifier") or "",
                     "outcome": v.get("outcome")}
                    if v.get("verdict") == "SELECTION"
                    and v.get("market") else None)}
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts, "date": "2026-12-02",
                       "arbiter_promoted": True}, f)
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump(events_for(verdicts), f)
        with open(os.path.join(self.dir, "codes.json"), "w") as f:
            json.dump({"date": "2026-12-02", "codes": REGEN_CODES}, f)
        # The archived morning codes: present in the same directory, under
        # the name place_regen_codes() gives them. The builder must ignore
        # this file entirely — it reads only BASE/codes.json.
        with open(os.path.join(self.dir, "codes_morning_2026-12-02.json"),
                  "w") as f:
            json.dump({"date": "2026-12-02", "codes": MORNING_CODES}, f)

    def tearDown(self):
        br.BASE = self._orig_base
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_report_shows_regen_codes_and_never_morning_codes(self):
        br.main([])
        with open(os.path.join(self.dir, "release_gate.json"),
                  encoding="utf-8") as f:
            gate = json.load(f)
        self.assertTrue(
            gate["checks"]["arbiter_promotion"]["passed"])
        with open(os.path.join(self.dir, "report.html"),
                  encoding="utf-8") as f:
            html_out = f.read()
        for code in ("XYSRAG", "K85U8B", "KWTDBC"):
            self.assertIn(code, html_out)
        self.assertNotIn("RH3MBW", html_out)
        self.assertNotIn("L5ZH56", html_out)
        self.assertNotIn(STALE_WORDING, html_out)
        self.assertIn("Standing code", html_out)
        # slips.json carries empty categories with their empty
        # reason (11 Dec 2026); standing-code rows stay out.
        with open(os.path.join(self.dir, "slips.json")) as f:
            written = json.load(f)["slips"]
        self.assertNotIn("Overnight", [s["name"] for s in written])
        self.assertTrue(all(s["legs"] or s.get("empty_reason")
                            for s in written))


def _table_html(rows):  # F-333: honesty section required
    """Minimal slip-codes table: rows is a list of (display, legs, code_html)."""
    body = "".join(
        f"<tr><td>{i}. {d}</td><td class='num'>{n}</td>"
        f"<td class='num'>1.00</td><td class='num'>—</td><td>{c}</td></tr>"
        for i, (d, n, c) in enumerate(rows, 1))
    return ("<h2 id='board-honesty'>Board honesty, eligibility and "
            "coverage</h2>"
            "<table><tr><th>Category</th><th>Legs</th><th>Combined odds</th>"
            "<th>Est. hit rate</th><th>Code</th></tr>" + body + "</table>")


class SyntheticLegReconciliationCase(unittest.TestCase):
    """NE27 code defect: synthetic Tier 1/family legs lost their
    exact-leg audit in projection, so the release gate judged
    them against the fixture card. The audit fields now ride
    through both projections and the gate reconciles synthetic
    legs internally, fail closed."""

    def _tier1_leg(self):
        v = board_verdicts()[0]
        r = {"eventId": v["eventId"], "home": v["home"],
             "away": v["away"], "league": v["league"],
             "ft_over15_odds": 1.50, "p_model_pct": 82.0,
             "p_market_pct": 78.0, "c_hat": 77.2}
        return v, slip_builder._tier1_synthetic_leg(v, r)

    def test_projections_carry_exact_leg_audit_fields(self):
        _v, leg = self._tier1_leg()
        for proj in (slip_builder.leg_object(leg),
                     br._leg_object(leg)):
            self.assertEqual(proj["goal_verifier"],
                             leg["goal_verifier"])
            self.assertEqual(proj["odds_age_hours"], 1.0)
            self.assertIs(proj["evaluated_not_selected"], True)
            self.assertEqual(proj["confidence_basis"],
                             "calibrated_p_over15")
            self.assertEqual(proj["claimed_raw_edge_pts"], 4.0)
            self.assertEqual(
                release_gates.synthetic_leg_reconciliation(proj),
                [])

    def test_family_leg_projection_reconciles_internally(self):
        v = board_verdicts()[0]
        line = {"market": "Corners - Over/Under",
                "outcome": "Over 9.5", "specifier": "total=9.5",
                "market_id": "99", "odds": 1.47, "raw_prob": 70.0,
                "confidence": 65.0, "value_edge": 2.0,
                "raw_edge": 2.0, "implied_prob": 68.0,
                "odds_age_hours": 0.5,
                "goal_verifier": {"evidence_audit": {
                    "verdict": "SUPPORTED",
                    "audited_market": "Corners - Over/Under",
                    "audited_specifier": "total=9.5",
                    "audited_outcome": "Over 9.5",
                    "audited_odds": 1.47}}}
        leg = slip_builder._family_synthetic_leg(v, "corners", line)
        for proj in (slip_builder.leg_object(leg),
                     br._leg_object(leg)):
            self.assertEqual(proj["odds_age_hours"], 0.5)
            self.assertIs(proj["evaluated_not_selected"], True)
            self.assertTrue(proj["confidence_basis"])
            self.assertEqual(
                release_gates.synthetic_leg_reconciliation(proj),
                [])

    def test_missing_or_mismatched_audit_withholds(self):
        v, leg = self._tier1_leg()
        proj = br._leg_object(leg)
        for broken, reason in (
                (dict(proj, goal_verifier=None),
                 "synthetic_leg_audit_missing"),
                (dict(proj, odds_age_hours=None),
                 "synthetic_leg_odds_age_missing"),
                (dict(proj, confidence_basis=None),
                 "synthetic_leg_confidence_basis_missing")):
            self.assertIn(
                reason,
                release_gates.synthetic_leg_reconciliation(broken))
            gate = release_gates.release_gate(
                {"cards": [v],
                 "slips": [{"category": "steady_5",
                            "legs": [broken]}],
                 "booking_time": "2027-12-02T10:00:00+00:00"})
            self.assertTrue(gate["withheld"], gate["checks"])
            self.assertFalse(
                gate["checks"]["reconciliation"]["passed"])
        mismatched = json.loads(json.dumps(proj))
        mismatched["goal_verifier"]["evidence_audit"][
            "audited_odds"] = 1.60
        self.assertIn(
            "synthetic_leg_audit_mismatch",
            release_gates.synthetic_leg_reconciliation(mismatched))

    def test_different_identity_card_passes_only_with_audit(self):
        # Test-change-reason: the regression the probability-match
        # fixture hid. The card selected a different market, so
        # card reconciliation can never judge this synthetic leg.
        # It passes on its own exact-leg audit and coherent
        # numbers, and withholds without that audit.
        v, leg = self._tier1_leg()
        card = json.loads(json.dumps(v))
        card.update(market="Handicap", specifier="hcp=1.0",
                    outcome="Away (+1.0)")
        card["goal_verifier"]["evidence_audit"].update(
            audited_market="Handicap", audited_specifier="hcp=1.0",
            audited_outcome="Away (+1.0)")
        proj = dict(br._leg_object(leg), lb_ev=0.05)
        board = {"cards": [card],
                 "slips": [{"category": "steady_5",
                            "legs": [proj]}],
                 "booking_time": "2027-12-02T10:00:00+00:00"}
        gate = release_gates.release_gate(board)
        self.assertTrue(gate["passed"], gate["checks"])
        board["slips"][0]["legs"] = [dict(proj, goal_verifier=None)]
        gate = release_gates.release_gate(board)
        self.assertTrue(gate["withheld"], gate["checks"])
        self.assertFalse(
            gate["checks"]["reconciliation"]["passed"])


class PlaceRegenCodesCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ne27-place-")
        self.run_dir = os.path.join(self.tmp, "run")
        self.regen_dir = os.path.join(self.tmp, "regen")
        os.makedirs(self.run_dir)
        os.makedirs(self.regen_dir)
        with open(os.path.join(self.run_dir, "codes.json"), "w") as f:
            json.dump({"date": "2026-12-02", "codes": MORNING_CODES}, f)
        with open(os.path.join(self.regen_dir, "codes.json"), "w") as f:
            json.dump({"date": "2026-12-02", "codes": REGEN_CODES}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_archives_morning_and_places_regen(self):
        archive, root = rb.place_regen_codes(self.run_dir, self.regen_dir,
                                             "2026-12-02")
        self.assertEqual(
            archive, os.path.join(self.run_dir, "codes_morning_2026-12-02.json"))
        with open(archive) as f:
            self.assertEqual(json.load(f)["codes"], MORNING_CODES)
        with open(root) as f:
            self.assertEqual(json.load(f)["codes"], REGEN_CODES)
        # The regen-folder copy is the untouched source.
        with open(os.path.join(self.regen_dir, "codes.json")) as f:
            self.assertEqual(json.load(f)["codes"], REGEN_CODES)

    def test_second_run_is_a_noop(self):
        rb.place_regen_codes(self.run_dir, self.regen_dir, "2026-12-02")
        archive, _ = rb.place_regen_codes(self.run_dir, self.regen_dir,
                                          "2026-12-02")
        self.assertIsNone(archive)
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "codes_morning_2026-12-02_2.json")))

    def test_archive_name_collision_gets_a_suffix(self):
        with open(os.path.join(self.run_dir, "codes_morning_2026-12-02.json"),
                  "w") as f:
            json.dump({"date": "2026-12-02", "codes": {"kept": "yes"}}, f)
        archive, _ = rb.place_regen_codes(self.run_dir, self.regen_dir,
                                          "2026-12-02")
        self.assertEqual(
            archive,
            os.path.join(self.run_dir, "codes_morning_2026-12-02_2.json"))
        with open(os.path.join(self.run_dir, "codes_morning_2026-12-02.json")) as f:
            self.assertEqual(json.load(f)["codes"], {"kept": "yes"})

    def test_missing_regen_codes_raises(self):
        os.remove(os.path.join(self.regen_dir, "codes.json"))
        with self.assertRaises(rb.RegenError):
            rb.place_regen_codes(self.run_dir, self.regen_dir, "2026-12-02")
        # The morning codes are untouched when placement fails.
        with open(os.path.join(self.run_dir, "codes.json")) as f:
            self.assertEqual(json.load(f)["codes"], MORNING_CODES)


class VerifyReportCodesCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ne27-verify-")
        self.cfg = slip_builder.load_config(CONFIG)
        # Reduced map: only the slips the synthetic table below renders.
        # The other board slips are "" here so the row checks are scoped
        # to the table under test (the full 12-slip case is covered by
        # the dry end-to-end rebuild, not by these unit rows).
        self.codes = {"Steady 2": "", "Steady 5": "XYSRAG",
                      "Value Picks": "K85U8B", "Overnight": "KWTDBC"}
        self.codes_path = os.path.join(self.tmp, "codes.json")
        self.report_path = os.path.join(self.tmp, "report.html")
        with open(self.codes_path, "w") as f:
            json.dump({"date": "2026-12-02", "codes": self.codes}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_report(self, rows):
        with open(self.report_path, "w") as f:
            f.write(_table_html(rows))

    def _good_rows(self):
        return [
            ("Steady 2", 4, "<i>Code not yet booked — this table updates once "
                          "booking completes.</i>"),
            ("Steady 5", 6, "XYSRAG"),
            ("Value Picks", 6, "K85U8B"),
            ("Overnight", 0, "<b>KWTDBC</b> <i>Standing code — already "
                             "booked; no legs in this board's pool.</i>"),
        ]

    def test_passes_when_every_code_is_shown_in_its_row(self):
        self._write_report(self._good_rows())
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path, self.report_path, self.cfg)
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])

    def test_fails_when_a_code_is_not_in_its_row(self):
        rows = [("Steady 2", 4, "<i>Code not yet booked — this table updates "
                              "once booking completes.</i>"),
                ("Steady 5", 6, "<i>Code not yet booked — this table updates "
                                "once booking completes.</i>"),
                ("Value Picks", 6, "K85U8B"),
                ("Overnight", 0, "<b>KWTDBC</b>")]
        self._write_report(rows)
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path, self.report_path, self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("Steady 5" in p and "XYSRAG" in p
                            for p in problems), problems)

    def test_fails_when_a_slip_has_a_code_but_no_row(self):
        rows = [("Steady 2", 4, "<i>Code not yet booked.</i>"),
                ("Value Picks", 6, "K85U8B"),
                ("Overnight", 0, "<b>KWTDBC</b>")]
        self._write_report(rows)
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path, self.report_path, self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("Steady 5" in p and "no row" in p
                            for p in problems), problems)

    def test_fails_on_stale_placeholder_wording_anywhere(self):
        rows = self._good_rows()
        self._write_report(rows)
        with open(self.report_path, "a") as f:
            f.write("<p>Codes being booked — updated before the 06:00 "
                    "delivery</p>")
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path, self.report_path, self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("06:00" in p for p in problems), problems)

    def test_fails_when_no_slip_of_the_board_is_booked(self):
        with open(self.codes_path, "w") as f:
            json.dump({"date": "2026-12-02",
                       "codes": {k: "" for k in self.codes}}, f)
        self._write_report(self._good_rows())
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path, self.report_path, self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("no slip" in p for p in problems), problems)

    def test_missing_report_file_fails(self):
        ok, problems = rb.verify_report_codes(
            self.tmp, self.codes_path,
            os.path.join(self.tmp, "no-such-report.html"), self.cfg)
        self.assertFalse(ok)
        self.assertTrue(any("missing" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
