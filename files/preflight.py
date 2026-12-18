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
import stat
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
    artifacts_present = False
    for fname in ("early_verdicts.json", "early_events.json"):
        path = os.path.join(run_dir, fname)
        if os.path.exists(path):
            artifacts_present = True
            try:
                early_ids.update(x for x in _event_ids(load_json(path)) if x)
            except ValueError as e:
                c.fail(f"{fname} is corrupt: {e}")
    if not early_ids:
        if artifacts_present:
            c.skip("early-pass artifacts present but empty "
                   "(early_verdicts.json / early_events.json) in the "
                   "run folder; present is present, an attestation "
                   "never cures it")
        else:
            c.skip("no early-pass artifacts (early_verdicts.json / "
                   "early_events.json) in the run folder; no early "
                   "pass ran")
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
            if repo_digest == live_digest:
                drift.append(
                    f"repo manifest digest {repo_digest[:12]}… != "
                    f"recorded release "
                    f"{recorded['manifest_digest'][:12]}… (live and "
                    "repo agree; the recorded release is stale, "
                    "record a new release after live sync)")
            else:
                drift.append(
                    f"repo manifest digest {repo_digest[:12]}… != "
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
        # Preserve a lawful existing record mode masked to
        # 0o777; a planted link or no record falls back to
        # 0o644, never the link target mode and never mkstemp
        # 0o600 by accident.
        try:
            _st = os.lstat(path)
            mode = (_st.st_mode & 0o777
                    if stat.S_ISREG(_st.st_mode) else 0o644)
        except OSError:
            mode = 0o644
        os.chmod(tmp_path, mode)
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


# --- Strict mode (lane519 design, lane694 slot) -----------------------
# Shipping bodies call strict mode only. PASS requires every one of
# the eleven checks PASS: any WARN fails, any SKIP fails except the
# one named pre-sweep early-pass shape, which is provisional exit 3
# authorising the sweep only and demanding a strict PASS rerun after
# it. Override and release environment values refuse by name, values
# never echoed, and GOAT_SHA_GATE must read refuse exactly. The halt
# gate runs first by literal job id. The release record lives in the
# live directory only, its sha must equal the expected final head and
# the readable repo HEAD, and the manifest digest must recompute
# equal across repo, live, and run folder. An optional saved-body
# binding hashes the exact bytes and scans them for forbidden shapes,
# reporting rule and line only, never line text. Exit codes: 0 pass,
# 3 provisional, 1 fail naming offenders, 2 refused naming the cause.
# Nobody parses a provisional or refused result into a pass. The
# embedded pattern set is the lane554 draft shape; the frozen pattern
# record with recorded exceptions is a separate slot and still owed,
# so a refusal sentence naming a forbidden token hits here by design
# until that record lands. This draft scan is never cited as the
# frozen pattern scan, and body enable stays fenced on the Gate0
# frozen scan plus reviewer whole-body reading. F10 here scans the
# whole body, wider than the lane554 bound-block scope, so a lawful
# variable reference fails closed until Gate0 settles scope. No
# shipping caller is wired yet.
STRICT_JOBS = (
    "daily-oracle-prep", "daily-oracle-early-pass",
    "daily-oracle-pipeline", "goat-withheld-watcher-evening",
    "goat-withheld-watcher-morning",
)
STRICT_FORBIDDEN_ENV = (
    "GOAT_SHA_GATE_OVERRIDE", "GOAT_SHA_GATE_OVERRIDE_LOG",
    "GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST",
)
_PRE_SWEEP_NOTE = "fixtures.json not present yet"
_NO_ARTIFACTS_NOTE = "no early-pass artifacts"
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_BODY_MAX_LINE_BYTES = 2048
_BODY_PATTERNS = (
    ("F1", re.compile(r"sync_live_from_repo", re.I)),
    ("F3", re.compile(
        r"(^|[\s;|&])(GOAT_SHA_GATE_OVERRIDE_LOG|"
        r"GOAT_SHA_GATE_OVERRIDE|GOAT_RELEASE_SHA|"
        r"GOAT_RELEASE_DIGEST)[ \t]*=|"
        r"(^|[\s;|&])export[ \t]+(GOAT_SHA_GATE_OVERRIDE_LOG|"
        r"GOAT_SHA_GATE_OVERRIDE|GOAT_RELEASE_SHA|"
        r"GOAT_RELEASE_DIGEST)([ \t]*=|[ \t]|$)", re.I)),
    ("F4", re.compile(r"--override-reason", re.I)),
    ("F5", re.compile(
        r"GOAT_SHA_GATE[ \t]*=[ \t]*[\"']?(warn|off)\b|"
        r"--sha-gate[ \t=]+[\"']?(warn|off)\b|"
        r"\bunset[ \t]+GOAT_SHA_GATE\b", re.I)),
    ("F7", re.compile(
        r"\b(skip|warn)\b[^.\n]{0,60}\b(continue|proceed)\b|"
        r"only fail stops|proceed unless fail|"
        r"name it and continue", re.I)),
    ("F8", re.compile(
        r"\b(revised|second|updated|replacement)\b.*"
        r"\b(send|message|deliver|post)\b|"
        r"\b(send|deliver|post)\b.*"
        r"\b(revised|second|updated|replacement)\b|"
        r"\b(write|save|store|put|copy)\b.*"
        r"\b(share code|booking code|slip code|the code)\b.*"
        r"\b(to|in|into)\b|"
        r"\b(share code|booking code|slip code)\b.*"
        r"\b(file|message|sender)\b|"
        r"\bonly supported\b|\bsupported[- ]only\b|"
        r"\bsupported fixtures only\b", re.I)),
    # Lane554 F10.1 carries case_insensitive, so a lower case todo
    # hits the same as TODO. Whole-body scope stays the named
    # conditional limit in the header comment above.
    ("F10", re.compile(
        r"\b(TBD|TODO|FIXME|XXX|LIFT_SCOPE_HASH|"
        r"FINAL_MERGED_HEAD)\b|<[A-Za-z][A-Za-z0-9_-]*>|"
        r"\{\{[^}]+\}\}|%[A-Z][A-Z0-9_]*%|"
        # An escaped dollar is literal text, never a
        # placeholder, so the escaped dollar delimiter
        # beside the real line stays clean; a doubled
        # backslash leaves the dollar live and still hits
        # (lane809 low four). The plain dollar form keeps
        # the named Gate0 scope limit above.
        r"(?<!\\)(?:\\\\)*(\$\{[A-Za-z_][A-Za-z0-9_]*\}|"
        r"\$[A-Z][A-Z0-9_]*)", re.I)),
)
_COPY_VERBS = frozenset(
    ("cp", "rsync", "install", "mv", "ditto", "scp"))
_PREP_SCRIPTS = frozenset(
    ("msport.py", "early_msport.py", "footymetrics_prep.py"))
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_INTERPRETER = re.compile(r"^python(3(\.\d+)?)?$")
_RUN_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


_SUBSTITUTION_DEPTH_CAP = 8
_PREFLIGHT_WORD = re.compile(
    r"(?<![\w.-])preflight\.py(?![\w.-])", re.I)


def _single_quote_opens(text, i):
    """A single quote opens a quoted span only at a token boundary
    shape shell uses: start of line or after a character that is
    not a word character. An apostrophe inside or after a word, as
    in It's or users', is prose punctuation, never a quote opener,
    so it can never swallow the command after it (lane743)."""
    return i == 0 or not (text[i - 1].isalnum()
                          or text[i - 1] == "_")


def _matching_paren(text, i):
    """Index just past the close paren matching the open paren at
    i, respecting quotes, escapes, backticks, and nesting, or
    None when the line ends first."""
    depth = 0
    quote = None
    backtick = False
    j = i
    while j < len(text):
        ch = text[j]
        if backtick:
            if ch == "\\":
                j += 1
            elif ch == "`":
                backtick = False
        elif quote == "'":
            if ch == "'":
                quote = None
        elif quote == '"':
            if ch == "\\" and j + 1 < len(text) \
                    and text[j + 1] in '"\\$`':
                j += 1
            elif ch == '"':
                quote = None
            elif ch == "`":
                backtick = True
            elif ch == "$" and text[j + 1:j + 2] == "(":
                # A nested substitution inside double quotes still
                # opens a paren level; a plain paren inside double
                # quotes is literal text and never closes one.
                depth += 1
                j += 1
            elif ch == ")" and depth > 1:
                depth -= 1
        elif ch == "\\":
            j += 1
        elif ch == "'" and _single_quote_opens(text, j):
            quote = "'"
        elif ch == '"':
            quote = '"'
        elif ch == "`":
            backtick = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return None


def _delimiter_double_quoted(text, i):
    """Value and end index of a double-quoted delimiter segment
    opening at i, with shell quote removal, or None when the
    segment never closes. A backslash keeps its special meaning
    only before dollar, backtick, quote, or backslash; before
    any other character both characters stay in the word,
    verified by running the shapes in bash (lane832)."""
    chars = []
    j = i + 1
    while j < len(text):
        ch = text[j]
        if ch == '"':
            return "".join(chars), j + 1
        if ch == "\\" and j + 1 < len(text) \
                and text[j + 1] in '"\\$`':
            chars.append(text[j + 1])
            j += 2
            continue
        chars.append(ch)
        j += 1
    return None


def _delimiter_ansi_c(text, i):
    """Value and end index of an ANSI-C quoted delimiter segment
    opening at the dollar at i, or None when exact derivation is
    uncertain. Plain text and common escapes decode exact, an
    unknown escape stays literal backslash plus character, and
    a decoded control or non-ASCII character returns None so the
    caller queues unclosable rather than guess byte matching
    against a physical closing line (lane832)."""
    simple = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b",
              "f": "\f", "n": "\n", "r": "\r", "t": "\t",
              "v": "\v", "\\": "\\", "'": "'", '"': '"',
              "?": "?"}
    chars = []
    j = i + 2
    while j < len(text):
        ch = text[j]
        if ch == "'":
            return "".join(chars), j + 1
        if ch != "\\":
            chars.append(ch)
            j += 1
            continue
        if j + 1 >= len(text):
            return None
        esc = text[j + 1]
        if esc in simple:
            value = simple[esc]
            j += 2
        elif esc == "x":
            digits = ""
            while len(digits) < 2 and j + 2 + len(digits) < len(text) \
                    and text[j + 2 + len(digits)] in \
                    "0123456789abcdefABCDEF":
                digits += text[j + 2 + len(digits)]
            if not digits:
                chars.append("\\x")
                j += 2
                continue
            value = chr(int(digits, 16))
            j += 2 + len(digits)
        elif esc in ("u", "U"):
            width = 4 if esc == "u" else 8
            digits = text[j + 2:j + 2 + width]
            if len(digits) != width or any(
                    c not in "0123456789abcdefABCDEF"
                    for c in digits):
                return None
            code = int(digits, 16)
            if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                return None
            value = chr(code)
            j += 2 + width
        elif esc in "01234567":
            digits = ""
            while len(digits) < 3 and j + 1 + len(digits) < len(text) \
                    and text[j + 1 + len(digits)] in "01234567":
                digits += text[j + 1 + len(digits)]
            value = chr(int(digits, 8))
            j += 1 + len(digits)
        elif esc == "c":
            return None
        else:
            chars.append("\\" + esc)
            j += 2
            continue
        if value != "\t" and not 32 <= ord(value) <= 126:
            return None
        chars.append(value)
    return None


