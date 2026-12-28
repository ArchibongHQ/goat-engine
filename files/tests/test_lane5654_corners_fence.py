#!/usr/bin/env python3
"""Lane 5654 corners fence, 28 December 2026.

A signed Arbiter final corners pick carrying an UNVERIFIABLE
evidence audit was admitted by slip admission and labelled by
the release gate, yet the board card watchlisted it through
gate_pass. Downstream code must not watchlist what Arbiter
signed. A stale audit stays a named exception, an unsigned
corners leg still needs a SUPPORTED audit, and Under
direction still never slips. The corners blend and discount
check pins selectability on the raw edge before discounts, so
the 0.85 bookie blend and the 4.0 corner discount are not
counted as a second fence.

Lane 5728 closes the two lane 5708 fresh review blockers:
the printed card line scopes UNVERIFIABLE the same way the
gate does, and corners identity reads the singular corner
shape the market register owns, in both directions.

Lane 5758 closes the three lane 5746 security blockers:
card text judges stale through the one audit_stale
definition, corners identity counts only real string family
and market values, and non-dict rows fail closed without
raising while a string gate label reads as one label.

Lane 5787 closes the two lane 5780 security blockers: the
stale definition covers every location and label shape
audit_state and leg_parity already read, label aware so a
NOT_SUPPORTED signed final keeps its ranking scope, and
non-dict rows fail closed at the presentation entry points.
Lane 5779 fresh blockers land in the same fix: a padded list
stale label strips like the string form, a blank or container
primary family stamp yields to the first usable string stamp
while an honest non-corners primary still governs, and
pick_label normalises a non-dict row like the other entry
points.

Lane 5796 security blockers and the lane 5795 fresh
blocker land in lane 5805: the NOT_SUPPORTED exemption in
audit_stale applies only when every stamped mismatch audit
itself carries NOT_SUPPORTED, so a separate label cannot
mask a stamped mismatch, and one row normaliser guards
every presentation entry point, gate_pass, watchlist_reason,
pick_label, card_text, headline_pass, card_headline,
no_bet_reason and ranking_labels, so a non-dict row fails
closed at each of them without raising.

Lane 5817 security review found the same non-dict shape
still raising at the remaining public entry points, and
lane 5821 closes it at the shared root: kickoff, bookable
and started through kickoff, headline_ev,
raw_edge_diagnostic, leg_odds_age through _age_minutes,
coverage_vector, is_thin_tier and story_conflict_line all
read the row through the one normaliser, so a list, string,
integer or boolean row fails closed at those entry points
without raising.

Lane 5829 fresh review and lane 5830 security review found
the same shape still raising at is_srl_row and
exclusion_record, and at mapping arguments in
presentation_order, coverage_counts, board_data and
future_selection_index. Lane 5835 closes it at the shared
root: those rows read through the one normaliser, every
mapping argument and mapping value reads through the same
isinstance guard before .get, and the whole file audit
closes the same shape at the other public collection
entry points, so a non-dict row, mapping or collection
fails closed at every public presentation entry point
without raising.

Lane 5836 fresh review and lane 5837 security review found
wider shapes in the same class still raising: an unhashable
reason_code used as a counting key, listed ids tested for
set membership without a hashable guard, and a non-finite
count in the heading conversion. Lane 5838 closes them at
the shared roots, with the same conversion guard at the
shared numeric reading, so an unhashable or non-finite
value fails closed at every public presentation entry
point without raising.

Lane 5839 fresh review and lane 5840 security review found
wider shapes in the same class still raising: a huge
integer reaching text conversion at public count and text
entry points, and finite arithmetic overflow printing an
infinite value. Lane 5841 closes them at the shared roots,
one bounded count guard, one safe text reading and the
shared numeric reading on arithmetic results, so a huge
integer or an overflowed result fails closed at every
public presentation entry point without raising.

Lane 5843 fresh review and lane 5844 security review found
wider shapes in the same class still raising: a huge
confidence, odds or lb_ev value reaching leg_parity
through the clean pool probe, a superscript or circled
digit string reaching int conversion in the count guard,
and board_data stamping raw hostile identity values, plus
an honest lb_ev of exactly 0.0 failing the clean band and
split_placeholder_fixtures keeping a non-dict row against
the lane 5835 expectation. Lane 5848 closes them at the
shared roots, numeric fields read through the shared
numeric guard before the probe with a probe failure
reading as clean_pool_unavailable, the count conversion
itself guarded, identity stamps read through a bounded
scalar guard, the clean band testing None instead of
truthiness, and non-dict rows dropped in the split so
the shape fails closed, so a huge integer, a hostile
digit string or an overflowed result fails closed at
every public presentation entry point without raising.

Lane 5854 fresh review and lane 5855 security review
found wider shapes in the classes lane 5848 opened: the
probe copy recursion raised on deep nesting, a self
cycle and a shared reference graph, the clean band
helper lost the sign on overflow, stamped strings
passed whole with lone surrogates and no length cap,
and both reconciliation surfaces returned caller rows
untouched. Lane 5861 closes them at the shared roots,
one iterative bounded probe walk with depth and node
caps, cycle detection and a shared reference memo
reading any bound breach as clean_pool_unavailable,
the clean band clamping by sign, stamped strings
through a bounded text guard, and both reconciliation
surfaces through one bounded record guard, so a huge
integer, a hostile digit string, an overflowed result,
a deep or cyclic row or a hostile identity string
fails closed at every public presentation entry point
without raising.

Lane 5868 fresh review and lane 5869 security review
found wider shapes in the classes lane 5861 opened:
deep containers raised RecursionError through the
shared text and repr readings, both bounded walks
allocated a wide container whole before either node
cap judged breadth, stamped record keys collided and
silently lost fields, and printed name, reason and
problem text passed oversized whole. Lane 5870 closes
them at the shared roots, the text conversion refusal
covering recursion, container width judged against
the remaining node budget before any copy or child
allocation in both walks, stamped keys unique inside
the bounds with bounded integer keys preserved, and
printed name, reason and problem text capped through
the bounded text guard, so a deep container, a wide
flood, a colliding stamp key or an oversized printed
string fails closed at every public presentation
entry point without raising.

Lane 5875 security review and the lane 5874 fresh
probe found wider shapes in the classes lane 5870
opened: nested wide containers allocated whole
through the text and repr readings because only the
outer width was judged, stamp key suffix search was
quadratic under colliding keys, and printed rationale,
board header times and audit label text passed
oversized whole. Lane 5879 closes them at the shared
roots, total container nodes judged iteratively
before text or repr allocation, stamp suffix
assignment linear, and printed rationale, header and
audit label text capped through the bounded text
guard. Clean dashes stays a whole document transform
for string input, because report builders pass the
finished document through it, so its output is the
caller document with dashes replaced and never
amplified, while container input to it reads as no
text past the node bound.
"""
import copy
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import board_presentation  # noqa: E402
import corners_pricing  # noqa: E402
import goat_scoring  # noqa: E402
import leg_parity  # noqa: E402

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 28, 13, 50, tzinfo=WAT)


def corners_row(**kw):
    row = {
        "eventId": "sr:match:5654",
        "home": "Home", "away": "Away",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": "2026-12-28T16:00:00+01:00",
        "verdict": "SELECTION",
        "market": "Total Corners", "specifier": "total=8.5",
        "outcome": "Over 8.5", "market_family": "corners",
        "odds": 1.58, "confidence": 62.0, "implied_prob": 63.3,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "UNVERIFIABLE",
        "gate_labels": ["audit_unverifiable"],
        "lb_ev": -0.05, "lb_chance": 0.60, "ev_value": -5.0,
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {"verdict": "UNVERIFIABLE"}},
    }
    row.update(kw)
    return row


class TestSignedCornersFinalNotWatchlisted(unittest.TestCase):
    def test_unverifiable_signed_corners_ships_on_card(self):
        row = corners_row()
        before = copy.deepcopy(row)
        self.assertEqual(
            leg_parity.admission_reasons("single_pick", dict(row)),
            [])
        self.assertTrue(board_presentation.gate_pass(row, NOW))
        self.assertEqual(
            board_presentation.watchlist_reason(row, NOW), "")
        self.assertEqual(
            board_presentation.pick_label(row, NOW), "Slip-eligible")
        # Arbiter final is never swapped by the card gate.
        self.assertEqual(row, before)

    def test_unsigned_corners_still_needs_supported_audit(self):
        row = corners_row(arbiter_final=False, arbiter=None)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "SUPPORTED",
            board_presentation.watchlist_reason(row, NOW))

    def test_stale_audit_stays_named_exception(self):
        row = corners_row(evidence_audit_stale=True)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "stale", board_presentation.watchlist_reason(row, NOW))

    def test_under_direction_still_never_slips(self):
        row = corners_row(outcome="Under 8.5")
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "Under", board_presentation.watchlist_reason(row, NOW))


class TestBlendDiscountNotDoubleCounted(unittest.TestCase):
    def test_selectable_judged_on_raw_edge_before_discounts(self):
        self.assertEqual(corners_pricing.BOOKIE_MU_BLEND, 0.85)
        self.assertEqual(goat_scoring.CORNER_DISCOUNT, 4.0)
        # Borneo shape from corners_pricing: raw edge positive,
        # calibrated edge negative after discounts. Selectable
        # must not count the discounts as a second fence.
        self.assertTrue(corners_pricing.selectable(
            True, True, 55.0, 0.7, ev_pts=-9.1))
        self.assertFalse(corners_pricing.selectable(
            True, True, 55.0, -0.7, ev_pts=-9.1))


class TestCardTextAndSingularCornerIdentity(unittest.TestCase):
    def test_signed_corners_card_text_names_ranking_evidence(self):
        text = board_presentation.card_text(corners_row(), NOW)
        self.assertIn("Slip-eligible", text)
        self.assertIn("printed ranking evidence", text)
        self.assertNotIn("analysis only", text)
        self.assertNotIn("not in slips", text)
        self.assertNotIn("did not support", text)

    def test_unsigned_unverifiable_card_still_analysis_only(self):
        row = corners_row(arbiter_final=False, arbiter=None)
        text = board_presentation.card_text(row, NOW)
        self.assertIn("analysis only", text)

    def test_signed_singular_corner_final_ships_on_card(self):
        for market, family in (("Total Corner", "corner"),
                               ("Total Corner", None)):
            row = corners_row(market=market, market_family=family)
            self.assertFalse(
                board_presentation.audit_blocked(row), market)
            self.assertTrue(
                board_presentation.gate_pass(row, NOW), market)
            self.assertEqual(
                board_presentation.watchlist_reason(row, NOW),
                "", market)
        # Corner Handicap is corners by the register name rule.
        row = corners_row(market="Corner Handicap",
                          market_family=None)
        self.assertFalse(board_presentation.audit_blocked(row))

    def test_unsigned_singular_corner_still_needs_supported(self):
        row = corners_row(market="Total Corner",
                          market_family="corner",
                          arbiter_final=False, arbiter=None)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "SUPPORTED",
            board_presentation.watchlist_reason(row, NOW))

    def test_signed_non_corners_unverifiable_still_fenced(self):
        row = corners_row(market="Total Goals",
                          market_family="goals",
                          specifier="total=2.5",
                          outcome="Over 2.5")
        self.assertTrue(board_presentation.audit_blocked(row))
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "analysis only",
            board_presentation.card_text(row, NOW))


