"""Permanent recurrence prevention for the 22 Dec 2026 families.

Each test uses the real shape of that day at the seam where the
failure crossed from one stage to the next, because the targeted
unit tests each passed inside their own stage while the board
failed between stages. One test per family: audit stub coverage
collapse, audit write-back, single odds snapshot, printed value
coherence shape, thin gate at selection time, calibration freeze
order, completeness collapse, and the withheld page.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer  # noqa: E402
import board_gate  # noqa: E402
import build_fixtures_file  # noqa: E402
import build_report  # noqa: E402
import completeness_coverage  # noqa: E402
import engine_selfcheck  # noqa: E402
import leg_parity  # noqa: E402
import refresh_selection_odds  # noqa: E402
import release_gates  # noqa: E402
import repair_evidence  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import stage_run_chain  # noqa: E402
import validate_board  # noqa: E402


def stub_selection(index):
    """One selection carrying the bound audit stub of 22 Dec."""
    return {
        "eventId": "sr:match:%d" % (73400000 + index),
        "verdict": "SELECTION",
        "market": "1X2", "outcome": "Home", "odds": 1.80,
        "thin_data": False, "level": "Senior",
        "goal_verifier": {"evidence_audit": {
            "verdict": "UNVERIFIABLE",
            "method": "no_bound_audit_for_exact_leg",
            "audited_market": "1X2", "audited_outcome": "Home",
            "audited_odds": 1.80}},
        "evidence_audit_stale": False,
    }


class Recurrence20261222Test(unittest.TestCase):
    def test_audit_stub_pool_collapse_and_repair(self):
        # Coverage collapse simulation: sixty stub selections.
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation and C-plus: an unverifiable audit stub
        # labels and penalty-ranks, it no longer fences every
        # slip, so zero are blocked and all sixty carry the
        # audit_unverifiable label until a fresh audit repairs
        # them. NOT_SUPPORTED still fences.
        legs = [stub_selection(i) for i in range(60)]
        blocked = [leg for leg in legs
                   if leg_parity.audit_block_reasons(leg)]
        self.assertEqual(len(blocked), 0)
        labelled = [leg for leg in legs
                    if "audit_unverifiable"
                    in slip_builder.slip_ranking_labels(leg)]
        self.assertEqual(len(labelled), 60)

        def fresh(verdict, record):
            return {"verdict": "SUPPORTED",
                    "evidence": "form and price agree",
                    "flags": [], "recomputed_probability": 0.60}

        repaired, stats = repair_evidence.repair_verdicts(
            {"verdicts": legs}, reaudit_fn=fresh, enrichment={})
        self.assertEqual(stats["reaudited"], 60)
        still = [leg for leg in repaired["verdicts"]
                 if leg_parity.audit_block_reasons(leg)]
        self.assertEqual(still, [])
        still_labelled = [
            leg for leg in repaired["verdicts"]
            if "audit_unverifiable"
            in slip_builder.slip_ranking_labels(leg)]
        self.assertEqual(still_labelled, [])

    def test_repaired_board_is_the_board_on_disk(self):
        # The seam: slips read memory, the self check reads disk.
        with tempfile.TemporaryDirectory() as tmp:
            verdicts = [stub_selection(1)]
            verdicts[0]["goal_verifier"]["evidence_audit"][
                "verdict"] = "SUPPORTED"
            wrote = build_report.persist_repaired_verdicts(
                {"verdicts": verdicts}, verdicts,
                {"reaudited": 1}, base=tmp)
            self.assertTrue(wrote)
            saved = json.load(open(os.path.join(
                tmp, "verdicts.json")))
            audit = saved["verdicts"][0]["goal_verifier"][
                "evidence_audit"]
            self.assertEqual(audit["verdict"], "SUPPORTED")

    def test_single_odds_snapshot_proven(self):
        # One snapshot prices the board, or validation names it.
        good = []
        for i in range(3):
            row = stub_selection(i)
            row["odds_snapshot_id"] = "snap-20261222-0930"
            row["needs_odds_refresh"] = False
            row["odds_check"] = {
                "snapshot_id": "snap-20261222-0930",
                "checked_at": "2026-12-22T08:30:00Z"}
            good.append(row)
        self.assertEqual(
            validate_board.snapshot_coherence_violations(good), [])
        mixed = [dict(row) for row in good]
        mixed[1]["odds_snapshot_id"] = "snap-other"
        mixed[1]["odds_check"] = {
            "snapshot_id": "snap-other",
            "checked_at": "2026-12-22T08:30:00Z"}
        problems = validate_board.snapshot_coherence_violations(
            mixed)
        self.assertTrue(any("mixed odds snapshot" in problem
                            for problem in problems))
        unstamped = [dict(row) for row in good]
        del unstamped[0]["odds_snapshot_id"]
        problems = validate_board.snapshot_coherence_violations(
            unstamped)
        self.assertTrue(any("no odds_snapshot_id" in problem
                            for problem in problems))

    def test_printed_values_repaired_for_every_selection(self):
        # 22 Dec shape: raw win chance ninety two point eight,
        # calibrated chance eighty seven point eight, printed
        # fields describing the raw number. The final pricing
        # sweep repaired Double Chance rows only, so this row
        # reached validation incoherent.
        verdict = {
            "eventId": "sr:match:77499740", "verdict": "SELECTION",
            "market": "Home Team Or Over X.5", "outcome": "Yes",
            "market_family": "result_and_totals", "odds": 1.02,
            "c_hat": 87.8, "p_win_pct": 92.8, "raw_prob": 92.8,
            "implied_prob": 89.6, "claimed_raw_edge_pts": 10.0,
            "value_edge": 5.0, "ev_value": 5.0}
        refresh_selection_odds._repair_dc_selections([verdict])
        self.assertEqual(verdict["p_win_pct"], 87.8)
        self.assertAlmostEqual(
            verdict["claimed_raw_edge_pts"], 3.2, places=4)
        self.assertAlmostEqual(
            verdict["value_edge"], -1.8, places=4)

    def test_unknown_push_split_suppresses_edge_claim(self):
        # 22 Dec shape: a Draw No Bet pick whose push split is
        # unknown was priced as if the push chance were zero,
        # inventing an expected value the data cannot support.
        verdict = {
            "eventId": "sr:match:73601884", "verdict": "SELECTION",
            "market": "Draw No Bet", "outcome": "Home",
            "market_family": "draw_no_bet", "odds": 1.65,
            "c_hat": 54.1, "p_win_pct": 54.1, "raw_prob": 54.1,
            "implied_prob": 56.0, "p_push_pct": 0.0,
            "push_split_known": False,
            "claimed_raw_edge_pts": -1.9, "value_edge": -1.9,
            "ev_value": -10.735, "slip_eligible": True}
        refresh_selection_odds._repair_dc_selections([verdict])
        self.assertTrue(verdict["edge_suppressed"])
        self.assertIsNone(verdict["ev_value"])
        # The suppressed claim bars the leg from every slip,
        # Lottery included, and the eligibility record names
        # that suppression as its reason.
        self.assertFalse(verdict["slip_eligible"])
        self.assertIn("edge_suppressed",
                      leg_parity.audit_block_reasons(verdict))
        self.assertFalse(leg_parity.slip_admission_ok(
            "Lottery ticket", verdict))

    def test_release_gate_reads_bound_audit_only(self):
        # 22 Dec shape: the audit bound to the shipped leg was
        # weakly supported, while a stamped audit of a different
        # leg read unverifiable. The release gate counted both
        # and withheld eight slip eligible picks as watchlist.
        verdict = {
            "eventId": "sr:match:77499726", "verdict": "SELECTION",
            "market": "Home O/U", "outcome": "Over 0.5",
            "specifier": "total=0.5", "odds": 1.10,
            "goal_verifier": {
                "evidence_audit": {
                    "verdict": "WEAKLY_SUPPORTED",
                    "audited_market": "Home O/U",
                    "audited_outcome": "Over 0.5",
                    "audited_specifier": "total=0.5",
                    "audited_odds": 1.10, "evidence_stale": False},
                "swap_target_audit": {
                    "verdict": "UNVERIFIABLE",
                    "audited_market": "Away O/U",
                    "audited_outcome": "Over 1.5",
                    "audited_specifier": "total=1.5",
                    "audited_odds": 4.30, "evidence_stale": True}}}
        disposition = release_gates.audit_disposition(verdict)
        self.assertEqual(disposition["status"], "ok")

    def test_report_css_contains_wide_content(self):
        # 22 Dec design proof: sideways overflow at phone and
        # desktop widths from wide preformatted and table content.
        css = build_report.CSS
        self.assertIn("pre{white-space:pre-wrap", css)
        self.assertIn("overflow-wrap:anywhere", css)
        self.assertIn("min-width:0", css)
        self.assertIn("minmax(0,1fr)", css)
        self.assertIn("code{overflow-wrap:anywhere}", css)
        self.assertIn("overflow-x:clip", css)
        # Anchor landing must be immediate and visible. Smooth scrolling
        # captured blank sections in phone and desktop proof.
        self.assertIn("html{scroll-behavior:auto;overflow-x:clip}", css)
        self.assertIn("scroll-margin-top:76px", css)
        self.assertIn(
            ".slips,.fixtures{grid-template-columns:1fr}", css)
        # 22 Dec 2026 all fixtures shape: a long unbroken fixture
        # identifier inside a list item in the count
        # reconciliation card pushed the phone layout six pixels
        # past the phone window. List and paragraph text must
        # wrap anywhere, not only preformatted and code text.
        self.assertIn("p,li,a,span,div{overflow-wrap:anywhere}",
                      css)
        # 22 Dec 2026 extract proof: the reconciliation list
        # itself, carrying the long underscore token
        # placeholder_id_bindable_markets_excluded, pushed the
        # all fixtures page to 396 pixels wide on a 390 pixel
        # phone. The list element needs its own break rule on
        # both style surfaces, because the all fixtures page
        # joins the shared report style with its full data
        # style. Adding this rule cut the extract width from
        # 396 pixels to 375 pixels.
        ul_rule = "ul{overflow-wrap:anywhere;word-break:break-word}"
        self.assertIn(ul_rule, css)
        self.assertIn(ul_rule, build_fixtures_file.FULL_DATA_CSS)

    def test_thin_gate_holds_at_selection_time(self):
        # The thin exclusion holds in the gate itself, not only
        # when the validator reads the finished board.
        verdict = {
            "eventId": "sr:match:77192576", "verdict": "NO_BET",
            "no_bet_reason_code": "nonsenior_thin",
            "home": "Barnet FC", "away": "Leicester",
            "league": "EFL Trophy",
            "level": "Senior", "thin_data": True,
            "data_score": 39.0, "data_score_published": 39.0,
            "score_breakdown": {"data": 39.0}}
        self.assertEqual(board_gate._no_market_or_data(verdict),
                         "nonsenior_thin")
        self.assertEqual(board_gate.classify_bucket(verdict),
                         "nonsenior_thin")

    def test_stale_thin_code_does_not_gate_a_rich_fixture(self):
        # 22 Dec shape: a development fixture whose published
        # data score rose to sixty five still carried the thin
        # exclusion code. Keeping it gated failed validation,
        # because the code was no longer true of the fixture.
        verdict = {
            "eventId": "sr:match:72962458", "verdict": "NO_BET",
            "no_bet_reason_code": "nonsenior_thin",
            "home": "Sporting Braga",
            "away": "Estrela Amadora U23",
            "league": "Liga Next Gen", "level": "U23",
            "thin_data": False, "data_score": 65.0,
            "data_score_published": 65.0,
            "score_breakdown": {"data": 65.0}}
        self.assertNotEqual(
            board_gate._no_market_or_data(verdict),
            "nonsenior_thin")

    def test_development_class_gates_despite_senior_level(self):
        # 22 Dec shape: the level field said Senior while the
        # competition class was development and data was thin.
        # One D-42 definition must judge the gate and validation.
        verdict = {
            "eventId": "sr:match:77192576", "verdict": "NO_BET",
            "no_bet_reason_code": "nonsenior_thin",
            "home": "Barnet FC", "away": "Leicester",
            "league": "EFL Trophy", "level": "Senior",
            "thin_data": True, "data_score": 39.0,
            "data_score_published": 39.0,
            "score_breakdown": {"data": 39.0}}
        self.assertEqual(board_gate._no_market_or_data(verdict),
                         "nonsenior_thin")

    def test_calibration_freeze_before_price_scrape(self):
        # Staging freezes the map, and only then may a price file
        # appear. The freeze record carries its true time.
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-22")
            os.makedirs(run_dir)
            frozen = stage_run_chain.freeze_calibration_for_run(
                run_dir)
            self.assertIsNotNone(frozen)
            path, created = frozen
            self.assertTrue(created)
            self.assertTrue(os.path.isfile(path))
            price_path = os.path.join(run_dir, "fixtures.json")
            with open(price_path, "w", encoding="utf-8") as fh:
                json.dump([], fh)
            self.assertLessEqual(os.path.getmtime(path),
                                 os.path.getmtime(price_path))
            again = stage_run_chain.freeze_calibration_for_run(
                run_dir)
            self.assertFalse(again[1])

    def test_completeness_collapse_simulation(self):
        # Sixty five acquired, one unique slip fixture: withheld.
        with tempfile.TemporaryDirectory() as tmp:
            fixtures = [{"eventId": "sr:match:%d" % i}
                        for i in range(65)]
            verdicts = [{"eventId": "sr:match:%d" % i,
                         "market": "1X2"} for i in range(65)]
            slips = [{"name": "Bold 20", "legs": [
                {"eventId": "sr:match:0"}]}]
            for name, doc in (("fixtures.json", fixtures),
                              ("verdicts.json",
                               {"verdicts": verdicts}),
                              ("slips.json", {"slips": slips})):
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["acquired_fixture_count"], 65)
            self.assertEqual(
                record["unique_slip_fixture_count"], 1)
            self.assertTrue(any("six fixture fault" in problem
                                for problem in record["problems"]))
            self.assertEqual(
                completeness_coverage.main([tmp]), 1)

    def test_checklist_counts_current_fixture_cards(self):
        # 22 Dec shape: the report renders fixture cards as
        # class fixture reveal, the design checker counted sixty
        # five, and the checklist counted zero with a stale
        # section card selector, withholding a sound board.
        html = ("<article class='fixture reveal'></article>" * 65
                + "<section class='card'></section>")
        self.assertEqual(
            run_checklist.report_fixture_card_count(html), 65)

    def test_bindable_placeholder_is_not_phantom_excluded(self):
        # 22 Dec shape: two placeholder identifier fixtures with
        # priced bindable markets were phantom excluded by the
        # completeness check while the checklist correctly
        # failed them as real fixtures dropped with no verdict.
        # Both seams must judge the same evidence.
        with tempfile.TemporaryDirectory() as tmp:
            placeholder = {
                "eventId": "sr:match:111111114467035",
                "home": "Abahani Limited Dhaka",
                "away": "Rahmatganj MFS",
                "listing_markets": [{
                    "name": "1X2",
                    "outcomes": {"Home": 1.84, "Draw": 3.4,
                                 "Away": 3.8}}]}
            fixtures = [placeholder,
                        {"eventId": "sr:match:2"}]
            verdicts = [{"eventId": "sr:match:2",
                         "market": "1X2"}]
            slips = [{"name": "Bold 20", "legs": [
                {"eventId": "sr:match:2"}]}]
            docs = (("fixtures.json", fixtures),
                    ("verdicts.json", {"verdicts": verdicts}),
                    ("slips.json", {"slips": slips}),
                    ("phantom_exclusions.json", {
                        "excluded_phantom_fixtures": [{
                            "eventId":
                                "sr:match:111111114467035"}]}))
            for name, doc in docs:
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["acquired_fixture_count"], 2)
            self.assertEqual(record["missing_fixture_count"], 1)
            self.assertTrue(record["problems"])

    def test_missing_kicked_off_fixture_restored_no_bet(self):
        # A listed fixture dropped before analysis whose
        # kickoff has passed is restored as a truthful No bet
        # with the kicked off reason, never as an invented
        # pick, and a future missing fixture is never restored
        # because its analysis cannot be invented.
        from datetime import datetime, timedelta, timezone
        wat = timezone(timedelta(hours=1))
        now = datetime(2026, 12, 22, 15, 41, tzinfo=wat)
        listed = [
            {"eventId": "sr:match:111111114467035",
             "home": "Abahani Limited Dhaka",
             "away": "Rahmatganj MFS",
             "league": "Federation Cup",
             "ko": "2026-12-22 09:30:00+01:00",
             "listing_markets": [{
                 "name": "1X2",
                 "outcomes": {"Home": 1.84}}]},
            {"eventId": "sr:match:99", "home": "Future Home",
             "away": "Future Away", "league": "League",
             "ko": "2026-12-22 20:00:00+01:00"}]
        restored = arbiter_producer.restore_missing_kicked_off(
            [], listed, now)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["verdict"], "NO_BET")
        self.assertEqual(
            restored[0]["no_bet_reason_code"], "kicked_off")
        self.assertTrue(restored[0]["placeholder_markets_bind"])


    def test_booked_code_verify_achieved_names_and_empty(self):
        # 22 Dec shape: empty long slips carry achieved odds
        # names in slips.json while codes.json carries their
        # base names with empty codes, and one numbered
        # Singles Basket entry records an empty code. The
        # verifier called those empty entries orphan codes
        # and withheld delivery after codes were minted and
        # reload verified. An empty code is a recorded no
        # code outcome, never an orphan code.
        with tempfile.TemporaryDirectory() as tmp:
            slips = [
                {"name": "Long 50 (achieved 17.65 odds)",
                 "category": "long_50", "legs": []},
                {"name": "Singles Basket (separate codes) (7 legs)",
                 "category": "singles_basket", "legs": []}]
            codes = {"codes": {"Long 50": "",
                               "Singles Basket (separate codes) 07": ""},
                     "slips": []}
            booking = {"slips": {
                "Long 50 (achieved 17.65 odds)": {
                    "code": "", "category": "long_50",
                    "display_name": "Long 50"},
                "Singles Basket (separate codes) 07": {
                    "code": "", "category": "singles_basket"}}}
            for name, doc in (("slips.json", {"slips": slips}),
                              ("codes.json", codes),
                              ("verdicts.json", {"verdicts": []}),
                              ("booking_2026-12-22.json", booking)):
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            ok, problems, _detail = (
                engine_selfcheck.verify_booked_codes(
                    tmp, "2026-12-22"))
            self.assertTrue(ok, problems)


    def test_report_code_lookup_achieved_name_key(self):
        # 22 Dec shape: Double Pick booked under its achieved
        # odds name in codes.json while slips.json carries
        # the base name, so the report printed the booked
        # heading without its code and the delivered checker
        # failed the slip card honesty check.
        codes = {"Double Pick (achieved 1.49 odds)": "MKB69U"}
        slip = {"name": "Double Pick", "category": "steady_2"}
        self.assertEqual(
            build_report._slip_code(codes, slip, {}), "MKB69U")


    def test_report_booked_card_with_no_slip_legs_shows_code(self):
        # 22 Dec shape: Double Pick booked two legs through
        # the booking pool while slips.json carries zero legs
        # for the category, so the report printed Booked with
        # a copy control beside No code wording and the
        # delivered checker failed the card honesty check.
        slip = {"name": "Double Pick", "category": "steady_2",
                "legs": [], "leg_summaries": [], "note": "",
                "hit_rate": None, "combined_odds": None,
                "empty_reason": "no selections in this category"}
        html = build_report.slip_table(
            [slip], {"Double Pick (achieved 1.49 odds)": "MKB69U"},
            display={}, booked_names={
                "steady_2": "Double Pick (achieved 1.49 odds)"})
        self.assertIn("MKB69U", html)
        self.assertNotIn("No code", html)


    def test_booking_accounting_pool_filled_empty_slip(self):
        # 22 Dec shape: Double Pick slips record carried
        # zero legs, the booking pool backfilled both
        # requested places, both booked, none unmatched.
        # Requested plus backfilled double counts the
        # filled places and failed the final checklist.
        entry = {"requested": 2, "booked": 2, "unmatched": [],
                 "backfill_added": [{"eventId": "a"},
                                    {"eventId": "b"}]}
        self.assertIsNone(run_checklist.booking_accounting_problem(
            "Double Pick", entry, original_n=0, cand_n=0))
        # A genuinely unaccounted leg still fails.
        entry["booked"] = 1
        self.assertIn("unaccounted shortfall",
                      run_checklist.booking_accounting_problem(
                          "Double Pick", entry, original_n=0,
                          cand_n=0))

    def test_family_best_line_reconciles_to_recorded_best_line(self):
        # 23 Dec fresh board: Goal Rush carried two totals best
        # line legs. The board pick was a different market, so
        # card identity lookup found no matching card and the
        # board withheld, although the verdict recorded the
        # exact best line and the leg carried an exact audit.
        card = {
            "eventId": "sr:match:77918958", "verdict": "SELECTION",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Away", "odds": 1.25, "confidence": 63.0,
            "slip_eligible": True,
            "kickoff_wat": "2026-12-23T17:00:00+01:00",
            "odds_age_hours": 0.0,
            "evaluated_families": {"totals": {"best_line": {
                "market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.43, "raw_prob": 71.0}}},
            "goal_verifier": {"evidence_audit": {
                "verdict": "SUPPORTED", "audited_market": "Draw No Bet",
                "audited_specifier": "", "audited_outcome": "Away",
                "audited_odds": 1.25}}}
        leg = {
            "eventId": "sr:match:77918958", "market": "Over/Under",
            "market_id": "18", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.43,
            "confidence": 71.0, "c_hat": 71.0, "raw_prob": 71.0,
            "implied_prob": 64.1, "value_edge": 6.9,
            "raw_edge": 6.9, "lb_ev": -0.1624,
            "sourced_from": "family_best_line:totals",
            "evaluated_not_selected": True, "is_alt": True,
            "confidence_basis": "calibrated_unconditional_win_prob",
            "odds_age_hours": 0.0,
            "kickoff_wat": "2026-12-23T17:00:00+01:00",
            "evidence_verdict": "WEAKLY_SUPPORTED",
            "goal_verifier": {"evidence_audit": {
                "verdict": "WEAKLY_SUPPORTED",
                "audited_market": "Over/Under",
                "audited_specifier": "total=1.5",
                "audited_outcome": "Over 1.5",
                "audited_odds": 1.43, "basis": "parity_exact_leg"}}}
        board = {"generated_at": "2026-12-23T11:00:00+01:00",
                 "cards": [card],
                 "slips": [{"category": "goal_rush", "legs": [leg]}]}
        result = release_gates.release_gate(board)
        self.assertEqual(
            result["checks"]["reconciliation"]["failures"], [])
        # Fail closed: a leg that drifts from the recorded
        # best line still withholds.
        drifted = dict(leg, odds=1.50)
        board["slips"] = [{"category": "goal_rush",
                           "legs": [drifted]}]
        result = release_gates.release_gate(board)
        self.assertTrue(
            result["checks"]["reconciliation"]["failures"])
        # Fail closed: no recorded best line, no pass.
        bare = dict(card)
        bare.pop("evaluated_families")
        board = {"generated_at": "2026-12-23T11:00:00+01:00",
                 "cards": [bare],
                 "slips": [{"category": "goal_rush", "legs": [leg]}]}
        result = release_gates.release_gate(board)
        self.assertTrue(
            result["checks"]["reconciliation"]["failures"])


if __name__ == "__main__":
    unittest.main()
