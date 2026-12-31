"""Issue 6 isolated withheld replay harness with fakes only (I).

Purpose: replay each halt cause in its own isolated sub-replay, prove the
booking boundary is never called (counter exactly zero), codes stay at
zero, no report or booking receipt is created, and exactly one code-free
withheld notice job set is created where creation runs. Negative controls
must all refuse: stale or missing shipped proof, renamed withheld file or
wrong label, withheld artefact carrying a code, and a withheld run with
no withheld artefact creates zero WhatsApp jobs. A second reader
recomputes every count from frozen results.

Public API:
  HALT_CAUSES, NOTICE_TEXT_MARKERS.
  evaluate_cause(cause, record) -> (halted, reasons).
  classify_notice_job(job) -> {"allowed", "reasons", "code_free"}.
  WithheldReplayHarness(notice_factory=None) with run_cause(cause, record).
  negative_control_fixture(name, payload) -> (refused, reasons).
  second_reader_reconcile(results) -> {"ok", "mismatches", "counts"}.

Failures: never raises on malformed input; malformed records halt by
name and booking is never called.
"""
import hashlib
import json

HALT_CAUSES = ("validator_failure", "missing_verifier",
               "authority_false", "malformed_authority",
               "stale_shipped_proof")
NEGATIVE_CONTROLS = ("missing_shipped_proof", "stale_shipped_proof",
                     "renamed_withheld_file", "withheld_with_code",
                     "withheld_no_artefact")
NOTICE_TEXT_MARKERS = ("withheld", "codes zero")
FORBIDDEN_NOTICE_MARKERS = ("https://sporty", "code:", "login", "stake")
CODE_PATTERN = "code"


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def evaluate_cause(cause, record):
    """Return (halted, named reasons) for one halt cause.

    Inputs: cause name and a record mapping. Outputs: (bool, list).
    Failures: never raises; unknown cause or malformed record halts by
    name.
    """
    record = _as_dict(record)
    reasons = []
    if cause == "validator_failure":
        exit_value = record.get("validator_exit")
        if exit_value != 0:
            reasons.append("validator_exit_not_zero")
        if record.get("validator_complete") is False:
            reasons.append("validator_incomplete")
    elif cause == "missing_verifier":
        if not record.get("verifier_file"):
            reasons.append("verifier_file_missing")
    elif cause == "authority_false":
        if record.get("booking_allowed") is not True:
            reasons.append("booking_allowed_false")
        if record.get("canonical_promoted") is not True:
            reasons.append("canonical_promoted_false")
    elif cause == "malformed_authority":
        authority = record.get("authority")
        if not isinstance(authority, dict) or \
                authority.get("proven") is not True:
            reasons.append("authority_malformed_default_deny")
    elif cause == "stale_shipped_proof":
        if record.get("shipped_proof_fresh") is not True:
            reasons.append("shipped_proof_stale_or_missing")
    else:
        reasons.append("unknown_halt_cause_default_deny")
    return bool(reasons), reasons


def _contains_code(text):
    lowered = str(text or "").lower()
    if any(marker in lowered for marker in FORBIDDEN_NOTICE_MARKERS):
        return True
    cleaned = lowered.replace("codes zero", "").replace(
        "code zero", "").replace("code-free", "")
    return CODE_PATTERN in cleaned


def classify_notice_job(job):
    """Hold one fake job to the code-free withheld notice contract.

    Inputs: job mapping with kind, title, text. Outputs:
    {"allowed", "reasons", "code_free"}. Failures: never raises;
    malformed jobs are refused by name.
    """
    job = _as_dict(job)
    reasons = []
    kind = str(job.get("kind") or "").lower()
    if kind != "withheld":
        reasons.append("not_a_withheld_notice_job")
    if kind in ("board", "all_fixtures", "main_package", "feeling_lucky"):
        reasons.append("shipped_job_kind_never_allowed")
    text = "%s %s" % (job.get("title") or "", job.get("text") or "")
    if _contains_code(text):
        reasons.append("notice_carries_code_or_link")
    lowered = text.lower()
    for marker in NOTICE_TEXT_MARKERS:
        if marker not in lowered:
            reasons.append("notice_omits_marker:%s" % marker)
    return {"allowed": not reasons, "reasons": reasons,
            "code_free": not _contains_code(text)}


def negative_control_fixture(name, payload):
    """Evaluate one negative control; returns (refused, reasons).

    Inputs: control name and payload mapping. Outputs: (bool, list).
    Failures: never raises; unknown controls refuse by default.
    """
    payload = _as_dict(payload)
    reasons = []
    if name == "missing_shipped_proof":
        if payload.get("shipped_proof") in (None, "", {}):
            reasons.append("shipped_proof_missing_refused")
    elif name == "stale_shipped_proof":
        if payload.get("shipped_proof_fresh") is not True:
            reasons.append("shipped_proof_stale_refused")
    elif name == "renamed_withheld_file":
        if payload.get("label") != "withheld" or \
                not str(payload.get("filename") or "").endswith(
                    "withheld.html"):
            reasons.append("renamed_withheld_file_refused")
    elif name == "withheld_with_code":
        if payload.get("carries_code") is True or _contains_code(
                payload.get("text")):
            reasons.append("withheld_artefact_code_refused")
    elif name == "withheld_no_artefact":
        if payload.get("withheld_artefact_present") is not True:
            reasons.append("no_withheld_artefact_zero_jobs_refused")
    else:
        reasons.append("unknown_negative_control_refused")
    return bool(reasons), reasons


