#!/usr/bin/env python3
"""preflight.py — the pre-flight gate for the GOAT AI daily pipeline.

Usage:
  python3 preflight.py [--run-dir <run folder>] [--live-dir <live files dir>]
      [--repo-dir <repo files dir>] [--with-suite]

Runs BEFORE acquisition (after the sweep, before the odds pass — the
sweep has written fixtures.json by then) and fails fast, naming the
fault, on any of:
  (a) checklist-template <-> slips_config.json approved-slip mismatch
      (F-257: the template hardcoded 10 slips while the config approved
      11, so every board carrying xG 10 FAILed slip-build at the 03:44
      gate) — checked in both the repo and the live copies;
  (b) live <-> repo drift over the gate-module set in
      gate_modules_manifest.json (F-262/F-263: merged fixes never
      reaching live, gate modules missing from run folders) — file
      hashes compared against the checkout on disk, never origin, so
      the check works while git fetch is down;
  (c) early-pass flag mismatch (F-256 class): a fixture the early pass
      completed (present in early_verdicts.json / early_events.json)
      whose fixtures.json entry does not say early_pass_done=true —
      the shape that left two 01:30 fixtures with market_count 0;
  (d) gate-module import check: the F-263 set (goat_verifier,
      xg_fetcher, run_manifest, goat_errors, story_validator, goat_env)
      must import from the run folder where the gates run (and from the
      live dir), and verifier_params.json must exist in both;
  (e) slips_config sanity: no hardcoded share-code literal in any
      category note (F-257: the Overnight note carried the stale code
      S4J5NU) — any note matching a share-code pattern ([A-Z0-9]{6}
      with at least one letter and one digit, e.g. S4J5NU, KHEXJ6)
      that is not a documented placeholder fails;
  (f) with --with-suite, ALSO the full regression suite (default OFF —
      the suite gate stays at gate 1; pre-flight itself must stay fast).

Fast, no network, no booking, no live mutation: every check is a local
file read, hash, or import in a subprocess. Exit 0 only when every
applicable check passes; exit 1 with a CLEAR message naming each fault
otherwise. A check whose inputs do not exist yet (no run folder, no
fixtures.json before the sweep) is reported SKIP, never PASS — a
missing input is not a clean bill of health.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# Phase 5 (11 Dec 2026): the standalone verifier folded into the
# engine self-check — goat_verifier lives under engine/ now, so the
# F-263 import set names it by its dotted path.
F263_MODULES = ["engine.goat_verifier", "xg_fetcher", "run_manifest",
                "goat_errors", "story_validator", "goat_env"]
# A share code is 6 alphanumerics mixing letters and digits (S4J5NU,
# KHEXJ6, J01G9U). Pure words (AGENTS) and pure numbers have no digit /
# no letter respectively and are not codes. ABC123 is the suite's
# documented example code and is the only allowed literal.
SHARE_CODE_RE = re.compile(r"\b(?=[A-Z0-9]*[0-9])(?=[A-Z0-9]*[A-Z])[A-Z0-9]{6}\b")
SHARE_CODE_ALLOWLIST = {"ABC123"}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Check:
    """One pre-flight check: name, status (PASS/FAIL/SKIP), notes."""

    def __init__(self, name):
        self.name = name
        self.status = "PASS"
        self.notes = []

    def fail(self, note):
        self.status = "FAIL"
        self.notes.append(note)

    def skip(self, note):
        if self.status == "PASS":
            self.status = "SKIP"
        self.notes.append(note)

    def note(self, text):
        self.notes.append(text)


def check_template_config(repo_dir, live_dir):
    """(a) checklist-template <-> slips_config.json consistency."""
    c = Check("(a) template<->config approved slips")
    try:
        from generate_checklist_template import diff_template
    except ImportError:
        c.fail("generate_checklist_template.py is missing beside preflight.py "
               "— cannot verify template<->config consistency")
        return c
    seen = False
    for label, d in (("repo", repo_dir), ("live", live_dir)):
        tpl_path = os.path.join(d, "run_checklist.json")
        cfg_path = os.path.join(d, "slips_config.json")
        if not (os.path.exists(tpl_path) and os.path.exists(cfg_path)):
            c.skip(f"{label}: run_checklist.json or slips_config.json absent")
            continue
        seen = True
        try:
            faults = diff_template(load_json(tpl_path), load_json(cfg_path))
        except (OSError, ValueError) as e:
            c.fail(f"{label}: cannot compare template and config: {e}")
            continue
        for f in faults:
            c.fail(f"{label}: {f}")
        if not faults:
            c.note(f"{label}: template matches slips_config.json")
    if not seen:
        c.skip("no template+config pair found in repo or live dir")
    # The code's own approved set must agree with the config too (the
    # F-243/F-257 class in run_checklist.py itself). Parsed with ast so
    # a formatting change does not break the check; absent literal means
    # the code reads the config directly, which is also fine.
    for label, d in (("repo", repo_dir), ("live", live_dir)):
        rc_path = os.path.join(d, "run_checklist.py")
        cfg_path = os.path.join(d, "slips_config.json")
        if not (os.path.exists(rc_path) and os.path.exists(cfg_path)):
            continue
        try:
            tree = ast.parse(open(rc_path, encoding="utf-8").read())
            approved = None
            for node in ast.walk(tree):
                if (isinstance(node, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "APPROVED_CATEGORIES"
                                for t in node.targets)):
                    approved = set(ast.literal_eval(node.value))
            if approved is None:
                c.note(f"{label}: run_checklist.py has no APPROVED_CATEGORIES "
                       "literal (reads config directly?)")
                continue
            config = load_json(cfg_path)
            by_name = {cat["name"]: cat.get("display") or cat["name"]
                       for cat in config.get("categories", [])
                       if isinstance(cat, dict) and "name" in cat}
            # F-257 (11 Dec 2026, rebase onto the Phase 4 v2.5 config):
            # APPROVED_CATEGORIES is the FULL approved set (13 slips,
            # including phase4_only top_5) — the checklist must accept
            # every approved slip name, flag ON or OFF. The flag-OFF
            # distinction belongs to the builder (which slips get
            # built), not to the checklist's category validation; a
            # Top 5 slip built with the flag ON must not read as
            # unknown. So compare against the full approved list
            # (same rule as test_f257_checklist_template), not the
            # flag-OFF effective list.
            want = {by_name[n] for n in config.get("approved_slips", [])
                    if n in by_name}
            if approved != want:
                c.fail(f"{label}: run_checklist.py APPROVED_CATEGORIES "
                       f"{sorted(approved)} != slips_config.json display "
                       f"names {sorted(want)}")
        except (OSError, ValueError, SyntaxError) as e:
            c.fail(f"{label}: cannot parse run_checklist.py approved set: {e}")
    return c


def check_drift(repo_dir, live_dir):
    """(b) live<->repo drift over the manifest set (checkout on disk)."""
    c = Check("(b) live<->repo drift (manifest set)")
    manifest_path = os.path.join(repo_dir, "gate_modules_manifest.json")
    try:
        manifest = load_json(manifest_path)
        names = list(manifest.get("modules", [])) + list(manifest.get("import_closure", []))
    except (OSError, ValueError) as e:
        c.fail(f"cannot load manifest {manifest_path}: {e}")
        return c
    if not names:
        c.fail("manifest lists no modules")
        return c
    for name in names:
        repo_path = os.path.join(repo_dir, name)
        live_path = os.path.join(live_dir, name)
        if not os.path.isfile(repo_path):
            c.fail(f"manifest lists {name} but it is missing from the repo checkout")
            continue
        if not os.path.isfile(live_path):
            c.fail(f"live dir is missing {name} (present in repo) — sync it before the gates run")
            continue
        if sha256_file(repo_path) != sha256_file(live_path):
            c.fail(f"drifted: {name} differs between live and repo "
                   f"(live sha256 {sha256_file(live_path)[:12]}… vs repo "
                   f"{sha256_file(repo_path)[:12]}…) — port the fix or sync it")
    if c.status == "PASS":
        c.note(f"{len(names)} manifest files identical live vs repo")
    return c


def _event_ids(data):
    if isinstance(data, list):
        return [x.get("eventId") for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("verdicts", "events", "fixtures"):
            if isinstance(data.get(key), list):
                return [x.get("eventId") for x in data[key]
                        if isinstance(x, dict)]
        return [k for k in data.keys() if isinstance(k, str)
                and k.startswith("sr:match:")]
    return []


def check_early_pass(run_dir):
    """(c) early-pass flag consistency (F-256 class)."""
    c = Check("(c) early-pass flag consistency")
    if not run_dir or not os.path.isdir(run_dir):
        c.skip("no run folder yet (re-run after the sweep)")
        return c
    fixtures_path = os.path.join(run_dir, "fixtures.json")
    if not os.path.exists(fixtures_path):
        c.skip("fixtures.json not present yet — re-run after the sweep")
        return c
    early_ids = set()
    for fname in ("early_verdicts.json", "early_events.json"):
        path = os.path.join(run_dir, fname)
        if os.path.exists(path):
            try:
                early_ids.update(x for x in _event_ids(load_json(path)) if x)
            except ValueError as e:
                c.fail(f"{fname} is corrupt: {e}")
    if not early_ids:
        c.skip("no early-pass artifacts (early_verdicts.json / early_events.json) "
               "in the run folder — no early pass ran")
        return c
    try:
        fixtures = load_json(fixtures_path)
    except ValueError as e:
        c.fail(f"fixtures.json is corrupt: {e}")
        return c
    if not isinstance(fixtures, list):
        c.fail("fixtures.json is not a list — cannot check early-pass flags")
        return c
    by_id = {f.get("eventId"): f for f in fixtures if isinstance(f, dict)}
    bad = []
    for eid in sorted(early_ids):
        entry = by_id.get(eid)
        if entry is None:
            bad.append(f"{eid} (early-pass fixture missing from fixtures.json)")
        elif entry.get("early_pass_done") is not True:
            bad.append(f"{eid} (early_pass_done={entry.get('early_pass_done')!r}, "
                       "early pass completed it — acquire would live-fetch "
                       "after kickoff and record 0 markets)")
    for b in bad:
        c.fail(f"early-pass flag mismatch: {b}")
    if not bad:
        c.note(f"{len(early_ids)} early-pass fixture(s) correctly flagged")
    return c


def _import_check(directory, label):
    """Import the F-263 set from `directory` in a subprocess.

    Returns a list of fault strings (empty on success)."""
    faults = []
    if not directory or not os.path.isdir(directory):
        return [f"{label}: directory does not exist"]
    missing = [m for m in F263_MODULES
               if not os.path.isfile(os.path.join(
                   directory, m.replace(".", os.sep) + ".py"))]
    if missing:
        return [f"{label}: missing module file(s): {', '.join(missing)}"]
    code = ("import sys; sys.path.insert(0, %r); "
            "import %s" % (directory, ", ".join(F263_MODULES)))
    try:
        proc = subprocess.run([sys.executable, "-c", code],
                              capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return [f"{label}: import of the F-263 set timed out (>120s)"]
    if proc.returncode != 0:
        err = (proc.stderr.strip().splitlines() or ["import failed"])[-1]
        faults.append(f"{label}: cannot import the F-263 set: {err}")
    return faults


def check_imports(run_dir, live_dir):
    """(d) gate-module import check + verifier_params.json presence."""
    c = Check("(d) gate-module imports (F-263 set)")
    for label, d in (("live", live_dir), ("run folder", run_dir)):
        if label == "run folder" and (not d or not os.path.isdir(d)):
            c.skip("run folder absent — run-folder import check deferred "
                   "until after the sync step")
            continue
        for f in _import_check(d, label):
            c.fail(f)
        params = os.path.join(d, "verifier_params.json")
        if not os.path.isfile(params):
            c.fail(f"{label}: verifier_params.json missing — the verifier "
                   "has no tuning file to read")
    if c.status == "PASS":
        c.note("F-263 set imports from live and run folder; "
               "verifier_params.json present in both")
    return c


def check_share_code_literals(repo_dir, live_dir):
    """(e) no hardcoded share-code literal in slips_config notes."""
    c = Check("(e) slips_config notes carry no share-code literal")
    for label, d in (("repo", repo_dir), ("live", live_dir)):
        path = os.path.join(d, "slips_config.json")
        if not os.path.exists(path):
            c.skip(f"{label}: slips_config.json absent")
            continue
        try:
            config = load_json(path)
        except ValueError as e:
            c.fail(f"{label}: slips_config.json is corrupt: {e}")
            continue
        for cat in config.get("categories", []):
            if not isinstance(cat, dict):
                continue
            for token in SHARE_CODE_RE.findall(cat.get("note", "") or ""):
                if token not in SHARE_CODE_ALLOWLIST:
                    c.fail(f"{label}: slips_config.json category "
                           f"{cat.get('name')} note carries a share-code "
                           f"literal {token!r} — codes live in the booking "
                           "journal / codes.json, never in the config")
    return c


def check_hypothesis_registry(repo_dir, live_dir):
    """(g) hypothesis registry validates (P1-6): weekly cap, falsifier,
    multiplicity + frozen-holdout fields. Missing file is SKIP (input
    absent), invalid content is FAIL -- a corrupt registry must not
    silently pass the Loop's false-positive control."""
    c = Check("(g) hypothesis registry validates")
    seen = set()
    for label, d in (("repo", repo_dir), ("live", live_dir)):
        path = os.path.join(d, "karpathy-loop", "hypothesis_registry.json")
        if path in seen:
            continue
        seen.add(path)
        if not os.path.exists(path):
            c.skip(f"{label}: hypothesis_registry.json absent")
            continue
        try:
            import hypothesis_registry as hr
            errors = hr.validate(hr.load(path))
        except Exception as e:  # noqa: BLE001
            c.fail(f"{label}: hypothesis registry unreadable: {e}")
            continue
        for err in errors:
            c.fail(f"{label}: {err}")
        if not errors:
            c.note(f"{label}: registry valid")
    return c


