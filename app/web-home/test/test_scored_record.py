#!/usr/bin/env python3
"""Fixture registry for the scored bundle validator, lane 593 shapes.

B0 and B1 build in memory from the exact lane 593 values. The builder
computes attestation first under its exclusion, inserts it, then the
bundle hash under its exclusion. One-change discipline holds per case.
145 counted executions: R33 E24 H12 D12 S17 W29 C18.
"""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import scored_record as sr  # noqa: E402

BUILDER_VERSION = "lane686-fixture-builder-1"
SECRET_MARKER = "synthetic-secret-marker-value"


def canonical(bundle, exclude=()):
    return sr.canonical_bundle_bytes(bundle, exclude)


def resign(bundle):
    bundle = copy.deepcopy(bundle)
    bundle["source"]["signing"]["attestation_sha256"] = "0" * 64
    bundle["bundle_sha256"] = "0" * 64
    bundle["source"]["signing"]["attestation_sha256"] = hashlib.sha256(
        canonical(bundle, ("bundle_sha256",
                           "source.signing.attestation_sha256"))).hexdigest()
    bundle["bundle_sha256"] = hashlib.sha256(
        canonical(bundle, ("bundle_sha256",))).hexdigest()
    return bundle


def denominators():
    rows = [
        ("edition_graded",
         "Graded picks in the dated edition, counted from wins, losses, "
         "pushes, and half results.",
         "edition.summary.n_graded", "edition.summary.n",
         ["ungraded", "pending", "cancelled", "not gradeable"]),
        ("decisive_picks", "Headline picks that won or lost.",
         "calibration.decisive_picks", "calibration.headline_picks",
         ["push", "half", "void", "pending", "not gradeable",
          "cancelled", "unbooked"]),
        ("claimed_confidence",
         "Decisive picks eligible for the claimed confidence comparison, "
         "with the numerator carrying a signed claimed value.",
         "calibration.claimed_confidence_n",
         "calibration.claimed_confidence_denominator",
         ["decisive picks outside the eligible claimed population",
          "missing signed claimed value", "substitute claimed value"]),
        ("hit_rate", "Wins divided by decisive picks.",
         "calibration.wins", "calibration.decisive_picks",
         ["push", "half", "void", "pending", "not gradeable",
          "cancelled", "unbooked"]),
        ("clv_coverage",
         "Headline picks due a closing price that have an exact identity "
         "recorded close used in the mean.",
         "calibration.clv_n", "calibration.clv_denominator",
         ["cancelled", "unbooked", "not due", "ambiguous close",
          "missing close"]),
    ]
    return {k: {"plain_definition": d, "numerator_field": n,
                "denominator_field": dn, "excludes": ex}
            for k, d, n, dn, ex in rows}


def build_b0():
    hits = [{"fixture": "Synthetic Fixture %02d" % k,
             "league": "Synthetic League", "market": "Over 1.5 goals",
             "outcome": "Over", "odds_decimal": "1.500000",
             "result": "win"} for k in range(1, 37)]
    bundle = {
        "schema_version": 1,
        "generated_at_wat": "2026-12-25T06:00:00+01:00",
        "timezone": "Africa/Lagos",
        "latest_scored_date": "2026-12-24",
        "edition": {"date": "2026-12-24",
                    "summary": {"n": 60, "n_graded": 52, "n_win": 36,
                                "n_loss": 15, "n_push": 1, "n_half": 0},
                    "hits": hits},
        "calibration": {
            "scored_days": 30, "target_days": 30, "decisive_picks": 2620,
            "wins": 1864, "losses": 756, "headline_picks": 2772,
            "claimed_confidence_n": 2400,
            "claimed_confidence_denominator": 2620,
            "claimed_confidence_pct": "61.500000",
            "hit_rate_pct": "71.145038",
            "hit_rate_ci": {"lower_pct": "68.900000",
                            "upper_pct": "73.300000"},
            "per_bin_min_resolved": 300, "clv_n": 2300,
            "clv_denominator": 2772, "mean_clv_pct": "1.250000",
            "claim": "Every claims bar passes. No proven edge is "
                     "claimed from this snapshot."},
        "denominators": denominators(),
        "claims_policy": {
            "hit_rate_bar": {"scored_days_min": 30,
                             "resolved_per_bin_min": 300,
                             "confidence_interval_required": True},
            "clv_bar": {"coverage_min_pct": "80.000000",
                        "close_source_required": True},
            "publishable": True,
            "reason": "Every claims bar passes.",
            "close_source": "Synthetic Close Source"},
        "source": {
            "tracker_sha256": "a" * 64, "scores_sha256": "b" * 64,
            "generation_ids": ["synthetic-generation-2026-12-24"],
            "scoring_owner_role": "Scoring Owner",
            "evaluator_role": "Independent Evaluator",
            "producer_command": "synthetic bundle producer fixture only",
            "signing": {"owner_role": "Scoring Owner",
                        "evaluator_role": "Independent Evaluator",
                        "signed_at_wat": "2026-12-25T06:05:00+01:00",
                        "attestation_sha256": "0" * 64}},
        "bundle_sha256": "0" * 64,
    }
    return resign(bundle)


def build_b1():
    b = build_b0()
    b["generated_at_wat"] = "2026-12-18T06:00:00+01:00"
    b["latest_scored_date"] = "2026-12-17"
    b["edition"]["date"] = "2026-12-15"
    c = b["calibration"]
    c["scored_days"] = 17
    c["claimed_confidence_n"] = 0
    c["claimed_confidence_denominator"] = 0
    c["claimed_confidence_pct"] = None
    c["hit_rate_pct"] = None
    c["hit_rate_ci"] = None
    c["per_bin_min_resolved"] = 299
    c["clv_n"] = 504
    c["mean_clv_pct"] = None
    c["claim"] = ("Confidence is interim judgement. No proven edge is "
                  "claimed from this snapshot.")
    b["claims_policy"]["publishable"] = False
    b["claims_policy"]["reason"] = "Scored days bar is not met."
    b["claims_policy"]["close_source"] = None
    b["source"]["generation_ids"] = ["synthetic-generation-2026-12-15"]
    b["source"]["signing"]["signed_at_wat"] = "2026-12-18T06:05:00+01:00"
    return resign(b)


B0 = build_b0()
B1 = build_b1()
print("builder %s B0 canonical %d bytes bundle %s" % (
    BUILDER_VERSION, len(canonical(B0)), B0["bundle_sha256"]))
print("builder %s B1 canonical %d bytes bundle %s" % (
    BUILDER_VERSION, len(canonical(B1)), B1["bundle_sha256"]))