class TestSecurityBlockersLane5758(unittest.TestCase):
    def test_every_stale_spelling_fences_gate_reason_and_card(self):
        shapes = (
            {"evidence_audit_stale": True},
            {"audit_stale": True},
            {"gate_labels": ["evidence_audit_stale"]},
            {"gate_labels": "evidence_audit_stale"},
            {"goal_verifier": {
                "action": "KEEP", "trigger": "NONE",
                "evidence_audit": {"verdict": "UNVERIFIABLE",
                                   "stale": True}}},
            {"engine_selfcheck": {
                "evidence_audit": {"verdict": "UNVERIFIABLE",
                                   "evidence_stale": True}}},
        )
        for kw in shapes:
            row = corners_row(**kw)
            text = board_presentation.card_text(row, NOW)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW), kw)
            self.assertIn(
                "stale",
                board_presentation.watchlist_reason(row, NOW), kw)
            self.assertIn("stale", text, kw)
            self.assertNotIn("printed ranking evidence", text, kw)
            self.assertNotIn("does not fence it", text, kw)

    def test_stale_not_supported_card_never_stays_in_slips(self):
        row = corners_row(
            audit_stale=True, evidence_verdict="NOT_SUPPORTED",
            gate_labels=[],
            goal_verifier={"evidence_audit": {
                "verdict": "NOT_SUPPORTED"}})
        text = board_presentation.card_text(row, NOW)
        self.assertIn("stale", text)
        self.assertNotIn("stays in slips", text)

    def test_hostile_stale_values_do_not_split_card_from_gate(self):
        for value in ("false", 1, [True]):
            row = corners_row(evidence_audit_stale=value)
            text = board_presentation.card_text(row, NOW)
            self.assertTrue(
                board_presentation.gate_pass(row, NOW), value)
            self.assertNotIn(
                "watchlist until a fresh exact audit", text, value)
            self.assertIn("printed ranking evidence", text, value)

    def test_padded_family_counts_both_directions(self):
        for family in (" corner ", "Corner", "CORNERS",
                       "\tcorners\n"):
            row = corners_row(market="Total",
                              market_family=family)
            self.assertFalse(
                board_presentation.audit_blocked(row), family)
            unsigned = corners_row(
                market="Total", market_family=family,
                arbiter_final=False, arbiter=None)
            self.assertIn(
                "SUPPORTED",
                board_presentation.watchlist_reason(
                    unsigned, NOW), family)

    def test_hostile_family_and_market_fail_closed(self):
        for family in (["corner"], {"x": "corner"}, b"corner",
                       123, True):
            row = corners_row(market="Total Goals",
                              market_family=family,
                              specifier="total=2.5",
                              outcome="Over 2.5")
            self.assertTrue(
                board_presentation.audit_blocked(row), family)
        for market in (["Total Corner"],
                       {"name": "Total Corner"},
                       b"Total Corner", 123, None):
            row = corners_row(market=market,
                              market_family="goals",
                              specifier="total=2.5",
                              outcome="Over 2.5")
            self.assertTrue(
                board_presentation.audit_blocked(row), market)
            self.assertIn(
                "analysis only",
                board_presentation.card_text(row, NOW), market)

    def test_non_dict_rows_fail_closed_without_raising(self):
        for bad in (None, {}, [], "corner", 123, True):
            self.assertIsInstance(
                board_presentation.audit_blocked(bad), bool)
            self.assertFalse(board_presentation.arbiter_final(bad))
            self.assertFalse(board_presentation.audit_stale(bad))
            self.assertFalse(board_presentation._is_corners(bad))

class TestSecurityBlockersLane5787(unittest.TestCase):
    def test_wider_stale_shapes_fence_gate_reason_and_card(self):
        shapes = (
            {"gate_labels": {"evidence_audit_stale": 1}},
            {"labels": {"evidence_audit_stale": True}},
            {"evidence_audit": {"verdict": "UNVERIFIABLE",
                                "stale": True}},
            {"goal_verifier": {
                "action": "KEEP", "trigger": "NONE",
                "evidence_audit": {"verdict": "UNVERIFIABLE"},
                "swap_target_audit": {
                    "verdict": "UNVERIFIABLE", "stale": True}}},
            {"goal_verifier": {
                "action": "KEEP", "trigger": "NONE",
                "evidence_audit": {
                    "verdict": "UNVERIFIABLE",
                    "evidence_key": {
                        "eventId": "sr:match:5654",
                        "market": "Total Corners",
                        "outcome": "Over 8.5",
                        "specifier": "total=8.5",
                        "odds": 1.40}}}},
        )
        for kw in shapes:
            row = corners_row(**kw)
            text = board_presentation.card_text(row, NOW)
            self.assertTrue(
                board_presentation.audit_stale(row), kw)
            self.assertTrue(
                board_presentation.audit_blocked(row), kw)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW), kw)
            self.assertIn(
                "stale",
                board_presentation.watchlist_reason(row, NOW), kw)
            self.assertIn("stale", text, kw)
            self.assertNotIn("printed ranking evidence", text, kw)

    def test_not_supported_signed_final_keeps_ranking_scope(self):
        # An unbound NOT_SUPPORTED stamp alone is ranking
        # evidence on the signed final, never a stale fence.
        row = corners_row(
            evidence_verdict="NOT_SUPPORTED", gate_labels=[],
            goal_verifier={"evidence_audit": {
                "verdict": "NOT_SUPPORTED",
                "evidence_key": {
                    "eventId": "sr:match:5654",
                    "market": "Total Corners",
                    "outcome": "Over 8.5",
                    "specifier": "total=8.5", "odds": 1.40}}})
        self.assertFalse(board_presentation.audit_stale(row))
        self.assertFalse(board_presentation.audit_blocked(row))
        self.assertIn("stays in slips",
                      board_presentation.card_text(row, NOW))

    def test_non_dict_rows_fail_closed_at_presentation(self):
        for bad in (["corner"], "corner", 123):
            self.assertFalse(
                board_presentation.gate_pass(bad, NOW), bad)
            self.assertIsInstance(
                board_presentation.watchlist_reason(bad, NOW), str)
            self.assertIsInstance(
                board_presentation.card_text(bad, NOW), str)


class TestFreshBlockersLane5779(unittest.TestCase):
    def test_padded_list_stale_label_fences_all_surfaces(self):
        row = corners_row(gate_labels=[" evidence_audit_stale "])
        text = board_presentation.card_text(row, NOW)
        self.assertFalse(board_presentation.gate_pass(row, NOW))
        self.assertIn(
            "stale",
            board_presentation.watchlist_reason(row, NOW))
        self.assertIn("stale", text)
        self.assertNotIn("printed ranking evidence", text)

    def test_blank_or_container_primary_family_yields(self):
        for primary in (" ", ["goals"], {"x": "goals"}, 123):
            row = corners_row(market="Total",
                              market_family=primary,
                              family="corners")
            self.assertFalse(
                board_presentation.audit_blocked(row), primary)
            unsigned = corners_row(
                market="Total", market_family=primary,
                family="corners", arbiter_final=False, arbiter=None)
            self.assertIn(
                "SUPPORTED",
                board_presentation.watchlist_reason(
                    unsigned, NOW), primary)

    def test_honest_non_corners_primary_still_governs(self):
        row = corners_row(market="Total", market_family="goals",
                          family="corners")
        self.assertTrue(board_presentation.audit_blocked(row))

    def test_non_dict_pick_label_fails_closed(self):
        for bad in (["corner"], "corner", 123):
            self.assertEqual(
                board_presentation.pick_label(bad, NOW), "No bet")


class TestMaskingAndEntryPointsLane5805(unittest.TestCase):
    def test_separate_not_supported_cannot_mask_mismatch(self):
        mismatch = {
            "eventId": "sr:match:5654",
            "market": "Total Corners", "outcome": "Over 8.5",
            "specifier": "total=8.5", "odds": 1.40}
        shapes = (
            {"evidence_verdict": "NOT_SUPPORTED",
             "gate_labels": [],
             "goal_verifier": {"evidence_audit": {
                 "verdict": "UNVERIFIABLE",
                 "evidence_key": mismatch}}},
            {"gate_labels": [],
             "goal_verifier": {"evidence_audit": {
                 "verdict": "UNVERIFIABLE",
                 "evidence_key": mismatch}},
             "engine_selfcheck": {"evidence_audit": {
                 "verdict": "NOT_SUPPORTED"}}},
            {"evidence_verdict": "NOT_SUPPORTED",
             "gate_labels": [],
             "goal_verifier": {"evidence_audit": {
                 "verdict": "SUPPORTED",
                 "evidence_key": mismatch}}},
        )
        for kw in shapes:
            row = corners_row(**kw)
            text = board_presentation.card_text(row, NOW)
            self.assertTrue(
                board_presentation.audit_state(row)["stale"], kw)
            self.assertTrue(
                board_presentation.audit_stale(row), kw)
            self.assertTrue(
                board_presentation.audit_blocked(row), kw)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW), kw)
            self.assertIn(
                "stale",
                board_presentation.watchlist_reason(row, NOW), kw)
            self.assertIn("stale", text, kw)
            self.assertNotIn("stays in slips", text, kw)
            self.assertNotIn("printed ranking evidence", text, kw)

    def test_non_dict_rows_fail_closed_every_entry_point(self):
        for bad in (["corner"], "corner", 123, True):
            self.assertFalse(
                board_presentation.gate_pass(bad, NOW), bad)
            self.assertIsInstance(
                board_presentation.watchlist_reason(bad, NOW),
                str, bad)
            self.assertEqual(
                board_presentation.pick_label(bad, NOW),
                "No bet", bad)
            self.assertIsInstance(
                board_presentation.card_text(bad, NOW), str, bad)
            self.assertFalse(
                board_presentation.headline_pass(bad, NOW), bad)
            self.assertIsInstance(
                board_presentation.card_headline(bad, NOW),
                str, bad)
            reason = board_presentation.no_bet_reason(bad, NOW)
            self.assertIsInstance(reason, dict, bad)
            self.assertIn("code", reason, bad)
            self.assertEqual(
                board_presentation.ranking_labels(bad), [], bad)


