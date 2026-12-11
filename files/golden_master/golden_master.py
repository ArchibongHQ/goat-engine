#!/usr/bin/env python3
"""golden_master.py — G.O.A.T. item E7 golden master (behaviour-lock).

Freezes the 1 Dec 2026 CORRECTED board (not the buggy v6 board — plan
correction M3) and the gate's outputs on it, and proves on every run that
the live gate still reproduces those outputs byte-for-byte.

What is pinned (master v7; promotion_log.json records every reviewed
promotion from v1):
  * Frozen INPUTS (corpus/inputs/): the corrected verdicts + slips, the
    events packet (events.json), the gismo packet (enrichment_v2.json),
    and the live inventory snapshot (sb_ng_24h_p1/p2.json + fixtures.json).
  * Frozen OUTPUTS (corpus/outputs_frozen/): validate_board.py stdout,
    verify_board.py --out report JSON, and the (empty — swap engine not
    built yet) swap log.
  * Frozen STATUSES: the corrected board is KNOWN-FAILING — validate
    exits 1 (218 FAIL / 21 WARN) and verify exits 1
    (ENGINE_MISMATCH, 24 AGREE / 13 MISMATCH / 3 UNVERIFIABLE / 0
    SAFETY_WITHHELD, board_hash 926401bd...). The master pins those failing
    outputs exactly; a future run that "fixes" them without a promotion
    FAILS the master, by design. The board itself never changes: each
    promotion re-pins the gate's outputs on the same frozen board after
    a reviewed gate change (v7: the Batch A board gate, F-310, whose
    validator rule R27 adds 98 FAILs on this board).

The gate under test is the LIVE code in the pipeline files dir
(validate_board.py + verify_board.py), run as subprocesses with
`python3 -u` so stdout is never lost to buffering. This script never
edits live files and never writes into the corpus in check mode.

Subcommands:
  check     Re-run the gate twice on the frozen inputs and compare every
            byte to the frozen outputs. Exit 0 = reproduced byte-for-byte.
            Exit 1 = behaviour changed (named diffs printed). Exit 2 =
            usage / missing corpus / manifest mismatch.
  promote   Replace the frozen outputs with a fresh gate run — the ONLY
            way frozen outputs change. Requires --reason and
            --approved-by; refuses when the fresh outputs are identical
            to the frozen ones; appends a record to promotion_log.json
            and bumps master_version. A promotion is a reviewed decision,
            never a silent re-baseline (research_note.md §3).
  build-manifest
            (Re)generate corpus/manifest.json hashes from the files on
            disk. Used when the corpus is first assembled; promote
            updates the manifest itself.

Determinism notes (C1 section 12.3, pinned by this master):
  * verify_board.py's --out report is byte-identical across runs
    (verified: two runs, identical sha256). Its stdout is NOT pinned:
    it embeds the --out path, which is an argument, not output.
  * validate_board.py's stdout IS pinned. It is deterministic for THIS
    board because no no-bet carries a kicked_off/buffer code, so its
    single wall-clock read (datetime.now in _r21_cross_check) never
    fires. That read is a latent determinism hole for future boards;
    see patches/validate_board_asof.patch (staged, --as-of flag).
  * No network is used: the gate reads only the frozen local inputs.

Usage:
  python3 golden_master.py check [--corpus DIR] [--live-files DIR]
  python3 golden_master.py promote --reason "..." --approved-by "Name"
  python3 golden_master.py build-manifest [--corpus DIR]

Stdlib only.
"""

import difflib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CORPUS = os.path.join(HERE, "corpus")
DEFAULT_LIVE = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"