def raw(bundle):
    return json.dumps(bundle, sort_keys=True,
                      separators=(",", ":")).encode() + b"\n"


def set_path(bundle, path, value):
    node = bundle
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return bundle


def del_path(bundle, path):
    node = bundle
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return bundle


def mut(path, value, base=None, do_resign=True):
    b = copy.deepcopy(base if base is not None else B0)
    set_path(b, path, value)
    if do_resign:
        b = resign(b)
    return sr.validate_bundle(raw(b))


def mut_fn(fn, base=None, do_resign=True):
    b = copy.deepcopy(base if base is not None else B0)
    fn(b)
    if do_resign:
        b = resign(b)
    return sr.validate_bundle(raw(b))


def bundle_of(base=None, fn=None):
    b = copy.deepcopy(base if base is not None else B0)
    if fn:
        fn(b)
        b = resign(b)
    return b


def pub(bundle, **over):
    result = sr.validate_bundle(raw(bundle))
    inp = {"publish_date": "2026-12-25",
           "publish_at_wat": "2026-12-25T07:00:00+01:00",
           "latest_signable_scored_date": "2026-12-24",
           "surface": "hitsBar lead",
           "wording": "Dated edition, 24 Dec 2026: 36 won, 15 lost, "
                      "1 push, 52 graded.",
           "wins_and_losses_together": True}
    inp.update(over)
    return sr.validate_publish_state(result, inp)


def surf(bundle, **over):
    result = sr.validate_bundle(raw(bundle))
    inp = {"candidate_commit": "synthetic-candidate-commit",
           "homepage_sha256": "c" * 64,
           "latest_signable_scored_date": "2026-12-24",
           "surfaces": [],
           "freeze_record": {"bundle_sha256": bundle["bundle_sha256"]},
           "domain": {"state": "planned_not_bought",
                      "publish_blocked": True,
                      "visible_claims_address": False,
                      "metadata_address": True},
           "brand_guide": {"anchors": [], "approved_address": None},
           "preview": None,
           "rendered": {"candidate_commit": "synthetic-candidate-commit",
                        "homepage_sha256": "c" * 64,
                        "phone_visible": ["36 won, 15 lost"],
                        "desktop_accessible": ["Scored record"],
                        "structured_data": ["Scored record"],
                        "script_strings": ["scored record"]},
           "source_scan": {"beta_labels": [], "beta_word_count": 0},
           "conversion": {
               "text": "Six local shape targets: Bet9ja, 1xBet, BetKing, "
                       "MSport, Betano, and Premier Bet. Betway refused "
                       "with no link. Zero live routes proven.",
               "live_routes_proven_claimed": 0, "public_proven_routes": 0},
           "claims_source": "app/web-home/scored-record.json",
           "claims_text": "Hash attestation only. Signer identity rests "
                          "on the commit, review record, and freeze "
                          "record roles.",
           "ticker": {"text": "36 won, 15 lost, 1 push, 52 graded",
                      "aria_label": "36 won, 15 lost, 1 push, 52 graded",
                      "wins_and_losses_together": True, "rendered": True}}
    inp.update(over)
    return sr.validate_surface_freeze(result, inp)


def flip_hex(text, index=0):
    ch = "0" if text[index] != "0" else "1"
    return text[:index] + ch + text[index + 1:]


CASES = []


def case(cid, expected_exit, expected_codes, fn):
    CASES.append((cid, expected_exit, expected_codes, fn))


# R01 to R33
case("R01", 2, ["parse_duplicate_key"], lambda: sr.validate_bundle(
    raw(B0).replace(b'"schema_version":1',
                    b'"schema_version":1,"schema_version":1')))
case("R02", 2, ["parse_trailing_bytes"],
     lambda: sr.validate_bundle(raw(B0) + b"x"))
case("R03", 2, ["float_forbidden"], lambda: sr.validate_bundle(
    raw(B0).replace(b'"claimed_confidence_pct":"61.500000"',
                    b'"claimed_confidence_pct":61.5')))
case("R04", 2, ["unknown_field"], lambda: mut(["debug_note"], "x"))
case("R05", 2, ["missing_field"],
     lambda: mut_fn(lambda b: del_path(b, ["timezone"])))
case("R06", 2, ["schema_version_unsupported"],
     lambda: mut(["schema_version"], 2))
case("R07", 2, ["timezone_invalid"], lambda: mut(["timezone"], "UTC"))
case("R08", 2, ["timestamp_invalid"],
     lambda: mut(["generated_at_wat"], "2026-12-25T06:00:00"))
case("R09", 2, ["date_invalid"],
     lambda: mut(["latest_scored_date"], "2026-02-30"))
case("R10", 2, ["type_invalid"],
     lambda: mut(["calibration", "scored_days"], True))
case("R11", 2, ["count_negative"],
     lambda: mut(["edition", "summary", "n_loss"], -1))
case("R12", 2, ["type_invalid"],
     lambda: mut(["edition", "summary", "n_win"], "36"))
case("R13", 2, ["type_invalid"],
     lambda: mut(["calibration", "claimed_confidence_pct"], 62))
case("R14", 2, ["decimal_string_invalid"],
     lambda: mut(["calibration", "claimed_confidence_pct"], "61.5000000"))
case("R15", 2, ["odds_not_above_one"],
     lambda: mut(["edition", "hits", 0, "odds_decimal"], "1.000000"))
case("R16", 2, ["string_empty"],
     lambda: mut(["edition", "hits", 0, "fixture"], ""))
case("R17", 2, ["hit_result_invalid"],
     lambda: mut(["edition", "hits", 0, "result"], "loss"))
case("R18", 2, ["generation_ids_invalid"], lambda: mut(
    ["source", "generation_ids"],
    ["synthetic-generation-2026-12-24"] * 2))
case("R19", 2, ["generation_ids_invalid"], lambda: mut(
    ["source", "generation_ids"],
    ["synthetic-generation-b", "synthetic-generation-a"]))
case("R20", 2, ["roles_equal"],
     lambda: mut(["source", "evaluator_role"], "Scoring Owner"))
case("R21", 2, ["role_not_standing"], lambda: mut_fn(lambda b: (
    set_path(b, ["source", "scoring_owner_role"], "Lane 593"),
    set_path(b, ["source", "signing", "owner_role"], "Lane 593"))))
case("R22", 2, ["producer_command_secret_shaped"], lambda: mut(
    ["source", "producer_command"],
    "producer --token " + SECRET_MARKER))
case("R23", 2, ["unknown_field"],
     lambda: mut(["calibration", "extra_count"], 1))
case("R24", 2, ["missing_field"],
     lambda: mut_fn(lambda b: del_path(b, ["calibration", "wins"])))