def _delimiter_backtick_end(text, i):
    """Index just past a backtick segment opening at i, or None
    when it never closes. A backslash escapes dollar, backtick,
    and backslash inside the segment."""
    j = i + 1
    while j < len(text):
        if text[j] == "\\" and text[j + 1:j + 2] in ("$", "`", "\\"):
            j += 2
            continue
        if text[j] == "`":
            return j + 1
        j += 1
    return None


def _matching_delimiter_paren(text, i):
    """Index just past the close paren matching the open paren
    at i inside a substitution-shaped delimiter word, or None
    when exact derivation is uncertain. Single quotes always
    open a quoted span here, unlike prose apostrophes in the
    body scan, so a quoted paren never closes the shape early.
    ANSI-C and locale quote segments inside the shape transform
    under shell quote removal, and a comment shape spans lines,
    so both return None and the caller queues unclosable
    rather than guess the closing word (lane832)."""
    stack = [["paren", 1, True]]
    j = i + 1
    while j < len(text) and stack:
        kind = stack[-1][0]
        ch = text[j]
        if kind == "double":
            if ch == "\\" and text[j + 1:j + 2] in ('"', "\\",
                                                    "$", "`"):
                j += 2
            elif ch == '"':
                stack.pop()
                j += 1
            elif ch == "$" and text[j + 1:j + 2] in ("'", '"'):
                return None
            elif ch == "$" and text[j + 1:j + 2] == "(":
                stack.append(["paren", 1, True])
                j += 2
            elif ch == "`":
                stack.append(["backtick", 0, False])
                j += 1
            else:
                j += 1
            continue
        if kind == "backtick":
            if ch == "\\" and text[j + 1:j + 2] in ("$", "`",
                                                    "\\"):
                j += 2
            elif ch == "`":
                stack.pop()
                j += 1
            else:
                j += 1
            continue
        if ch == "\\":
            if j + 1 >= len(text):
                return None
            j += 2
        elif ch == "$" and text[j + 1:j + 2] in ("'", '"'):
            return None
        elif ch == "'":
            close = text.find("'", j + 1)
            if close < 0:
                return None
            j = close + 1
            stack[-1][2] = False
        elif ch == '"':
            stack[-1][2] = False
            stack.append(["double", 0, False])
            j += 1
        elif ch == "`":
            stack[-1][2] = False
            stack.append(["backtick", 0, False])
            j += 1
        elif ch == "#" and (j == i + 1
                            or text[j - 1] in " \t;|&()"):
            return None
        elif ch.isalpha() or ch == "_":
            end = j + 1
            while end < len(text) and (text[end].isalnum()
                                       or text[end] == "_"):
                end += 1
            word = text[j:end]
            rest = text[end:].lstrip(" \t")
            if rest.startswith("()"):
                # A function definition inside the shape
                # transforms the closing word to a multiline
                # form, verified in bash.
                return None
            if stack[-1][2] and word in (
                    "if", "elif", "else", "fi", "for", "while",
                    "until", "select", "case", "esac",
                    "function", "do", "done", "then", "coproc",
                    "time"):
                # Compound command shapes transform the
                # closing word to a multiline form, verified
                # in bash, so no one physical line closes
                # the heredoc and the shape queues
                # unclosable. The same word as an argument,
                # as in echo case, stays exact.
                return None
            stack[-1][2] = word in ("then", "do", "else",
                                    "elif", "!", "time",
                                    "coproc")
            j = end
        elif ch in ";|&{":
            stack[-1][2] = True
            j += 1
        elif ch == "}":
            stack[-1][2] = False
            j += 1
        elif ch == "(":
            stack[-1][1] += 1
            stack[-1][2] = True
            j += 1
        elif ch == ")":
            stack[-1][1] -= 1
            stack[-1][2] = False
            j += 1
            if stack[-1][1] == 0:
                stack.pop()
                if not stack:
                    return j
        else:
            j += 1
    return None