class TestRemainingEntryPointsLane5821(unittest.TestCase):
    def test_non_dict_rows_fail_closed_remaining_entry_points(self):
        # Lane 5817: these public entry points opened with a
        # truthiness fallback and then called .get, so a
        # non-dict row raised instead of failing closed.
        for bad in (["corner"], "corner", 123, True):
            self.assertIsNone(
                board_presentation.kickoff(bad), bad)
            self.assertFalse(
                board_presentation.bookable(bad, NOW), bad)
            self.assertFalse(
                board_presentation.started(bad, NOW), bad)
            self.assertIsNone(
                board_presentation.headline_ev(bad), bad)
            self.assertEqual(
                board_presentation.raw_edge_diagnostic(bad),
                "", bad)
            age = board_presentation.leg_odds_age(bad, NOW)
            self.assertIsNone(age["minutes"], bad)
            self.assertIsNone(age["over_4h"], bad)
            cov = board_presentation.coverage_vector(bad, NOW)
            self.assertEqual(cov["tier"], "thin", bad)
            self.assertEqual(cov["present"], 0, bad)
            self.assertTrue(
                board_presentation.is_thin_tier(bad, NOW), bad)
            self.assertEqual(
                board_presentation.story_conflict_line(bad),
                "", bad)


class TestRemainingEntryPointsLane5835(unittest.TestCase):
    def test_non_dict_rows_fail_closed_srl_and_exclusion(self):
        # Lanes 5829 and 5830: both opened with a truthiness
        # fallback and then called .get, so a non-dict row
        # raised instead of failing closed.
        for bad in (["corner"], "corner", 123, True):
            self.assertFalse(
                board_presentation.is_srl_row(bad), bad)
            record = board_presentation.exclusion_record(bad)
            self.assertIsNone(record["eventId"], bad)
            self.assertIsNone(record["market_count"], bad)
            self.assertEqual(record["bindable_markets"], 0, bad)
            self.assertEqual(
                record["reason_code"],
                "no_verdict_unexplained", bad)
        self.assertTrue(board_presentation.is_srl_row(
            {"league": "SRL League", "home": "A", "away": "B"}))
        honest = board_presentation.exclusion_record(
            {"eventId": "sr:match:1", "home": "A", "away": "B"})
        self.assertEqual(honest["eventId"], "sr:match:1")

    def test_non_dict_mappings_fail_closed(self):
        # Lane 5830: mapping arguments and mapping values
        # opened with a truthiness fallback and then called
        # .get, so a list, string, integer or boolean
        # mapping raised instead of failing closed.
        fixture = {"eventId": "sr:match:1",
                   "kickoff_wat": "2026-12-28T16:00:00+01:00"}
        row = corners_row()
        for bad in (["corner"], "corner", 123, True):
            self.assertEqual(
                board_presentation.presentation_order(
                    [fixture], bad, NOW), [fixture], bad)
            self.assertEqual(
                board_presentation.presentation_order(
                    [fixture], {"sr:match:1": bad}, NOW),
                [fixture], bad)
            counts = board_presentation.coverage_counts(
                [row], NOW, enrichment=bad, events=bad)
            self.assertEqual(counts["fixtures"], 1, bad)
            data = board_presentation.board_data(
                [row], NOW, enrichment=bad, events=bad)
            self.assertEqual(len(data["cards"]), 1, bad)
            index = board_presentation.future_selection_index(
                [row], NOW, anchor_by_id=bad)
            self.assertEqual(len(index), 1, bad)
            self.assertIsNone(index[0]["anchor"], bad)

    def test_unhashable_event_id_mapping_lookups_fail_closed(self):
        # A list eventId cannot key a mapping lookup. The
        # lookup reads as missing, never raises.
        row = corners_row(eventId=["corner"])
        fixture = {"eventId": ["corner"],
                   "kickoff_wat": "2026-12-28T16:00:00+01:00"}
        self.assertEqual(
            board_presentation.presentation_order(
                [fixture], {"sr:match:1": {}}, NOW), [fixture])
        counts = board_presentation.coverage_counts(
            [row], NOW, enrichment={"sr:match:1": {}},
            events={"sr:match:1": {}})
        self.assertEqual(counts["fixtures"], 1)
        data = board_presentation.board_data(
            [row], NOW, enrichment={"sr:match:1": {}},
            events={"sr:match:1": {}})
        self.assertEqual(len(data["cards"]), 1)
        index = board_presentation.future_selection_index(
            [row], NOW, anchor_by_id={"sr:match:1": "anchor"})
        self.assertIsNone(index[0]["anchor"])

    def test_non_dict_collections_fail_closed_public_entry_points(self):
        # Whole file audit, lane 5835: the other public
        # collection entry points iterated the argument
        # after a truthiness fallback, so an integer or
        # boolean collection raised instead of reading as
        # no rows.
        for bad in (["corner"], "corner", 123, True):
            self.assertEqual(
                board_presentation.odds_age_stats(bad, NOW)["n"],
                0, bad)
            self.assertEqual(
                board_presentation.assert_board_counts(
                    bad, bad)["fixtures"], 0, bad)
            self.assertEqual(
                board_presentation.split_placeholder_fixtures(bad),
                ([], []), bad)
            record = board_presentation.reconcile_fixture_counts(
                bad, bad, excluded=bad)
            if bad == ["corner"]:
                # Lane 5848 decision: reconcile listed and
                # reported rows may be bare ids by contract,
                # so "corner" reads as one listed and
                # reported id, while the non-dict exclusion
                # record fails closed as a named problem.
                # The split drops non-dict rows instead,
                # because its rows are fixture dicts only.
                self.assertFalse(record["ok"], bad)
                self.assertEqual(
                    record["counts"],
                    {"listed": 1, "reported": 1,
                     "excluded": 0}, bad)
                self.assertTrue(record["problems"], bad)
            else:
                self.assertTrue(record["ok"], bad)
                self.assertEqual(
                    record["counts"],
                    {"listed": 0, "reported": 0,
                     "excluded": 0}, bad)
            self.assertEqual(
                board_presentation.future_selections(bad, NOW),
                [], bad)
            self.assertEqual(
                board_presentation.presentation_order(
                    bad, bad, NOW), [], bad)
            self.assertEqual(
                board_presentation.coverage_counts(bad, NOW)
                ["fixtures"], 0, bad)
            self.assertEqual(
                board_presentation.board_data(bad, NOW)["cards"],
                [], bad)
            recon = board_presentation.excluded_reconciliation(
                bad, bad, excluded=bad)
            self.assertTrue(recon["ok"], bad)
            self.assertEqual(recon["listed"], 0, bad)

    def test_value_wording_non_numeric_fails_closed(self):
        for bad in (["corner"], "corner", True):
            self.assertEqual(
                board_presentation.value_wording(bad),
                "value not recorded at this price", bad)


class TestUnhashableAndNonFiniteLane5838(unittest.TestCase):
    def test_unhashable_reason_code_counts_named_fallback(self):
        # Lanes 5836 and 5837: an accepted exclusion record
        # whose reason_code is a list passed the named reason
        # check, then raised as a dictionary key in the
        # by_reason count.
        for bad in (["named"], {"named": 1}, {"named"}):
            record = board_presentation.reconcile_fixture_counts(
                [{"eventId": "sr:match:1"}], [],
                excluded=[{"eventId": "sr:match:1",
                           "reason_code": bad}])
            self.assertTrue(record["ok"], bad)
            self.assertEqual(record["excluded_by_reason"],
                             {"named_reason": 1}, bad)
        honest = board_presentation.reconcile_fixture_counts(
            [{"eventId": "sr:match:1"}], [],
            excluded=[{"eventId": "sr:match:1",
                       "reason_code": "no_odds"}])
        self.assertTrue(honest["ok"])
        self.assertEqual(honest["excluded_by_reason"],
                         {"no_odds": 1})

    def test_unhashable_listed_id_membership_fails_closed(self):
        # Lanes 5836 and 5837: listed ids reached set
        # membership in the return counts without a hashable
        # guard, alone and beside a derived placeholder row.
        bad_row = {"eventId": ["corner"]}
        alone = board_presentation.excluded_reconciliation(
            [bad_row], [])
        self.assertEqual(alone["reported"], 0)
        self.assertEqual(alone["unexplained"], [bad_row])
        self.assertFalse(alone["ok"])
        pair = board_presentation.excluded_reconciliation(
            [{"eventId": "sr:match:111111111"}, bad_row], [],
            excluded=[])
        self.assertEqual(pair["reported"], 0)
        self.assertEqual(pair["excluded_count"], 1)
        self.assertEqual(pair["unexplained"], [bad_row])
        self.assertFalse(pair["ok"])
        honest = board_presentation.excluded_reconciliation(
            [{"eventId": "sr:match:1"}],
            [{"eventId": "sr:match:1"}])
        self.assertTrue(honest["ok"])
        self.assertEqual(honest["reported"], 1)

    def test_non_finite_count_heading_fails_closed(self):
        # Lanes 5836 and 5837: an infinite count raised
        # OverflowError in the integer conversion instead of
        # reading as no qualified picks.
        for bad in (float("inf"), float("-inf"), float("nan"),
                    ["corner"], "corner"):
            self.assertEqual(
                board_presentation.strongest_heading(bad),
                "Strongest picks: none qualified", bad)
        self.assertEqual(
            board_presentation.strongest_heading(3),
            "Strongest 3")

    def test_hostile_numeric_conversion_fails_closed(self):
        # Same class at the shared numeric reading: a huge
        # integer overflowed the finite check and the odds
        # conversion, and an infinite price counted as a
        # bindable market and printed as infinite odds.
        huge = 10 ** 400
        self.assertIsNone(board_presentation.headline_ev(
            {"odds": huge, "confidence": 50}))
        self.assertEqual(
            board_presentation.value_wording(huge),
            "value not recorded at this price")
        for bad_odds in (huge, float("inf"), float("nan")):
            self.assertEqual(
                board_presentation.bindable_market_count(
                    {"markets": [{"outcomes": [
                        {"isActive": True,
                         "odds": bad_odds}]}]}),
                0, bad_odds)
        self.assertEqual(
            board_presentation.bindable_market_count(
                {"markets": [{"outcomes": [
                    {"isActive": True, "odds": 2.5}]}]}), 1)
        heading = board_presentation.plain_slip_heading(
            "Long 50 (1 legs)", legs=1, odds=float("inf"))
        self.assertNotIn("inf", heading)
        self.assertIn("1 leg", heading)

    def test_extreme_dates_fail_closed(self):
        # Same hostile scalar class: the day before the
        # first representable date and a booking time at
        # the last representable moment raised OverflowError
        # in date arithmetic.
        self.assertEqual(
            board_presentation.postmortem_label("0001-01-01"),
            "Yesterday")
        row = {"kickoff_wat": "9999-12-31T23:59:59+01:00"}
        self.assertFalse(board_presentation.bookable(
            row, "9999-12-31T23:59:59+01:00"))
        self.assertTrue(board_presentation.started(
            row, "9999-12-31T23:59:59+01:00"))