case("R25", 2, ["forbidden_null"], lambda: mut(["edition"], None))
case("R26", 2, ["bar_value_changed"], lambda: mut(
    ["claims_policy", "hit_rate_bar", "scored_days_min"], 29))
case("R27", 2, ["bar_value_changed"], lambda: mut(
    ["claims_policy", "hit_rate_bar", "resolved_per_bin_min"], 299))
case("R28", 2, ["bar_value_changed"], lambda: mut(
    ["claims_policy", "clv_bar", "coverage_min_pct"], "79.999999"))
case("R29", 2, ["string_empty"],
     lambda: mut(["claims_policy", "close_source"], ""))
case("R30", 2, ["hash_format_invalid"],
     lambda: mut(["bundle_sha256"], "A" * 64, do_resign=False))
case("R31", 2, ["hash_format_invalid"], lambda: mut(
    ["source", "signing", "attestation_sha256"], "a" * 63,
    do_resign=False))
case("R32", 2, ["edition_after_latest"],
     lambda: mut(["edition", "date"], "2026-12-25"))
case("R33", 2, ["pct_out_of_range"], lambda: mut(
    ["calibration", "claimed_confidence_pct"], "100.000001"))

# E01 to E24
case("E01", 2, ["edition_equation_broken"],
     lambda: mut(["edition", "summary", "n_graded"], 51))
case("E02", 2, ["graded_above_n"],
     lambda: mut(["edition", "summary", "n"], 51))
case("E03", 2, ["hit_count_mismatch"], lambda: mut_fn(
    lambda b: b["edition"]["hits"].pop()))
case("E04", 2, ["hit_count_mismatch"], lambda: mut_fn(
    lambda b: b["edition"]["hits"].append(
        dict(b["edition"]["hits"][0],
             fixture="Synthetic Fixture 37"))))
case("E05", 2, ["decisive_equation_broken"],
     lambda: mut(["calibration", "wins"], 1865))
case("E06", 2, ["headline_below_decisive"],
     lambda: mut(["calibration", "headline_picks"], 2619))
case("E07", 2, ["claimed_n_above_denominator"],
     lambda: mut(["calibration", "claimed_confidence_n"], 2621))
case("E08", 2, ["claimed_denominator_above_decisive"], lambda: mut(
    ["calibration", "claimed_confidence_denominator"], 2621))
case("E09", 2, ["claimed_pct_without_population"], lambda: mut(
    ["calibration", "claimed_confidence_pct"], "61.500000", base=B1))
case("E10", 2, ["claimed_pct_missing_with_population"], lambda: mut(
    ["calibration", "claimed_confidence_pct"], None))
case("E11", 2, ["hit_rate_below_bar"], lambda: mut(
    ["calibration", "hit_rate_pct"], "71.145038", base=B1))
case("E12", 2, ["hit_rate_below_bar"],
     lambda: mut(["calibration", "per_bin_min_resolved"], 299))
case("E13", 2, ["hit_rate_interval_missing"],
     lambda: mut(["calibration", "hit_rate_ci"], None))
case("E14", 2, ["hit_rate_interval_inverted"], lambda: mut(
    ["calibration", "hit_rate_ci"],
    {"lower_pct": "73.300000", "upper_pct": "68.900000"}))
case("E15", 2, ["hit_rate_arithmetic_mismatch"],
     lambda: mut(["calibration", "hit_rate_pct"], "71.145039"))


def _e16(b):
    b["calibration"]["clv_n"] = 2000
    b["calibration"]["clv_denominator"] = 2500


case("E16", 2, ["clv_mean_at_or_below_bar"], lambda: mut_fn(_e16))
case("E17", 2, ["clv_mean_without_close_source"],
     lambda: mut(["claims_policy", "close_source"], None))
case("E18", 2, ["target_days_mismatch"],
     lambda: mut(["calibration", "target_days"], 29))
case("E19", 2, ["publishable_mismatch"],
     lambda: mut(["claims_policy", "publishable"], True, base=B1))
case("E20", 2, ["publishable_mismatch"],
     lambda: mut(["claims_policy", "publishable"], False))
case("E21", 2, ["publishable_reason_mismatch"], lambda: mut(
    ["claims_policy", "reason"],
    "Per-bin resolved bar is not met: 299 of 300.", base=B1))
case("E22", 2, ["claim_above_bars"], lambda: mut(
    ["calibration", "claim"], "A proven edge is established.", base=B1))
case("E23", 1, ["scored_days_definition_unexplained"], lambda: surf(
    B1, freeze_record={"bundle_sha256": B1["bundle_sha256"],
                       "tracker_scored_rows": 18,
                       "scored_days_definition": None}))
case("E24", 2, ["clv_n_above_denominator"],
     lambda: mut(["calibration", "clv_n"], 2773))

# H01 to H12
def _h01():
    b = copy.deepcopy(B0)
    b["source"]["signing"]["attestation_sha256"] = flip_hex(
        b["source"]["signing"]["attestation_sha256"])
    b["bundle_sha256"] = hashlib.sha256(
        canonical(b, ("bundle_sha256",))).hexdigest()
    return sr.validate_bundle(raw(b))


def _h03():
    b = copy.deepcopy(B0)
    b["source"]["signing"]["attestation_sha256"] = hashlib.sha256(
        canonical(b, ("source.signing.attestation_sha256",))).hexdigest()
    b["bundle_sha256"] = hashlib.sha256(
        canonical(b, ("bundle_sha256",))).hexdigest()
    return sr.validate_bundle(raw(b))


def _h04():
    b = copy.deepcopy(B0)
    b["bundle_sha256"] = hashlib.sha256(canonical(
        b, ("bundle_sha256",
            "source.signing.attestation_sha256"))).hexdigest()
    return sr.validate_bundle(raw(b))


def _h10():
    b = bundle_of(fn=lambda x: set_path(
        x, ["edition", "hits", 0, "league"], None))
    b["edition"]["hits"][0]["league"] = "Synthetic League"
    return sr.validate_bundle(raw(b))


case("H01", 2, ["attestation_hash_mismatch"], _h01)
case("H02", 2, ["bundle_hash_mismatch"], lambda: mut(
    ["bundle_sha256"], flip_hex(B0["bundle_sha256"]), do_resign=False))
case("H03", 2, ["attestation_hash_mismatch"], _h03)
case("H04", 2, ["bundle_hash_mismatch"], _h04)
case("H05", 2, ["signing_owner_mismatch"],
     lambda: mut(["source", "signing", "owner_role"], "Archive Owner"))
case("H06", 2, ["signing_evaluator_mismatch"], lambda: mut(
    ["source", "signing", "evaluator_role"], "Archive Evaluator"))