def check_suite(repo_dir):
    """(f) full regression suite (--with-suite only)."""
    c = Check("(f) full regression suite (--with-suite)")
    suite = os.path.join(repo_dir, "tests", "run_tests.py")
    if not os.path.isfile(suite):
        c.fail(f"suite not found: {suite}")
        return c
    proc = subprocess.run([sys.executable, suite],
                          capture_output=True, text=True, timeout=1800)
    tail = (proc.stdout.strip().splitlines() or ["(no output)"])[-5:]
    if proc.returncode != 0:
        c.fail("regression suite FAILED (exit "
               f"{proc.returncode}): " + " | ".join(tail))
    else:
        c.note("regression suite green: " + " | ".join(tail))
    return c


def run_all(run_dir=None, live_dir=None, repo_dir=None, with_suite=False):
    repo_dir = repo_dir or HERE
    live_dir = live_dir or HERE
    checks = [
        check_template_config(repo_dir, live_dir),
        check_drift(repo_dir, live_dir),
        check_early_pass(run_dir),
        check_imports(run_dir, live_dir),
        check_share_code_literals(repo_dir, live_dir),
        check_hypothesis_registry(repo_dir, live_dir),
    ]
    if with_suite:
        checks.append(check_suite(repo_dir))
    return checks


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", default=os.environ.get("GOAT_RUN_DIR"),
                   help="run folder (default: $GOAT_RUN_DIR)")
    p.add_argument("--live-dir", default=HERE,
                   help="live/canonical files dir (default: this script's dir)")
    p.add_argument("--repo-dir", default=HERE,
                   help="repo checkout files dir (default: this script's dir)")
    p.add_argument("--with-suite", action="store_true",
                   help="also run the full regression suite (default off: "
                        "the suite gate stays at gate 1)")
    args = p.parse_args(argv)
    checks = run_all(args.run_dir, args.live_dir, args.repo_dir,
                     with_suite=args.with_suite)
    failed = [c for c in checks if c.status == "FAIL"]
    for c in checks:
        print(f"[{c.status}] {c.name}")
        for note in c.notes:
            print(f"    - {note}")
    if failed:
        print(f"PREFLIGHT: FAIL — {len(failed)} check(s) failed: "
              + "; ".join(c.name for c in failed), file=sys.stderr)
        print("Fix the faults above and re-run preflight before acquisition. "
              "Nothing was booked, sent, or mutated.", file=sys.stderr)
        return 1
    skipped = [c.name for c in checks if c.status == "SKIP"]
    print(f"PREFLIGHT: PASS ({len(checks)} checks"
          + (f"; skipped: {', '.join(skipped)}" if skipped else "") + ")")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