class TestHugeIntegerTextLane5841(unittest.TestCase):
    HUGE = 10 ** 10000

    def test_huge_count_conversions_fail_closed(self):
        # Lanes 5839 and 5840: a huge count passed int()
        # then raised at percent d formatting, a huge legs
        # value and a 5,000 digit leg count raised the same
        # way, and huge scored days and sample size raised
        # at percent s and the comma format.
        huge = self.HUGE
        self.assertEqual(
            board_presentation.strongest_heading(huge),
            "Strongest picks: none qualified")
        self.assertEqual(
            board_presentation.strongest_heading(3),
            "Strongest 3")
        heading = board_presentation.plain_slip_heading(
            "Long 50 (1 legs)", legs=huge, odds=1.31)
        self.assertIn("1.31 odds", heading)
        self.assertNotIn("leg", heading.split("target")[1])
        digit_heading = board_presentation.plain_slip_heading(
            "Long 50 (" + "9" * 5000 + " legs)")
        self.assertTrue(
            digit_heading.startswith("Short today: Long 50"))
        honest = board_presentation.plain_slip_heading(
            "Long 50 (2 legs)", legs=2, odds=1.31)
        self.assertIn("2 legs", honest)
        for kwargs in ({"scored_days": huge},
                       {"sample_size": huge}):
            line = board_presentation.interim_confidence_line(
                **kwargs)
            self.assertIn("not recorded", line, kwargs)
        honest_line = board_presentation.interim_confidence_line(
            scored_days=21, sample_size=1550)
        self.assertIn("21 scored days", honest_line)
        self.assertIn("sample size 1,550 graded picks",
                      honest_line)

    def test_huge_text_conversions_fail_closed(self):
        # Lane 5839: plain text conversion of a huge
        # integer raised at the scalar entry points, in
        # card and story text, in board_data build time,
        # and in percent r problem messages.
        huge = self.HUGE
        self.assertEqual(board_presentation.clean_dashes(huge), "")
        self.assertEqual(
            board_presentation.clean_dashes("a\u2014b"), "a-b")
        self.assertEqual(
            board_presentation.slip_display_name(
                category=huge, name=huge), "")
        self.assertEqual(
            board_presentation.slip_display_name(
                category="corners_10", name="Corners 10"),
            "Corners Rush 10")
        self.assertEqual(
            board_presentation.presentation_violations(huge), [])
        self.assertEqual(
            board_presentation.presentation_violations(
                "headline pool"), ["headline pool"])
        self.assertIsNone(board_presentation.parse_time(huge))
        self.assertIsNotNone(board_presentation.parse_time(
            "2026-12-28T16:00:00+01:00"))
        self.assertEqual(
            board_presentation.postmortem_label(huge),
            "Yesterday")
        self.assertEqual(
            board_presentation.postmortem_label("2026-12-28"),
            "Yesterday (27 Dec)")
        self.assertEqual(
            board_presentation.scrub_rationale(huge), "")
        self.assertIn(
            "form", board_presentation.scrub_rationale(
                "Good form."))
        card = board_presentation.card_text(
            corners_row(confidence=huge), NOW)
        self.assertIn("Estimated chance Not publicly "
                      "available%", card)
        honest_card = board_presentation.card_text(
            corners_row(), NOW)
        self.assertIn("Estimated chance 62.0%", honest_card)
        story = board_presentation.story_conflict_line(
            corners_row(gate_labels=["story_unaligned"],
                        selection_rule=huge))
        self.assertIn("Story conflict", story)
        self.assertNotIn("10000000000", story)
        data = board_presentation.board_data(
            [corners_row()], huge)
        self.assertEqual(
            data["header"]["build_time"], "not recorded")
        record = board_presentation.reconcile_fixture_counts(
            [{"eventId": ["x"], "note": huge}], [])
        self.assertFalse(record["ok"])
        self.assertTrue(record["problems"])
        with self.assertRaises(AssertionError):
            board_presentation.assert_board_counts(
                {"fixtures": huge}, [])
        self.assertEqual(
            board_presentation.assert_board_counts(
                {"fixtures": 0}, [])["fixtures"], 0)

    def test_huge_label_and_identity_text_fail_closed(self):
        # Lane 5840: a huge integer label, in a list or as
        # a dict key, raised when the label reading turned
        # it into text. The same reading guards identity
        # text in sorting and placeholder checks.
        huge = self.HUGE
        self.assertEqual(
            board_presentation.ranking_labels(
                corners_row(gate_labels=[huge])), [])
        self.assertEqual(
            board_presentation.ranking_labels(
                corners_row(gate_labels={huge: 1})), [])
        self.assertEqual(
            board_presentation.ranking_labels(
                corners_row(gate_labels=["negative_ev"])),
            ["negative_ev"])
        self.assertFalse(
            board_presentation.is_placeholder_id(huge))
        self.assertTrue(board_presentation.is_placeholder_id(
            "sr:match:111111111"))

    def test_finite_arithmetic_overflow_fails_closed(self):
        # Lane 5839: finite odds and confidence multiplied
        # to infinity in headline_ev, board_data stamped
        # the infinite value, and the card clean floor
        # penalty printed inf points.
        row = corners_row(odds=1e308, confidence=100.0,
                          p_win_pct=None, p_lose_pct=None,
                          p_push_pct=None)
        self.assertIsNone(board_presentation.headline_ev(row))
        honest = corners_row(odds=2.0, confidence=60.0,
                             p_win_pct=None, p_lose_pct=None,
                             p_push_pct=None)
        self.assertEqual(
            board_presentation.headline_ev(honest), 20.0)
        data = board_presentation.board_data([row], NOW)
        self.assertIsNone(data["cards"][0]["headline_ev_pts"])
        self.assertIsNone(
            data["cards"][0]["headline_ev_fraction"])
        card = board_presentation.card_text(
            corners_row(lb_ev=-1e308), NOW)
        self.assertNotIn("inf points", card)
        self.assertIn("ranking penalty", card)
        honest_card = board_presentation.card_text(
            corners_row(lb_ev=-0.50), NOW)
        self.assertIn("ranking penalty of", honest_card)
        self.assertNotIn("inf", honest_card)


class TestProbeCountStampLane5848(unittest.TestCase):
    HUGE = 10 ** 10000

    def test_huge_probe_fields_fail_closed_every_entry(self):
        # Lanes 5843 and 5844: a huge confidence, odds or
        # lb_ev value raised OverflowError through the
        # clean pool probe into leg_parity at gate, label,
        # watchlist, card and board data.
        huge = self.HUGE
        for field in ("confidence", "odds", "lb_ev"):
            row = corners_row(**{field: huge})
            self.assertFalse(
                board_presentation.gate_pass(row, NOW), field)
            self.assertNotEqual(
                board_presentation.pick_label(row, NOW),
                "Slip-eligible", field)
            self.assertTrue(
                board_presentation.watchlist_reason(row, NOW),
                field)
            card = board_presentation.card_text(row, NOW)
            self.assertNotIn("Slip-eligible", card, field)
            data = board_presentation.board_data([row], NOW)
            self.assertFalse(
                data["cards"][0]["slip_eligible"], field)
            json.dumps(data)
        honest = corners_row()
        self.assertTrue(board_presentation.gate_pass(honest, NOW))
        self.assertEqual(
            board_presentation.pick_label(honest, NOW),
            "Slip-eligible")
        self.assertEqual(
            board_presentation.watchlist_reason(honest, NOW), "")

    def test_honest_lb_ev_zero_inside_clean_band(self):
        # Lane 5843: lb_ev of exactly 0.0 read as minus
        # 1e308 points through an or fallback and failed
        # the clean band, while minus 0.1 passed.
        def headline_row(lb):
            return corners_row(
                market="Over 2.5 Goals", market_family="goals",
                outcome="Over 2.5", specifier="total=2.5",
                evidence_verdict="SUPPORTED", gate_labels=[],
                slip_eligible=True, ev_value=-1.0, lb_ev=lb,
                goal_verifier={
                    "action": "KEEP", "trigger": "NONE",
                    "evidence_audit": {"verdict": "SUPPORTED"}})
        self.assertTrue(board_presentation.headline_pass(
            headline_row(0.0), NOW))
        self.assertTrue(board_presentation.headline_pass(
            headline_row(-0.1), NOW))
        self.assertFalse(board_presentation.headline_pass(
            headline_row(-0.30), NOW))

    def test_board_data_huge_identity_stamps_serialisable(self):
        # Lane 5843: board_data stamped raw hostile
        # identity values, so the next json write raised.
        huge = self.HUGE
        row = corners_row(
            eventId=huge, home=huge, away=huge, kickoff_wat=huge,
            verdict="SELECTION", market=huge, specifier=huge,
            outcome=huge, data_tier=huge,
            headline_market=huge, headline_outcome=huge,
            headline_divergence=huge)
        data = board_presentation.board_data(
            [row], NOW, scored_days=huge, sample_size=huge)
        json.dumps(data)
        card = data["cards"][0]
        for key in ("fixture_id", "home", "away", "kickoff",
                    "market", "outcome", "verdict_data_tier",
                    "headline_market", "headline_outcome",
                    "headline_divergence"):
            self.assertIsNone(card[key], key)
        self.assertEqual(card["specifier"], "")
        self.assertIsNone(data["header"]["scored_days"])
        self.assertIsNone(data["header"]["sample_size"])
        honest = board_presentation.board_data(
            [corners_row()], NOW, scored_days=21,
            sample_size=1550)
        json.dumps(honest)
        self.assertEqual(
            honest["cards"][0]["fixture_id"], "sr:match:5654")
        self.assertEqual(honest["cards"][0]["home"], "Home")
        self.assertEqual(
            honest["cards"][0]["market"], "Total Corners")
        self.assertEqual(honest["header"]["scored_days"], 21)
        self.assertEqual(honest["header"]["sample_size"], 1550)

    def test_superscript_digit_string_count_fails_closed(self):
        # Lane 5844: a superscript two or circled one
        # passed the digit check and raised ValueError in
        # int conversion in the count guard.
        for bad in ("²", "①"):
            self.assertEqual(
                board_presentation.strongest_heading(bad),
                "Strongest picks: none qualified", bad)
            line = board_presentation.interim_confidence_line(
                scored_days=bad, sample_size=10)
            self.assertNotIn("scored days", line, bad)
            self.assertIn("sample size 10", line, bad)
            line = board_presentation.interim_confidence_line(
                scored_days=21, sample_size=bad)
            self.assertIn("21 scored days", line, bad)
            self.assertNotIn("sample size", line, bad)
            line = board_presentation.interim_confidence_line(
                scored_days=bad, sample_size=bad)
            self.assertIn("not recorded", line, bad)
            self.assertEqual(
                board_presentation.bindable_market_count({
                    "placeholder_markets_bind": True,
                    "placeholder_bindable_markets": bad}), 0, bad)
            record = board_presentation.exclusion_record(
                {"market_count": bad})
            self.assertIsNone(record["market_count"], bad)
        self.assertEqual(
            board_presentation.strongest_heading("3"),
            "Strongest 3")
        self.assertEqual(
            board_presentation.strongest_heading("٣"),
            "Strongest 3")
        self.assertEqual(
            board_presentation.bindable_market_count({
                "placeholder_markets_bind": True,
                "placeholder_bindable_markets": "4"}), 4)
        self.assertEqual(
            board_presentation.exclusion_record(
                {"market_count": "7"})["market_count"], 7)

    def test_split_placeholder_drops_non_dict_rows(self):
        # Lane 5848 decision: non-dict rows drop in the
        # split so the shape fails closed and the lane
        # 5835 expectation stands. Honest dict rows keep
        # their reading.
        self.assertEqual(
            board_presentation.split_placeholder_fixtures(
                ["corner"]), ([], []))
        honest = {"eventId": "sr:match:5654", "home": "Home"}
        kept, excluded = \
            board_presentation.split_placeholder_fixtures(
                [honest, "corner", 123, None])
        self.assertEqual(kept, [honest])
        self.assertEqual(excluded, [])