case("H07", 2, ["signed_before_generated"], lambda: mut(
    ["source", "signing", "signed_at_wat"], "2026-12-25T05:59:00+01:00"))
case("H08", 2, ["attestation_hash_mismatch", "bundle_hash_mismatch"],
     lambda: mut(["source", "producer_command"],
                 "synthetic bundle producer changed", do_resign=False))
case("H09", 2, ["attestation_hash_mismatch", "bundle_hash_mismatch"],
     lambda: mut_fn(lambda b: b["edition"]["hits"].__setitem__(
         slice(0, 2), [b["edition"]["hits"][1], b["edition"]["hits"][0]]),
         do_resign=False))
case("H10", 2, ["attestation_hash_mismatch", "bundle_hash_mismatch"],
     _h10)
case("H11", 1, ["surface_bundle_hash_mismatch"], lambda: surf(B0, surfaces=[
    {"name": "confidence-honesty record hash line",
     "short_hash": flip_hex(B0["bundle_sha256"][:12], 11)}]))
case("H12", 1, ["freeze_bundle_hash_mismatch"], lambda: surf(
    B0, freeze_record={"bundle_sha256": flip_hex(B0["bundle_sha256"])}))

# D01 to D12
case("D01", 2, ["denominator_missing"], lambda: mut_fn(
    lambda b: del_path(b, ["denominators", "clv_coverage"])))
case("D02", 2, ["denominator_unknown"], lambda: mut(
    ["denominators", "extra_rate"],
    dict(B0["denominators"]["hit_rate"])))
case("D03", 2, ["denominator_field_missing"], lambda: mut(
    ["denominators", "hit_rate", "numerator_field"],
    "calibration.missing_wins"))
case("D04", 2, ["denominator_field_wrong"], lambda: mut(
    ["denominators", "hit_rate", "denominator_field"],
    "calibration.headline_picks"))
case("D05", 2, ["denominator_definition_empty"], lambda: mut(
    ["denominators", "decisive_picks", "plain_definition"], ""))
case("D06", 2, ["denominator_excludes_empty"], lambda: mut(
    ["denominators", "decisive_picks", "excludes"], []))
case("D07", 2, ["denominator_exclusion_missing"], lambda: mut(
    ["denominators", "decisive_picks", "excludes"],
    [x for x in B0["denominators"]["decisive_picks"]["excludes"]
     if x != "push"]))
case("D08", 1, ["surface_count_mismatch"], lambda: surf(B0, surfaces=[
    {"name": "ledger decisive picks line",
     "counts": {"calibration.decisive_picks": 2621}}]))


def _d09_bundle():
    def fn(b):
        b["calibration"]["claimed_confidence_n"] = 2400
        b["calibration"]["claimed_confidence_denominator"] = 2400
    return bundle_of(fn=fn)


case("D09", 1, ["claimed_denominator_wording_mismatch"], lambda: surf(
    _d09_bundle(), surfaces=[{
        "name": "confidence-honesty claimed confidence line",
        "text": "Claimed confidence over all 2,620 decisive picks."}]))


def _d10_bundle():
    def fn(b):
        b["calibration"]["clv_n"] = 0
        b["calibration"]["clv_denominator"] = 0
        b["calibration"]["mean_clv_pct"] = None
        b["claims_policy"]["publishable"] = False
        b["claims_policy"]["reason"] = (
            "Closing-line coverage bar is not met.")
        b["calibration"]["claim"] = (
            "Confidence is interim judgement. No proven edge is "
            "claimed from this snapshot.")
    return bundle_of(fn=fn)


case("D10", 1, ["clv_coverage_percent_without_denominator"],
     lambda: surf(_d10_bundle(), surfaces=[{
         "name": "ledger closing-line line",
         "text": "Closing-line coverage 0 percent, 0 of 0."}]))
case("D11", 2, ["denominator_field_wrong"], lambda: mut(
    ["denominators", "edition_graded", "denominator_field"],
    "edition.summary.n_graded"))


def _d12(b):
    d = b["denominators"]["claimed_confidence"]
    d["numerator_field"], d["denominator_field"] = (
        d["denominator_field"], d["numerator_field"])


case("D12", 2, ["denominator_field_wrong", "denominator_field_wrong"],
     lambda: mut_fn(_d12))

# S01 to S12 with S04a to S04f
case("S01", 1, ["yesterday_wording_false"], lambda: pub(
    B1, wording="Yesterday: 36 won, 15 lost, 1 push, 52 graded."))
case("S02", 1, ["yesterday_wording_false"], lambda: pub(
    B0, publish_date="2026-12-26",
    wording="Yesterday: 36 won, 15 lost, 1 push, 52 graded."))
case("S03", 1, ["today_wording_false"], lambda: pub(
    B0, wording="Today: 36 won, 15 lost, 1 push, 52 graded."))
for suffix, word, surface in [
        ("a", "today", "hero scored line"),
        ("b", "yesterday", "hero scored line"),
        ("c", "latest", "hero scored line"),
        ("d", "daily", "confidence-honesty"),
        ("e", "auto-updated", "confidence-honesty"),
        ("f", "every morning", "rules")]:
    case("S04" + suffix, 1, ["dated_snapshot_word_banned"],
         (lambda w, s: lambda: pub(
             B1, hero_path=True, surface=s,
             wording="Dated snapshot %s: 36 won, 15 lost." % w))(word,
                                                                   surface))
case("S05", 1, ["latest_edition_wording_false"], lambda: pub(
    B1, surface="rules",
    wording="Latest scored edition: 36 won, 15 lost, 1 push, 52 graded."))
case("S06", 1, ["bundle_not_current"], lambda: pub(
    B1, latest_signable_scored_date="2026-12-18",
    presents_as_current=True, surface="homepage hero path",
    wording="Dated edition, 15 Dec 2026: 36 won, 15 lost."))
case("S07", 2, ["bundle_missing", "stale_number_without_bundle"],
     lambda: sr.validate_publish_state(
         {"mode": "bundle", "exit": 2, "verdict": "refused",
          "publishable": None, "bundle_short_hash": None,
          "refusals": [{"code": "bundle_missing",
                        "field": "app/web-home/scored-record.json",
                        "repair": "Restore a signed bundle."}],
          "findings": []},
         {"publish_date": "2026-12-25",
          "publish_at_wat": "2026-12-25T07:00:00+01:00",
          "latest_signable_scored_date": "2026-12-24",
          "surface": "hitsBar", "stale_numbers_present": True,
          "wording": "36 won, 15 lost, 1 push, 52 graded.",
          "wins_and_losses_together": True}))
