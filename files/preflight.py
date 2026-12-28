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
      the suite gate stays at gate 1; pre-flight itself must stay fast);
  (h) immutable-release SHA gate (R24): the live gate-module manifest
      digest and the repo HEAD are compared with the recorded release
      (release_sha.json / $GOAT_RELEASE_SHA). WARN-FIRST by default
      (14 Dec 2026 decision, docs/immutable-release-sha-gate.md): drift
      warns and the run continues, so a fresh-board re-run is never
      broken by an unrecorded release; GOAT_SHA_GATE=refuse makes drift
      a FAIL. Either way an audited override
      (GOAT_SHA_GATE_OVERRIDE="<reason>") is appended to
      sha_gate_overrides.jsonl and counted as the override KPI — an
      override without a reason is not an override. No recorded release
      is a SKIP, never a PASS;
  (i) determinism probe: the manifest digest is computed twice over
      canonically ordered names and must agree byte for byte;
  (j) booking-gate manifest (15 Dec 2026 audit slice 3): slip_gate.py
      and the other booking/delivery gate modules must be NAMED in
      gate_modules_manifest.json and present in repo and live (and in
      a synced run folder). Absent means booking is refused, never
      proceeded ungated and copied in after codes are minted;
  (k) run-folder manifest completeness (17 Dec 2026): a partially
      synced run folder must hold every manifest file at the live
      hash. inventory_widening.py was absent from the manifest, so
      sync never copied it and acquisition fail-opened without the
      widening pass; a wholly unsynced folder still SKIPs, deferred
      to the sync step, exactly like checks (d) and (j);
  (l) temp space guard (19 Dec 2026): the system temp is a 512 MB tmpfs
      another project filled to 100% more than once. Heavy jobs write to
      GOAT's own TMPDIR under the workspace scratch area instead (export
      TMPDIR from temp_guard.py --print-tmpdir). This check FAILs only
      when that folder is short of room; a system temp at or past 70%
      WARNs with an alert line so the owner is found before 80%.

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
import tempfile
from datetime import datetime, timedelta, timezone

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
# Booking/delivery gate modules that must be in the manifest and on
# disk before any booking (15 Dec 2026: slip_gate.py was absent at
# booking and from the manifest, copied in after codes minted).
BOOKING_GATE_MODULES = ("slip_gate.py", "leg_parity.py", "doctrine.py",
                        "slip_eligibility.py",
                        "create_whatsapp_jobs.py", "withheld_page.py")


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

    def warn(self, note):
        if self.status in ("PASS", "SKIP"):
            self.status = "WARN"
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
    stale = _stale_checkout(repo_dir)
    if stale:
        c.fail(stale)
    if c.status == "PASS":
        c.note(f"{len(names)} manifest files identical live vs repo")
    return c