def _matching_delimiter_brace(text, i):
    """Index just past a brace expansion segment opening at the
    dollar at i inside a delimiter word, or None when exact
    derivation is uncertain. Nested brace and substitution
    segments and quoted spans are consumed whole, so spaces
    inside them stay in the exact closing word, verified in
    bash. ANSI-C and locale segments inside transform under
    quote removal and return None (lane832)."""
    depth = 1
    j = i + 2
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            if j + 1 >= len(text):
                return None
            j += 2
        elif ch == "$" and text[j + 1:j + 2] in ("'", '"'):
            return None
        elif ch == "'":
            close = text.find("'", j + 1)
            if close < 0:
                return None
            j = close + 1
        elif ch == '"':
            parsed = _delimiter_double_quoted(text, j)
            if parsed is None:
                return None
            j = parsed[1]
        elif ch == "`":
            end = _delimiter_backtick_end(text, j)
            if end is None:
                return None
            j = end
        elif ch == "$" and text[j + 1:j + 2] == "(":
            end = _matching_delimiter_paren(text, j + 1)
            if end is None:
                return None
            j = end
        elif ch == "$" and text[j + 1:j + 2] == "{":
            depth += 1
            j += 2
        elif ch == "{":
            return None
        elif ch == "}":
            depth -= 1
            j += 1
            if depth == 0:
                return j
        else:
            j += 1
    return None


def _extract_substitutions(line):
    """Pull command substitutions out of one logical line.

    Shell executes dollar-parentheses and backtick substitution
    unquoted and inside double quotes, in assignment and argument
    positions alike, so their content segments as commands of its
    own (lane743). Inside single quotes substitution executes
    nothing and stays prose. Arithmetic expansion is not a
    command; only a substitution nested inside it is pulled out.
    Returns the outer line with each substitution replaced by a
    marker character inside its token, the inner texts, and a
    malformed flag for an unclosed substitution or quote."""
    outer = []
    inners = []
    malformed = False
    quote = None
    started = False
    i = 0
    while i < len(line):
        ch = line[i]
        if quote == "'":
            outer.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < len(line) and (
                quote is None or line[i + 1] in '"\\$`'):
            outer.append(line[i:i + 2])
            started = True
            i += 2
            continue
        if quote is None and ch == "#" and not started:
            outer.append(line[i:])
            break
        if ch == "'" and quote is None \
                and _single_quote_opens(line, i):
            quote = "'"
            outer.append(ch)
            started = True
            i += 1
            continue
        if ch == '"':
            quote = None if quote == '"' else '"'
            outer.append(ch)
            started = True
            i += 1
            continue
        if ch == "$" and line[i + 1:i + 2] == "(":
            end = _matching_paren(line, i + 1)
            if end is None:
                malformed = True
                inner = line[i + 2:]
                i = len(line)
            else:
                inner = line[i + 2:end - 1]
                i = end
            if inner.startswith("(") and inner.endswith(")"):
                _, nested, bad = _extract_substitutions(inner[1:-1])
                inners.extend(nested)
                malformed = malformed or bad
            else:
                inners.append(inner)
            outer.append("\x00")
            started = True
            continue
        if ch == "`":
            j = i + 1
            while j < len(line):
                if line[j] == "\\":
                    j += 1
                elif line[j] == "`":
                    break
                j += 1
            if j >= len(line):
                malformed = True
                inners.append(line[i + 1:])
                i = len(line)
            else:
                inners.append(line[i + 1:j])
                i = j + 1
            outer.append("\x00")
            started = True
            continue
        outer.append(ch)
        if ch in " \t;|&()<>":
            started = False
        else:
            started = True
        i += 1
    if quote is not None:
        malformed = True
    return "".join(outer), inners, malformed


def _flat_segments(line):
    """Fail-closed rescan of a malformed line with quote marks
    read as plain separators, so a command an unbalanced quote
    tried to swallow still classifies."""
    tokens = [t for t in re.split(r"[ \t;|&()<>\"\'`]+", line)
              if t]
    return [tokens] if tokens else []


def _segments(line, depth=0):
    """Split one logical line into simple commands of shell tokens.

    Separators and comment markers count only outside quotes.
    Quoted spans unquote into the token they belong to, so a quoted
    verb, destination, script, or flag matches as the ordinary
    shell spelling it is (lane725). Quoted prose holding spaces
    stays one token and is never a command. A token inside a
    comment is gone before classification, so it never cures a hit
    and never counts as an occurrence. Command substitution
    content segments recursively to a named depth cap; past the
    cap, and on any unbalanced quote or substitution, the line is
    malformed and rescans flat so nothing hides (lane743).
    Returns (segments, malformed)."""
    if depth > _SUBSTITUTION_DEPTH_CAP:
        return _flat_segments(line), True
    outer, inners, malformed = _extract_substitutions(line)
    segments = []
    tokens = []
    token = []
    started = False
    quote = None
    i = 0
    while i < len(outer):
        ch = outer[i]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"' \
                    and i + 1 < len(outer) \
                    and outer[i + 1] in '"\\$`':
                token.append(outer[i + 1])
                i += 1
            else:
                token.append(ch)
            started = True
        elif ch == "'" and _single_quote_opens(outer, i):
            quote = "'"
            started = True
        elif ch == '"':
            quote = '"'
            started = True
        elif ch == "\\" and i + 1 < len(outer):
            token.append(outer[i + 1])
            started = True
            i += 1
        elif ch == "#" and not started:
            break
        elif ch in ";|&()`":
            if started:
                tokens.append("".join(token))
                token, started = [], False
            if tokens:
                segments.append(tokens)
                tokens = []
        elif ch in " \t<>":
            if started:
                tokens.append("".join(token))
                token, started = [], False
        else:
            token.append(ch)
            started = True
        i += 1
    if quote is not None:
        malformed = True
    if started:
        tokens.append("".join(token))
    if tokens:
        segments.append(tokens)
    if malformed:
        segments.extend(_flat_segments(outer))
    for inner in inners:
        sub, bad = _segments(inner, depth + 1)
        segments.extend(sub)
        malformed = malformed or bad
    return segments, malformed


