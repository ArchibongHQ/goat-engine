"""LLM reader — deterministic attachment of reader annotations.

The reader NEVER edits the deterministic verdict file. This module
reads the verdict file and the reader result file and writes a
separate sidecar (``reader_annotations_<date>.json``) that the
report builder merges. The verdict file is read-only here by
construction: this module opens it for reading only, and the
sidecar is the only file it writes.

The sidecar is NOT trusted input: a reader result file is
re-validated here (decision in the allowed set, haircut a strict
int in the ladder, reason a string, citations a list). An invalid
leg fails LOUDLY (ValueError — the CLI exits non-zero) instead of
being annotated silently. Duplicate eventIds in the reader file
are an error. Legs in the reader file but not in the verdicts are
skipped with a warning (they annotate nothing). A DOWNGRADE on a
leg whose recorded confidence is not a number is annotated with
display_confidence null and a warning.

Sidecar schema:
  {
    "reader_version": "goat-reader 1.0.0",
    "verdicts_file": "<path as given>",
    "reader_file": "<path as given>",
    "date": "2026-12-02",
    "annotations": {
      "sr:match:<digits>": {
        "decision": "KEEP" | "DOWNGRADE" | "VETO",
        "haircut": 0 | 5 | 10 | 15,
        "reason": "...",
        "citations": ["V1", ...],
        "label": "READER_VETO" | null,
        "display_confidence": <verdict confidence - haircut, or null>,
        "reader_status": "ok" | "grounding_failed" | ...,
        "slip": "<slip name>"
      }, ...
    },
    "warnings": ["..."],
    "summary": { ... same as the reader result summary ... }
  }

``display_confidence`` is the report layer's number: the verdict's
recorded confidence minus the reader's haircut, for DOWNGRADE legs
only. The deterministic combined score is never recomputed and the
verdict file's confidence is never overwritten. A VETO attaches the
READER_VETO label; the leg stays in every slip it was in.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from reader_constants import (
    DECISION_DOWNGRADE, DECISION_VETO, HAIRCUT_LADDER, READER_VERSION,
    READER_VETO_LABEL, VALID_DECISIONS,
)
from reader_evidence import load_json, verdict_list


def _atomic_write_json(path, obj):
    """Atomic write: mkstemp in the target dir (no predictable tmp
    name, no symlink following), fsync, then os.replace."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".attach_tmp_", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def attach_annotations(verdict_path, reader_path, out_path):
    """Build the annotations sidecar. Reads only; writes ``out_path``.

    Re-validates every reader leg (decision, haircut, reason,
    citations) and fails loudly on the first invalid one. Raises
    ValueError on a malformed reader file."""
    reader = load_json(reader_path, "reader result")
    verdicts = verdict_list(load_json(verdict_path, "verdicts"))
    confidence_by_id = {}
    for v in verdicts:
        if isinstance(v, dict) and v.get("eventId"):
            confidence_by_id[v["eventId"]] = v.get("confidence")

    legs = reader.get("legs")
    if not isinstance(legs, list):
        raise ValueError("reader file 'legs' is not a list")

    annotations = {}
    warnings = []
    for leg in legs:
        if not isinstance(leg, dict):
            raise ValueError("reader file leg is not an object")
        event_id = leg.get("eventId")
        if not event_id:
            raise ValueError("reader file leg has no eventId")
        if event_id in annotations:
            raise ValueError("duplicate eventId %r in reader file"
                             % event_id)
        decision = leg.get("decision")
        if decision not in VALID_DECISIONS:
            raise ValueError("leg %s: decision %r is not one of %s"
                             % (event_id, decision, list(VALID_DECISIONS)))
        haircut = leg.get("haircut", 0)
        if not _is_int(haircut) or haircut not in HAIRCUT_LADDER:
            raise ValueError("leg %s: haircut %r is not in the ladder %s"
                             % (event_id, haircut, list(HAIRCUT_LADDER)))
        if decision == DECISION_DOWNGRADE and haircut == 0:
            raise ValueError("leg %s: DOWNGRADE must carry a haircut"
                             % event_id)
        reason = leg.get("reason")
        if not isinstance(reason, str):
            raise ValueError("leg %s: reason is not a string" % event_id)
        citations = leg.get("citations", [])
        if not isinstance(citations, list) or not all(
                isinstance(c, str) for c in citations):
            raise ValueError("leg %s: citations is not a list of strings"
                             % event_id)
        if event_id not in confidence_by_id:
            warnings.append(
                "leg %s is in the reader file but not in the verdicts — "
                "not annotated" % event_id)
            continue
        recorded = confidence_by_id.get(event_id)
        display = None
        if decision == DECISION_DOWNGRADE and isinstance(recorded, (int, float)):
            display = max(0, recorded - haircut)
        elif decision == DECISION_DOWNGRADE:
            warnings.append(
                "leg %s: DOWNGRADE with no numeric recorded confidence — "
                "display_confidence is null" % event_id)
        annotations[event_id] = {
            "decision": decision,
            "haircut": haircut if decision == DECISION_DOWNGRADE else 0,
            "reason": reason,
            "citations": citations,
            "label": READER_VETO_LABEL if decision == DECISION_VETO else None,
            "display_confidence": display,
            "recorded_confidence": recorded,
            "reader_status": leg.get("reader_status"),
            "slip": leg.get("slip"),
        }

    sidecar = {
        "reader_version": READER_VERSION,
        "verdicts_file": verdict_path,
        "reader_file": reader_path,
        "date": reader.get("date"),
        "annotations": annotations,
        "warnings": warnings,
        "summary": reader.get("summary", {}),
    }
    _atomic_write_json(out_path, sidecar)
    return sidecar


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Attach reader annotations as a sidecar (never edits "
                    "the verdict file).")
    parser.add_argument("--verdicts", required=True,
                        help="verdicts file the reader read")
    parser.add_argument("--reader", required=True,
                        help="reader result file (reader_result_<date>.json)")
    parser.add_argument("--out", required=True,
                        help="annotations sidecar path")
    return vars(parser.parse_args(argv))


def main(argv=None):
    args = parse_args(argv)
    try:
        sidecar = attach_annotations(
            args["verdicts"], args["reader"], args["out"])
    except ValueError as exc:
        print("reader_attach: invalid reader file: %s" % exc,
              file=sys.stderr)
        return 2
    print("reader_attach: %d annotations written to %s "
          "(verdict file untouched)"
          % (len(sidecar["annotations"]), args["out"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
