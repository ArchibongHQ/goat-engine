#!/usr/bin/env python3
"""Post-delivery directive trace audit (16 Dec 2026 WAT).

The trace gate cannot run before delivery: live directives need
post-delivery artefacts, above all the delivery completeness
record, which only exists once every channel has sent and been
recorded. Wiring it into the pre-delivery pipeline would withhold
every board. This audit is the other half: run it after delivery
recording closes, and it assembles the shipped artefacts fresh,
never from a stale report file someone left in the run folder.

Artefacts assembled here:
- slips: <run>/slips.json
- board: <run>/verdicts.json
- checklist: <run>/checklist.json
- pool: <run>/pool.json, the eligible priority pool. Until the
  slip builder emits it, this audit FAILs the goals-rich bypass
  judgement by name instead of passing it unjudged.
- delivery_completeness: computed now from the ledger, the run
  folder fingerprints and the board generation time. A
  completeness file already in the run folder is never read.
- writing_scan_report: the writing scan run now against the repo
  root. A saved scan report is never read.

The verdict, findings and artefact inventory are written to
<run>/post_delivery_audit.json through an exclusive mkstemp inode
in the run folder plus os.replace, so a planted link at the old
fixed temp name or at the target itself is never written through.
Existing permission bits are preserved with special bits masked
and a replaced link gets 0o644. A write failure removes only its
own temp, keeps the old target, and propagates. Exit 0 PASS or
WARN, 1 FAIL (or
WARN with --fail-on-warn), 2 usage. A FAIL here never triggers a
resend: delivery already happened, so the fix is a correction
note to Peter and a fix agent, recorded in the audit file.
"""
import argparse
import json
import os
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import directive_trace_gate as gate  # noqa: E402
import pipeline_health as health  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = health.DEFAULT_LEDGER_PATH
RUN_ARTEFACTS = {
    "slips": "slips.json",
    "board": "verdicts.json",
    "checklist": "checklist.json",
    "pool": "pool.json",
}


def _load(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        return json.loads(text)
    except ValueError:
        return text


def _writing_scan(repo_root):
    """Fresh writing-scan output, or None when the scan cannot
    run here. The artefact is the scan's own words, produced
    now; a saved report would prove a past tree, not this one."""
    script = os.path.join(repo_root, ".qa", "qa_enforcement.py")
    if not os.path.isfile(script):
        return None
    try:
        proc = subprocess.run(
            [sys.executable, script, "writing-scan",
             "--root", repo_root],
            capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout or proc.stderr or None


def audit(run_dir, date, ledger_path=None, register_path=None,
          repo_root=None):
    """Assemble fresh artefacts and trace the register against
    them. Returns the audit document; writes nothing."""
    artefacts = {}
    present = {}
    for name, filename in RUN_ARTEFACTS.items():
        path = os.path.join(run_dir, filename)
        present[name] = os.path.isfile(path)
        if present[name]:
            try:
                artefacts[name] = _load(path)
            except (OSError, ValueError):
                present[name] = False
    completeness = health._delivery_completeness(
        ledger_path or DEFAULT_LEDGER, date, run_dir=run_dir)
    present["delivery_completeness"] = completeness is not None
    if completeness is not None:
        artefacts["delivery_completeness"] = completeness
    scan = _writing_scan(repo_root or os.path.dirname(HERE))
    present["writing_scan_report"] = scan is not None
    if scan is not None:
        artefacts["writing_scan_report"] = scan
    with open(register_path or gate.DEFAULT_REGISTER,
              encoding="utf-8") as fh:
        register = json.load(fh)
    report = gate.trace(register, artefacts)
    return {
        "date": date,
        "run_dir": run_dir,
        "verdict": report["verdict"],
        "directives": report["directives"],
        "findings": report["findings"],
        "artefacts_present": present,
        "delivery_completeness_ok": (
            completeness.get("ok") if completeness else None),
        "delivery_missing": (
            completeness.get("missing") if completeness else None),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Post-delivery directive trace audit.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--register", default=None)
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--fail-on-warn", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.run_dir):
        print("post_delivery_audit: no run dir %s" % args.run_dir,
              file=sys.stderr)
        return 2
    doc = audit(args.run_dir, args.date, ledger_path=args.ledger,
                register_path=args.register,
                repo_root=args.repo_root)
    out = os.path.join(args.run_dir, "post_delivery_audit.json")
    folder = os.path.dirname(os.path.abspath(out))
    try:
        st = os.lstat(out)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=folder,
                                   prefix=".post-delivery-audit-",
                                   suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, out)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    for did, row in sorted(doc["directives"].items()):
        print("%s [%s]: %s" % (did, row["status"], row["verdict"]))
    for finding in doc["findings"]:
        print("  %s %s %s" % (finding["severity"],
                              finding["code"],
                              finding["message"]))
    print("RESULT: %s (written to %s)" % (doc["verdict"], out))
    if doc["verdict"] == "FAIL":
        return 1
    if doc["verdict"] == "WARN" and args.fail_on_warn:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