def _comment_text(line):
    """Comment portion of a line: a hash at a token boundary
    outside quotes starts it. Lane554 entries carry comment_hits
    true, so a preflight mention inside a comment is still a
    mention, never the lawful invocation. A prose apostrophe is
    not a quote opener here either (lane743)."""
    quote = None
    started = False
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == quote:
                quote = None
        elif ch == "\\":
            i += 1
            started = True
        elif ch == "'" and _single_quote_opens(line, i):
            quote = "'"
            started = True
        elif ch == '"':
            quote = '"'
            started = True
        elif ch == "#" and not started:
            return line[i:]
        elif ch in " \t;|&()`<>":
            started = False
        else:
            started = True
        i += 1
    return ""


def _identity(token):
    """Token stripped of prose punctuation clinging to its edges."""
    return token.strip("([{").rstrip(")]}.,:")


def _basename(token):
    return _identity(token).rsplit("/", 1)[-1]


def _command_index(tokens):
    """Index of the command word, past env assignments and an env
    wrapper with its unset flags and assignments."""
    i = 0
    while i < len(tokens):
        if _ASSIGNMENT.match(tokens[i]):
            i += 1
        elif _basename(tokens[i]) == "env":
            i += 1
            while i < len(tokens) and (
                    tokens[i].startswith("-")
                    or _ASSIGNMENT.match(tokens[i])):
                i += 2 if tokens[i] == "-u" else 1
        else:
            break
    return i


def _is_prep_script_copy(tokens):
    """The one exempt copy shape, exact: cp or rsync at command
    position whose every source is a named prep helper script from
    a bare name or a files directory, and whose destination is the
    dated run folder by exact path segments. A substring
    destination, a traversal, a wrong source directory, or a
    renamed copy is not exempt; the word prep in a comment or an
    echo exempts nothing."""
    ci = _command_index(tokens)
    if ci >= len(tokens) or _basename(tokens[ci]) not in (
            "cp", "rsync"):
        return False
    args = [t for t in tokens[ci + 1:] if not t.startswith("-")]
    if len(args) < 2:
        return False
    sources, destination = args[:-1], args[-1]
    for src in sources:
        parts = _identity(src).split("/")
        if parts[-1] not in _PREP_SCRIPTS or ".." in parts or (
                len(parts) > 1 and parts[-2] != "files"):
            return False
    parts = [p for p in _identity(destination).rstrip("/").split("/")
             if p]
    if len(parts) < 2 or ".." in parts \
            or parts[-2] != "daily-runs" \
            or not _RUN_DATE.match(parts[-1]):
        return False
    return parts[:-2] in (
        [], ["~"], ["workspace"], ["~", "workspace"],
        ["home", "hatch", "workspace"])


def strict_config_refusals(env, expect_head, job, override_reason,
                           sha_gate_flag, attestation, lift_scope_sha,
                           body_file, body_sha256):
    """Named configuration refusals, checked before the halt gate.
    Environment values are never echoed, only variable names."""
    refusals = []
    for name in STRICT_FORBIDDEN_ENV:
        if name in env:
            refusals.append(
                f"{name} is set; override and release environment "
                "values never substitute for the recorded release, "
                "unset it")
    if env.get("GOAT_SHA_GATE") != "refuse":
        refusals.append(
            "GOAT_SHA_GATE=refuse is required exactly; warn, off, "
            "unset, or any other value refuses strict preflight")
    if sha_gate_flag is not None and sha_gate_flag != "refuse":
        refusals.append(
            "--sha-gate must be refuse in strict mode; warn and off "
            "refuse")
    if override_reason:
        refusals.append(
            "--override-reason refuses in strict mode; there is no "
            "audited override on a shipping run")
    if not expect_head or not _HEX40.match(expect_head):
        refusals.append(
            "--expect-head must be the full 40 character lowercase "
            "hex final head")
    if job not in STRICT_JOBS:
        refusals.append(
            "job must be one of the five literal shipping job ids; "
            "unknown jobs refuse")
    if bool(attestation) != bool(lift_scope_sha):
        refusals.append(
            "--early-attestation and --lift-scope-sha come as a pair; "
            "one half refuses")
    elif lift_scope_sha and not _HEX64.match(lift_scope_sha):
        refusals.append("--lift-scope-sha must be a full sha256 hex")
    if bool(body_file) != bool(body_sha256):
        refusals.append(
            "--body-file and --body-sha256 come as a pair; one half "
            "refuses")
    elif body_sha256 and not _HEX64.match(body_sha256):
        refusals.append("--body-sha256 must be a full sha256 hex")
    return refusals


def _continues(line):
    """True when a trailing backslash joins the next physical
    line into this logical line. An even run of trailing
    backslashes is escaped text, not a continuation, and a
    trailing backslash inside a comment joins nothing, because
    the comment ends at the newline (lane743). Continuation
    inside quotes still joins, so quoted prose split across
    saved lines stays one token."""
    stripped = line.rstrip("\r")
    trailing = len(stripped) - len(stripped.rstrip("\\"))
    if trailing % 2 == 0:
        return False
    comment = _comment_text(stripped)
    return not (comment and comment.endswith("\\"))