case("S08", 1, ["fetch_failure_line_missing"], lambda: pub(
    B1, surface="confidence-honesty",
    wording="Dated edition, 15 Dec 2026: 36 won, 15 lost.",
    fetch={"state": "failed", "live_record_line_present": False,
           "partial_update": False}))
case("S09", 1, ["fetch_partial_update"], lambda: pub(
    B0, surface="confidence-honesty",
    fetch={"state": "hash_mismatch", "live_record_line_present": True,
           "partial_update": True}))


def _s10():
    refused = mut(["edition", "summary", "n_graded"], 51)
    return sr.validate_publish_state(refused, {
        "publish_date": "2026-12-25",
        "publish_at_wat": "2026-12-25T07:00:00+01:00",
        "latest_signable_scored_date": "2026-12-24",
        "surface": "ledger edition line",
        "prints_refused_counts": True,
        "wording": "Dated edition counts.",
        "wins_and_losses_together": True})


case("S10", 2, ["edition_equation_broken", "refused_bundle_printed"],
     _s10)


def _s11_bundle():
    def fn(b):
        b["generated_at_wat"] = "2026-12-25T06:00:00+01:00"
        b["source"]["signing"]["signed_at_wat"] = (
            "2026-12-25T06:05:00+01:00")
    return bundle_of(base=B1, fn=fn)


case("S11", 1, ["today_wording_false"], lambda: pub(
    _s11_bundle(), surface="surface scored record line",
    wording="Today's scored record: 36 won, 15 lost."))
case("S12", 1, ["surface_bundle_hash_mismatch"], lambda: pub(
    B0, surface="ledger header",
    wording="Yesterday: 36 won, 15 lost, 1 push, 52 graded.",
    ledger_short_hash=flip_hex(B0["bundle_sha256"][:12])))

# W01 to W23 with subcases
case("W01", 1, ["wins_without_losses"], lambda: surf(B0, ticker={
    "text": "36 hits", "aria_label": "36 hits",
    "wins_and_losses_together": False, "rendered": True}))
case("W02", 1, ["dated_snapshot_word_banned"], lambda: surf(B1, surfaces=[
    {"name": "rules",
     "text": "Checked every morning. Dated edition: 36 won, 15 lost."}]))
case("W03", 1, ["dated_snapshot_word_banned"], lambda: surf(B1, surfaces=[
    {"name": "confidence-honesty",
     "text": "Checked against results daily. 36 won, 15 lost."}]))
case("W04", 1, ["dated_snapshot_word_banned"], lambda: surf(B1, surfaces=[
    {"name": "confidence-honesty",
     "text": "Auto-updated after scoring. 36 won, 15 lost."}]))
case("W05", 1, ["surface_bundle_hash_mismatch"], lambda: surf(
    B0, surfaces=[{"name": "ledger header",
                   "full_hash": flip_hex(B0["bundle_sha256"])}]))
case("W06", 1, ["claims_source_stale"], lambda: surf(
    B0, claims_source="app/web-home/calibration.json"))
case("W07a", 1, ["preview_domain_state_mixed"], lambda: surf(B0, preview={
    "canonical": "https://usedefter.app/", "og_url": None,
    "robots": "noindex,nofollow", "byte_identity_claim": False,
    "separate_hash": True}))
case("W07b", 1, ["preview_indexing_open"], lambda: surf(B0, preview={
    "canonical": None, "og_url": None, "robots": "index,follow",
    "byte_identity_claim": False, "separate_hash": True}))
case("W07c", 1, ["preview_byte_identity_claim_false"],
     lambda: surf(B0, preview={
         "canonical": None, "og_url": None, "robots": "noindex,nofollow",
         "byte_identity_claim": True, "separate_hash": True}))
case("W08", 1, ["unbought_domain_visible_claim"], lambda: surf(B0, domain={
    "state": "planned_not_bought", "publish_blocked": True,
    "visible_claims_address": True, "metadata_address": True}))
case("W09", 1, ["brand_guide_old_destination"], lambda: surf(
    B0, brand_guide={"anchors": ["https://example.invalid/"
                                 "goat-brand-guide"],
                     "approved_address": None}))
case("W10a", 1, ["brand_guide_placeholder"], lambda: surf(
    B0, brand_guide={"anchors": ["https://example.com/brand-guide"],
                     "approved_address": None}))
case("W10b", 1, ["brand_guide_placeholder"], lambda: surf(
    B0, brand_guide={"anchors": ["#brand-guide"],
                     "approved_address": None}))
APPROVED = "https://guides.synthetic.invalid/brand"
case("W11", 1, ["brand_guide_count_wrong"], lambda: surf(
    B0, brand_guide={"anchors": [APPROVED, APPROVED],
                     "approved_address": APPROVED}))
for cid, key, label in [
        ("W12", "phone_visible", "Beta scored record"),
        ("W13", "desktop_accessible", "Beta region"),
        ("W14", "structured_data", "beta record"),
        ("W15", "script_strings", "beta label")]:
    def _rendered(k=key, v=label):
        r = {"candidate_commit": "synthetic-candidate-commit",
             "homepage_sha256": "c" * 64,
             "phone_visible": ["36 won, 15 lost"],
             "desktop_accessible": ["Scored record"],
             "structured_data": ["Scored record"],
             "script_strings": ["scored record"]}
        r[k] = [v]
        return surf(B0, rendered=r)
    case(cid, 1, ["beta_word_rendered"], _rendered)
case("W16", 1, ["beta_code_label_remaining"], lambda: surf(
    B0, source_scan={"beta_labels": ["beta-note"], "beta_word_count": 0}))
for suffix, text in [
        ("a", "Betway works by link."),
        ("b", "Best price across bookies."),
        ("c", "Convert to all bookies."),
        ("d", "20+ bookies supported.")]:
    case("W17" + suffix, 1, ["conversion_wording_above_proof"],
         (lambda t: lambda: surf(B0, conversion={
             "text": t, "live_routes_proven_claimed": 0,
             "public_proven_routes": 0}))(text))
case("W18", 1, ["conversion_live_count_mismatch"], lambda: surf(
    B0, conversion={
        "text": "Six local shape targets. Betway refused with no link. "
                "1 live route proven.",
        "live_routes_proven_claimed": 1, "public_proven_routes": 0}))
case("W19", 1, ["byte_identity_mismatch"], lambda: surf(
    B0, freeze_record={"bundle_sha256": B0["bundle_sha256"],
                       "byte_identity_rows": [{
                           "file": "ledger.html",
                           "repository_sha256": "d" * 64,
                           "space_sha256": "e" * 64,
                           "public_sha256": "d" * 64}]}))