class TestProbeRecursionStampLane5861(unittest.TestCase):
    HUGE = 10 ** 10000

    def test_deep_cycle_shared_probe_fails_closed(self):
        # Lanes 5854 and 5855: the probe copy recursion
        # raised RecursionError on deep nesting and a self
        # cycle, and a shared reference graph doubled at
        # each level. Bound breach reads unavailable.
        deep_dict = cur = {}
        for _ in range(5000):
            cur["n"] = {}
            cur = cur["n"]
        deep_list = cur = []
        for _ in range(5000):
            nxt = []
            cur.append(nxt)
            cur = nxt
        cycle = {}
        cycle["self"] = cycle
        shared = {"x": 1}
        for _ in range(40):
            shared = {"a": shared, "b": shared}
        wide = [{"n": i} for i in range(200000)]
        for extra in (deep_dict, deep_list, cycle, wide):
            row = corners_row(extra=extra)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW))
            self.assertNotEqual(
                board_presentation.pick_label(row, NOW),
                "Slip-eligible")
            self.assertTrue(
                board_presentation.watchlist_reason(row, NOW))
            self.assertNotIn(
                "Slip-eligible",
                board_presentation.card_text(row, NOW))
            data = board_presentation.board_data([row], NOW)
            self.assertFalse(data["cards"][0]["slip_eligible"])
            json.dumps(data)
        # A shared reference graph inside the bounds is
        # copied and scanned once through the memo, so
        # the honest signed final still ships.
        row = corners_row(extra=shared)
        self.assertTrue(board_presentation.gate_pass(row, NOW))
        self.assertEqual(
            board_presentation.pick_label(row, NOW),
            "Slip-eligible")
        honest = corners_row(extra={"audit": {"depth": [1, 2]}})
        self.assertTrue(board_presentation.gate_pass(honest, NOW))

    def test_clean_band_overflow_keeps_sign(self):
        # Lane 5854: an overflowed lb_ev product read as
        # minus 1e308 points whatever the sign.
        def headline_row(lb):
            return corners_row(
                market="Over 2.5 Goals", market_family="goals",
                outcome="Over 2.5", specifier="total=2.5",
                evidence_verdict="SUPPORTED", gate_labels=[],
                slip_eligible=True, ev_value=-1.0, lb_ev=lb,
                goal_verifier={
                    "action": "KEEP", "trigger": "NONE",
                    "evidence_audit": {"verdict": "SUPPORTED"}})
        self.assertTrue(board_presentation.headline_pass(
            headline_row(1e307), NOW))
        self.assertFalse(board_presentation.headline_pass(
            headline_row(-1e307), NOW))
        self.assertTrue(board_presentation.headline_pass(
            headline_row(0.0), NOW))
        self.assertTrue(board_presentation.headline_pass(
            headline_row(-0.1), NOW))
        self.assertFalse(board_presentation.headline_pass(
            headline_row(-0.30), NOW))

    def test_stamped_strings_bounded_and_serialisable(self):
        # Lane 5854: a lone surrogate identity broke the
        # next json utf-8 write and an oversized identity
        # stamped whole.
        for home in ("\ud800x", "x" * 200000):
            data = board_presentation.board_data(
                [corners_row(home=home)], NOW)
            encoded = json.dumps(
                data, ensure_ascii=False).encode("utf-8")
            self.assertLess(len(encoded), 100000)
            self.assertLessEqual(
                len(data["cards"][0]["home"]), 512)
            record = board_presentation.exclusion_record(
                {"eventId": "sr:match:1", "home": home})
            json.dumps(
                record, ensure_ascii=False).encode("utf-8")
            self.assertLessEqual(len(record["home"]), 512)
        honest = board_presentation.board_data(
            [corners_row()], NOW)
        self.assertEqual(honest["cards"][0]["home"], "Home")
        record = board_presentation.exclusion_record(
            {"eventId": "sr:match:1", "home": "Home"})
        self.assertEqual(record["home"], "Home")

    def test_reconciliation_surfaces_stamp_identity(self):
        # Lane 5855: both reconciliation surfaces returned
        # caller rows untouched, so a huge integer
        # identity left either surface unserialisable.
        huge = self.HUGE
        fixtures = [{"eventId": "sr:match:1", "home": huge},
                    {"eventId": huge, "home": "Away"}]
        excluded = [{"eventId": "sr:match:1", "home": huge,
                     "reason_code": "named",
                     "nested": {"home": huge, "ok": "yes"}}]
        recon = board_presentation.excluded_reconciliation(
            fixtures, [], excluded)
        json.dumps(recon, ensure_ascii=False).encode("utf-8")
        self.assertIsNone(recon["excluded"][0]["home"])
        self.assertIsNone(
            recon["excluded"][0]["nested"]["home"])
        self.assertEqual(
            recon["excluded"][0]["nested"]["ok"], "yes")
        self.assertIsNone(recon["unexplained"][0]["eventId"])
        self.assertEqual(recon["unexplained"][0]["home"], "Away")
        honest = board_presentation.excluded_reconciliation(
            [{"eventId": "sr:match:1", "home": "Home"}],
            [{"eventId": "sr:match:1"}],
            [{"eventId": "sr:match:2", "home": "Away",
              "reason_code": "named"}])
        json.dumps(honest)
        record = board_presentation.reconcile_fixture_counts(
            [{"eventId": "sr:match:1", "home": "Home"},
             {"eventId": huge, "home": "Away"}],
            [],
            [{"eventId": "sr:match:1", "home": huge,
              "reason_code": "named"}])
        json.dumps(record, ensure_ascii=False).encode("utf-8")
        self.assertIsNone(record["excluded"][0]["home"])
        self.assertEqual(record["unexplained_ids"], [None])
        honest = board_presentation.reconcile_fixture_counts(
            [{"eventId": "sr:match:1", "home": "Home"}],
            [{"eventId": "sr:match:1"}], [])
        self.assertTrue(honest["ok"])
        self.assertEqual(honest["unexplained_ids"], [])