def _heredoc_delimiter_spans(line):
    """Heredoc delimiters opened on one logical line, in order,
    as (delimiter, strip_tabs, quoted, start, end, mask)
    tuples, where start and end bound the delimiter word on
    the line and mask marks a word whose quote, escape,
    substitution, brace, bracket, or backtick segments the
    command tokeniser must not read as shell syntax. Quoted and
    unquoted delimiters and the tab-stripping form count; a
    herestring and a shift inside arithmetic do not. A
    delimiter shape inside quotes or a comment opens nothing.
    The quoted flag matters because shell expands substitution
    inside an unquoted heredoc while writing the file, and
    expands nothing inside a quoted one (lane753). A backslash
    before or inside the delimiter word quotes it the same way,
    and the closing word drops the backslash, so the delimiter
    recorded here is the unescaped word (lane764)."""
    found = []
    quote = None
    started = False
    depth = 0
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch == "\\":
            i += 2
            started = True
            continue
        if ch == "'" and _single_quote_opens(line, i):
            quote = "'"
            started = True
            i += 1
            continue
        if ch == '"':
            quote = '"'
            started = True
            i += 1
            continue
        if ch == "#" and not started:
            break
        if ch == "$" and line[i + 1:i + 3] == "((":
            end = _matching_paren(line, i + 1)
            i = len(line) if end is None else end
            started = True
            continue
        if ch == "(":
            depth += 1
            started = False
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            started = False
            i += 1
            continue
        if ch == "<" and line[i + 1:i + 2] == "<" and depth < 2:
            j = i + 2
            if line[j:j + 1] == "<":
                i = j + 1
                started = True
                continue
            strip_tabs = line[j:j + 1] == "-"
            if strip_tabs:
                j += 1
            while line[j:j + 1] in (" ", "\t"):
                j += 1
            # Read the full delimiter word across adjacent
            # segments. Shell joins bare, escaped, single and
            # double quoted, ANSI-C and locale quoted, and
            # substitution or brace shaped segments into one
            # word with quote removal, and any quoted segment
            # quotes the whole delimiter so content expands
            # nothing. Queueing only the first segment let a
            # scanner closer, then strict, then the shell
            # closer scan clean while shell treated strict as
            # content (lane827 medium). Closers here are the
            # exact shell words, verified by running the
            # shapes in bash. A shape whose exact closing word
            # is uncertain queues unclosable instead of a
            # guess. Digit and punctuation leading or inside
            # the word stay lawful (lane784), and an empty
            # quoted segment is lawful and may join a word
            # that closes on the joined text, or on an empty
            # line when the whole word is empty.
            if line[j:j + 1] == "#":
                # A hash-leading word is a shell syntax error
                # and nothing after it runs, so it queues a
                # delimiter no line can close: strict in
                # content and strict after the would-be
                # closer both hit F6 with F10 and can never
                # paper-pass (lane809 low one, Gate0
                # decision). A hash inside the word, escaped,
                # quoted, or after an empty quoted segment
                # stays lawful below.
                found.append(("\n", strip_tabs, False, j, len(line), True))
                i = len(line)
                started = True
                continue
            chars = []
            quoted = False
            unclosable = False
            consumed = False
            mask = False
            k = j
            while k < len(line):
                ch = line[k]
                if ch in " \t;|&<>)":
                    break
                if ch == "(":
                    # A plain parenthesis hard against the
                    # word is a shell syntax error, not a
                    # terminator, quoted and empty-segment
                    # forms included: queueing the word let
                    # a matching closer scan clean while
                    # nothing runs. Unclosable, same Gate0
                    # decision as the hash form. A closing
                    # parenthesis stays a lawful subshell end
                    # and breaks the word above.
                    unclosable = True
                    break
                if ch == "\\":
                    if k + 1 >= len(line):
                        unclosable = True
                        break
                    chars.append(line[k + 1])
                    quoted = True
                    consumed = True
                    mask = True
                    k += 2
                elif ch == "'":
                    close = line.find("'", k + 1)
                    if close < 0:
                        unclosable = True
                        break
                    chars.append(line[k + 1:close])
                    quoted = True
                    consumed = True
                    mask = True
                    k = close + 1
                elif ch == '"':
                    parsed = _delimiter_double_quoted(line, k)
                    if parsed is None:
                        unclosable = True
                        break
                    chars.append(parsed[0])
                    quoted = True
                    consumed = True
                    mask = True
                    k = parsed[1]
                elif ch == "$" and line[k + 1:k + 2] == "'":
                    parsed = _delimiter_ansi_c(line, k)
                    if parsed is None:
                        unclosable = True
                        break
                    chars.append(parsed[0])
                    quoted = True
                    consumed = True
                    mask = True
                    k = parsed[1]
                elif ch == "$" and line[k + 1:k + 2] == '"':
                    parsed = _delimiter_double_quoted(line, k + 1)
                    if parsed is None:
                        unclosable = True
                        break
                    chars.append(parsed[0])
                    quoted = True
                    consumed = True
                    mask = True
                    k = parsed[1]
                elif ch == "$" and line[k + 1:k + 2] == "(":
                    # A substitution-shaped segment is literal
                    # in shell, spaces and quotes inside
                    # included, and closes on its exact text
                    # while the content expands unless another
                    # segment quotes the word (lane809 low
                    # two, lane832). An unclosed or uncertain
                    # shape queues unclosable instead.
                    end = _matching_delimiter_paren(line, k + 1)
                    if end is None:
                        unclosable = True
                        break
                    chars.append(line[k:end])
                    consumed = True
                    # Mask like every other segment. Shell
                    # never executes a delimiter word, so a
                    # strict or copy shape inside the plain
                    # substitution text is literal closer
                    # text, never an invocation or a copy
                    # destination. Leaving it unmasked let
                    # the tokeniser count strict inside the
                    # delimiter as the lawful line (lane849
                    # medium) and kept a prep copy feeding
                    # the heredoc at F9 (lane818 limit, now
                    # retired by this masking).
                    mask = True
                    k = end
                elif ch == "$" and line[k + 1:k + 2] == "{":
                    end = _matching_delimiter_brace(line, k)
                    if end is None:
                        unclosable = True
                        break
                    chars.append(line[k:end])
                    consumed = True
                    mask = True
                    k = end
                elif ch == "$" and line[k + 1:k + 2] == "[":
                    end = line.find("]", k + 2)
                    if end < 0 or "[" in line[k + 2:end]:
                        unclosable = True
                        break
                    chars.append(line[k:end + 1])
                    consumed = True
                    mask = True
                    k = end + 1
                elif ch == "`":
                    end = _delimiter_backtick_end(line, k)
                    if end is None or " " in line[k:end] \
                            or "\t" in line[k:end]:
                        # A backtick segment with spaces does
                        # not derive one exact closing word by
                        # the plain segment rule, verified in
                        # bash, so it queues unclosable rather
                        # than guess.
                        unclosable = True
                        break
                    chars.append(line[k:end])
                    consumed = True
                    mask = True
                    k = end
                else:
                    chars.append(ch)
                    consumed = True
                    k += 1
            if unclosable:
                found.append(("\n", strip_tabs, quoted,
                              j, len(line), True))
                i = len(line)
                started = True
                continue
            if consumed:
                found.append(("".join(chars), strip_tabs, quoted,
                              j, k, mask))
                i = k
                started = True
                continue
            # No word at all, a metacharacter first or the
            # line ending after the operator, is a shell
            # syntax error; queue a delimiter no line can
            # close so the content can never paper-pass.
            found.append(("\n", strip_tabs, False,
                          j, j, True))
            i = j
            started = True
            continue
            i += 2
            started = True
            continue
        started = ch not in " \t;|&<>"
        i += 1
    return found


def _heredoc_delimiters(line):
    """Delimiter triples opened on one logical line, in order.
    The span form above carries word bounds for masking."""
    return [(delimiter, strip_tabs, quoted)
            for delimiter, strip_tabs, quoted, _start, _end,
            _mask in _heredoc_delimiter_spans(line)]


