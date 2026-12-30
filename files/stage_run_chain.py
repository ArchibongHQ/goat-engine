#!/usr/bin/env python3
"""Stage the run-folder support files at run start (D-70).

Why this exists, in plain words: the pipeline copies its scripts into
the day's run folder and runs them from there. Small helper files
that the rating and checking scripts need were never copied along, so
the run folder is not self-contained and the checker dies there:

  goat_scoring.py, goat_pricing.py, model_core.py, xg_provenance.py

The failure, reproduced from the exact 9 Dec run-folder file set:
``from engine import goal_verifier`` fails with
``ModuleNotFoundError: No module named 'goat_scoring'`` (raised by
engine/goat_verifier_swap.py, which hard-imports goat_scoring). The 9 Dec run
folder held goal_verifier.py and tier1_ratings.py but no goat_scoring.py
or goat_pricing.py, so the verifier had to run from the live files dir
instead. The 10 Dec folder only had the two chain files because someone
copied them by hand mid-run (02:37) — no cron step does it, so it can
go missing again on any later day.

Why these files: each one is proven needed by a real import or by
the Arbiter live seam, not guessed:

  goat_scoring.py   engine/goat_verifier_swap.py hard-imports it (the 9 Dec
                    failure); tier1_ratings.py imports it too.
  goat_pricing.py   engine/goal_verifier_evidence.py imports pricing helpers
                    from it (its own dir goes on sys.path, so the file
                    must sit beside it); tier1_ratings.py imports it.
  model_core.py     tier1_ratings.py hard-imports it (dixon_coles_tau).
                    Same three files the F-250 regen fix already stages
                    in test_regen_e2e.py.
  xg_provenance.py  model_core.py hard-imports it at module top level,
                    so staging model_core without it just moves the
                    failure: ``import tier1_ratings`` from a staged dir
                    fails on ``ModuleNotFoundError: xg_provenance``.
                    Neither the 9 Dec nor the 10 Dec run folder has it.

The support files are stdlib-only, so staging them adds no new
dependency. The engine/goal_verifier_evidence.py and
engine/goal_verifier_story.py modules the verifier also imports were already
in both run folders — they are not staged here.

Usage (called from the 01:00 pipeline body, before any batch builder
or checker runs):

  python3 <files dir>/stage_run_chain.py --run-dir <today's run folder>

  --files-dir  where the support files live (default: this script's own
               directory, i.e. the live files dir)
  --check      do not copy anything; exit 0 if every support file is
               already in the run folder and byte-identical to the
               live copy, else exit 1 and list what is missing or stale

The copy is idempotent: re-running it changes nothing when the run
folder already holds identical bytes. A stale copy is replaced with
the live bytes. A missing live source file is a hard failure — the
script copies nothing and exits non-zero, because staging half the
set would hide the break instead of fixing it.
"""

import argparse
import hashlib
import importlib.util
import os
import re
import shutil
import sys

