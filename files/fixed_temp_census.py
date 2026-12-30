"""Fixed temp writer census and ratchet.

Purpose: count production writers that build a temp path from a fixed
suffix, the lane 4458 defect class where a planted hardlink or symlink
at that name truncates an outside file. The frozen counts below are
the census at lane 4513 head. They may only shrink: a new fixed temp
site fails the census test by name, and a removed site must shrink
this list in the same change so progress is recorded.

Inputs: a files directory to scan. Outputs: per file site counts and
the difference against the frozen census. Failure behaviour: unreadable
files raise, never a silent zero. Supplied oracle_imported code and the
never-import analyse_batch4 and analyze_batch6 scripts are excluded by
name, because supplied code is copied as is and those scripts never run
as imports. Tests are excluded because fixtures plant temp names on
purpose.
"""

import re
from pathlib import Path

EXCLUDED_FILES = {"analyse_batch4.py", "analyze_batch6.py", "fixed_temp_census.py"}
EXCLUDED_DIRS = {"tests", "oracle_imported", "__pycache__"}

# A temp assignment whose literal ends in a fixed temp suffix, with no
# process id, random token, or exclusive create making the name unique.
_SITE = re.compile(r"(tmp|temp)\w*\s*=")
_LITERAL = re.compile(r"""["'][^"']*(\.tmp|_tmp)["']""")
_UNIQUE = ("mkstemp", "getpid", "token_hex", "uuid", "secrets.",
           "urandom", "NamedTemporaryFile", "mkdtemp", "%s", "%d")

FROZEN_COUNTS = {
    "accel_dedup_stage.py": 1,
    "acceptance.py": 1,
    "acquire.py": 1,
    "aimode_gapfill.py": 2,
    "aimode_xg.py": 1,
    "analyse_batch1.py": 2,
    "analyse_batch2.py": 2,
    "analyse_batch3.py": 2,
    "arbiter_live.py": 1,
    "arbiter_producer.py": 1,
    "board_generation.py": 1,
    "build_batch5.py": 2,
    "build_feeling_lucky.py": 1,
    "build_fixtures_file.py": 1,
    "build_report.py": 1,
    "calibration_sample.py": 1,
    "candidate_log.py": 1,
    "capture_fixture_ids.py": 1,
    "consumption_ledger.py": 1,
    "corners_coverage_shadow.py": 1,
    "coverage_manifest.py": 1,
    "daily_bundle_ledger.py": 1,
    "direction_caps.py": 1,
    "early_acquire.py": 1,
    "early_acquire_stats.py": 1,
    "early_artifacts.py": 1,
    "early_enrich_v2.py": 1,
    "early_football_data.py": 1,
    "early_integrity_shadow.py": 1,
    "engine/b3_driver.py": 1,
    "engine/goat_verifier.py": 2,
    "engine/goat_verifier_swap.py": 1,
    "enrich_v2.py": 1,
    "fair_price_arm.py": 1,
    "finalize_snapshot.py": 1,
    "football_data_loader.py": 1,
    "held_arbiter_reflection.py": 1,
    "hypothesis_registry.py": 1,
    "inventory_widening.py": 1,
    "learning.py": 1,
    "merge_early.py": 1,
    "merge_early_pass.py": 1,
    "morning_scoring.py": 2,
    "news_ablation.py": 1,
    "oracle_fetch_results.py": 1,
    "oracle_learning.py": 1,
    "oracle_native_plumbing.py": 1,
    "p2_joint_xg.py": 1,
    "paired_settlement.py": 1,
    "pi_ratings.py": 1,
    "post_delivery_audit.py": 1,
    "prep_snapshot_odds.py": 1,
    "preview_search.py": 1,
    "producer_health.py": 1,
    "prune_journal_aliases.py": 1,
    "public_record_artifact.py": 1,
    "rebook_commit.py": 1,
    "recut_early_board.py": 1,
    "refetch_s4.py": 1,
    "release_gates.py": 1,
    "repair_s4.py": 2,
    "rss_news.py": 1,
    "run-archive/fix_no_bet_codes.py": 1,
    "scored_share.py": 1,
    "scoring_caller.py": 1,
    "send_feeling_lucky.py": 1,
    "send_telegram.py": 1,
    "shadow.py": 1,
    "sharp_closing.py": 1,
    "sidecar_archive.py": 1,
    "stage_early_board.py": 1,
    "story_selector.py": 1,
    "suite_gate.py": 2,
    "sweep.py": 1,
    "tomorrow_close.py": 1,
    "update_model_research.py": 1,
    "weather_metnorway.py": 1,
    "weather_openmeteo.py": 1,
    "withheld_prevention.py": 1,
    "write_heartbeat.py": 1,
    "xg_fetcher.py": 1,
    "xg_join.py": 1,
    "xg_prep.py": 1,
    "xg_reprobe.py": 1,
    "arbiter_signed_final_proof.py": 1,
    "endpoint_reattach.py": 1,
    "oracle_full/tools/agreement_compare.py": 1,
    "oracle_full/tools/fetch_results.py": 1,
    "oracle_full/tools/fetch_travel.py": 1,
    "oracle_full/tools/field_coverage.py": 1,
    "oracle_full/tools/gap_manifest_watch.py": 1,
    "oracle_full/tools/render_story_board.py": 1,
    "oracle_full/tools/results_board.py": 1,
    "oracle_full/tools/settlement/fit_method_state.py": 1,
    "oracle_full/tools/staking/plan.py": 1,
    "oracle_xg/build_xg_table.py": 1,
    "oracle_xg/daily_store.py": 1,
    "oracle_xg/fetch_xg.py": 1,
    "oracle_xg/football_data_features.py": 1,
    "oracle_xg/football_data_team_map.py": 1,
    "oracle_xg/lib/artifact_health.py": 1,
    "oracle_xg/scrape_fixtures.py": 3,
    "oracle_xg/scrape_google_ai.py": 1,
    "oracle_xg/xg_funnel.py": 1,
    "scored_bundle_producer.py": 1,
}


def is_fixed_temp_line(line):
    """Return True when one source line builds a fixed temp path."""
    stripped = line.strip()
    if stripped.startswith("#"):
        return False
    if any(token in line for token in _UNIQUE):
        return False
    return bool(_SITE.search(line) and _LITERAL.search(line))


def census(files_dir):
    """Count fixed temp sites per production file under files_dir.

    Returns a dict of relative path to count, only for files with at
    least one site. Raises OSError on an unreadable file rather than
    reporting a false zero.
    """
    root = Path(files_dir)
    counts = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if rel.name in EXCLUDED_FILES:
            continue
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="strict")
        found = sum(1 for line in text.splitlines() if is_fixed_temp_line(line))
        if found:
            counts[rel.as_posix()] = found
    return counts


def ratchet_diff(counts, frozen=None):
    """Compare live counts with the frozen census.

    Returns (grown, shrunk): grown names files whose count rose or
    appeared, shrunk names files whose count fell or vanished. A clean
    ratchet has both empty. Growth is a regression. Shrinkage is
    progress that must be recorded by lowering FROZEN_COUNTS.
    """
    frozen = FROZEN_COUNTS if frozen is None else frozen
    grown = {name: counts[name] for name in counts
             if counts[name] > frozen.get(name, 0)}
    shrunk = {name: counts.get(name, 0) for name in frozen
              if counts.get(name, 0) < frozen[name]}
    return grown, shrunk