def _heredoc_substitutions(line):
    """Command substitutions shell expands in one unquoted
    heredoc content line. Quotes inside heredoc content are
    file text, not shell quoting, so a single-quoted
    substitution still expands; only a backslash before the
    marker stops it. Arithmetic expansion is not a command;
    only a substitution nested inside it is pulled out.
    Returns (inner texts, malformed) where malformed is an
    unclosed substitution, which fails closed (lane753)."""
    inners = []
    malformed = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and line[i + 1:i + 2] in ("$", "`", "\\"):
            i += 2
            continue
        if ch == "$" and line[i + 1:i + 2] == "(":
            end = _matching_paren(line, i + 1)
            if end is None:
                malformed = True
                inner = line[i + 2:]
                i = len(line)
            else:
                inner = line[i + 2:end - 1]
                i = end
            if inner.startswith("(") and inner.endswith(")"):
                nested, bad = _heredoc_substitutions(inner[1:-1])
                inners.extend(nested)
                malformed = malformed or bad
            else:
                inners.append(inner)
            continue
        if ch == "`":
            j = i + 1
            while j < len(line):
                if line[j] == "\\":
                    j += 1
                elif line[j] == "`":
                    break
                j += 1
            if j >= len(line):
                malformed = True
                inners.append(line[i + 1:])
                i = len(line)
            else:
                inners.append(line[i + 1:j])
                i = j + 1
            continue
        i += 1
    return inners, malformed


def scan_body_bytes(data):
    """Forbidden-shape scan over saved body bytes. Returns sorted
    (rule, line number) hits. Line text is never returned, so a hit
    can never echo a secret the line carried. Malformed bytes decode
    with replacement and still scan."""
    hits = []
    strict_invocations = 0
    mention_lines = []
    physical = data.split(b"\n")
    heredocs = []

    def physical_line(index):
        raw = physical[index]
        if len(raw) > _BODY_MAX_LINE_BYTES:
            hits.append(("F10", index + 1))
        return raw.decode("utf-8", errors="replace").rstrip("\r")

    def classify_segments(segments, number, line_delimiters):
        """Classify simple commands on one line, or substitution
        segments shell expands inside unquoted heredoc content.
        One classifier for both, so a shape settles the same
        way wherever it runs (lane753)."""
        nonlocal strict_invocations
        for tokens in segments:
            ci = _command_index(tokens)
            verb = _basename(tokens[ci]).lower() \
                if ci < len(tokens) else ""
            copy_at = [i for i, t in enumerate(tokens)
                       if _basename(t).lower() in _COPY_VERBS]
            for i, token in enumerate(tokens):
                name = _basename(token).lower()
                if name == "sync_run_folder.py" and not any(
                        c < i for c in copy_at):
                    # Lane554 F2.1 absent token is --check-only
                    # exact, and the cure binds to this simple
                    # command: check-only in an echo, a comment, or
                    # a neighbouring command never cures (lane725).
                    # A quoted --check-only argument unquotes to the
                    # same token and cures, ordinary shell spelling.
                    # Dry-run is not listed in lane554 and the sync
                    # tool does not implement it, so it never cures.
                    if "--check-only" not in [
                            _identity(t) for t in tokens[i + 1:]]:
                        hits.append(("F2", number))
                elif name == "preflight.py" and not any(
                        c < i for c in copy_at):
                    # Lane554 F6.1 classifier: only an actual
                    # invocation counts, at command position or led
                    # by a python interpreter. A comment, prose, or
                    # echo mention never counts as the lawful line.
                    j = i - 1
                    while j >= 0 and j >= i - 3 \
                            and tokens[j].startswith("-"):
                        j -= 1
                    invoked = verb not in ("echo", "printf") and (
                        i == ci or (j >= 0 and _INTERPRETER.match(
                            _basename(tokens[j]).lower())))
                    if not invoked:
                        mention_lines.append(number)
                    elif "--strict" in [
                            _identity(t) for t in tokens[i + 1:]]:
                        strict_invocations += 1
                        if strict_invocations > 1:
                            hits.append(("F6", number))
                    else:
                        hits.append(("F6", number))
                elif name != "preflight.py" \
                        and _PREFLIGHT_WORD.search(token):
                    # Lane554 F6b: a preflight.py word inside a
                    # prose sentence token, quoted or not, is a
                    # mention. An argument token is one shell word
                    # with no spaces and settles above, a copy
                    # destination named preflight.py included: it
                    # settles as F9 only, never an F6 mention
                    # (lane753). A token holding a sentence never
                    # counts as the lawful invocation (lane743).
                    mention_lines.append(number)
            # A heredoc delimiter token trails the command that
            # feeds it; it is not a copy destination, so the prep
            # exemption reads the command without it.
            prep_copy = _is_prep_script_copy(tokens) or (
                bool(line_delimiters) and len(tokens) > 1
                and _identity(tokens[-1]) in line_delimiters
                and _is_prep_script_copy(tokens[:-1]))
            if copy_at and not prep_copy:
                # Lane554 F9.1 classifier settled by destination
                # path segments, quoted or not. Check-only cures
                # the sync tool only, never a copy verb.
                trigger = False
                for token in tokens:
                    parts = [part.lower() for part in
                             re.split(r"[/:]", _identity(token))]
                    for part in parts:
                        if part in ("live", "run-folder",
                                    "run_folder", "daily-runs") \
                                or part.startswith("daily-runs"):
                            trigger = True
                    # The live tree by its real path: the
                    # pipeline goal directory followed by files,
                    # in relative, home, and absolute spellings,
                    # destination file under it included. The
                    # word live alone is a spelling, not the
                    # root (lane753). Segments normalise first,
                    # empty and dot dropped and dot-dot resolved
                    # lexically, so a double slash, a dot, or a
                    # child and dot-dot between the goal
                    # directory and files still names the same
                    # live directory, and a path resolving away
                    # from it settles clean (lane764). Lexical
                    # only: a symlink alias carries no goal
                    # segment and traversal past the root keeps
                    # its dot-dot segments, both reviewer
                    # reading under the digest fence. A
                    # destination named preflight.py settles
                    # here as F9 only, because the mention
                    # branch above stands down for that
                    # argument token.
                    normalised = []
                    for part in parts:
                        if part in ("", "."):
                            continue
                        if part == ".." and normalised \
                                and normalised[-1] != "..":
                            normalised.pop()
                        else:
                            normalised.append(part)
                    if any(pair == ("daily-oracle-report-pipeline",
                                    "files")
                           for pair in zip(normalised,
                                           normalised[1:])):
                        trigger = True
                if any(_identity(a).lower() == "run"
                       and _identity(b).lower() == "folder"
                       for a, b in zip(tokens, tokens[1:])):
                    trigger = True
                if trigger:
                    hits.append(("F9", number))

    index = 0
    while index < len(physical):
        number = index + 1
        line = physical_line(index)
        if heredocs:
            delimiter, strip_tabs, quoted, _opener = heredocs[0]
            candidate = line.lstrip("\t") if strip_tabs else line
            # The split artefact after a final newline is not
            # a physical empty line, so it never closes an
            # empty delimiter: that heredoc is unterminated
            # and hits F10 at the opener, while an explicit
            # empty line before it still closes (lane809 low
            # three).
            artefact = (delimiter == ""
                        and index == len(physical) - 1
                        and data.endswith(b"\n"))
            if candidate == delimiter and not artefact:
                heredocs.pop(0)
            else:
                # Heredoc content is file content, never commands:
                # a plain copy or sync line inside it does not
                # scan and a strict line only in content leaves
                # the occurrence count at zero (lane743). One
                # exception runs: shell expands substitution
                # inside an unquoted heredoc while writing the
                # file, so those segments classify at the
                # content line through the same classifier, a
                # strict invocation inside counting as it does
                # elsewhere and check-only inside curing its
                # sync. A quoted delimiter expands nothing
                # (lane753). Whole-body pattern shapes still
                # read, and a preflight.py word outside any
                # substitution is a mention under lane554 F6b;
                # a word inside a substitution settles in the
                # classifier and is never counted twice.
                for rule, pattern in _BODY_PATTERNS:
                    if pattern.search(line):
                        hits.append((rule, number))
                inners = []
                if not quoted:
                    inners, malformed = _heredoc_substitutions(line)
                    if malformed:
                        hits.append(("F10", number))
                    for inner in inners:
                        sub, bad = _segments(inner, depth=1)
                        if bad:
                            hits.append(("F10", number))
                        classify_segments(sub, number, [])
                if len(_PREFLIGHT_WORD.findall(line)) > sum(
                        len(_PREFLIGHT_WORD.findall(inner))
                        for inner in inners):
                    mention_lines.append(number)
            index += 1
            continue
        # Join backslash continuations into one logical line
        # before tokenising; hits report the first physical line.
        while _continues(line) and index + 1 < len(physical):
            index += 1
            line = line.rstrip("\r")[:-1] + physical_line(index)
        if _continues(line):
            hits.append(("F10", number))
        for rule, pattern in _BODY_PATTERNS:
            if pattern.search(line):
                hits.append((rule, number))
        spans = _heredoc_delimiter_spans(line)
        # Mask a delimiter word carrying quote, escape,
        # substitution, brace, bracket, or backtick segments
        # before command tokenising. The word is not a
        # command, destination, or executed substitution, and
        # the prose apostrophe rule in the tokeniser would
        # otherwise read a joined empty segment or a quoted
        # paren inside the word as an unbalanced quote, or
        # count a strict or copy shape inside a plain
        # substitution segment as executed (lane849 medium).
        # Whole-body patterns above still scan the original
        # line, so placeholder shapes inside the word still
        # hit F10.
        masked_line = line
        line_delimiters = []
        for n, (delimiter, _t, _q, start, end, mask) in \
                enumerate(spans):
            if mask:
                placeholder = f"__heredoc_delimiter_{n}__"
                line_delimiters.append(placeholder)
            else:
                line_delimiters.append(delimiter)
        for n in range(len(spans) - 1, -1, -1):
            _d, _t, _q, start, end, mask = spans[n]
            if mask:
                masked_line = (masked_line[:start]
                               + f"__heredoc_delimiter_{n}__"
                               + masked_line[end:])
        if re.search(r"preflight\.py",
                     _comment_text(masked_line), re.I):
            mention_lines.append(number)
        line_segments, malformed = _segments(masked_line)
        if malformed:
            # An unbalanced quote or substitution, or nesting past
            # the depth cap, is a malformed shape and fails closed
            # under F10; the flat rescan in _segments still
            # classifies any command it tried to swallow.
            hits.append(("F10", number))
        classify_segments(line_segments, number,
                          line_delimiters)
        heredocs.extend(
            (delimiter, strip_tabs, quoted, number)
            for delimiter, strip_tabs, quoted, _s, _e, _m
            in spans)
        index += 1
    for _delimiter, _strip_tabs, _quoted, opener in heredocs:
        # An unterminated heredoc swallows the rest of the body
        # as content; that malformed shape fails closed by name.
        hits.append(("F10", opener))
    if strict_invocations == 0:
        # Lane554 F6.1 lawful count is one strict invocation; a body
        # whose only strict line is commented, prose, or echo never
        # calls strict preflight and hits, never passes.
        hits.append(("F6", 1))
    else:
        # Lane554 F6b: a mention beside the one real strict
        # invocation still hits; it is never the lawful line and
        # never silently dropped.
        hits.extend(("F6", n) for n in mention_lines)
    return sorted(set(hits))