# The run-folder support files (see the module docstring for the
# evidence behind each one). All stdlib-only.
STAGE_FILES = (
    "goat_scoring.py",
    "goat_pricing.py",
    "model_core.py",
    "xg_provenance.py",
    # Issue #489: acquire.py runs this beside itself to emit the
    # football-data proof; unstaged, every run skipped the proof.
    "verify_football_data_uses.py",
    # Arbiter live seam: staged so a run folder builds GOAT and
    # Oracle cards from one bucket and Arbiter picks one of them
    # before slips, report and booking. Never reject both.
    "arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
    "arbiter_booking.py", "karpathy_audit.py", "arbiter_live.py",
    "arbiter_producer.py", "arbiter_producers.py",
    "arbiter_judge.py", "trinity_router.py", "trinity_config.json",
    "arbiter_config.json",
    # Judge model resolution: arbiter_core imports this at module
    # load, so an unstaged run folder cannot import the Arbiter
    # judge seam at all.
    "latest_model.py",
    # Oracle exactly as imported: the adapter stages with the chain
    # and the imported Oracle tree stages beside it byte for byte,
    # so a run folder never runs a changed or missing Oracle.
    "oracle_adapter.py",
    # Oracle native statistics joining work: translates the
    # statistics GOAT already acquired into the native blocks
    # Oracle as imported reads, at bucket build time in the run
    # folder, so both engines read one frozen bucket.
    "oracle_bucket_stats.py",
    # Slice 2, 20 Dec 2026: acquire.py imports this for batched,
    # cached, retry aware weather. Unstaged, weather would read
    # missing with a named module error instead of fetching.
    "weather_openmeteo.py",
    "weather_metnorway.py",
    # Weather runtime config is read through goat_env from the
    # secure project .env or GOAT_ENV_FILE, never from chat or code.
    "goat_env.py",
    # 20 Dec 2026: story stage reads the slim projection. Stage the
    # writer with the chain so a run folder cannot fall back to the
    # full events file that OOM-killed the stage.
    "slim_events.py",
    "stats_extras.py",
    "fixture_full_data.py",
    "consumption_ledger.py",
    "promotion_bars.json",
    # 20 Dec 2026 combined reports gate decisions: the board
    # builder publishes the gate measurement on every board, so the
    # module and its promotion bars loader must stage with the
    # chain or the report build fails closed on import.
    "gate_measurement_registry.py",
    "promotion_bars.py",
    # 20 Dec 2026: root-cause audit + fix-dispatch proof; unstaged,
    # the withheld watcher cannot prove an owner was dispatched.
    "withheld_prevention.py",
    # V2 live cores: staged with every run so blend scoring,
    # independent verification and the front desk core cannot
    # silently stay behind in the repo while older live paths run.
    "v2_blend_live.py",
    "v2_verifier.py",
    "v2_front_desk.py",
    # Selector extraction stage one: story_selector.py loads the
    # extracted pure maths beside itself by explicit path. A run
    # folder without it cannot import the selector at all.
    "selector_maths.py",
    # 20 Dec 2026: no-shadow ledger and live measurement sidecars.
    # Unstaged, merge_main and merge_early would name a missing module
    # instead of writing the corners, acceleration and early-story
    # records on the live run.
    "no_shadow_ledger.py",
    "no_shadow_ledger.json",
    "accel_shadow.py",
    "accel_budget.py",
    # 24 Dec 2026: AI Mode backfill scheduler. Gap scan right after
    # acquisition, parallel shards while enrichment runs, no query cap,
    # late merge before Arbiter and slips. Unstaged, the run folder
    # cannot schedule backfill and gaps wait for nobody.
    "aimode_backfill_schedule.py",
    # 24 Dec 2026: one AI Mode apply path. google_ai_mode is the
    # executed backfill entrypoint; validation, gap/truth, xG queue
    # and consumption census are its libraries and the release gate
    # import. Unstaged, build_report dies on import in the run
    # folder and backfill cannot run there at all.
    "google_ai_mode.py",
    "aimode_validation.py",
    "aimode_gapfill.py",
    "aimode_xg.py",
    "oracle_xg_plumbing.py",
    "aimode_consumption_census.py",
    "corners_coverage_shadow.py",
    "corners_pressure_shadow.py",
    "early_story_shadow.py",
    "sportybet_stats_shadow.py",
    "shadow.py",
    "shadow_feed.py",
    "story_shadow.py",
    "promotion_report.py",
    "shadow_trial_f8.py",
    # Selector extraction stage two: story_selector.py loads the
    # extracted grid pricing beside itself by explicit path.
    "selector_grid.py",
    # Combined reports staging layer, 20 Dec 2026: candidate rows
    # carry as-of stamps and morning scoring publishes the learning
    # integrity report, so the module stages with every run folder.
    "learning_integrity.py",
    # Selector extraction stage three: story_selector.py loads the
    # extracted story arbitration beside itself by explicit path.
    "selector_arbitration.py",
    "selector_rates.py",
    # Selector extraction stage five: story_selector.py loads the
    # extracted market mapping beside itself by explicit path.
    "selector_market_mapping.py",
    # Selector extraction stage six: story_selector.py loads the
    # extracted data scoring beside itself by explicit path.
    "selector_data_scoring.py",
    # Selector extraction stage seven: story_selector.py loads the
    # extracted routing beside itself by explicit path.
    "selector_routing.py",
    # Selector extraction stage eight: story_selector.py loads the
    # extracted leg identity beside itself by explicit path.
    "selector_leg_identity.py",
    # Selector extraction stage nine: story_selector.py loads the
    # extracted candidate identity beside itself by explicit path.
    "selector_candidate_identity.py",
    # The staging command freezes the calibration map through this
    # module and the report builder imports it in the run folder,
    # so it stages with the chain like every other support file.
    "calibration_freeze.py",
    # The report builder reaudits stale verdicts through this
    # module on a hard import, so a run folder without it dies
    # before the release gate can withhold or deliver.
    "repair_evidence.py",
    # repair_evidence hard imports the coherence gate beside
    # itself, so the gate stages with it or the import above
    # still dies in the run folder.
    "coherence_gate.py",
    # 23 Dec 2026: producer health derives coverage and consumption
    # proof from run artifacts, so it stages with the chain and a run
    # folder never hand builds coverage rows again.
    "producer_health.py",
    # The report builder hard imports run_date, and both the
    # report builder and slip builder hard import the empty
    # majority gate. Unstaged, a staged regeneration dies on
    # import before any gate can withhold or deliver.
    "empty_majority_gate.py",
    "run_date.py",
    # 24 Dec 2026: release_gates hard imports funnel_census at
    # module load, and build_report prints the data consumption
    # census line from data_consumption_census. Unstaged, a staged
    # run folder dies on ModuleNotFoundError before the release
    # gate can judge the board, or prints the census unavailable.
    "funnel_census.py",
    "data_consumption_census.py",
    # 24 Dec 2026: closeout log freshness caller. It imports
    # run_checklist beside itself, so it stages with the chain
    # and a closeout check from a run folder never dies on
    # import or reads a stale log as fresh.
    "closeout_log_check.py",
    # 25 Dec 2026: the board generation identity module is hard
    # imported by the regeneration driver, the report builder
    # and engine/goal_verifier.py. It was missing from this
    # staging list, so a staged run folder died on import
    # before any gate could judge the board. It imports only
    # the standard library, so staging it closes the chain.
    "board_generation.py",
    # The report builder also hard imports the reader wording
    # cleaner at its write boundary and the producer stamping
    # module at its release record boundary. Producer stamping
    # imports the generation agreement assessor beside the
    # board generation identity. All three stage with the
    # chain or a staged report build dies after the board is
    # built, before the report file is written.
    "reader_wording.py",
    "generation_producers.py",
    "board_generation_agreement.py",
    # 26 Dec 2026: build_report hard imports the native Oracle
    # slip plumbing on every board build to write the held
    # categories artefact beside slips.json. It was in the gate
    # module manifest but missing from this staging list, so a
    # staged run folder died on import at the slips step. The
    # imported Oracle tree it reads already stages below.
    "oracle_native_slips.py",
    "oracle_native_chosen.py",
    # 28 Dec 2026: slip_builder hard imports best40_builder for
    # the five Best 40 categories. Unstaged, a staged run folder
    # dies on import at the slips step before any gate can judge
    # the board, so it stages with the chain.
    "best40_builder.py",
    # 29 Dec 2026: build_report hard gate imports the AI Mode
    # enrichment owner beside itself, and that owner imports the
    # caller, pipeline, acquisition owner, cloud dispatch, pack
    # producer and consumed producer beside themselves. Unstaged,
    # a staged run folder dies on ModuleNotFoundError before the
    # hard gate can judge enrichment, so the whole closure stages
    # with the chain. No gate is weakened: staging only makes the
    # gate importable where the board is built.
    "aimode_enrichment_owner.py",
    "aimode_owner_caller.py",
    "aimode_owner_pipeline.py",
    "aimode_acquisition_owner.py",
    "aimode_cloud_dispatch.py",
    "aimode_pack_producer.py",
    "aimode_consumed_producer.py",
)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stage_chain(run_dir, files_dir=None):
    """Copy the support files into run_dir, byte-identical.

    files_dir defaults to this script's own directory (the live files
    dir). Returns a dict: {"staged": [...], "already": [...],
    "replaced": [...]} listing each staged file once.

    Raises FileNotFoundError (before copying anything) when a support
    file is missing from files_dir, and ValueError when a written
    copy does not hash-identical to its source.
    """
    if files_dir is None:
        files_dir = os.path.dirname(os.path.abspath(__file__))
    run_dir = os.path.abspath(run_dir)

    # Validate first: never stage a partial set.
    sources = {}
    for name in STAGE_FILES:
        src = os.path.join(files_dir, name)
        if not os.path.isfile(src):
            raise FileNotFoundError(
                "support file missing from files dir %s: %s"
                % (files_dir, name)
            )
        sources[name] = src

    if not os.path.isfile(os.path.join(files_dir, "oracle_xg", "HASH_MANIFEST.json")):
        raise FileNotFoundError("oracle_xg tree missing from files dir %s" % files_dir)
    oracle_src = os.path.join(files_dir, "oracle_imported")
    if not os.path.isfile(os.path.join(oracle_src, "MANIFEST.json")):
        raise FileNotFoundError(
            "imported Oracle tree missing from files dir %s"
            % files_dir)
    os.makedirs(run_dir, exist_ok=True)
    result = {"staged": [], "already": [], "replaced": []}
    for name in STAGE_FILES:
        src = sources[name]
        dst = os.path.join(run_dir, name)
        want = _sha256(src)
        if os.path.isfile(dst) and _sha256(dst) == want:
            result["already"].append(name)
            continue
        if os.path.islink(dst):
            raise ValueError("staged symlink refused: %s" % dst)
        existed = os.path.isfile(dst)
        shutil.copyfile(src, dst)
        if _sha256(dst) != want:
            raise ValueError(
                "staged copy failed verification (sha256 mismatch): %s" % dst
            )
        result["replaced" if existed else "staged"].append(name)
    # Stage the imported Oracle tree byte for byte. Oracle works
    # exactly as imported, so every staged file must hash identical
    # to the imported copy or staging fails before any board runs.
    for tree in ("oracle_xg", "oracle_imported"):
        _dst_root = os.path.join(run_dir, tree)
        _src_root = os.path.join(files_dir, tree)
        if os.path.islink(_dst_root):
            raise ValueError("staged tree symlink refused: %s" % _dst_root)
        if os.path.isdir(_dst_root) and os.path.isdir(_src_root):
            _expected = set()
            for _dp, _dn, _fn in os.walk(_src_root):
                for _f in _fn:
                    if not _f.endswith(".pyc"):
                        _expected.add(os.path.relpath(os.path.join(_dp, _f), _src_root))
            for _dp, _dn, _fn in os.walk(_dst_root):
                for _d in _dn:
                    if os.path.islink(os.path.join(_dp, _d)):
                        raise ValueError("staged dir symlink refused: %s" % os.path.join(_dp, _d))
                for _f in _fn:
                    _rel = os.path.relpath(os.path.join(_dp, _f), _dst_root)
                    if os.path.basename(_dp) == "__pycache__":
                        _mod = _f.split(".cpython-")[0] + ".py"
                        _parent = os.path.relpath(os.path.dirname(_dp), _dst_root)
                        _want = _mod if _parent == "." else os.path.join(_parent, _mod)
                        if not (_f.endswith(".pyc") and ".cpython-" in _f and _want in _expected):
                            raise ValueError("staged extra file refused: %s/%s" % (tree, _rel))
                        continue
                    if _rel not in _expected:
                        raise ValueError("staged extra file refused: %s/%s" % (tree, _rel))
                    if os.path.islink(os.path.join(_dp, _f)):
                        raise ValueError("staged symlink refused: %s/%s" % (tree, _rel))
    for tree in ("oracle_xg",):
        src_root = os.path.join(files_dir, tree)
        if not os.path.isfile(os.path.join(src_root, "HASH_MANIFEST.json")):
            raise FileNotFoundError("oracle_xg tree missing: %s" % src_root)
        copied = False
        for dirpath, _d, filenames in os.walk(src_root):
            for filename in filenames:
                if filename.endswith(".pyc"):
                    continue
                src = os.path.join(dirpath, filename)
                dst = os.path.join(run_dir, tree, os.path.relpath(src, src_root))
                if os.path.islink(dst):
                    raise ValueError("staged oracle_xg symlink refused: %s" % dst)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.isfile(dst) and _sha256(dst) == _sha256(src):
                    continue
                shutil.copyfile(src, dst); copied = True
                if _sha256(dst) != _sha256(src):
                    raise ValueError("staged oracle_xg mismatch: %s" % dst)
        result["staged" if copied else "already"].append(tree + "/")
    oracle_dst = os.path.join(run_dir, "oracle_imported")
    oracle_copied = False
    oracle_existed = os.path.isdir(oracle_dst)
    for dirpath, _dirnames, filenames in os.walk(oracle_src):
        for filename in filenames:
            src = os.path.join(dirpath, filename)
            relative = os.path.relpath(src, oracle_src)
            dst = os.path.join(oracle_dst, relative)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isfile(dst) and _sha256(dst) == _sha256(src):
                continue
            shutil.copyfile(src, dst)
            oracle_copied = True
            if _sha256(dst) != _sha256(src):
                raise ValueError(
                    "staged imported Oracle copy failed verification "
                    "(sha256 mismatch): %s" % dst)
    # Idempotent like the flat files: a second run that copied
    # nothing reports the tree as already staged, never staged.
    if oracle_copied:
        result["replaced" if oracle_existed else "staged"].append(
            "oracle_imported/")
    else:
        result["already"].append("oracle_imported/")
    # Check after staging, before any chain step can run: extras,
    # bytecode and symlink parents that appeared during staging
    # refuse the whole stage by name.
    ok, problems = check_chain(run_dir, files_dir)
    if not ok:
        raise ValueError("staged chain failed check: %s"
                         % "; ".join(problems))
    return result