case("W20", 1, ["byte_identity_evidence_missing"], lambda: surf(
    B0, freeze_record={"bundle_sha256": B0["bundle_sha256"],
                       "screenshots_only": True,
                       "byte_identity_rows": []}))
case("W21", 1, ["surface_bundle_hash_disagreement"], lambda: surf(
    B0, surfaces=[
        {"name": "confidence-honesty",
         "short_hash": B0["bundle_sha256"][:12]},
        {"name": "ledger header",
         "short_hash": flip_hex(B0["bundle_sha256"][:12])}]))
case("W22", 1, ["hash_attestation_overclaimed"], lambda: surf(
    B0, claims_text="bundle_sha256 is a cryptographic signature "
                    "proving signer identity."))
case("W23", 1, ["surface_count_mismatch"], lambda: surf(
    B0, ticker={"text": "37 won, 15 lost, 1 push, 52 graded",
                "aria_label": "37 won, 15 lost, 1 push, 52 graded",
                "wins_and_losses_together": True, "rendered": True},
    surfaces=[{"name": "hitsBar lead and aria-label",
               "counts": {"edition.summary.n_win": 37}}]))

# C01 to C18
case("C01", 0, [], lambda: sr.validate_bundle(raw(B0)))
case("C02", 0, [], lambda: sr.validate_bundle(raw(B1)))
case("C03", 0, [], lambda: pub(
    B0, wording="Yesterday: 36 won, 15 lost, 1 push, 52 graded.",
    ledger_short_hash=B0["bundle_sha256"][:12]))
case("C04", 0, [], lambda: surf(B1, surfaces=[{
    "name": "ledger archive",
    "text": "Dated edition, 15 Dec 2026: 36 won, 15 lost, 1 push, "
            "52 graded. Latest scored date 17 Dec 2026. Record %s."
            % B1["bundle_sha256"][:12]}],
    ticker={"text": "", "aria_label": "",
            "wins_and_losses_together": True, "rendered": False}))
case("C05", 0, [], lambda: pub(
    B1, surface="confidence-honesty",
    wording="Dated edition, 15 Dec 2026: 36 won, 15 lost. Live record "
            "did not load. The dated snapshot above is what this page "
            "can prove.",
    fetch={"state": "failed", "live_record_line_present": True,
           "partial_update": False}))
case("C06", 0, [], lambda: mut(["edition", "hits", 0, "league"], None))


def _c07():
    first = pub(B0, wording="Yesterday: 36 won, 15 lost, 1 push, "
                            "52 graded.")
    def fn(b):
        b["edition"]["summary"]["n_push"] = 2
        b["edition"]["summary"]["n_loss"] = 14
    second = pub(bundle_of(fn=fn),
                 wording="Yesterday: 36 won, 14 lost, 2 pushes, "
                         "52 graded.")
    assert first["exit"] == 0 and second["exit"] == 0, (first, second)
    return second


case("C07", 0, [], _c07)


def _c08_bundle():
    def fn(b):
        b["edition"]["summary"].update(
            {"n": 60, "n_graded": 15, "n_win": 0, "n_loss": 15,
             "n_push": 0, "n_half": 0})
        b["edition"]["hits"] = []
        c = b["calibration"]
        c.update({"decisive_picks": 15, "wins": 0, "losses": 15,
                  "headline_picks": 15, "claimed_confidence_n": 0,
                  "claimed_confidence_denominator": 0,
                  "claimed_confidence_pct": None, "hit_rate_pct": None,
                  "hit_rate_ci": None, "per_bin_min_resolved": 15,
                  "claim": "Confidence is interim judgement. No proven "
                           "edge is claimed from this snapshot."})
        b["claims_policy"]["publishable"] = False
        b["claims_policy"]["reason"] = (
            "Per-bin resolved bar is not met.")
    return bundle_of(fn=fn)


def _c08():
    bundle = _c08_bundle()
    judged = sr.validate_bundle(raw(bundle))
    assert judged["exit"] == 0, judged
    return surf(bundle, ticker={
        "text": "", "aria_label": "", "wins_and_losses_together": True,
        "rendered": False}, surfaces=[{
            "name": "ledger edition line",
            "text": "Dated edition, 24 Dec 2026: 0 won, 15 lost."}])


case("C08", 0, [], _c08)
case("C09", 0, [], lambda: surf(B0))
case("C10", 0, [], lambda: surf(B0, preview={
    "canonical": None, "og_url": None, "robots": "noindex,nofollow",
    "byte_identity_claim": False, "separate_hash": True}))
case("C11", 0, [], lambda: surf(B0, freeze_record={
    "bundle_sha256": B0["bundle_sha256"],
    "brand_guide": {"state": "removed",
                    "removal_reason": "Defter guide unpublished."}}))
case("C12", 0, [], lambda: surf(
    B0, brand_guide={"anchors": [APPROVED],
                     "approved_address": APPROVED},
    freeze_record={"bundle_sha256": B0["bundle_sha256"],
                   "brand_guide": {
                       "state": "published", "address": APPROVED,
                       "peter_review_at_wat": "2026-12-25T07:00:00+01:00",
                       "checked_date": "2026-12-25",
                       "destination_sha256": "f" * 64}}))
case("C13", 0, [], lambda: surf(B0, rendered={
    "candidate_commit": "synthetic-candidate-commit",
    "homepage_sha256": "c" * 64,
    "phone_visible": ["Betano and Betway tokens, 36 won, 15 lost"],
    "desktop_accessible": ["Betano region"],
    "structured_data": ["Betway token"],
    "script_strings": ["betano betway"]}))
case("C14", 0, [], lambda: surf(B0))