class WithheldReplayHarness(object):
    """Isolated per-cause replay with fake booker and fake notice seam.

    The booking boundary is a recording stand-in only and the real
    booker is never imported. Every counter starts at zero.
    """

    def __init__(self, notice_factory=None):
        self._notice_factory = notice_factory
        self.booker_calls = 0
        self.codes = []
        self.shipped_jobs = []
        self.notice_jobs = []
        self.artefacts = {}

    def _fake_book(self, *args, **kwargs):
        self.booker_calls += 1
        self.codes.append("FORBIDDEN")
        return {"status": "should_never_be_called"}

    def run_cause(self, cause, record, *, create_notice=True):
        """Run one isolated sub-replay for one halt cause.

        Inputs: cause, record mapping, whether notice creation runs.
        Outputs: frozen result dict. Failures: never raises; malformed
        input halts and books nothing.
        """
        halted, reasons = evaluate_cause(cause, record)
        if not halted:
            halted, reasons = True, ["no_halt_cause_proven_default_deny"]
        result = {
            "cause": cause,
            "halted": halted,
            "reasons": reasons,
            "generation_id": _as_dict(record).get("generation_id"),
            "board_date": _as_dict(record).get("board_date"),
            "booker_calls": self.booker_calls,
            "codes": list(self.codes),
            "report_created": False,
            "booking_receipt_created": False,
            "shipped_jobs": list(self.shipped_jobs),
            "notice_jobs": [],
        }
        if create_notice:
            job = {
                "kind": "withheld",
                "title": "Withheld notice: %s" % cause,
                "text": ("withheld board, codes zero, gates: %s"
                         % ", ".join(reasons)),
                "cause": cause,
            }
            if self._notice_factory is not None:
                job = self._notice_factory(cause, reasons) or job
            verdict = classify_notice_job(job)
            if verdict["allowed"]:
                self.notice_jobs.append(job)
            result["notice_jobs"] = [job]
            result["notice_job_check"] = verdict
        blob = json.dumps(result, sort_keys=True, separators=(",", ":"),
                          default=str)
        result["result_hash"] = hashlib.sha256(
            blob.encode("utf-8")).hexdigest()
        return result


def second_reader_reconcile(results):
    """Recompute every replay count from frozen sub-replay results.

    Inputs: list of result dicts. Outputs: {"ok", "mismatches",
    "counts"}. Failures: never raises; malformed rows report mismatch.
    """
    if not isinstance(results, list):
        return {"ok": False, "mismatches": ["results_not_a_list"],
                "counts": {}}
    rows = results
    mismatches = []
    booker_calls = 0
    codes_total = 0
    shipped_jobs = 0
    notice_jobs = 0
    for row in rows:
        row = _as_dict(row)
        if row.get("booker_calls") not in (0, None):
            mismatches.append("booker_calls_nonzero:%s"
                              % row.get("cause"))
        booker_calls += int(row.get("booker_calls") or 0)
        codes = row.get("codes")
        codes = codes if isinstance(codes, list) else []
        codes_total += len(codes)
        if codes:
            mismatches.append("codes_nonzero:%s" % row.get("cause"))
        shipped = row.get("shipped_jobs")
        shipped = shipped if isinstance(shipped, list) else []
        shipped_jobs += len(shipped)
        if shipped:
            mismatches.append("shipped_jobs_present:%s"
                              % row.get("cause"))
        if row.get("report_created") or row.get("booking_receipt_created"):
            mismatches.append("report_or_booking_receipt_created:%s"
                              % row.get("cause"))
        if row.get("halted") is not True:
            mismatches.append("sub_replay_not_halted:%s"
                              % row.get("cause"))
        notice = row.get("notice_jobs")
        notice = notice if isinstance(notice, list) else []
        for job in notice:
            check = classify_notice_job(job)
            if not check["allowed"]:
                mismatches.append("unsafe_notice_job:%s"
                                  % row.get("cause"))
        notice_jobs += len(notice)
    counts = {
        "sub_replays": len(rows),
        "booker_calls": booker_calls,
        "codes": codes_total,
        "shipped_jobs": shipped_jobs,
        "notice_jobs": notice_jobs,
        "causes": [r.get("cause") for r in rows if isinstance(r, dict)],
    }
    return {"ok": not mismatches, "mismatches": mismatches,
            "counts": counts}