class TestTextBreadthStampPrintLane5870(unittest.TestCase):
    def test_deep_container_text_repr_fails_closed(self):
        # Lane 5868: a container nested about 20,000 deep
        # raised RecursionError inside str and repr at the
        # shared text roots every entry point reads through.
        deep_dict = cur = {}
        for _ in range(20000):
            cur["n"] = {}
            cur = cur["n"]
        deep_list = cur = []
        for _ in range(20000):
            nxt = []
            cur.append(nxt)
            cur = nxt
        for deep in (deep_dict, deep_list):
            self.assertEqual(
                board_presentation.clean_dashes(deep), "")
            self.assertIsInstance(
                board_presentation.slip_display_name(
                    name=deep), str)
            self.assertIsNone(
                board_presentation.parse_time(deep))
            self.assertIsInstance(
                board_presentation.scrub_rationale(deep), str)
            self.assertIsInstance(board_presentation.card_text(
                corners_row(market=deep), NOW), str)
            self.assertIsInstance(board_presentation.card_text(
                corners_row(outcome=deep), NOW), str)
            self.assertIsInstance(
                board_presentation.story_conflict_line(
                    corners_row(
                        labels=["story_unaligned"],
                        selection_rule=deep)), str)
            json.dumps(board_presentation.board_data(
                [corners_row()], deep))
            self.assertIsInstance(
                board_presentation.ranking_labels(
                    corners_row(gate_labels=[deep])), list)
            with self.assertRaises(AssertionError) as caught:
                board_presentation.assert_board_counts(
                    {"fixtures": deep}, [])
            self.assertLess(len(str(caught.exception)), 5000)
        # Honest readings beside the guard stay exact.
        self.assertEqual(
            board_presentation.clean_dashes("a\u2014b"), "a-b")
        self.assertEqual(
            board_presentation.slip_display_name(
                name="Steady 5"), "Steady 5")
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_breadth_budget_judged_before_allocation(self):
        # Lanes 5868 and 5869: both walks copied a wide
        # container whole and pushed every child before
        # the node cap judged any child, so width was
        # unbounded. A flood now reads as a breach at the
        # probe and not recorded at the stamp leaf.
        wide_list = list(range(300000))
        wide_dict = {str(i): None for i in range(300000)}
        for wide in (wide_list, wide_dict):
            row = corners_row(extra=wide)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW))
            self.assertNotEqual(
                board_presentation.pick_label(row, NOW),
                "Slip-eligible")
            self.assertIsNone(
                board_presentation._stamp_record(wide))
            nested = board_presentation._stamp_record(
                {"wide": wide, "ok": "yes"})
            self.assertIsNone(nested["wide"])
            self.assertEqual(nested["ok"], "yes")
            recon = board_presentation.excluded_reconciliation(
                [{"eventId": "sr:match:1"}], [],
                [{"eventId": "sr:match:1", "wide": wide}])
            json.dumps(recon)
            self.assertIsNone(recon["excluded"][0]["wide"])
            record = board_presentation.reconcile_fixture_counts(
                [{"eventId": "sr:match:1"}], [],
                [{"eventId": "sr:match:1",
                  "reason_code": "named", "wide": wide}])
            json.dumps(record)
            self.assertIsNone(record["excluded"][0]["wide"])
        # Honest wide readings inside the budget keep
        # every field and still ship.
        honest = board_presentation._stamp_record(
            {"items": list(range(100)), "ok": "yes"})
        self.assertEqual(honest["items"], list(range(100)))
        self.assertEqual(honest["ok"], "yes")
        row = corners_row(extra=list(range(100)))
        self.assertTrue(board_presentation.gate_pass(row, NOW))

    def test_stamp_keys_unique_and_preserved(self):
        # Lanes 5868 and 5869: non-string keys collapsed
        # to one not_recorded field and long keys differing
        # past the cap overwrote each other, silently
        # losing honest fields on an evidence surface.
        stamp = board_presentation._stamp_record
        self.assertEqual(
            stamp({1: "a", 2: "b", 3: "c"}),
            {1: "a", 2: "b", 3: "c"})
        self.assertEqual(
            stamp({1.5: "a", 2.5: "b"}), {1.5: "a", 2.5: "b"})
        long_keys = stamp({"x" * 600: "a", "x" * 600 + "y": "b"})
        self.assertEqual(len(long_keys), 2)
        self.assertEqual(sorted(long_keys.values()), ["a", "b"])
        self.assertTrue(
            all(len(key) <= 512 for key in long_keys))
        mixed = stamp({"": "empty", "not_recorded": "literal",
                       None: "none", (1, 2): "tuple",
                       10 ** 10000: "huge",
                       10 ** 10000 + 1: "huger"})
        self.assertEqual(len(mixed), 6)
        self.assertEqual(
            sorted(mixed.values()),
            ["empty", "huge", "huger", "literal", "none",
             "tuple"])
        json.dumps(mixed)
        honest = stamp({"eventId": "sr:match:1", "home": "Home",
                        "nested": {"ok": "yes"}})
        self.assertEqual(honest["home"], "Home")
        self.assertEqual(honest["nested"]["ok"], "yes")

    def test_printed_name_reason_problem_text_capped(self):
        # Lane 5868: printed name, reason and problem
        # text passed oversized whole because those
        # callers named no bound on the text guard.
        oversized = "x" * 200000
        self.assertLess(len(board_presentation.slip_display_name(
            name=oversized)), 5000)
        self.assertLess(len(board_presentation.plain_empty_reason(
            oversized)), 5000)
        record = board_presentation.reconcile_fixture_counts(
            [{"eventId": oversized}, {"eventId": oversized}],
            [], [])
        self.assertTrue(record["problems"])
        self.assertTrue(
            all(len(p) < 5000 for p in record["problems"]))
        line = board_presentation.story_conflict_line(
            corners_row(labels=["story_unaligned"],
                        selection_rule=oversized))
        self.assertLess(len(line), 5000)
        with self.assertRaises(AssertionError) as caught:
            board_presentation.assert_board_counts(
                {"fixtures": oversized}, [])
        self.assertLess(len(str(caught.exception)), 5000)
        # Honest printed readings beside the caps stay exact.
        self.assertEqual(
            board_presentation.slip_display_name(
                name="Steady 5"), "Steady 5")
        self.assertEqual(
            board_presentation.plain_empty_reason(
                "no qualifying legs"),
            "No code. No pick passed the checks for this slip.")
        honest = board_presentation.reconcile_fixture_counts(
            [{"eventId": "sr:match:1"},
             {"eventId": "sr:match:1"}], [], [])
        self.assertIn("sr:match:1", honest["problems"][0])


