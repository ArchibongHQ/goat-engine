"""Failing-first contract for fouls, offsides and cards pricing.

Purpose: bind the lane 4367 slices 4, 5 and 6 contract (fouls, then
offsides, then cards and bookings, one family per position 19 slot)
as tests before any pricing module exists. Every test imports the
future family module inside the test body, so the red state today is
an honest import failure per family, never a claimed pass.

Inputs: none at preparation time. Each landing slice replaces its
section with real fixtures against its own module in its own slot.
Outputs: pass only when that family prices every offered outcome,
selects lawful direction only, and books on exact identity.
Failure behaviour: missing module, missing attribute, invented
constant or assumed settlement semantics all fail by name.
"""

import importlib


def _family(module_name):
    """Import a future pricing module or fail naming the slice owed."""
    return importlib.import_module(module_name)


# Slice 4, fouls. Inputs already present in the batch drivers:
# last-5 fouls_for and fouls_against, min sample 5, league shrinkage.

def test_fouls_total_home_away_lines_all_priced():
    mod = _family("fouls_pricing")
    assert callable(mod.price_fouls)


def test_fouls_referee_unresolved_named_not_averaged():
    mod = _family("fouls_pricing")
    assert mod.REFEREE_UNRESOLVED_REASON


def test_fouls_spellings_classify_once():
    mod = _family("fouls_pricing")
    assert mod.classify("Fouls Over/Under") == "fouls"
    assert mod.classify("Total Bookings") != "fouls"


def test_fouls_variance_ratio_measured_not_corners_constant():
    mod = _family("fouls_pricing")
    # Corners variance ratio is 1.35 measured for corners. Fouls must
    # carry its own held-out measurement record, never that constant.
    assert mod.VARIANCE_RATIO_SOURCE == "held_out_measured"
    assert mod.VARIANCE_RATIO != 1.35 or mod.VARIANCE_RATIO_MEASURED_ON


# Slice 5, offsides. Low counts: the count law and the min sample
# quarantine are decisive, and a Poisson collapse must be measured.

def test_offsides_low_count_law_calibration():
    mod = _family("offsides_pricing")
    assert callable(mod.price_offsides)
    assert mod.CALIBRATION_RECORD


def test_offsides_thin_sample_quarantined():
    mod = _family("offsides_pricing")
    assert mod.MIN_SAMPLE >= 3
    assert mod.THIN_SAMPLE_REASON


def test_offsides_variance_ratio_measured_not_corners_constant():
    mod = _family("offsides_pricing")
    assert mod.VARIANCE_RATIO_SOURCE == "held_out_measured"


def test_offsides_exact_outcomes_lawful_direction_only():
    mod = _family("offsides_pricing")
    assert mod.is_selectable_outcome("Over 2.5") is True
    assert mod.is_selectable_outcome("Under 2.5") is False


# Slice 6, cards and bookings. Bookings points and red card
# settlement semantics come from the offered description, never
# assumed. Referee average stays separate from referee identity.

def test_cards_bookings_points_semantics_from_offered_desc():
    mod = _family("cards_pricing")
    assert callable(mod.bookings_points_from_description)


def test_cards_referee_average_separate_from_identity():
    mod = _family("cards_pricing")
    assert mod.REFEREE_IDENTITY_FIELD != mod.REFEREE_AVERAGE_FIELD


def test_cards_red_and_second_yellow_settlement_from_desc():
    mod = _family("cards_pricing")
    assert callable(mod.settlement_from_description)


def test_cards_variance_ratio_measured_not_corners_constant():
    mod = _family("cards_pricing")
    assert mod.VARIANCE_RATIO_SOURCE == "held_out_measured"


# Common contract, every family. Hard bans and exact identity bind
# all three slices; register stage moves only with pricing proof.

def test_family_under_direction_never_selected():
    for name in ("fouls_pricing", "offsides_pricing", "cards_pricing"):
        mod = _family(name)
        assert mod.is_selectable_outcome("Under 3.5") is False
        assert mod.is_selectable_outcome("GG-No") is False


def test_family_missing_data_named_not_invented():
    for name in ("fouls_pricing", "offsides_pricing", "cards_pricing"):
        mod = _family(name)
        assert mod.MISSING_DATA_REASON == "Not publicly available"


def test_family_exact_triple_books_and_reloads():
    for name in ("fouls_pricing", "offsides_pricing", "cards_pricing"):
        mod = _family(name)
        assert callable(mod.exact_identity)