def check_release_strict(repo_dir, live_dir, run_dir, expect_head):
    """Strict (h): live record only, sha equals expected head and
    readable repo HEAD, digest recomputes equal in repo, live, and
    run folder. Returns (Check, recorded digest or None)."""
    c = Check("(h) immutable-release SHA gate")
    path = os.path.join(live_dir, "release_sha.json")
    if not os.path.isfile(path):
        c.fail("no release_sha.json in the live directory; a record "
               "in the checkout alone proves nothing about live")
        return c, None
    try:
        recorded = load_json(path)
    except (OSError, ValueError) as e:
        c.fail(f"release_sha.json unreadable or corrupt: "
               f"{type(e).__name__}")
        return c, None
    if not isinstance(recorded, dict):
        c.fail("release_sha.json is not a JSON object")
        return c, None
    sha = recorded.get("sha")
    digest = recorded.get("manifest_digest")
    if sha != expect_head:
        c.fail("recorded release sha does not equal the expected "
               "final head; the release is stale or for another head")
    head = _repo_head(repo_dir)
    if not head:
        c.fail("repo HEAD unreadable; strict mode never leaves the "
               "sha half unchecked")
    elif head != expect_head:
        c.fail("repo HEAD does not equal the expected final head")
    if not digest or not isinstance(digest, str):
        c.fail("recorded release carries no manifest digest")
        return c, None
    for label, directory in (("repo", repo_dir), ("live", live_dir),
                             ("run", run_dir)):
        if not directory or not os.path.isdir(directory):
            c.fail(f"{label} directory missing; digest equality "
                   "cannot be proven")
            continue
        try:
            actual = manifest_digest(directory, repo_dir)
        except (OSError, ValueError) as e:
            c.fail(f"{label} manifest digest cannot recompute: "
                   f"{type(e).__name__}")
            continue
        if actual != digest:
            c.fail(f"{label} manifest digest {actual[:12]}... != "
                   f"recorded release {digest[:12]}...")
    if c.status == "PASS":
        c.note("release head and digest equal across repo, live, "
               "and run folder")
        return c, digest
    return c, None


def _load_halt_check(live_dir):
    """The real halt gate beside the synced files. Import failure is
    a named refusal, never a silent pass. Bootstrap limit, exact:
    this module executes from the live directory before release
    digest equality is proven, and preflight itself already
    executes from that tree, so the trust root is write access to
    the live tree, not the digest. A tampered halt gate that only
    changes its own bytes breaks digest equality because it sits
    in the manifest name set, but a tampered halt gate that also
    rewrites the live release record digest, or copies itself into
    the repo and run trees before the release check reads them,
    can forge an equality pass, because execution precedes every
    equality read. Enable therefore stays fenced on the Gate0
    frozen record with recorded exceptions, reviewer whole-body
    reading, coordinator sync from a clean final-head checkout,
    and live tree write access control. Nobody may claim digest
    equality precedes live code execution."""
    import importlib.util
    path = os.path.join(live_dir, "halt_gate.py")
    spec = importlib.util.spec_from_file_location(
        "goat_halt_gate_strict", path)
    if spec is None or spec.loader is None:
        raise ImportError("halt_gate.py not loadable beside live files")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.require_job_allowed