def _reversed(value):
    if isinstance(value, dict):
        return {k: _reversed(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [_reversed(v) for v in value]
    return value


case("C15", 0, [], lambda: sr.validate_bundle(
    json.dumps(_reversed(B0), separators=(",", ":")).encode() + b"\n"))


def _c16_bundle():
    def fn(b):
        b["calibration"]["clv_n"] = 2000
        b["calibration"]["clv_denominator"] = 2500
        b["calibration"]["mean_clv_pct"] = None
        b["claims_policy"]["publishable"] = False
        b["claims_policy"]["reason"] = (
            "Closing-line coverage bar is not met.")
        b["calibration"]["claim"] = (
            "Confidence is interim judgement. No proven edge is "
            "claimed from this snapshot.")
    return bundle_of(fn=fn)


def _c16():
    bundle = _c16_bundle()
    judged = sr.validate_bundle(raw(bundle))
    assert judged["exit"] == 0, judged
    return surf(bundle, surfaces=[{
        "name": "ledger closing-line line",
        "text": "Closing-line coverage 80 percent, 2,000 of 2,500, "
                "no mean printed."}])


case("C16", 0, [], _c16)
case("C17", 0, [], lambda: surf(B1, surfaces=[{
    "name": "confidence-honesty claimed confidence line",
    "text": "Claimed confidence 0 of 0 eligible decisive picks, "
            "no percent printed."}]))
case("C18", 0, [], lambda: sr.validate_bundle(raw(B0)))


class ScoredRecordRegistryTest(unittest.TestCase):
    def test_145_counted_executions(self):
        self.assertEqual(145, len(CASES))
        ids = [c[0] for c in CASES]
        self.assertEqual(len(ids), len(set(ids)))
        for cid, expected_exit, expected_codes, fn in CASES:
            with self.subTest(case=cid):
                result = fn()
                rendered = sr.render_result(result)
                codes = [r["code"] for r in result.get("refusals", [])]
                codes += [f["code"] for f in result.get("findings", [])]
                self.assertEqual(expected_exit, result["exit"],
                                 (cid, rendered))
                self.assertEqual(expected_codes, codes, (cid, rendered))
                self.assertNotIn(SECRET_MARKER, rendered)
                if expected_exit == 2:
                    self.assertIsNone(result["publishable"])
                    self.assertIsNone(result["bundle_short_hash"])
                    for scored in ("71.145038", "2620", "1864"):
                        self.assertNotIn(scored, rendered)
        print("counted executions %d by identifier %s" % (
            len(CASES), " ".join(ids)))

    def test_wrapper_writes_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            bundle_path = Path(tmp) / "scored-record.json"
            bundle_path.write_bytes(raw(B0))
            before = sorted(p.name for p in Path(tmp).iterdir())
            code = sr.main(["bundle", "--bundle", str(bundle_path)])
            after = sorted(p.name for p in Path(tmp).iterdir())
            self.assertEqual(0, code)
            self.assertEqual(before, after)
            missing = sr.main(["bundle", "--bundle",
                               str(Path(tmp) / "absent.json")])
            self.assertEqual(2, missing)
            self.assertEqual(before,
                             sorted(p.name for p in Path(tmp).iterdir()))


class Lane1788ReviewFixTest(unittest.TestCase):
    """Lane 691 findings, asserted outside the counted registry."""

    def codes(self, result):
        return [r["code"] for r in result.get("refusals", [])]

    def test_publish_input_types_refuse_without_traceback_or_echo(self):
        for over, field in [
                ({"publish_date": 20261225}, "publish_date"),
                ({"publish_date": "2026-02-30"}, "publish_date"),
                ({"wording": 42}, "wording"),
                ({"surface": ["x"]}, "surface"),
                ({"hero_path": "yes"}, "hero_path"),
                ({"fetch": "failed"}, "fetch"),
                ({"fetch": {"state": 7}}, "fetch.state"),
                ({"unknown_" + SECRET_MARKER: 1}, "input")]:
            with self.subTest(field=field):
                result = pub(B0, **over)
                self.assertEqual(2, result["exit"], result)
                self.assertIn(field,
                              [r["field"] for r in result["refusals"]])
                self.assertNotIn(SECRET_MARKER, sr.render_result(result))

    def test_surface_input_types_refuse_without_traceback_or_echo(self):
        for over, field in [
                ({"surfaces": ["x"]}, "surfaces[0]"),
                ({"surfaces": [{"name": "n", "counts": {"x": "1"}}]},
                 "surfaces[0].counts"),
                ({"brand_guide": {"anchors": [7]}},
                 "brand_guide.anchors[0]"),
                ({"ticker": {"rendered": "yes"}}, "ticker.rendered"),
                ({"conversion": {"live_routes_proven_claimed": True}},
                 "conversion.live_routes_proven_claimed"),
                ({"rendered": {"phone_visible": [7]}},
                 "rendered.phone_visible[0]"),
                ({"freeze_record": {"byte_identity_rows": ["x"]}},
                 "freeze_record.byte_identity_rows[0]"),
                ({"latest_signable_scored_date": "not-a-date"},
                 "latest_signable_scored_date")]:
            with self.subTest(field=field):
                result = surf(B0, **over)
                self.assertEqual(2, result["exit"], result)
                self.assertIn(field,
                              [r["field"] for r in result["refusals"]])

    def test_findings_never_echo_caller_text(self):
        marker = SECRET_MARKER
        results = [
            surf(B0, conversion={
                "text": "Best price " + marker,
                "live_routes_proven_claimed": 0,
                "public_proven_routes": 0}),
            surf(B0, rendered={
                "candidate_commit": "synthetic-candidate-commit",
                "homepage_sha256": "c" * 64,
                "phone_visible": ["Beta " + marker],
                "desktop_accessible": [], "structured_data": [],
                "script_strings": []}),
            surf(B0, surfaces=[{"name": marker,
                                "counts": {marker: 1}}]),
            surf(B1, surfaces=[{"name": marker,
                                "text": "Checked daily " + marker}]),
            pub(B1, hero_path=True, surface=marker,
                wording="Dated snapshot today " + marker),
            surf(B0, freeze_record={
                "bundle_sha256": B0["bundle_sha256"],
                "byte_identity_rows": [{
                    "file": marker, "repository_sha256": "d" * 64,
                    "space_sha256": "e" * 64,
                    "public_sha256": "d" * 64}]}),
        ]
        for result in results:
            self.assertNotIn(marker, sr.render_result(result), result)

    def test_exact_reason_and_claim_templates(self):
        wrong_reason = mut(
            ["claims_policy", "reason"],
            "Scored days, per-bin, interval, coverage and close "
            "source bars all named.", base=B1)
        self.assertEqual(["publishable_reason_mismatch"],
                         self.codes(wrong_reason))
        bare = mut(["claims_policy", "reason"], "coverage", base=B1)
        self.assertEqual(["publishable_reason_mismatch"],
                         self.codes(bare))
        guaranteed = mut(
            ["calibration", "claim"],
            "Guaranteed profit. Confidence is interim judgement. "
            "No proven edge is claimed from this snapshot.", base=B1)
        self.assertEqual(2, guaranteed["exit"], guaranteed)
        self.assertEqual(["claim_template_mismatch"],
                         self.codes(guaranteed))

    def test_zero_decisive_never_publishable(self):
        def zero(b, rate):
            c = b["calibration"]
            c.update({"decisive_picks": 0, "wins": 0, "losses": 0,
                      "headline_picks": 0, "claimed_confidence_n": 0,
                      "claimed_confidence_denominator": 0,
                      "claimed_confidence_pct": None,
                      "hit_rate_pct": rate,
                      "hit_rate_ci": ({"lower_pct": "40.000000",
                                       "upper_pct": "60.000000"}
                                      if rate else None),
                      "per_bin_min_resolved": 300,
                      "claim": "Confidence is interim judgement. "
                               "No proven edge is claimed from "
                               "this snapshot."})
            b["claims_policy"]["publishable"] = False
            b["claims_policy"]["reason"] = (
                "Per-bin resolved bar is not met.")
        rated = mut_fn(lambda b: zero(b, "50.000000"))
        self.assertEqual(2, rated["exit"], rated)
        self.assertIn("hit_rate_without_decisive", self.codes(rated))
        publishable, bar, _r, _c = sr.recompute_claims(
            bundle_of(fn=lambda b: zero(b, None)))
        self.assertFalse(publishable)
        self.assertIn(bar, ("per_bin", "interval"))

    def test_interval_must_contain_hit_rate(self):
        result = mut(["calibration", "hit_rate_ci"],
                     {"lower_pct": "80.000000",
                      "upper_pct": "90.000000"})
        self.assertEqual(["hit_rate_interval_excludes_rate"],
                         self.codes(result))


class Lane1827ProjectionHashTest(unittest.TestCase):
    """Lane 1802 block, asserted outside the counted registry."""

    def finding_codes(self, result):
        return [f["code"] for f in result.get("findings", [])]

    def test_projection_same_hash_true_passes_claims_source(self):
        result = surf(
            B0, claims_source="app/web-home/calibration.json",
            calibration_projection_same_hash=True)
        self.assertNotIn("claims_source_stale",
                         self.finding_codes(result), result)
        self.assertEqual([], result.get("refusals", []), result)

    def test_projection_same_hash_false_or_absent_still_stale(self):
        for over in ({}, {"calibration_projection_same_hash": False},
                     {"calibration_projection_same_hash": None}):
            with self.subTest(over=over):
                result = surf(
                    B0, claims_source="app/web-home/calibration.json",
                    **over)
                self.assertIn("claims_source_stale",
                              self.finding_codes(result), result)

    def test_projection_same_hash_string_refuses_without_echo(self):
        result = surf(
            B0, claims_source="app/web-home/calibration.json",
            calibration_projection_same_hash=SECRET_MARKER)
        self.assertEqual(2, result["exit"], result)
        self.assertEqual(
            [("input_type_invalid", "calibration_projection_same_hash")],
            [(r["code"], r["field"]) for r in result["refusals"]])
        self.assertNotIn(SECRET_MARKER, sr.render_result(result))

    def test_every_top_level_read_field_is_in_its_spec(self):
        # Audit guard: a validator must never read a top level input
        # field its shape spec forgot, or lawful input refuses as
        # unknown. Nested reads were audited by hand in lane 1827.
        import ast
        source = Path(sr.__file__).read_text()
        tree = ast.parse(source)
        wanted = {"validate_publish_state": ("publish_input",
                                             sr._PUBLISH_SPEC),
                  "validate_surface_freeze": ("surface_input",
                                              sr._SURFACE_SPEC)}
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name not in wanted:
                continue
            var, spec = wanted[node.name]
            reads = set()
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "get"
                        and isinstance(sub.func.value, ast.Name)
                        and sub.func.value.id == var
                        and sub.args
                        and isinstance(sub.args[0], ast.Constant)):
                    reads.add(sub.args[0].value)
                if (isinstance(sub, ast.Subscript)
                        and isinstance(sub.value, ast.Name)
                        and sub.value.id == var
                        and isinstance(sub.slice, ast.Constant)):
                    reads.add(sub.slice.value)
            self.assertLessEqual(reads, set(spec), node.name)


class Lane2579ParserBoundsTest(unittest.TestCase):
    def test_deep_nesting_refuses_by_name(self):
        raw = ('{"a":' + '[' * 2000 + ']' * 2000 + '}').encode()
        result = sr.validate_bundle(raw)
        self.assertEqual(result["exit"], 2)
        self.assertEqual([r["code"] for r in result["refusals"]],
                         ["parse_too_deep"])

    def test_huge_integer_refuses_by_name(self):
        raw = ('{"a":' + '9' * 5000 + '}').encode()
        result = sr.validate_bundle(raw)
        self.assertEqual(result["exit"], 2)
        self.assertEqual([r["code"] for r in result["refusals"]],
                         ["parse_integer_too_large"])
        self.assertEqual(result["refusals"][0]["field"], "a")

    def test_input_at_byte_bound_still_parses(self):
        raw = b"{}" + b" " * (1048576 - 2)
        value, refusals = sr.strict_load_bundle_bytes(raw)
        self.assertEqual(value, {})
        self.assertEqual(refusals, [])

    def test_input_over_byte_bound_refuses_by_name(self):
        raw = b"{}" + b" " * (1048576 - 1)
        result = sr.validate_bundle(raw)
        self.assertEqual(result["exit"], 2)
        self.assertEqual([r["code"] for r in result["refusals"]],
                         ["parse_input_too_large"])
        self.assertEqual(result["refusals"][0]["field"], "$")

    def test_secret_shaped_parse_key_is_never_echoed(self):
        hostile = "sk-" + SECRET_MARKER
        cases = [
            ('{"' + hostile + '": NaN}', "$"),
            ('{"a": {"' + hostile + '": ' + "9" * 5000 + "}}", "a"),
            ('{"' + hostile + '": {"d": ' + "[" * 200 + "]" * 200 + "}}", None),
        ]
        for raw, field in cases:
            with self.subTest(field=field):
                result = sr.validate_bundle(raw.encode())
                self.assertEqual(result["exit"], 2, result)
                refusal_field = result["refusals"][0]["field"]
                if field is not None:
                    self.assertEqual(refusal_field, field)
                self.assertLessEqual(len(refusal_field), 160)
                self.assertNotIn(SECRET_MARKER, refusal_field)
                self.assertNotIn(SECRET_MARKER, sr.render_result(result))

    def test_plain_key_parse_path_is_bounded_and_kept(self):
        result = sr.validate_bundle(b'{"a": {"b": NaN}}')
        self.assertEqual(result["refusals"][0]["field"], "a.b")
        long_key = "k" * 64
        deep = "{" + "".join('"%s%d": {' % (long_key, i) for i in range(4)) \
            + "NaN" + "}" * 4 + "}"
        result = sr.validate_bundle(deep.encode())
        field = result["refusals"][0]["field"]
        self.assertLessEqual(len(field), 160)
        self.assertNotIn(long_key * 3, field)


if __name__ == "__main__":
    unittest.main()