def _stale_checkout(repo_dir):
    """Name a checkout strictly behind origin/main (local ref only,
    no network). 17 Dec 2026: live had the merged grading.py fix, the
    checkout did not, and drift read as a live fault. Ahead or
    diverged checkouts (feature worktrees) are not stale."""
    root = os.path.dirname(os.path.abspath(repo_dir))
    def git(*args):
        try:
            proc = subprocess.run(["git", "-C", root] + list(args),
                                  capture_output=True, text=True,
                                  timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None
    # Only judge a repo dir that belongs to the git top-level read:
    # a fixture nested inside a real checkout otherwise inherits
    # that checkout's HEAD and fails clean-tree tests whenever the
    # outer checkout is behind a fetched origin/main (F-371).
    top = git("rev-parse", "--show-toplevel")
    if not top or os.path.realpath(top) != os.path.realpath(root):
        return None
    head = git("rev-parse", "HEAD")
    origin = git("rev-parse", "--verify", "-q", "refs/remotes/origin/main")
    if not head or not origin or head == origin:
        return None
    behind = git("rev-list", "--count", f"{head}..{origin}")
    ahead = git("rev-list", "--count", f"{origin}..{head}")
    if behind and behind != "0" and ahead == "0":
        return (f"repo checkout is stale: HEAD {head[:12]}... is "
                f"{behind} commit(s) behind origin/main "
                f"{origin[:12]}... -- pull/fast-forward the checkout "
                "before judging live drift (live may already carry "
                "the merged fix)")
    return None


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
    """(d) gate-module import check + verifier_params.json presence.

    Ordering (14 Dec 2026 arming): the cron SHA gate runs preflight
    FIRST, on a fresh run folder the sync step has not populated yet.
    A run folder holding NONE of the F-263 set (and no
    verifier_params.json) is unsynced, not broken — SKIP, deferred
    until after sync_run_folder.py. A PARTIAL set is the F-263 fault
    and still FAILs naming every missing file."""
    c = Check("(d) gate-module imports (F-263 set)")
    for label, d in (("live", live_dir), ("run folder", run_dir)):
        if label == "run folder" and (not d or not os.path.isdir(d)):
            c.skip("run folder absent — run-folder import check deferred "
                   "until after the sync step")
            continue
        if label == "run folder":
            present = [m for m in F263_MODULES
                       if os.path.isfile(os.path.join(
                           d, m.replace(".", os.sep) + ".py"))]
            if not present and not os.path.isfile(
                    os.path.join(d, "verifier_params.json")):
                c.skip("run folder unsynced (no gate modules yet) — "
                       "run-folder import check deferred until after "
                       "sync_run_folder.py; re-run preflight after sync")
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


def _manifest_names(repo_dir):
    manifest = load_json(os.path.join(repo_dir, "gate_modules_manifest.json"))
    return sorted(set(manifest.get("modules", []))
                  | set(manifest.get("import_closure", [])))


def manifest_digest(directory, repo_dir=None):
    """One digest over the gate-module set in `directory`: canonically
    ordered names + per-file sha256. Missing files hash as MISSING so
    absence is drift, not a crash."""
    names = _manifest_names(repo_dir or directory)
    h = hashlib.sha256()
    for name in names:
        path = os.path.join(directory, name)
        h.update(name.encode() + b"\0")
        h.update((sha256_file(path) if os.path.isfile(path)
                  else "MISSING").encode() + b"\n")
    return h.hexdigest()


def determinism_probe(repo_dir, live_dir):
    """Digest the same trees twice; identical inputs must give
    identical digests (no dict-order, mtime or walk-order leakage)."""
    return {label: (manifest_digest(d, repo_dir),
                    manifest_digest(d, repo_dir))
            for label, d in (("repo", repo_dir), ("live", live_dir))}


def check_determinism(repo_dir, live_dir):
    """(i) determinism probe."""
    c = Check("(i) determinism probe (manifest digest x2)")
    try:
        for label, (first, second) in determinism_probe(repo_dir, live_dir).items():
            if first != second:
                c.fail(f"{label}: manifest digest not deterministic: "
                       f"{first[:12]}… != {second[:12]}…")
            else:
                c.note(f"{label}: digest {first[:12]}… stable across recomputation")
    except (OSError, ValueError) as e:
        c.fail(f"cannot run determinism probe: {e}")
    return c


def _repo_head(repo_dir):
    try:
        proc = subprocess.run(
            ["git", "-C", os.path.dirname(os.path.abspath(repo_dir)),
             "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
        return proc.stdout.strip() or None if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def override_kpi(log_path):
    """Audited-override KPI: overrides recorded so far. A rising count
    is the signal the gate is being routed around, not obeyed."""
    try:
        with open(log_path, encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except OSError:
        return 0


def check_release_sha(repo_dir, live_dir, run_dir=None, env=None):
    """(h) immutable-release SHA gate — warn-first by default."""
    c = Check("(h) immutable-release SHA gate")
    env = os.environ if env is None else env
    mode = (env.get("GOAT_SHA_GATE") or "warn").lower()
    if mode == "off":
        c.skip("GOAT_SHA_GATE=off (explicitly disabled, recorded as SKIP)")
        return c
    if mode not in ("warn", "refuse"):
        c.fail(f"GOAT_SHA_GATE={mode!r} is not warn/refuse/off")
        return c
    recorded = {}
    for d in (live_dir, repo_dir):
        path = os.path.join(d, "release_sha.json")
        if os.path.isfile(path):
            try:
                recorded = load_json(path)
            except ValueError as e:
                c.fail(f"release_sha.json corrupt: {e}")
                return c
            break
    if env.get("GOAT_RELEASE_SHA"):
        recorded = {**recorded, "sha": env["GOAT_RELEASE_SHA"]}
    if env.get("GOAT_RELEASE_DIGEST"):
        recorded = {**recorded, "manifest_digest": env["GOAT_RELEASE_DIGEST"]}
    if not recorded.get("sha") and not recorded.get("manifest_digest"):
        c.skip("no immutable release recorded (release_sha.json / "
               "GOAT_RELEASE_SHA absent) — record one with "
               "preflight.py --record-release-sha; gate not armed")
        return c
    try:
        live_digest = manifest_digest(live_dir, repo_dir)
    except (OSError, ValueError) as e:
        c.fail(f"cannot digest live gate-module set: {e}")
        return c
    head = _repo_head(repo_dir)
    drift = []
    if recorded.get("manifest_digest") and recorded["manifest_digest"] != live_digest:
        drift.append(f"live manifest digest {live_digest[:12]}… != recorded "
                     f"release {recorded['manifest_digest'][:12]}…")
    if recorded.get("manifest_digest"):
        try:
            repo_digest = manifest_digest(repo_dir, repo_dir)
        except (OSError, ValueError):
            repo_digest = None
        if repo_digest and repo_digest != recorded["manifest_digest"]:
            drift.append(f"repo manifest digest {repo_digest[:12]}… != "
                         f"recorded release "
                         f"{recorded['manifest_digest'][:12]}… (checkout "
                         "and live disagree; one of them is stale)")
    if recorded.get("sha") and head and recorded["sha"] != head:
        drift.append(f"repo HEAD {head[:12]}… != recorded release SHA "
                     f"{recorded['sha'][:12]}…")
    if recorded.get("sha") and not head:
        c.note("repo HEAD unreadable (no git checkout?) — SHA half unchecked")
    if not drift:
        c.note(f"live tree matches recorded release "
               f"(digest {live_digest[:12]}…, mode={mode})")
        return c
    reason = (env.get("GOAT_SHA_GATE_OVERRIDE") or "").strip()
    if reason:
        log_path = env.get("GOAT_SHA_GATE_OVERRIDE_LOG") or os.path.join(
            run_dir if run_dir and os.path.isdir(run_dir) else live_dir,
            "sha_gate_overrides.jsonl")
        record = {
            "at": datetime.now(timezone(timedelta(hours=1))).isoformat(),
            "reason": reason, "mode": mode, "drift": drift,
            "recorded": recorded, "live_digest": live_digest,
            "repo_head": head,
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True) + "\n")
        c.warn("DRIFT overridden with audited reason "
               f"{reason!r}; override KPI={override_kpi(log_path)} "
               f"({log_path}); drift: " + "; ".join(drift))
        return c
    if mode == "refuse":
        for d in drift:
            c.fail(f"immutable-release drift: {d} — sync live to the "
                   "recorded release, record a new release, or override "
                   "with GOAT_SHA_GATE_OVERRIDE='<reason>' (audited)")
    else:
        for d in drift:
            c.warn(f"immutable-release drift (warn-first, run continues): {d} "
                   "— sync/record a release, or set GOAT_SHA_GATE=refuse "
                   "to make this refuse the run")
    return c


def record_release(repo_dir, live_dir):
    """Write release_sha.json into the live dir: repo HEAD + live
    manifest digest. Explicit operator action only (--record-release-sha).
    Refuses when live and repo manifest digests differ: recording then
    would bless a drifted live tree against a stale HEAD (17 Dec 2026)."""
    live_digest = manifest_digest(live_dir, repo_dir)
    repo_digest = manifest_digest(repo_dir, repo_dir)
    if live_digest != repo_digest:
        raise ValueError(
            "refusing to record release: live manifest digest "
            f"{live_digest[:12]}... != repo digest "
            f"{repo_digest[:12]}... -- sync live from the repo (or "
            "pull the checkout) until check (b) passes, then record")
    record = {
        "sha": _repo_head(repo_dir),
        "manifest_digest": live_digest,
        "recorded_at": datetime.now(timezone(timedelta(hours=1))).isoformat(),
    }
    path = os.path.join(live_dir, "release_sha.json")
    # Exclusive temp in the live folder plus replace: a planted symlink
    # or hardlink at release_sha.json is replaced itself, never followed
    # or truncated through (lane 4458 hole 7).
    fd, tmp_path = tempfile.mkstemp(dir=live_dir, prefix=".release_sha.",
                                    suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return path, record


def check_booking_gate_manifest(repo_dir, live_dir, run_dir=None):
    """(j) booking gate modules named in manifest and present."""
    c = Check("(j) booking-gate manifest (slip_gate present)")
    try:
        manifest = load_json(os.path.join(
            repo_dir, "gate_modules_manifest.json"))
        names = set(manifest.get("modules", [])) | set(
            manifest.get("import_closure", []))
    except (OSError, ValueError) as e:
        c.fail(f"cannot load manifest: {e}; booking refused")
        return c
    for name in BOOKING_GATE_MODULES:
        if name not in names:
            c.fail(f"{name} absent from gate_modules_manifest.json "
                   "-- booking refused until it is named and synced")
        for label, d in (("repo", repo_dir), ("live", live_dir)):
            if d and not os.path.isfile(os.path.join(d, name)):
                c.fail(f"{label} dir missing {name} -- booking refused")
    if run_dir and os.path.isdir(run_dir):
        synced = [n for n in BOOKING_GATE_MODULES if os.path.isfile(
            os.path.join(run_dir, n))]
        # A run folder with SOME gate modules but no slip_gate is the
        # 15 Dec shape; a wholly unsynced folder defers to sync.
        if synced and "slip_gate.py" not in synced:
            c.fail("run folder synced without slip_gate.py -- "
                   "booking refused; re-run sync_run_folder.py")
    if c.status == "PASS":
        c.note("slip_gate.py and booking gate modules named in "
               "manifest and present")
    return c


def check_run_folder_manifest(repo_dir, live_dir, run_dir=None):
    """(k) a partially synced run folder holds the full manifest set
    at live hashes; wholly unsynced defers to the sync step."""
    c = Check("(k) run-folder manifest completeness")
    if not run_dir or not os.path.isdir(run_dir):
        c.skip("no run folder yet -- completeness deferred until sync")
        return c
    try:
        names = _manifest_names(repo_dir)
    except (OSError, ValueError) as e:
        c.fail(f"cannot load manifest: {e}")
        return c
    present = [n for n in names
               if os.path.isfile(os.path.join(run_dir, n))]
    if not present:
        c.skip("run folder unsynced (no manifest files yet) -- "
               "completeness deferred until sync_run_folder.py")
        return c
    for name in names:
        dst = os.path.join(run_dir, name)
        src = os.path.join(live_dir, name)
        if not os.path.isfile(dst):
            c.fail(f"run folder missing {name} -- re-run "
                   "sync_run_folder.py before acquisition (a missing "
                   "module fail-opens silently downstream)")
        elif os.path.isfile(src) and sha256_file(src) != sha256_file(dst):
            c.fail(f"run folder copy of {name} differs from live -- "
                   "re-run sync_run_folder.py before acquisition")
    if c.status == "PASS":
        c.note(f"all {len(names)} manifest files present in run "
               "folder at live hashes")
    return c


def check_temp_guard():
    """(l) temp space: GOAT TMPDIR room is a FAIL, a filling system
    temp is a WARN alert before 80% (19 Dec 2026). Read-only: cleanup
    of own stale dirs is temp_guard.py --cleanup, never preflight."""
    c = Check("(l) temp space guard")
    try:
        import temp_guard
    except ImportError:
        c.skip("temp_guard.py not beside preflight yet -- sync first")
        return c
    verdict = temp_guard.preflight_verdict()
    for note in verdict["notes"]:
        c.note(note)
    if verdict["status"] == "FAIL":
        c.fail("GOAT TMPDIR short of room -- heavy jobs must not start")
    elif verdict["status"] == "WARN":
        c.warn("system temp filling -- alert before 80%, GOAT runs "
               "from its own TMPDIR")
    return c


def run_all(run_dir=None, live_dir=None, repo_dir=None, with_suite=False,
            env=None):
    repo_dir = repo_dir or HERE
    live_dir = live_dir or HERE
    checks = [
        check_template_config(repo_dir, live_dir),
        check_drift(repo_dir, live_dir),
        check_early_pass(run_dir),
        check_imports(run_dir, live_dir),
        check_share_code_literals(repo_dir, live_dir),
        check_release_sha(repo_dir, live_dir, run_dir, env=env),
        check_determinism(repo_dir, live_dir),
        check_hypothesis_registry(repo_dir, live_dir),
        check_booking_gate_manifest(repo_dir, live_dir, run_dir),
        check_run_folder_manifest(repo_dir, live_dir, run_dir),
        check_temp_guard(),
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
    p.add_argument("--sha-gate", choices=("warn", "refuse", "off"),
                   help="immutable-release SHA gate mode (default warn: "
                        "drift warns, run continues; refuse: drift FAILs)")
    p.add_argument("--override-reason",
                   help="audited override reason for SHA-gate drift "
                        "(appended to sha_gate_overrides.jsonl, KPI-counted)")
    p.add_argument("--record-release-sha", action="store_true",
                   help="record the current repo HEAD + live manifest "
                        "digest as the immutable release, then exit")
    args = p.parse_args(argv)
    if args.record_release_sha:
        try:
            path, record = record_release(args.repo_dir, args.live_dir)
        except ValueError as e:
            print(f"record-release refused: {e}", file=sys.stderr)
            return 1
        print(f"recorded immutable release in {path}: {record}")
        return 0
    env = dict(os.environ)
    if args.sha_gate:
        env["GOAT_SHA_GATE"] = args.sha_gate
    if args.override_reason:
        env["GOAT_SHA_GATE_OVERRIDE"] = args.override_reason
    checks = run_all(args.run_dir, args.live_dir, args.repo_dir,
                     with_suite=args.with_suite, env=env)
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
    warned = [c.name for c in checks if c.status == "WARN"]
    print(f"PREFLIGHT: PASS ({len(checks)} checks"
          + (f"; WARN: {', '.join(warned)}" if warned else "")
          + (f"; skipped: {', '.join(skipped)}" if skipped else "") + ")")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