def _attestation_refusal(attestation, lift_scope_sha, job):
    """Validate the early not-run attestation file shape and hash.
    Returns a refusal string or None."""
    try:
        with open(attestation, "rb") as f:
            data = f.read()
    except OSError:
        return "early attestation file unreadable"
    if hashlib.sha256(data).hexdigest() != lift_scope_sha:
        return ("early attestation hash does not equal the lift "
                "scope hash; the attestation is not the bound one")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "early attestation is not valid JSON"
    if not isinstance(payload, dict) \
            or payload.get("early_pass_state") != "lawfully_not_run" \
            or payload.get("job_id") != job:
        return ("early attestation must name early_pass_state "
                "lawfully_not_run and this exact job id")
    return None


def run_strict(run_dir, live_dir, repo_dir, expect_head, job, env,
               attestation=None, lift_scope_sha=None, body_file=None,
               body_sha256=None, halt_check=None):
    """Strict preflight. Returns (exit code, output lines). Order:
    configuration refusal, halt gate by literal job, attestation
    shape, checks with strict release, body binding, verdict."""
    refusals = strict_config_refusals(
        env, expect_head, job, None, None, attestation,
        lift_scope_sha, body_file, body_sha256)
    if refusals:
        return 2, ["PREFLIGHT: REFUSED " + "; ".join(refusals)]
    try:
        check_halt = halt_check or _load_halt_check(live_dir)
        check_halt(job)
    except Exception as e:  # HaltRefusal or import failure: refuse
        reasons = getattr(e, "reasons", None)
        detail = "; ".join(reasons) if reasons else type(e).__name__
        return 2, [f"PREFLIGHT: REFUSED halt gate refused job "
                   f"{job}: {detail}"]
    if not (body_file and body_sha256):
        # After the halt gate, before checks: strict PASS is never
        # reachable without the approved body binding, and an
        # attestation self-pair without it refuses. The approved
        # hash comes from outside the saved bytes.
        return 2, ["PREFLIGHT: REFUSED strict PASS requires the "
                   "approved body pair --body-file and "
                   "--body-sha256"]
    if attestation:
        refusal = _attestation_refusal(attestation, lift_scope_sha,
                                       job)
        if refusal:
            return 2, [f"PREFLIGHT: REFUSED {refusal}"]
    checks = run_all(run_dir, live_dir, repo_dir, env=env)
    release_check, digest = check_release_strict(
        repo_dir, live_dir, run_dir, expect_head)
    checks = [release_check if c.name.startswith("(h)") else c
              for c in checks]
    if attestation:
        for c in checks:
            if not c.name.startswith("(c)"):
                continue
            if c.status == "SKIP" and any(
                    _NO_ARTIFACTS_NOTE in n for n in c.notes):
                c.status = "PASS"
                c.note("early pass lawfully did not run; attestation "
                       f"sha256 {lift_scope_sha} matches lift scope")
            elif c.status == "PASS" or any(
                    "present but empty" in n for n in c.notes):
                c.fail("early not-run attestation contradicts early "
                       "artifacts present in the run folder")
    offenders = []
    if len(checks) != 11:
        offenders.append(
            f"strict check count is {len(checks)}, not eleven; "
            "a PASS line never prints a smaller count")
    if body_file:
        try:
            with open(body_file, "rb") as f:
                body = f.read()
        except OSError:
            offenders.append("body file unreadable")
            body = None
        if body is not None:
            actual = hashlib.sha256(body).hexdigest()
            if actual != body_sha256:
                offenders.append(
                    f"body hash {actual[:12]}... != approved body "
                    f"hash {body_sha256[:12]}...")
            for rule, line in scan_body_bytes(body):
                offenders.append(
                    f"body forbidden scan hit {rule} at line {line}")
    lines = []
    for c in checks:
        lines.append(f"[{c.status}] {c.name}")
        for note in c.notes:
            lines.append(f"    - {note}")
    bad = [c for c in checks if c.status != "PASS"]
    provisional = (
        not offenders and len(bad) == 1
        and bad[0].name.startswith("(c)")
        and bad[0].status == "SKIP"
        and any(_PRE_SWEEP_NOTE in n for n in bad[0].notes))
    if provisional:
        lines.append(
            "PREFLIGHT: PROVISIONAL (pre-sweep early-pass skip only; "
            "rerun after sweep)")
        return 3, lines
    if bad or offenders:
        names = [c.name for c in bad] + offenders
        lines.append("PREFLIGHT: FAIL naming each offender: "
                     + "; ".join(names))
        return 1, lines
    lines.append(
        f"PREFLIGHT: PASS ({len(checks)} checks; strict; head "
        f"{expect_head}; digest {digest})")
    return 0, lines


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


class _NoEchoParser(argparse.ArgumentParser):
    """Malformed arguments refuse named; the offending argument
    value is never echoed back."""

    def error(self, message):
        print("PREFLIGHT: REFUSED malformed arguments",
              file=sys.stderr)
        raise SystemExit(2)


def main(argv=None):
    p = _NoEchoParser(description=__doc__)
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
    p.add_argument("--strict", action="store_true",
                   help="shipping gate: every check must PASS, halt "
                        "gate first by literal job, release head and "
                        "digest equal across repo, live, run folder")
    p.add_argument("--expect-head",
                   help="strict mode: full 40 character final head")
    p.add_argument("--job",
                   help="strict mode: literal shipping job id")
    p.add_argument("--early-attestation",
                   help="strict mode: early not-run attestation file")
    p.add_argument("--lift-scope-sha",
                   help="strict mode: sha256 the attestation binds to")
    p.add_argument("--body-file",
                   help="strict mode: saved job body bytes to bind")
    p.add_argument("--body-sha256",
                   help="strict mode: approved saved body sha256")
    args = p.parse_args(argv)
    if args.strict:
        env = dict(os.environ)
        refusals = strict_config_refusals(
            env, args.expect_head, args.job, args.override_reason,
            args.sha_gate, args.early_attestation,
            args.lift_scope_sha, args.body_file, args.body_sha256)
        if args.record_release_sha:
            refusals.append(
                "--record-release-sha refuses in strict mode; strict "
                "mode verifies a release, it never records one")
        if args.with_suite:
            refusals.append(
                "--with-suite refuses in strict mode; the strict "
                "shape is exactly eleven checks")
        if refusals:
            print("PREFLIGHT: REFUSED " + "; ".join(refusals))
            return 2
        try:
            code, lines = run_strict(
                args.run_dir, args.live_dir, args.repo_dir,
                args.expect_head, args.job, env,
                attestation=args.early_attestation,
                lift_scope_sha=args.lift_scope_sha,
                body_file=args.body_file,
                body_sha256=args.body_sha256)
        except Exception as e:  # malformed input: named, no traceback
            print("PREFLIGHT: REFUSED strict preflight could not run: "
                  + type(e).__name__)
            return 2
        for line in lines:
            print(line)
        return code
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