def freeze_calibration_for_run(run_dir, files_dir=None):
    """Freeze the calibration map for this run date (D-19).

    Staging runs before the sweep reads any price, so the freeze
    belongs here. 22 Dec 2026 the chain never froze the map and
    board validation failed on the missing file after every other
    stage had run. An existing freeze is kept, never overwritten.
    Returns (path, created), or None when the run date cannot be
    read from the folder name or GOAT_RUN_DATE.
    """
    if files_dir is None:
        files_dir = os.path.dirname(os.path.abspath(__file__))
    date = os.environ.get("GOAT_RUN_DATE") or os.path.basename(
        os.path.abspath(run_dir))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        return None
    source = os.path.join(files_dir, "calibration_freeze.py")
    spec = importlib.util.spec_from_file_location(
        "calibration_freeze_staged", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _snapshot, created = module.freeze_calibration(run_dir, date)
    return module.frozen_path(run_dir, date), created


def check_chain(run_dir, files_dir=None):
    """Return (ok, problems): ok is True only when every support file
    is in run_dir and byte-identical to the live copy."""
    if files_dir is None:
        files_dir = os.path.dirname(os.path.abspath(__file__))
    problems = []
    for name in STAGE_FILES:
        src = os.path.join(files_dir, name)
        dst = os.path.join(os.path.abspath(run_dir), name)
        if not os.path.isfile(src):
            problems.append("%s: missing from files dir %s" % (name, files_dir))
        elif os.path.islink(dst):
            problems.append("%s: symlink refused in run folder" % name)
        elif not os.path.isfile(dst):
            problems.append("%s: missing from run folder" % name)
        elif _sha256(dst) != _sha256(src):
            problems.append("%s: stale copy in run folder" % name)
    oracle_src = os.path.join(files_dir, "oracle_imported")
    oracle_dst = os.path.join(os.path.abspath(run_dir),
                              "oracle_imported")
    if not os.path.isfile(os.path.join(oracle_src, "MANIFEST.json")):
        problems.append("oracle_imported: missing from files dir %s"
                        % files_dir)
    else:
        for dirpath, _dirnames, filenames in os.walk(oracle_src):
            for filename in filenames:
                src = os.path.join(dirpath, filename)
                relative = os.path.relpath(src, oracle_src)
                dst = os.path.join(oracle_dst, relative)
                if not os.path.isfile(dst):
                    problems.append(
                        "oracle_imported/%s: missing from run folder"
                        % relative)
                elif _sha256(dst) != _sha256(src):
                    problems.append(
                        "oracle_imported/%s: stale copy in run folder"
                        % relative)
    xg_src = os.path.join(files_dir, "oracle_xg")
    xg_dst = os.path.join(os.path.abspath(run_dir), "oracle_xg")
    if not os.path.isfile(os.path.join(xg_src, "HASH_MANIFEST.json")):
        problems.append("oracle_xg: missing from files dir %s" % files_dir)
    else:
        for dirpath, _d, filenames in os.walk(xg_src):
            for filename in filenames:
                if filename.endswith(".pyc"): continue
                src = os.path.join(dirpath, filename)
                rel = os.path.relpath(src, xg_src)
                dst = os.path.join(xg_dst, rel)
                if not os.path.isfile(dst):
                    problems.append("oracle_xg/%s: missing from run folder" % rel)
                elif _sha256(dst) != _sha256(src):
                    problems.append("oracle_xg/%s: stale copy in run folder" % rel)
        # Extra or symlinked staged files are refused by name: a planted
        # module must never shadow verbatim Oracle imports.
        expected = set()
        for dirpath, _d, filenames in os.walk(xg_src):
            for filename in filenames:
                if not filename.endswith(".pyc"):
                    expected.add(os.path.relpath(os.path.join(dirpath, filename), xg_src))
        if os.path.islink(xg_dst):
            problems.append("oracle_xg: symlink refused in run folder")
        elif os.path.isdir(xg_dst):
            # scandir recursion that never follows links, so a
            # symlinked parent directory and planted .pyc files
            # are named instead of hidden or ignored.
            stack = [xg_dst]
            while stack:
                current = stack.pop()
                try:
                    entries = list(os.scandir(current))
                except OSError:
                    continue
                for entry in entries:
                    rel = os.path.relpath(entry.path, xg_dst)
                    if entry.is_symlink():
                        problems.append(
                            "oracle_xg/%s: symlink refused in run folder" % rel)
                    elif entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif os.path.basename(os.path.dirname(entry.path)) == "__pycache__":
                        _mod = entry.name.split(".cpython-")[0] + ".py"
                        _parent = os.path.relpath(os.path.dirname(os.path.dirname(entry.path)), xg_dst)
                        _want = _mod if _parent == "." else os.path.join(_parent, _mod)
                        if not (entry.name.endswith(".pyc") and ".cpython-" in entry.name and _want in expected):
                            problems.append("oracle_xg/%s: unexpected extra file in run folder" % rel)
                    elif rel not in expected:
                        problems.append(
                            "oracle_xg/%s: unexpected extra file in run folder" % rel)
    # Same extra/symlink refusal for oracle_imported.
    if os.path.isdir(oracle_src):
        _expected = set()
        for _dp, _dn, _fn in os.walk(oracle_src):
            for _f in _fn:
                if not _f.endswith(".pyc"):
                    _expected.add(os.path.relpath(os.path.join(_dp, _f), oracle_src))
        if os.path.islink(oracle_dst):
            problems.append("oracle_imported: symlink refused in run folder")
        elif os.path.isdir(oracle_dst):
            _stack = [oracle_dst]
            while _stack:
                _cur = _stack.pop()
                try: _entries = list(os.scandir(_cur))
                except OSError: continue
                for _e in _entries:
                    _rel = os.path.relpath(_e.path, oracle_dst)
                    if _e.is_symlink():
                        problems.append("oracle_imported/%s: symlink refused in run folder" % _rel)
                    elif _e.is_dir(follow_symlinks=False):
                        _stack.append(_e.path)
                    elif os.path.basename(os.path.dirname(_e.path)) == "__pycache__":
                        _mod = _e.name.split(".cpython-")[0] + ".py"
                        _parent = os.path.relpath(os.path.dirname(os.path.dirname(_e.path)), oracle_dst)
                        _want = _mod if _parent == "." else os.path.join(_parent, _mod)
                        if not (_e.name.endswith(".pyc") and ".cpython-" in _e.name and _want in _expected):
                            problems.append("oracle_imported/%s: unexpected extra file in run folder" % _rel)
                    elif _rel not in _expected:
                        problems.append("oracle_imported/%s: unexpected extra file in run folder" % _rel)
    return (not problems, problems)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Stage the run-folder support files at run start (D-70)."
    )
    ap.add_argument("--run-dir", required=True,
                    help="today's run folder, e.g. ~/workspace/daily-runs/2026-12-11")
    ap.add_argument("--files-dir", default=None,
                    help="where the support files live (default: this script's dir)")
    ap.add_argument("--check", action="store_true",
                    help="only check; copy nothing; exit 0 if staged, 1 if not")
    args = ap.parse_args(argv)

    if args.check:
        ok, problems = check_chain(args.run_dir, args.files_dir)
        for p in problems:
            print("MISSING/STALE: %s" % p)
        if ok:
            print("chain staged: %s" % ", ".join(STAGE_FILES))
        return 0 if ok else 1

    try:
        result = stage_chain(args.run_dir, args.files_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print("stage_run_chain FAILED: %s" % exc, file=sys.stderr)
        return 2
    for name in result["staged"]:
        print("staged: %s" % name)
    for name in result["replaced"]:
        print("replaced stale copy: %s" % name)
    for name in result["already"]:
        print("already staged: %s" % name)
    try:
        frozen = freeze_calibration_for_run(args.run_dir,
                                            args.files_dir)
    except (FileNotFoundError, ValueError, OSError,
            ImportError) as exc:
        print("stage_run_chain FAILED: calibration freeze failed: %s"
              % exc, file=sys.stderr)
        return 2
    if frozen is None:
        print("stage_run_chain FAILED: the run date cannot be read, "
              "so the calibration cannot be frozen before the "
              "price scrape", file=sys.stderr)
        return 2
    print("calibration %s: %s" % (
        "frozen" if frozen[1] else "already frozen, kept",
        os.path.basename(frozen[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