class TestNestedWideStampCostPrintLane5879(unittest.TestCase):
    def test_nested_wide_container_text_repr_refused(self):
        # Lanes 5874 and 5875: only the outer container
        # width was judged, so width nested one level
        # down allocated its whole repr before any cap.
        nested_list = [[0] * 2000 for _ in range(2000)]
        nested_dict = {"k%d" % i: [0] * 2000
                       for i in range(2000)}
        small_outer = {"a": [0] * 200000}
        shared = [0]
        for _ in range(30):
            shared = [shared, shared]
        for nested in (nested_list, nested_dict, small_outer,
                       shared, {"a": "x" * 200000}):
            self.assertEqual(
                board_presentation.clean_dashes(nested), "")
            self.assertEqual(
                board_presentation._safe_repr(nested),
                "not recorded")
            self.assertLess(len(
                board_presentation.slip_display_name(
                    name=nested)), 5000)
            self.assertLess(len(
                board_presentation.scrub_rationale(nested)),
                5000)
            header = board_presentation.board_data(
                [], nested)["header"]
            self.assertLess(len(header["build_time"]), 5000)
        # Honest small container readings stay exact.
        self.assertEqual(
            board_presentation.clean_dashes({"a": [1, 2]}),
            "{'a': [1, 2]}")
        self.assertEqual(
            board_presentation._safe_repr({"a": [1, 2]}),
            "{'a': [1, 2]}")

    def test_stamp_colliding_keys_linear_unique(self):
        # Lanes 5874 and 5875: suffix search restarted
        # at 2 per collision, so colliding keys inside
        # the node bound took seconds. Assignment is
        # linear now and keys stay unique in json form.
        import time
        stamp = board_presentation._stamp_record
        capped = {"x" * 600 + str(i): i for i in range(3000)}
        start = time.time()
        out = stamp(capped)
        self.assertEqual(len(out), 3000)
        self.assertLess(time.time() - start, 1.0)
        self.assertEqual(len(json.loads(json.dumps(out))), 3000)
        fallback = {(i,): i for i in range(3000)}
        start = time.time()
        out = stamp(fallback)
        self.assertEqual(len(out), 3000)
        self.assertLess(time.time() - start, 1.0)
        # Honest and literal suffix readings stay exact
        # or unique beside the counter.
        self.assertEqual(stamp({"a": 1, "b": 2}),
                         {"a": 1, "b": 2})
        mixed = stamp({"x" * 600: "a", "x" * 600 + "y": "b",
                       "x" * 508 + " #2": "literal"})
        self.assertEqual(len(mixed), 3)
        self.assertEqual(sorted(mixed.values()),
                         ["a", "b", "literal"])

    def test_printed_rationale_header_audit_capped(self):
        # Lanes 5874 and 5875: printed rationale, board
        # header times and audit label text passed
        # oversized whole at those public surfaces.
        oversized = "x" * 200000
        self.assertLess(len(
            board_presentation.scrub_rationale(oversized)),
            5000)
        header = board_presentation.board_data(
            [], oversized, delivery_time=oversized,
            cutoff_time=oversized)["header"]
        for key in ("build_time", "delivery_time",
                    "cutoff_time"):
            self.assertLess(len(header[key]), 5000)
        row = corners_row(arbiter_final=False, arbiter=None,
                          evidence_verdict=oversized,
                          goal_verifier=None)
        self.assertLess(len(
            board_presentation.accepted_audit_label(row)
            or ""), 5000)
        self.assertLess(len(
            board_presentation.watchlist_reason(row, NOW)),
            5000)
        board = board_presentation.board_data([row], NOW)
        self.assertLess(
            len(json.dumps(board)), 50000)
        self.assertLess(len(json.dumps(
            board_presentation.ranking_labels(
                {"labels": [oversized]}))), 4000)
        self.assertLess(len(json.dumps(
            board_presentation.no_bet_reason(
                {"verdict": "NO_BET",
                 "reason": oversized}))), 4000)
        self.assertLess(len(json.dumps(
            board_presentation.presentation_violations(
                oversized))), 4000)
        # Honest printed readings beside the caps stay
        # exact, and clean dashes keeps transforming a
        # whole string document without truncation.
        self.assertEqual(
            board_presentation.scrub_rationale(
                "Strong home form. Bookie Nigeria price."),
            "Strong home form. the bookmaker price.")
        header = board_presentation.board_data(
            [corners_row()], NOW)["header"]
        self.assertIn("2026", header["build_time"])
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row()), "UNVERIFIABLE")
        document = ("a\u2014b " * 2000)
        self.assertEqual(
            board_presentation.clean_dashes(document),
            "a-b " * 2000)

    def test_container_leaf_text_total_refused(self):
        # Lanes 5886 and 5887: many leaves just under the
        # single leaf bound sat inside the node bound
        # while total printed text ran to tens of
        # millions of characters.
        import time
        aggregate = ["x" * 9999 for _ in range(2000)]
        start = time.time()
        self.assertEqual(
            board_presentation.clean_dashes(aggregate), "")
        self.assertEqual(
            board_presentation._safe_repr(aggregate),
            "not recorded")
        self.assertLess(len(
            board_presentation.slip_display_name(
                name=aggregate)), 5000)
        self.assertLess(time.time() - start, 1.0)
        aggregate_bytes = [b"\x00" * 9999
                           for _ in range(500)]
        self.assertEqual(
            board_presentation._safe_repr(aggregate_bytes),
            "not recorded")
        nested = {"a": ["y" * 4000, "z" * 4000,
                        "w" * 4000]}
        self.assertEqual(
            board_presentation.clean_dashes(nested), "")
        # Honest small container readings stay exact, and
        # a whole string document still transforms whole.
        self.assertEqual(
            board_presentation.clean_dashes(
                {"a": [1, "b"]}), "{'a': [1, 'b']}")
        self.assertEqual(
            board_presentation.clean_dashes(
                ["a" * 100, "b" * 100]),
            str(["a" * 100, "b" * 100]))
        document = "a\u2014b " * 2000
        self.assertEqual(
            board_presentation.clean_dashes(document),
            "a-b " * 2000)

    def test_padded_audit_label_reads_normalised(self):
        # Lane 5887: padding before the cap hid a known
        # label, so the card lost its printed ranking
        # evidence and board data stamped blank spaces.
        pad = " " * 600
        for verdict in (" NOT_SUPPORTED ",
                        pad + "NOT_SUPPORTED",
                        "NOT_SUPPORTED" + pad,
                        "\t not_supported \n"):
            row = corners_row(evidence_verdict=verdict,
                              goal_verifier=None)
            self.assertEqual(
                board_presentation.accepted_audit_label(row),
                "NOT_SUPPORTED", verdict[:20])
            board = board_presentation.board_data([row], NOW)
            self.assertEqual(
                board["cards"][0]["audit_label"],
                "NOT_SUPPORTED")
        row = corners_row(arbiter_final=False, arbiter=None,
                          evidence_verdict=pad + "UNVERIFIABLE",
                          goal_verifier=None)
        self.assertEqual(
            board_presentation.accepted_audit_label(row),
            "UNVERIFIABLE")
        self.assertFalse(
            board_presentation.gate_pass(row, NOW))
        # Bound audit verdict and audit label list shapes
        # normalise the same way.
        bound = corners_row(goal_verifier={
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {
                "verdict": pad + "NOT_SUPPORTED",
                "evidence_key": {
                    "eventId": "sr:match:5654",
                    "market": "Total Corners",
                    "outcome": "Over 8.5",
                    "specifier": "total=8.5",
                    "odds": 1.58}}})
        self.assertEqual(
            board_presentation.accepted_audit_label(bound),
            "NOT_SUPPORTED")
        # Honest labels stay exact beside the padding.
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row()), "UNVERIFIABLE")
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_reconcile_membership_linear_duplicates_kept(self):
        # Lane 5886: duplicate checks read list
        # membership inside the row loop, so cost grew
        # with the square of the row count.
        import time
        ids = [{"eventId": "sr:match:%d" % i}
               for i in range(12000)]
        start = time.time()
        out = board_presentation.reconcile_fixture_counts(
            ids, list(ids), [])
        self.assertTrue(out["ok"])
        self.assertLess(time.time() - start, 1.0)
        excluded = [{"eventId": "sr:match:%d" % i,
                     "reason_code": "named"}
                    for i in range(12000)]
        start = time.time()
        out = board_presentation.reconcile_fixture_counts(
            ids, [], excluded)
        self.assertTrue(out["ok"])
        self.assertLess(time.time() - start, 1.0)
        # Duplicate detection and problem order stay
        # exactly as recorded beside the set reading.
        listed = [{"eventId": "a"}, {"eventId": "b"},
                  {"eventId": "c"}]
        out = board_presentation.reconcile_fixture_counts(
            listed,
            [{"eventId": "a"}, {"eventId": "a"},
             {"eventId": "b"}, {"eventId": "b"}],
            [{"eventId": "c", "reason_code": "named"},
             {"eventId": "c", "reason_code": "named"}])
        self.assertFalse(out["ok"])
        self.assertEqual(
            [p for p in out["problems"]
             if p.startswith("duplicate")],
            ["duplicate reported eventId a",
             "duplicate reported eventId b",
             "duplicate exclusion for c"])

    def test_known_label_past_scan_bound_still_reads(self):
        # Lanes 5898 and 5899: a known fence or ranking
        # label past the first 10,000 recorded labels was
        # dropped, so a padded list hid the stale fence.
        import time
        junk = ["junk%d" % i for i in range(10000)]
        for key in ("gate_labels", "labels"):
            row = corners_row(**{key: junk
                                 + ["evidence_audit_stale"]})
            if key == "labels":
                row["gate_labels"] = []
            self.assertTrue(
                board_presentation.audit_stale(row), key)
            self.assertFalse(
                board_presentation.gate_pass(row, NOW), key)
        self.assertIn(
            "story_unaligned",
            board_presentation.ranking_labels(corners_row(
                labels=junk + ["story_unaligned"],
                gate_labels=[])))
        # A junk flood still reads bounded and fast, and
        # honest short lists stay exact.
        start = time.time()
        self.assertEqual(
            board_presentation.ranking_labels(
                {"labels": ["label%d" % i
                            for i in range(1000000)]}), [])
        self.assertLess(time.time() - start, 1.0)
        self.assertEqual(
            board_presentation.ranking_labels(corners_row(
                gate_labels=["negative_ev",
                             "story_unaligned"])),
            ["negative_ev", "story_unaligned"])
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_invisible_and_case_label_variants_read(self):
        # Lane 5899: zero width, byte order mark and
        # other default ignorable padding inside or
        # around a known label, and case variants,
        # evaded the audit and gate label comparisons.
        for verdict in ("\u200bNOT_SUPPORTED",
                        "NOT_\u200bSUPPORTED",
                        "\ufeffNOT_SUPPORTED\ufeff",
                        "\u00a0not_supported\u00a0",
                        "\u2060NOT\u00ad_SUPPORTED",
                        "NOT_SUPPORTED\ufe0f"):
            row = corners_row(evidence_verdict=verdict,
                              goal_verifier=None)
            self.assertEqual(
                board_presentation.accepted_audit_label(row),
                "NOT_SUPPORTED", repr(verdict))
        for label in ("Evidence_Audit_Stale",
                      "\u200bevidence_audit_stale",
                      "evidence_\u200baudit_stale",
                      "\ufeffEVIDENCE_AUDIT_STALE "):
            row = corners_row(gate_labels=[label])
            self.assertTrue(
                board_presentation.audit_stale(row),
                repr(label))
            self.assertFalse(
                board_presentation.gate_pass(row, NOW),
                repr(label))
        self.assertIn(
            "story_unaligned",
            board_presentation.ranking_labels(corners_row(
                gate_labels=["Story_Unaligned"])))
        # Honest labels stay exact beside the variants.
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row()), "UNVERIFIABLE")
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_bytearray_memoryview_leaf_budget(self):
        # Lanes 5898 and 5899: bytearray and memoryview
        # leaves drew no leaf text budget, so aggregate
        # and single oversized leaves printed whole.
        aggregate = [bytearray(b"x" * 9000),
                     bytearray(b"y" * 9000)]
        self.assertEqual(
            board_presentation.clean_dashes(aggregate), "")
        self.assertEqual(
            board_presentation._safe_repr(aggregate),
            "not recorded")
        self.assertEqual(
            board_presentation.clean_dashes(
                bytearray(b"x" * 20000)), "")
        view = memoryview(b"x" * 20000)
        self.assertEqual(
            board_presentation.clean_dashes([view, view]),
            "")
        self.assertEqual(
            board_presentation._safe_repr(view),
            "not recorded")
        # Honest small readings stay exact.
        self.assertEqual(
            board_presentation.clean_dashes(
                [bytearray(b"ab")]),
            str([bytearray(b"ab")]))
        self.assertEqual(
            board_presentation.clean_dashes(["ab", "cd"]),
            str(["ab", "cd"]))

    def test_full_invisible_separator_label_variants_read(self):
        # Lanes 5906 and 5907: tag, shorthand, musical,
        # specials and control characters, separator
        # variants, fullwidth letters and combining marks
        # evaded the known label readings.
        import time
        for ch in ("\U000e0061", "\U000e0001", "\u180b",
                   "\U0001bca0", "\U0001d173", "\ufff0",
                   "\x00", "\x7f", "\x1b"):
            row = corners_row(
                gate_labels=["evidence" + ch + "_audit_stale"])
            self.assertTrue(
                board_presentation.audit_stale(row), repr(ch))
            row = corners_row(
                evidence_verdict="NOT" + ch + "_SUPPORTED",
                goal_verifier=None)
            self.assertEqual(
                board_presentation.accepted_audit_label(row),
                "NOT_SUPPORTED", repr(ch))
        for label in ("evidence-audit-stale",
                      "evidence audit stale",
                      "evidence.audit.stale"):
            self.assertTrue(board_presentation.audit_stale(
                corners_row(gate_labels=[label])), label)
        for verdict in (
                "\uff2e\uff2f\uff34_\uff33\uff35\uff30"
                "\uff30\uff2f\uff32\uff34\uff25\uff24",
                "NOT_SUPPORTE\u0301D", "NOT-SUPPORTED"):
            row = corners_row(evidence_verdict=verdict,
                              goal_verifier=None)
            self.assertEqual(
                board_presentation.accepted_audit_label(row),
                "NOT_SUPPORTED", repr(verdict))
        # A huge unknown label reads in bounded time, and
        # honest labels stay exact beside the variants.
        start = time.time()
        board_presentation._labels(corners_row(
            gate_labels=["Z" * 2000000] * 20))
        self.assertLess(time.time() - start, 1.0)
        self.assertEqual(
            board_presentation._labels(corners_row(
                gate_labels=["negative_ev", "custom_label"])),
            ["negative_ev", "custom_label"])
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_nested_bytes_generator_label_shapes_read(self):
        # Lanes 5906 and 5907: nested, bytes and
        # generator label shapes, and list or bytes
        # audit verdicts, evaded the fence.
        for labels in ([["evidence_audit_stale"]],
                       [("evidence_audit_stale",)],
                       [b"evidence_audit_stale"],
                       b"evidence_audit_stale",
                       (x for x in ["evidence_audit_stale"])):
            row = corners_row(gate_labels=labels)
            self.assertTrue(
                board_presentation.audit_stale(row),
                type(labels).__name__)
            if hasattr(labels, "__next__"):
                # A generator is consumed by the first
                # reading, so the gate check records a
                # fresh generator with the same label.
                row = corners_row(gate_labels=(
                    x for x in ["evidence_audit_stale"]))
            self.assertFalse(
                board_presentation.gate_pass(row, NOW),
                type(labels).__name__)
        cyclic = []
        cyclic.append(cyclic)
        cyclic.append("evidence_audit_stale")
        self.assertTrue(board_presentation.audit_stale(
            corners_row(gate_labels=cyclic)))
        for verdict in (["NOT_SUPPORTED"],
                        b"NOT_SUPPORTED",
                        [["NOT_SUPPORTED"]]):
            row = corners_row(evidence_verdict=verdict,
                              goal_verifier=None)
            self.assertEqual(
                board_presentation.accepted_audit_label(row),
                "NOT_SUPPORTED", repr(verdict))
        # Honest readings stay exact beside the shapes.
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row()), "UNVERIFIABLE")
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_array_deque_released_view_leaf_budget(self):
        # Lanes 5906 and 5907: array leaves and deque
        # containers printed whole past the bound, and a
        # released memoryview raised.
        import array
        import collections
        self.assertEqual(
            board_presentation.clean_dashes(
                [array.array("B", b"x" * 20000)]), "")
        self.assertEqual(
            board_presentation.clean_dashes(
                [array.array("B", b"x" * 9000),
                 array.array("B", b"y" * 9000)]), "")
        self.assertEqual(
            board_presentation.clean_dashes(
                collections.deque(
                    ["x" * 9000, "y" * 9000])), "")
        view = memoryview(bytearray(b"x" * 10))
        view.release()
        self.assertEqual(
            board_presentation.clean_dashes([view]), "")
        self.assertEqual(
            board_presentation._safe_repr(view),
            "not recorded")
        # Honest small readings stay exact.
        self.assertEqual(
            board_presentation.clean_dashes(
                [array.array("B", b"ab")]),
            str([array.array("B", b"ab")]))
        self.assertEqual(
            board_presentation.clean_dashes(
                collections.deque(["ab", "cd"])),
            str(collections.deque(["ab", "cd"])))

    def test_generator_labels_fence_every_reading_bounded(self):
        # Lanes 5912 and 5913: a generator label fences
        # on the first reading and ships on the second,
        # an infinite generator hangs, and a generator
        # raising after the fence label raises.
        import time
        row = corners_row(gate_labels=(
            x for x in ["evidence_audit_stale"]))
        self.assertTrue(
            board_presentation.audit_stale(row))
        self.assertFalse(
            board_presentation.gate_pass(row, NOW))
        row = corners_row(
            evidence_verdict=(x for x in ["NOT_SUPPORTED"]),
            goal_verifier=None)
        self.assertEqual(
            board_presentation.accepted_audit_label(row),
            "NOT_SUPPORTED")
        self.assertEqual(
            board_presentation.accepted_audit_label(row),
            "NOT_SUPPORTED")
        start = time.time()
        self.assertFalse(board_presentation.audit_stale(
            corners_row(gate_labels=(
                x for x in iter(lambda: "junk", None)))))
        self.assertLess(time.time() - start, 3.0)
        start = time.time()
        self.assertIsNone(
            board_presentation.accepted_audit_label(
                corners_row(
                    evidence_verdict=(
                        x for x in iter(lambda: "junk", None)),
                    goal_verifier=None)))
        self.assertLess(time.time() - start, 3.0)

        def raising():
            yield "evidence_audit_stale"
            raise RuntimeError("boom")
        self.assertTrue(board_presentation.audit_stale(
            corners_row(gate_labels=raising())))
        # Honest readings stay exact beside the shapes.
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_shared_nested_labels_and_audit_past_bound(self):
        # Lane 5912: a shared sublist nested 24 deep
        # expands without a node bound. Lane 5913: the
        # audit container bound hides a known label
        # past it.
        import time
        shared = ["junk"]
        for _ in range(24):
            shared = [shared, shared]
        start = time.time()
        self.assertFalse(board_presentation.audit_stale(
            corners_row(gate_labels=shared)))
        self.assertLess(time.time() - start, 3.0)
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row(
                    evidence_verdict=["junk"] * 10000
                    + ["NOT_SUPPORTED"],
                    goal_verifier=None)),
            "NOT_SUPPORTED")
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row(
                    evidence_verdict=[["junk"] * 10000,
                                      ["NOT_SUPPORTED"]],
                    goal_verifier=None)),
            "NOT_SUPPORTED")
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_any_separator_homoglyph_iterable_labels_read(self):
        # Lanes 5912 and 5913: separator spellings past
        # the named set, homoglyph spellings, dict
        # values, key views, custom iterables and array
        # label items evade the fence.
        import array
        import collections
        for sep in ("+", ":", "|", "\\", ",", ";", "#",
                    "@", "=", "~", "(", ")", "\u2013",
                    "\u2014", "\u2212", "\ue000", "\ufffe",
                    "\u0378", "\u0600"):
            label = "evidence%saudit%sstale" % (sep, sep)
            self.assertTrue(
                board_presentation.audit_stale(
                    corners_row(gate_labels=[label])),
                repr(sep))
        for label in ("[evidence_audit_stale]",
                      '"evidence_audit_stale"',
                      "\u0435vidence_audit_stale",
                      "evidence_audit_stale" + "\u0301" * 2000,
                      "evidence_audit_stale" + "\uff3f" * 2000):
            self.assertTrue(
                board_presentation.audit_stale(
                    corners_row(gate_labels=[label])),
                repr(label[:30]))
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row(evidence_verdict="N\u039fT_SUPPORTED",
                            goal_verifier=None)),
            "NOT_SUPPORTED")
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row(evidence_verdict="NOT+SUPPORTED",
                            goal_verifier=None)),
            "NOT_SUPPORTED")

        class Bag:
            def __iter__(self):
                return iter(["evidence_audit_stale"])
        for labels in (
                collections.OrderedDict(
                    [("evidence_audit_stale", 1)]),
                collections.Counter(["evidence_audit_stale"]),
                {"evidence_audit_stale": 1}.keys(),
                {"label": "evidence_audit_stale"},
                Bag(),
                [array.array("B", b"evidence_audit_stale")]):
            self.assertTrue(
                board_presentation.audit_stale(
                    corners_row(gate_labels=labels)),
                type(labels).__name__)
        self.assertFalse(board_presentation.audit_stale(
            corners_row(gate_labels=range(3))))
        self.assertEqual(
            board_presentation.accepted_audit_label(
                corners_row(
                    evidence_verdict={"verdict": "NOT_SUPPORTED"},
                    goal_verifier=None)),
            "NOT_SUPPORTED")
        # Honest labels stay exact beside the variants.
        self.assertEqual(
            board_presentation._labels(corners_row(
                gate_labels=["negative_ev", "custom_label"])),
            ["negative_ev", "custom_label"])
        self.assertIn(
            "mystery_label",
            board_presentation._labels(corners_row(
                gate_labels=["mystery_label"])))
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))

    def test_numeric_and_wider_leaf_budget(self):
        # Lanes 5912 and 5913: numeric leaves amplify
        # past the leaf budget, and dict views,
        # UserList, UserDict, ChainMap and UserString
        # leaves print whole.
        import array
        import collections
        from fractions import Fraction
        clean = board_presentation.clean_dashes
        self.assertLessEqual(
            len(clean([10 ** 18] * 9999)), 10000)
        self.assertLessEqual(
            len(clean([1.23456789012345] * 2000)), 10000)
        self.assertEqual(
            clean([array.array("q", [10 ** 18] * 1000)]), "")
        self.assertLessEqual(
            len(clean([Fraction(10 ** 9000, 3)])), 10000)
        self.assertLessEqual(
            len(clean(collections.deque([10 ** 18] * 9999))),
            10000)
        self.assertLess(
            len(clean({("x" * 9000): 1,
                       ("y" * 9000): 2}.keys())), 5000)
        self.assertLess(
            len(clean({"a": "x" * 9000,
                       "b": "y" * 9000}.values())), 5000)
        self.assertLess(
            len(clean({"a": "x" * 9000,
                       "b": "y" * 9000}.items())), 5000)
        self.assertLess(
            len(clean(collections.UserList(
                ["x" * 9000, "y" * 9000]))), 5000)
        self.assertLess(
            len(clean(collections.UserDict(
                {"a": "x" * 9000, "b": "y" * 9000}))), 5000)
        self.assertLess(
            len(clean(collections.ChainMap(
                {"a": "x" * 9000}, {"b": "y" * 9000}))), 5000)
        self.assertLess(
            len(clean(collections.UserString("x" * 20000))),
            5000)
        # Honest small readings stay exact.
        self.assertEqual(clean({"a": [1, 2]}), "{'a': [1, 2]}")
        self.assertEqual(
            clean({"a": 1}.keys()), str({"a": 1}.keys()))
        self.assertEqual(
            clean(collections.UserString("ab")), "ab")


    def test_confusable_string_labels_read_as_known(self):
        # Lanes 5921 and 5922, capped by the coordinator
        # ruling of 28 December 2026: a recorded string
        # label is a real JSON shape, so a confusable
        # string spelling of a known label reads as
        # that label. Generator, iterable and other
        # non JSON source shapes are named limits in
        # the production comments, not expanded here.
        for label in ("evidence_audit_stal\u0565",
                      "\u13acvidence_audit_stale",
                      "evidenc\u0565_audit_stale",
                      "evidence_audit_stal\u0565"
                      + "\uff3f" * 2000,
                      "\u13acvidence_audit_stale"
                      + "\u0301" * 2000):
            recorded = json.loads(json.dumps([label]))
            self.assertTrue(
                board_presentation.audit_stale(
                    corners_row(gate_labels=recorded)),
                repr(label[:30]))
        self.assertTrue(board_presentation.audit_stale(
            corners_row(
                gate_labels="evidence_audit_stal\u0565")))
        self.assertTrue(board_presentation.audit_stale(
            corners_row(gate_labels={
                "label": "\u13acvidence_audit_stale"})))
        for verdict in ("NOT_SUPPORT\u0565D",
                        "NOT_SUPPORT\u13acD",
                        ["junk", "NOT_SUPPORT\u0565D"]):
            recorded = json.loads(json.dumps(verdict))
            self.assertEqual(
                board_presentation.accepted_audit_label(
                    corners_row(
                        evidence_verdict=recorded,
                        goal_verifier=None)),
                "NOT_SUPPORTED", repr(verdict)[:40])
        # Honest recorded string labels stay exact: an
        # ascii letter that differs, and foreign words
        # whose ascii letters match no known label.
        self.assertFalse(board_presentation.audit_stale(
            corners_row(
                gate_labels=["evidence_audit_stalx"])))
        self.assertIn(
            "caf\u00e9_label",
            board_presentation._labels(corners_row(
                gate_labels=["caf\u00e9_label"])))
        self.assertIn(
            "mystery_label",
            board_presentation._labels(corners_row(
                gate_labels=["mystery_label"])))
        self.assertTrue(board_presentation.gate_pass(
            corners_row(), NOW))


if __name__ == "__main__":
    unittest.main()