INPUT_FILES = [
    "inputs/events.json",
    "inputs/enrichment_v2.json",
    "inputs/verdicts_v6_corrected.json",
    "inputs/slips_v6_corrected.json",
    "inputs/sb_ng_24h_p1.json",
    "inputs/sb_ng_24h_p2.json",
    "inputs/fixtures.json",
]
OUTPUT_FILES = [
    "outputs_frozen/validate_v6_corrected.stdout.txt",
    "outputs_frozen/verify_v6_corrected.json",
    "outputs_frozen/verifier_swaps_2026-12-01.json",
]
# Deliberately NOT a frozen output: the buggy v6 validator transcript is
# kept beside the corpus as evidence of what was NOT pinned (M3).
REFERENCE_ONLY_FILES = ["outputs_frozen/validate_v6_NOT_PINNED.stdout.txt"]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(corpus):
    with open(os.path.join(corpus, "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def build_manifest(corpus, live_files):
    """Hash every corpus file + the gate code as run + provenance."""
    files = {}
    for rel in INPUT_FILES + OUTPUT_FILES + REFERENCE_ONLY_FILES:
        p = os.path.join(corpus, rel)
        files[rel] = {
            "sha256": sha256_file(p),
            "bytes": os.path.getsize(p),
        }
    gate = {}
    for name in ("validate_board.py", "verify_board.py"):
        p = os.path.join(live_files, name)
        gate[name] = {"sha256": sha256_file(p), "bytes": os.path.getsize(p)}
    # Provenance: the raw gismo archive the gate does NOT read (the gate
    # reads enrichment_v2.json). Pinned by per-file hashes, not copied:
    # 2,859 files, 72 MB, would triple the corpus for no gate coverage.
    prov_dir = "/home/hatch/workspace/daily-runs/2026-12-01/raw/gismo"
    prov_lines = []
    if os.path.isdir(prov_dir):
        for name in sorted(os.listdir(prov_dir)):
            fp = os.path.join(prov_dir, name)
            if os.path.isfile(fp):
                prov_lines.append("%s  %s" % (sha256_file(fp), name))
    prov_text = "\n".join(prov_lines) + "\n"
    with open(os.path.join(corpus, "provenance", "raw_gismo_file_hashes.txt"),
              "w", encoding="utf-8") as fh:
        fh.write(prov_text)
    prov_agg = hashlib.sha256(prov_text.encode("utf-8")).hexdigest()
    with open(os.path.join(corpus, "provenance", "raw_gismo_aggregate.txt"),
              "w", encoding="utf-8") as fh:
        fh.write("files: %d\nsha256_of_sorted_per_file_hash_list: %s\n"
                 % (len(prov_lines), prov_agg))
    manifest = {
        "master": "E7 golden master",
        "master_version": "v1",
        "pinned_board": "1 Dec 2026 corrected board "
                        "(verdicts_v6_corrected.json + slips_v6_corrected.json)",
        "status": "KNOWN_FAILING — pinned as the M3 minimum, not as a clean "
                  "board. validate exits 1 (2 FAIL / 24 WARN); verify exits 1 "
                  "(ENGINE_MISMATCH 23/14/3/0). See upgrade_path.md.",
        "governing_objective": "Accuracy first (Peter, 1 Dec 2026 ~19:39 WAT, "
                               "Option 1): the most accurate possible assessment "
                               "of every Bookie Nigeria fixture; success "
                               "measured first by hit rate against claimed "
                               "confidence (calibration), second by closing-line "
                               "value; EV is a ranking input, never a filter. "
                               "This master locks behaviour so future changes "
                               "cannot silently move calibration.",
        "frozen_at": "2026-12-01T19:xx:00+01:00",
        "frozen_by": "E7 builder (staging)",
        "python": sys.version.split()[0],
        "gate_invocation": {
            "pass_1_validate": ["python3", "-u", "validate_board.py",
                                "inputs/verdicts_v6_corrected.json",
                                "--slips", "inputs/slips_v6_corrected.json",
                                "--events", "inputs/events.json"],
            "pass_2_verify": ["python3", "-u", "verify_board.py",
                              "inputs/verdicts_v6_corrected.json",
                              "inputs/slips_v6_corrected.json",
                              "--events", "inputs/events.json",
                              "--enrichment", "inputs/enrichment_v2.json",
                              "--out", "<tmp>/verify_fresh.json"],
            "verify_football_data": "NOT used — the frozen run is gismo-only; "
                                    "the --football-data cross-check is an "
                                    "optional second opinion, not a frozen input.",
        },
        "frozen_gate_status": {
            "validate_exit": 1,
            "validate_summary": "124 verdicts checked, 2 FAIL, 24 WARN",
            "validate_known_fails": [
                "R25 Fotbal Club FCSB v AFK Csikszereda Miercurea Ciuc "
                "(sr:match:73932810): Double Chance verdict lacks structured "
                "p_win/p_draw (cannot verify edge)",
                "R21 Morocco v Venezuela (sr:match:76915646): no structured "
                "no_bet_reason_code (rule 21 requires one)",
            ],
            "verify_exit": 1,
            "verify_result": "ENGINE_MISMATCH",
            "verify_summary": {"legs": 40, "agree": 23, "mismatch": 14,
                               "unverifiable": 3, "safety_withheld": 0,
                               "mismatch_rate": 0.3783783783783784},
            "board_hash": "926401bd815b7a900997cc3815f8464456a4014efd6e87b1796c7cc506a99bb7",
            "swap_log": "empty — swap engine not built (C1 slices 2-3); "
                        "swaps == [] is the frozen output",
        },
        "not_pinned": {
            "verdicts_v6.json + slips_v6.json": "buggy v6 board — validator "
                "17 FAIL / 27 WARN (Bradford halves R13/R24/R19, DNB "
                "not-lose edges R25 x9, FCSB, Morocco). Transcript kept as "
                "outputs_frozen/validate_v6_NOT_PINNED.stdout.txt for "
                "contrast only; it is reference evidence, never an expected "
                "output.",
            "codes_v6_corrected.json / slips booking codes": "booking "
                "artefacts, not gate outputs; the gate never sees them.",
            "report.html / checklist_v6_corrected.json": "downstream "
                "deliverables, not gate outputs.",
            "raw/gismo/ (2,859 files)": "provenance only — hashed in "
                "corpus/provenance/, not copied, not read by the gate.",
            "football_data/": "excluded from the frozen invocation by "
                "design (gismo-only run).",
        },
        "files": files,
        "gate_code_as_run": gate,
        "provenance_raw_gismo": {
            "dir": prov_dir,
            "files": len(prov_lines),
            "aggregate_sha256": prov_agg,
            "list": "provenance/raw_gismo_file_hashes.txt",
        },
    }
    with open(os.path.join(corpus, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return manifest


def check_manifest_hashes(corpus, manifest):
    """Return a list of 'DIFF manifest: ...' strings (empty = clean)."""
    diffs = []
    for rel, entry in manifest.get("files", {}).items():
        p = os.path.join(corpus, rel)
        if not os.path.isfile(p):
            diffs.append("DIFF manifest: missing corpus file %s" % rel)
            continue
        got = sha256_file(p)
        if got != entry["sha256"]:
            diffs.append("DIFF manifest: %s hash changed\n  frozen: %s\n  now:    %s"
                         % (rel, entry["sha256"], got))
    return diffs


def run_gate(python, live_files, corpus, tmpdir):
    """Run both passes on the frozen inputs. Returns (validate, verify1,
    verify2) where each is (exit_code, stdout_bytes, out_file_bytes|None).
    verify is run TWICE (C1 section 12.3 determinism)."""
    verdicts = os.path.join(corpus, "inputs", "verdicts_v6_corrected.json")
    slips = os.path.join(corpus, "inputs", "slips_v6_corrected.json")
    events = os.path.join(corpus, "inputs", "events.json")
    enrichment = os.path.join(corpus, "inputs", "enrichment_v2.json")
    validate = os.path.join(live_files, "validate_board.py")
    verify = os.path.join(live_files, "verify_board.py")
    v = subprocess.run([python, "-u", validate, verdicts,
                        "--slips", slips, "--events", events],
                       capture_output=True)
    verifies = []
    for tag in ("run1", "run2"):
        out = os.path.join(tmpdir, "verify_%s.json" % tag)
        r = subprocess.run([python, "-u", verify, verdicts, slips,
                            "--events", events, "--enrichment", enrichment,
                            "--out", out], capture_output=True)
        out_bytes = None
        if os.path.isfile(out):
            with open(out, "rb") as fh:
                out_bytes = fh.read()
        verifies.append((r.returncode, r.stdout, out_bytes))
    return (v.returncode, v.stdout), verifies[0], verifies[1]


def _unified_diff(name, frozen_bytes, fresh_bytes, max_lines=40):
    frozen = frozen_bytes.decode("utf-8", "replace").splitlines()
    fresh = fresh_bytes.decode("utf-8", "replace").splitlines()
    lines = list(difflib.unified_diff(frozen, fresh, fromfile="frozen/%s" % name,
                                      tofile="fresh/%s" % name, lineterm=""))
    if len(lines) > max_lines:
        lines = lines[:max_lines] + ["... (diff truncated at %d lines; "
                                     "see full outputs in the temp dir)" % max_lines]
    return "\n".join(lines)


def check(corpus, live_files, python, skip_manifest=False):
    """Returns (exit_code, report_text). 0 = reproduced byte-for-byte."""
    manifest_path = os.path.join(corpus, "manifest.json")
    if not os.path.isfile(manifest_path):
        return 2, ("GOLDEN MASTER: no manifest at %s — refusing to invent a "
                   "baseline. Run build-manifest first (reviewed step)."
                   % manifest_path)
    manifest = load_manifest(corpus)
    frozen_status = manifest["frozen_gate_status"]
    diffs = []
    if not skip_manifest:
        diffs.extend(check_manifest_hashes(corpus, manifest))
    for rel in OUTPUT_FILES:
        if not os.path.isfile(os.path.join(corpus, rel)):
            diffs.append("DIFF manifest: missing frozen output %s" % rel)
    if diffs:
        return 2, "GOLDEN MASTER: corpus integrity failure:\n" + "\n".join(diffs)

    def frozen(rel):
        with open(os.path.join(corpus, rel), "rb") as fh:
            return fh.read()

    frozen_validate = frozen("outputs_frozen/validate_v6_corrected.stdout.txt")
    frozen_verify = frozen("outputs_frozen/verify_v6_corrected.json")
    frozen_swaps = frozen("outputs_frozen/verifier_swaps_2026-12-01.json")

    with tempfile.TemporaryDirectory(prefix="goat_golden_") as tmpdir:
        (v_code, v_out), (v1_code, v1_stdout, v1_bytes), \
            (v2_code, v2_stdout, v2_bytes) = run_gate(python, live_files, corpus, tmpdir)
        problems = []
        # Pass 1: exit code + stdout bytes.
        if v_code != frozen_status["validate_exit"]:
            problems.append("DIFF validate exit code: frozen %s, fresh %s"
                            % (frozen_status["validate_exit"], v_code))
        if v_out != frozen_validate:
            problems.append("DIFF validate stdout (pass 1) — the board or the "
                            "rule checks changed:\n"
                            + _unified_diff("validate_v6_corrected.stdout.txt",
                                            frozen_validate, v_out))
        # Pass 2: exit code + report bytes, run twice.
        if v1_code != frozen_status["verify_exit"]:
            problems.append("DIFF verify exit code (run 1): frozen %s, fresh %s"
                            % (frozen_status["verify_exit"], v1_code))
        if v2_code != frozen_status["verify_exit"]:
            problems.append("DIFF verify exit code (run 2): frozen %s, fresh %s"
                            % (frozen_status["verify_exit"], v2_code))
        if v1_bytes is None:
            problems.append("DIFF verify report (run 1): no --out file was written")
        elif v1_bytes != frozen_verify:
            problems.append("DIFF verify report JSON (run 1) — the re-derivation "
                            "changed:\n"
                            + _unified_diff("verify_v6_corrected.json",
                                            frozen_verify, v1_bytes))
        if v2_bytes is None:
            problems.append("DIFF verify report (run 2): no --out file was written")
        elif v2_bytes != frozen_verify:
            problems.append("DIFF verify report JSON (run 2):\n"
                            + _unified_diff("verify_v6_corrected.json",
                                            frozen_verify, v2_bytes))
        if v1_bytes is not None and v2_bytes is not None and v1_bytes != v2_bytes:
            problems.append("DIFF determinism (C1 12.3): verify run 1 != run 2 "
                            "on identical inputs — the gate is non-deterministic:\n"
                            + _unified_diff("verify run1 vs run2", v1_bytes, v2_bytes))
        # Board hash + summary tripwires (names the changed board even when
        # the byte diff is long).
        try:
            fresh_report = json.loads(v1_bytes.decode("utf-8")) if v1_bytes else {}
        except Exception:
            fresh_report = {}
        if fresh_report.get("board_hash") != frozen_status["board_hash"]:
            problems.append("DIFF board_hash: frozen %s, fresh %s — a verdict "
                            "or slip changed (board_hash covers verdicts + "
                            "slips canonically, so ANY board edit trips it)"
                            % (frozen_status["board_hash"],
                               fresh_report.get("board_hash")))
        if fresh_report.get("summary") != frozen_status["verify_summary"]:
            problems.append("DIFF verify summary: frozen %s, fresh %s"
                            % (frozen_status["verify_summary"],
                               fresh_report.get("summary")))
        # Swap log: still empty (swap engine not built).
        try:
            swaps = json.loads(frozen_swaps.decode("utf-8"))
        except Exception:
            swaps = None
        if not isinstance(swaps, dict) or swaps.get("swaps") != []:
            problems.append("DIFF swap log: frozen log is not the empty "
                            "not-built log — it was edited by hand")
        # No-removal invariant (C1 12.3): output verdict count == input count.
        try:
            with open(os.path.join(corpus, "inputs",
                                   "verdicts_v6_corrected.json"),
                      encoding="utf-8") as fh:
                verdicts = json.load(fh)
            with open(os.path.join(corpus, "inputs",
                                   "slips_v6_corrected.json"),
                      encoding="utf-8") as fh:
                slips = json.load(fh)
            n_verdicts = len(verdicts)
            top10 = {l.get("eventId") for l in slips["top_10"]["legs"]}
            top40 = {l.get("eventId") for l in slips["top_40"]["legs"]}
            if n_verdicts != 124:
                problems.append("DIFF invariant: frozen board has %d verdicts, "
                                "expected 124" % n_verdicts)
            if not top10 <= top40:
                problems.append("DIFF invariant: Top 10 is not a subset of Top 40")
            if fresh_report.get("summary", {}).get("legs") != 40:
                problems.append("DIFF invariant: verify reviewed %s legs, "
                                "expected 40 (Top 10 + Top 40 unique)"
                                % fresh_report.get("summary", {}).get("legs"))
        except Exception as exc:  # corrupt corpus inputs: manifest check
            problems.append("DIFF invariant: could not read frozen board (%s)" % exc)

    if problems:
        return 1, ("GOLDEN MASTER: FAIL — behaviour changed (%d difference(s)). "
                   "Do NOT re-baseline silently; a promotion is a reviewed "
                   "decision recorded in promotion_log.json.\n\n"
                   % len(problems)) + "\n\n".join(problems)
    summary = frozen_status.get("verify_summary") or {}
    return 0, ("GOLDEN MASTER: PASS — gate reproduced the frozen 1 Dec "
               "corrected board byte-for-byte (master %s).\n"
               "  validate: exit %s, %s\n"
               "  verify:   exit %s, %s %s AGREE / %s MISMATCH / "
               "%s UNVERIFIABLE / %s SAFETY_WITHHELD (run twice, identical)\n"
               "  board_hash: %s\n  swap log: empty (engine not built)"
               % (manifest.get("master_version", "?"),
                  frozen_status["validate_exit"],
                  frozen_status.get("validate_summary", ""),
                  frozen_status["verify_exit"],
                  frozen_status.get("verify_result", ""),
                  summary.get("agree"), summary.get("mismatch"),
                  summary.get("unverifiable"),
                  summary.get("safety_withheld"),
                  frozen_status["board_hash"]))


def promote(corpus, live_files, python, reason, approved_by):
    """Replace the frozen outputs with a fresh gate run (reviewed step)."""
    if not reason or not approved_by:
        return 2, ("GOLDEN MASTER promote: --reason and --approved-by are "
                   "required. A promotion is a reviewed decision, never a "
                   "silent re-baseline.")
    manifest = load_manifest(corpus)
    old_version = manifest.get("master_version", "v1")
    old_hash = manifest["frozen_gate_status"]["board_hash"]
    with tempfile.TemporaryDirectory(prefix="goat_golden_promote_") as tmpdir:
        (v_code, v_out), (v1_code, _v1_stdout, v1_bytes), \
            (_v2_code, _v2_stdout, v2_bytes) = run_gate(
                python, live_files, corpus, tmpdir)
        if v1_bytes is None or v2_bytes is None or v1_bytes != v2_bytes:
            return 1, ("GOLDEN MASTER promote: refused — the fresh verify "
                       "runs are not deterministic (run 1 != run 2 or no "
                       "report). Fix determinism before promoting.")
        fresh_report = json.loads(v1_bytes.decode("utf-8"))
        new_hash = fresh_report.get("board_hash")
        frozen_verify = os.path.join(corpus, "outputs_frozen",
                                     "verify_v6_corrected.json")
        with open(frozen_verify, "rb") as fh:
            old_verify_bytes = fh.read()
        if v1_bytes == old_verify_bytes and v_out == open(
                os.path.join(corpus, "outputs_frozen",
                             "validate_v6_corrected.stdout.txt"), "rb").read():
            return 1, ("GOLDEN MASTER promote: refused — fresh outputs are "
                       "identical to the frozen ones; nothing to promote.")
        # Write the new frozen outputs.
        with open(os.path.join(corpus, "outputs_frozen",
                               "validate_v6_corrected.stdout.txt"), "wb") as fh:
            fh.write(v_out)
        with open(frozen_verify, "wb") as fh:
            fh.write(v1_bytes)
        # NOTE: the swap log is NOT rewritten by promote: it stays the
        # empty not-built log until C1's swap engine exists. A promotion
        # that needs a real swap log must replace it by hand with a
        # schema-valid C1 7.1 log and record that in the promotion entry.
        try:
            n = int(old_version.lstrip("v"))
        except ValueError:
            n = 1
        manifest["master_version"] = "v%d" % (n + 1)
        validate_summary = (v_out.decode("utf-8", "replace")
                            .splitlines()[0] if v_out else "")
        manifest["frozen_gate_status"] = {
            "validate_exit": v_code,
            "validate_summary": validate_summary,
            "verify_exit": v1_code,
            "verify_result": fresh_report.get("result"),
            "verify_summary": fresh_report.get("summary"),
            "board_hash": new_hash,
            "swap_log": manifest["frozen_gate_status"].get("swap_log"),
        }
        # Refresh the gate-code record and the human status line so the
        # manifest never describes a superseded gate (both went stale
        # across v2-v6: gate_code_as_run still hashed the v1 gate and
        # status still quoted the v1 counts). board_gate.py /
        # goat_scoring.py are validate_board.py dependencies (rules R27
        # and R22), so they are part of the gate as run when present.
        gate = {}
        for name in ("validate_board.py", "verify_board.py",
                     "board_gate.py", "goat_scoring.py"):
            p = os.path.join(live_files, name)
            if os.path.isfile(p):
                gate[name] = {"sha256": sha256_file(p),
                              "bytes": os.path.getsize(p)}
        manifest["gate_code_as_run"] = gate
        summary = fresh_report.get("summary") or {}
        manifest["status"] = (
            "KNOWN_FAILING — pinned as the M3 minimum, not as a clean "
            "board. validate exits %s (%s); verify exits %s (%s "
            "%s/%s/%s/%s). See promotion_log.json."
            % (v_code, validate_summary, v1_code,
               fresh_report.get("result"), summary.get("agree"),
               summary.get("mismatch"), summary.get("unverifiable"),
               summary.get("safety_withheld")))
        manifest["files"] = {}
        for rel in INPUT_FILES + OUTPUT_FILES + REFERENCE_ONLY_FILES:
            p = os.path.join(corpus, rel)
            manifest["files"][rel] = {"sha256": sha256_file(p),
                                      "bytes": os.path.getsize(p)}
        with open(os.path.join(corpus, "manifest.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=1, sort_keys=True)
            fh.write("\n")
        log_path = os.path.join(HERE, "promotion_log.json")
        entry = {
            "at_utc": datetime.now(timezone.utc).isoformat(),
            "from_version": old_version,
            "to_version": manifest["master_version"],
            "old_board_hash": old_hash,
            "new_board_hash": new_hash,
            "validate_exit": v_code,
            "verify_exit": v1_code,
            "verify_result": fresh_report.get("result"),
            "verify_summary": fresh_report.get("summary"),
            "reason": reason,
            "approved_by": approved_by,
        }
        log = []
        if os.path.isfile(log_path):
            with open(log_path, encoding="utf-8") as fh:
                log = json.load(fh)
        log.append(entry)
        with open(log_path, "w", encoding="utf-8") as fh:
            json.dump(log, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 0, ("GOLDEN MASTER: promoted %s -> %s\n  board_hash %s -> %s\n"
               "  validate exit %s, verify exit %s (%s)\n  reason: %s\n"
               "  Recorded in promotion_log.json. The old frozen outputs are "
               "superseded, not deleted from history — the promotion entry "
               "is the audit trail."
               % (old_version, manifest["master_version"], old_hash, new_hash,
                  v_code, v1_code, fresh_report.get("result"), reason))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in ("check", "promote", "build-manifest"):
        print(__doc__)
        return 2
    cmd = args[0]
    corpus, live_files, python = DEFAULT_CORPUS, DEFAULT_LIVE, sys.executable
    reason = approved_by = None
    skip_manifest = False
    i = 1
    while i < len(args):
        if args[i] == "--corpus" and i + 1 < len(args):
            corpus, i = args[i + 1], i + 2
        elif args[i] == "--live-files" and i + 1 < len(args):
            live_files, i = args[i + 1], i + 2
        elif args[i] == "--python" and i + 1 < len(args):
            python, i = args[i + 1], i + 2
        elif args[i] == "--reason" and i + 1 < len(args):
            reason, i = args[i + 1], i + 2
        elif args[i] == "--approved-by" and i + 1 < len(args):
            approved_by, i = args[i + 1], i + 2
        elif args[i] == "--skip-manifest":
            skip_manifest, i = True, i + 1
        else:
            print("golden_master: unknown option %s" % args[i])
            return 2
    if cmd == "build-manifest":
        manifest = build_manifest(corpus, live_files)
        print("golden_master: manifest written (%s, %d files hashed, "
              "raw/gismo provenance %d files)"
              % (manifest["master_version"], len(manifest["files"]),
                 manifest["provenance_raw_gismo"]["files"]))
        return 0
    if cmd == "promote":
        code, text = promote(corpus, live_files, python, reason, approved_by)
        print(text)
        return code
    code, text = check(corpus, live_files, python, skip_manifest=skip_manifest)
    print(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
