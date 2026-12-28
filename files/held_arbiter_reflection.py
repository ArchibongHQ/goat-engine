"""Held Arbiter reflection wrapper, commits 1, 2, and 7.

Coordinator proof tool outside the gate manifest. No shipping caller may
import this module; a shipping import flips classification and stops the
slot. Commit 1 proves containment and binding: contained paths, an exact
hash-bound input inventory, a generation record that agrees with those
hashes, a pinned environment, a clean checkout at the expected head and
tree, and a transitive imported-module closure inside the repository
files folder or the standard library. Commit 2 adds assertions over the
held result: canonical hashes before held writes, after held writes, and
after the binding write; arithmetic set partitions by event identity;
named identity and label assertions; slips document cross-check against
repository categories with combined odds recomputed; nested code scan;
and a two-stage binding writer whose digest recomputes outside itself,
with a plain binding print. Commit 7 adds the reviewer limit behaviour
matrix, the import boundary recorder over denied booking, delivery,
journal, receipt, minting, Telegram, and WhatsApp surfaces, and the
degraded judge line in the binding print. Checker absence in held mode
is degraded deterministic fallback, never judge approval. Nothing here
books, delivers, mints, or writes outside held output.
"""

import argparse
import hashlib
import json
import math
import os
import re
import stat
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

BOUND_INPUTS = (
    "verdicts.json",
    "verdicts_pre_arbiter.json",
    "fixtures.json",
    "events.json",
    "enrichment_v2.json",
)
GENERATION_HASH_INPUTS = (
    "verdicts.json",
    "fixtures.json",
    "events.json",
    "enrichment_v2.json",
)
PINNED_MARKER = "HELD_ARBITER_PINNED"
_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TERM")


class HeldRefusal(Exception):
    """Named refusal before held writes. Field names the fault location."""

    def __init__(self, code, field):
        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field


def _sha256_file(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"bytes": size, "sha256": digest.hexdigest()}


def _hash_tree(root):
    """Hash every regular file under root without following symlinks."""
    root = Path(root)
    result = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(dirnames):
            if (Path(dirpath) / name).is_symlink():
                raise HeldRefusal(
                    "symlink_input", str((Path(dirpath) / name)
                                         .relative_to(root)))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            relative = str(path.relative_to(root))
            if path.is_symlink():
                raise HeldRefusal("symlink_input", relative)
            if not path.is_file():
                raise HeldRefusal("non_regular_input", relative)
            result[relative] = _sha256_file(path)
    return result


def _resolve_contained_paths(repo, held_input, held_output, canonical):
    """Realpath containment for the four folders, overlap refused."""
    named = {
        "repo": Path(repo),
        "held_input": Path(held_input),
        "held_output": Path(held_output),
        "canonical": Path(canonical),
    }
    resolved = {}
    for label, path in named.items():
        if path.is_symlink():
            raise HeldRefusal("symlink_escape", label)
        if not path.is_dir():
            raise HeldRefusal("missing_folder", label)
        resolved[label] = path.resolve()
    labels = list(resolved)
    for index, first in enumerate(labels):
        for second in labels[index + 1:]:
            a, b = resolved[first], resolved[second]
            if a == b or a in b.parents or b in a.parents:
                raise HeldRefusal("path_overlap", f"{first} and {second}")
            try:
                if os.path.samefile(a, b):
                    raise HeldRefusal("path_alias", f"{first} and {second}")
            except OSError:
                pass
    return resolved


def _inventory_exact_inputs(held_input, expected, generation_record):
    """Exact held input inventory, every name hash-bound, nothing ignored."""
    if generation_record not in expected:
        raise HeldRefusal("missing_generation_record", generation_record)
    for name in BOUND_INPUTS:
        if name not in expected:
            raise HeldRefusal("missing_input", name)
    actual = _hash_tree(Path(held_input))
    for name in sorted(actual):
        if name not in expected:
            raise HeldRefusal("extra_input", name)
    for name in sorted(expected):
        if name not in actual:
            code = ("missing_generation_record" if name == generation_record
                    else "missing_input")
            raise HeldRefusal(code, name)
        want = expected[name]
        got = actual[name]
        if got["bytes"] != want.get("bytes") or \
                got["sha256"] != want.get("sha256"):
            raise HeldRefusal("input_hash_mismatch", name)
    return actual


def _load_generation_proof(record_path, expected_generation, inventory):
    """Generation record proof against the bound input hashes."""
    record_path = Path(record_path)
    if record_path.is_symlink() or not record_path.is_file():
        raise HeldRefusal("missing_generation_record", record_path.name)
    try:
        record = json.loads(record_path.read_bytes())
    except (ValueError, UnicodeDecodeError):
        raise HeldRefusal("generation_record_unreadable", record_path.name)
    if not isinstance(record, dict):
        raise HeldRefusal("generation_record_unreadable", record_path.name)
    for field in ("generation", "board_date", "board_time", "hashes"):
        if field not in record:
            raise HeldRefusal("generation_field_missing", field)
    if record["generation"] != expected_generation:
        raise HeldRefusal("generation_mismatch", "generation")
    hashes = record["hashes"]
    if not isinstance(hashes, dict):
        raise HeldRefusal("generation_field_missing", "hashes")
    for name in GENERATION_HASH_INPUTS:
        if hashes.get(name) != inventory[name]["sha256"]:
            raise HeldRefusal("generation_hash_mismatch", name)
    return {
        "generation": record["generation"],
        "board_date": record["board_date"],
        "board_time": record["board_time"],
        "producing_head": record.get("producing_head"),
    }


def _pinned_reexec(argv, repo_files, scratch):
    """Re-exec once with a cleared allowlist environment before repo imports.

    Returns False when already pinned. Otherwise replaces this process and
    never returns. Environment names and non-secret values are fixed here:
    timezone Africa/Lagos, hash seed zero, bytecode writing off, Python path
    limited to the repository files folder.
    """
    if os.environ.get(PINNED_MARKER) == "1":
        return False
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    if any(scratch.iterdir()):
        raise HeldRefusal("scratch_not_empty", "held_output scratch")
    env = {name: os.environ[name] for name in _ENV_ALLOWLIST
           if name in os.environ}
    env.update({
        "TZ": "Africa/Lagos",
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(Path(repo_files).resolve()),
        PINNED_MARKER: "1",
    })
    try:
        previous_cwd = os.getcwd()
    except OSError:
        previous_cwd = None
    os.chdir(scratch)
    try:
        os.execve(sys.executable,
                  [sys.executable, "-B", "-S",
                   str(Path(__file__).resolve())] + list(argv),
                  env)
    except BaseException:
        # A failed exec must not strand the caller in the scratch
        # folder. Lane728: a mocked execve in the held tests left
        # the suite worker standing in a temp folder that fixture
        # cleanup then deleted, and every later os.getcwd() in
        # that worker raised FileNotFoundError.
        if previous_cwd is not None:
            os.chdir(previous_cwd)
        raise
    # execve only returns when it did not replace this process
    # (a test double). Restore the caller directory either way.
    if previous_cwd is not None:
        os.chdir(previous_cwd)
    return True


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo)] + list(args),
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise HeldRefusal("checkout_unreadable", "repo")
    return done.stdout.strip()


def _bind_checkout_and_modules(repo, expected_head, expected_tree,
                               expected_modules=None):
    """Expected head, tree, clean tracked state, transitive module closure."""
    repo = Path(repo).resolve()
    head = _git(repo, "rev-parse", "HEAD")
    if head != expected_head:
        raise HeldRefusal("head_mismatch", "expected_head")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    if tree != expected_tree:
        raise HeldRefusal("tree_mismatch", "expected_tree")
    dirty = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        first = dirty.splitlines()[0].strip().split()[-1]
        raise HeldRefusal("dirty_checkout", first)
    files_dir = (repo / "files").resolve()
    stdlib = Path(sysconfig.get_paths()["stdlib"]).resolve()
    modules = {}
    for name, module in sorted(sys.modules.items()):
        if name in ("sitecustomize", "usercustomize"):
            # Host interpreter customisation. The pinned re-exec passes
            # the no-site flag, so neither loads inside a real held run.
            continue
        origin = getattr(module, "__file__", None)
        if not origin:
            continue
        path = Path(origin).resolve()
        if files_dir in path.parents:
            modules[name] = _sha256_file(path)["sha256"]
        elif stdlib in path.parents or path.parent == stdlib:
            continue
        elif "site-packages" in path.parts or "dist-packages" in path.parts:
            # Already loaded by a host test process only. The pinned
            # re-exec sets PYTHONPATH to repository files, so site packages
            # cannot load inside a real held run.
            continue
        elif path.suffix == ".py":
            raise HeldRefusal("module_outside_repository", name)
    if expected_modules is not None:
        for name in sorted(expected_modules):
            if modules.get(name) != expected_modules[name]:
                raise HeldRefusal("module_drift", name)
        for name in sorted(modules):
            if name not in expected_modules:
                raise HeldRefusal("module_drift", name)
    return {
        "head": head,
        "tree": tree,
        "wrapper_sha256": _sha256_file(Path(__file__).resolve())["sha256"],
        "modules": modules,
        "python_version": sys.version.split()[0],
        "executable": sys.executable,
    }


def _assert_canonical_unchanged(before, after, stage):
    """Full canonical hash comparison, changed names fault by stage."""
    for name in sorted(set(before) | set(after)):
        if before.get(name) != after.get(name):
            raise HeldRefusal("canonical_changed", f"{stage}: {name}")
    return {"files": len(before), "unchanged": True, "stage": stage}


_PARTITION_CHAIN = (
    "universe", "considered", "choices", "applied_verdicts",
    "signed_coverage", "exact_coverage",
)


def _event_set(census, name):
    values = census.get(name)
    if not isinstance(values, (list, tuple)):
        raise HeldRefusal("arithmetic_partition_break", name)
    seen = set()
    for value in values:
        if not isinstance(value, str) or not value:
            raise HeldRefusal("arithmetic_partition_break", name)
        if value in seen:
            raise HeldRefusal("arithmetic_partition_break",
                              f"{name}: {value}")
        seen.add(value)
    return seen


def _assert_arithmetic_partitions(census):
    """Set partitions by event identity, every break names the event.

    Chain: exact coverage inside signed coverage inside applied verdicts
    inside choices inside considered inside universe. Category leg events
    sit inside signed coverage, and each category leg total equals its
    leg instance count. Fixture coverage and exact coverage are reported
    separately and never merged into one number.
    """
    if not isinstance(census, dict):
        raise HeldRefusal("arithmetic_partition_break", "census")
    sets = {name: _event_set(census, name) for name in _PARTITION_CHAIN}
    for inner, outer in zip(_PARTITION_CHAIN[1:], _PARTITION_CHAIN):
        for event in sorted(sets[inner] - sets[outer]):
            raise HeldRefusal(
                "arithmetic_partition_break",
                f"{inner} outside {outer}: {event}")
    category_legs = census.get("category_legs") or {}
    category_totals = census.get("category_leg_totals") or {}
    if not isinstance(category_legs, dict) or \
            not isinstance(category_totals, dict):
        raise HeldRefusal("arithmetic_partition_break", "category_legs")
    for category in sorted(set(category_legs) | set(category_totals)):
        legs = category_legs.get(category)
        if not isinstance(legs, (list, tuple)):
            raise HeldRefusal("arithmetic_partition_break", category)
        for event in legs:
            if event not in sets["signed_coverage"]:
                raise HeldRefusal(
                    "arithmetic_partition_break",
                    f"{category} leg outside signed_coverage: {event}")
        if category_totals.get(category) != len(legs):
            raise HeldRefusal(
                "arithmetic_partition_break",
                f"{category} leg total {category_totals.get(category)}"
                f" against {len(legs)} legs")
    signed = sets["signed_coverage"]
    exact = sets["exact_coverage"]
    applied = sets["applied_verdicts"]
    return {
        "counts": {name: len(sets[name]) for name in _PARTITION_CHAIN},
        "category_leg_totals": {
            name: len(category_legs[name]) for name in sorted(category_legs)
        },
        "fixture_coverage": f"{len(signed)} of {len(applied)}",
        "exact_coverage": f"{len(exact)} of {len(signed)}",
        "exact_uncovered": sorted(signed - exact),
    }


def _assert_named_identities(rows, expected):
    """Named identity and label assertions, every break names the row.

    Expected entries carry name, event_id, role, and label for buffer
    rows, producer skips, Manama Club, USM Blida, Baish, and any other
    named row the caller binds. Every signed final row must also carry
    a non-empty label, named or not.
    """
    if not isinstance(rows, (list, tuple)) or \
            not isinstance(expected, (list, tuple)):
        raise HeldRefusal("named_identity_label_break", "rows")
    by_name = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("name"):
            raise HeldRefusal("named_identity_label_break", "unnamed row")
        if row["name"] in by_name:
            raise HeldRefusal("named_identity_label_break", row["name"])
        by_name[row["name"]] = row
        if row.get("role") == "signed_final":
            labels = row.get("labels") or (
                [row["label"]] if row.get("label") else [])
            if not row.get("event_id") or not labels:
                raise HeldRefusal("named_identity_label_break", row["name"])
    for want in expected:
        name = want.get("name") if isinstance(want, dict) else None
        row = by_name.get(name)
        if row is None:
            raise HeldRefusal("named_identity_label_break",
                              f"{name}: missing")
        labels = row.get("labels") or (
            [row["label"]] if row.get("label") else [])
        if row.get("event_id") != want.get("event_id") or \
                row.get("role") != want.get("role") or \
                want.get("label") not in labels:
            raise HeldRefusal("named_identity_label_break", name)
    return {"named": len(expected), "rows": len(rows)}


def _cross_check_slips_document(document, repository_categories):
    """Slips document against repository categories, odds recomputed.

    Category name sets must match exactly. Each leg identity is event,
    market, specifier, and outcome, unique inside its category, with
    numeric odds above one. Combined odds recompute as the leg product,
    allowing two-decimal rounding in the document. An empty category
    carries combined odds null, never a number.
    """
    categories = document.get("categories") if isinstance(document, dict) \
        else None
    if isinstance(categories, list):
        categories = {entry.get("name"): entry for entry in categories
                      if isinstance(entry, dict)}
    if not isinstance(categories, dict):
        raise HeldRefusal("slips_document_mismatch", "categories")
    wanted = set(repository_categories)
    for name in sorted(set(categories) - wanted):
        raise HeldRefusal("slips_document_mismatch",
                          f"{name}: not a repository category")
    for name in sorted(wanted - set(categories)):
        raise HeldRefusal("slips_document_mismatch",
                          f"{name}: missing from document")
    summary = {}
    for name in sorted(categories):
        entry = categories[name] or {}
        legs = entry.get("legs")
        if not isinstance(legs, list):
            raise HeldRefusal("slips_document_mismatch", name)
        identities = set()
        product = 1.0
        for leg in legs:
            if not isinstance(leg, dict):
                raise HeldRefusal("slips_document_mismatch", name)
            identity = (leg.get("event_id"), leg.get("market"),
                        leg.get("specifier"), leg.get("outcome"))
            if not all(isinstance(part, str) and part
                       for part in identity):
                raise HeldRefusal("slips_document_mismatch",
                                  f"{name}: leg identity incomplete")
            if identity in identities:
                raise HeldRefusal(
                    "slips_document_mismatch",
                    f"{name}: duplicate leg {identity[0]}")
            identities.add(identity)
            odds = leg.get("odds")
            if isinstance(odds, bool) or not isinstance(odds, (int, float)) \
                    or not math.isfinite(odds) or odds <= 1:
                raise HeldRefusal("slips_document_mismatch",
                                  f"{name}: leg odds {identity[0]}")
            product *= odds
        stated = entry.get("combined_odds")
        if not legs:
            if stated is not None:
                raise HeldRefusal("slips_document_mismatch",
                                  f"{name}: empty category combined odds")
            summary[name] = {"legs": 0, "combined_odds": None}
            continue
        if isinstance(stated, bool) or \
                not isinstance(stated, (int, float)) or \
                abs(stated - product) > max(0.0051, product * 1e-6):
            raise HeldRefusal(
                "slips_document_mismatch",
                f"{name}: combined odds stated {stated}"
                f" recomputed {product}")
        summary[name] = {"legs": len(legs), "combined_odds": product}
    return summary


_CODE_KEYS = {
    "code", "codes", "sharecode", "bookingcode", "slipcode", "loadcode",
    "bookingcodes", "sharecodes",
}
_SHARE_CODE_PATTERNS = (
    re.compile(r"\b[A-Z]{2,4}\d{4,}[A-Z0-9]*\b"),
    re.compile(r"[?&](?:code|shareCode|share_code)=[^&\s]+"),
    re.compile(r"\bshare[-_ ]?code\s*[:=]\s*\S+", re.IGNORECASE),
)


def _scan_nested_codes(payload, path=""):
    """Nested code scan. Faults name the path, never the value.

    Code-like keys fault on any non-empty value, so an envelope with
    codes empty and code count zero passes while a non-empty code
    collection faults. Booking allowed true faults anywhere. Share-code
    shaped strings fault under any key.
    """
    if isinstance(payload, dict):
        for key in sorted(payload, key=str):
            value = payload[key]
            here = f"{path}.{key}" if path else str(key)
            normalised = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if normalised == "bookingallowed" and value is True:
                raise HeldRefusal("nested_code", here)
            if normalised in _CODE_KEYS and value not in (None, "", [], {}):
                raise HeldRefusal("nested_code", here)
            _scan_nested_codes(value, here)
    elif isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            _scan_nested_codes(value, f"{path}[{index}]")
    elif isinstance(payload, str):
        for pattern in _SHARE_CODE_PATTERNS:
            if pattern.search(payload):
                raise HeldRefusal("nested_code", path or "value")
    return True

FORBIDDEN_IMPORT_ROOTS = frozenset({
    "arbiter_booking", "book_early_slips", "book_feeling_lucky",
    "book_main_slips", "book_signals", "book_slips_api",
    "booking_journal", "booking_links",
    "build_telegram_codes_message", "create_whatsapp_jobs",
    "delivery_guard", "delivery_ledger", "delivery_receipts",
    "post_delivery_audit", "rebook_commit", "send_document_telegram",
    "send_late_added_telegram", "send_telegram", "telegram_agent",
})

# Reviewer limit matrix, lane616 commit 7. Each row names the
# shape, the surface judged, the expected admit or fence, the
# label printed, and the governing limit relied on. Rows are
# declarations checked for completeness here; the thin exact
# and NOT_SUPPORTED exact rows also run as live behaviour
# probes in the test file against slip admission, oracle
# views, and the release gate.
REVIEWER_LIMIT_MATRIX = (
    ("copied stamp with no parity", "slip admission",
     "admit labelled", "audit_not_supported where audited",
     "copied stamp with no parity record and no verdict "
     "identity reads as final row where no distinct verdict "
     "is supplied"),
    ("empty parity", "slip admission", "admit labelled",
     "audit_not_supported where audited",
     "empty parity beside no distinct verdict keeps the "
     "copied stamp limit"),
    ("ok true no-identity parity", "release gate",
     "admit labelled", "parity ok printed",
     "ok true parity with no identity is trusted only where "
     "no distinct verdict is supplied"),
    ("no-identity ok false parity", "release gate", "fence",
     "parity fault named",
     "no-identity parity ok false passes audit disposition "
     "alone beside a signed verdict and is fenced by parity"),
    ("stored signed provenance with no distinct verdict",
     "slip admission", "admit labelled",
     "signed provenance printed",
     "stored signed provenance with parity ok true is "
     "trusted where no distinct verdict is supplied, and a "
     "fully forged record is indistinguishable there"),
    ("forged parity beside unsigned verdict", "release gate",
     "fence", "audit_not_supported",
     "an unsigned distinct verdict removes copied stamp "
     "and forged parity exemption"),
    ("legacy identity without provenance", "slip admission",
     "fence", "audit_not_supported",
     "legacy identity without signed provenance keeps the "
     "unsigned fence"),
    ("explicit false provenance", "release gate", "fence",
     "audit_not_supported",
     "explicit false stamp wins over a copied source label"),
    ("no parity beside signed real verdict", "shipped legs",
     "admit labelled", "exact final label printed",
     "no parity beside a signed real verdict gets the "
     "cross-market audit exemption at admission and audit, "
     "with parity enforced later at shipped-leg and slip "
     "gate"),
    ("thin exact", "slip admission", "admit labelled",
     "thin_data",
     "thin exact signed final admits with label and penalty, "
     "downstream never erases the signed final"),
    ("thin cross-market", "slip admission", "fence",
     "thin_data",
     "thin synthetic leg fences either way, cross-market "
     "audit label does not cure thin data"),
    ("NOT_SUPPORTED exact", "slip admission",
     "admit labelled", "audit_not_supported",
     "NOT_SUPPORTED exact signed final admits with label "
     "and penalty, never a fence"),
    ("NOT_SUPPORTED cross-market", "slip admission",
     "admit labelled", "audit_not_supported",
     "cross-market synthetic leg keeps the audit label "
     "printed and penalty-ranked and does not fence on it"),
    ("NOT_SUPPORTED unsigned", "release gate", "fence",
     "audit_not_supported",
     "unsigned NOT_SUPPORTED hard-blocks everywhere"),
    ("already-booked Overnight exception", "slip gate",
     "exception only", "already booked named",
     "already-booked Overnight is the one named exception "
     "and widens to no other category"),
    ("mirrored oracle thin drop beside slip admission "
     "thin exact label", "oracle views", "drop",
     "thin_data label at slip admission",
     "mirrored oracle view drops the thin exact signed "
     "leg while slip admission admits it with its label"),
)


def _record_import_boundary(imported, calls=()):
    """Import boundary recorder. Forbidden import or call faults.

    Denied surfaces are booker, delivery, journal, receipt,
    code minting, Telegram, and WhatsApp modules. The record
    names what was checked and proves the forbidden set is
    empty, or faults naming the first forbidden root.
    """
    roots = sorted({str(name).split(".")[0] for name in imported})
    for root in roots:
        if root in FORBIDDEN_IMPORT_ROOTS:
            raise HeldRefusal("forbidden_import", root)
    for call in calls:
        root = str(call).split(".")[0]
        if root in FORBIDDEN_IMPORT_ROOTS:
            raise HeldRefusal("forbidden_call", str(call))
    return {"checked_roots": roots, "forbidden": [],
            "calls_checked": sorted(str(c) for c in calls)}


def _run_behaviour_probes(matrix=REVIEWER_LIMIT_MATRIX):
    """Behaviour probe runner over the reviewer limit matrix.

    Every row must name shape, surface, expected admit or
    fence, label printed, and governing limit. An incomplete
    or duplicated row faults by shape name, so silence about
    a limit can never read as a ruling.
    """
    rows = []
    seen = set()
    for entry in matrix:
        if len(entry) != 5 or not all(
                isinstance(part, str) and part.strip()
                for part in entry):
            raise HeldRefusal(
                "behaviour_probe_incomplete",
                str(entry[0]) if entry else "empty row")
        shape, surface, expected, label, limit = entry
        if shape in seen:
            raise HeldRefusal("behaviour_probe_duplicate", shape)
        seen.add(shape)
        if expected not in ("admit labelled", "fence", "drop",
                            "exception only"):
            raise HeldRefusal("behaviour_probe_expected", shape)
        rows.append({"shape": shape, "surface": surface,
                     "expected": expected, "label": label,
                     "limit": limit})
    return rows


def _binding_digest(binding):
    """Canonical digest of the binding outside its own digest field."""
    body = {key: value for key, value in binding.items()
            if key != "binding_sha256"}
    canonical = json.dumps(body, sort_keys=True,
                           separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _write_binding_atomic(path, data):
    """Write binding bytes to path through an exclusive temp inode.

    Inputs: target path and the exact bytes to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created, so a missing
    target folder raises as the old fixed name write did.
    """
    path = Path(path)
    folder = str(path.absolute().parent)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".held-binding-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_binding_two_stage(path, binding, canonical, canonical_before,
                             held_output):
    """Two-stage binding writer with canonical checks at every stage.

    Stage one refuses before any write when canonical hashes moved after
    held writes, forces codes empty, code count zero, booking allowed
    false, and withheld true, scans for nested codes, inventories held
    output, and writes the binding with a null digest. Stage two writes
    the digest computed outside itself, then canonical hashes are
    checked again after the binding write and the stored file is read
    back and its digest recomputed.
    """
    path = Path(path)
    held_output = Path(held_output)
    if held_output.resolve() not in path.resolve().parents:
        raise HeldRefusal("binding_outside_held_output", path.name)
    _assert_canonical_unchanged(
        canonical_before, _hash_tree(canonical), "after held writes")
    record = dict(binding)
    record.update({"held": True, "codes": [], "code_count": 0,
                   "booking_allowed": False, "withheld": True,
                   "binding_sha256": None})
    _scan_nested_codes(record)
    inventory = _hash_tree(held_output)
    inventory.pop(str(path.relative_to(held_output)), None)
    record["held_output_inventory"] = inventory
    record["canonical"] = {"files": len(canonical_before),
                           "unchanged_after_held_writes": True}
    _scan_nested_codes(record)

    def write_atomically(payload):
        _write_binding_atomic(path, json.dumps(
            payload, sort_keys=True, separators=(",", ":")).encode())

    write_atomically(record)
    _assert_canonical_unchanged(
        canonical_before, _hash_tree(canonical), "after binding stage one")
    record["binding_sha256"] = _binding_digest(record)
    write_atomically(record)
    _assert_canonical_unchanged(
        canonical_before, _hash_tree(canonical), "after binding write")
    stored = json.loads(path.read_bytes())
    if stored.get("binding_sha256") != _binding_digest(stored):
        raise HeldRefusal("binding_hash_mismatch", path.name)
    _scan_nested_codes(stored)
    return stored


def _render_binding(binding):
    """Plain binding print. Codes print as zero, never as values."""
    _scan_nested_codes(binding)
    generation = binding.get("generation") or {}
    if isinstance(generation, str):
        generation = {"generation": generation}
    checkout = binding.get("binding") or {}
    arithmetic = binding.get("arithmetic") or {}
    reasons = binding.get("exact_uncovered_reasons") or {}
    lines = [
        f"generation: {generation.get('generation', 'not recorded')}",
        f"board time: {generation.get('board_time', 'not recorded')}",
        f"head: {checkout.get('head', 'not recorded')}",
        f"tree: {checkout.get('tree', 'not recorded')}",
        f"wrapper sha256: {checkout.get('wrapper_sha256', 'not recorded')}",
    ]
    for name in sorted(binding.get("inputs") or {}):
        entry = binding["inputs"][name] or {}
        lines.append(f"input {name}: {entry.get('sha256', 'not recorded')}")
    for name in sorted(checkout.get("modules") or {}):
        lines.append(f"module {name}: {checkout['modules'][name]}")
    canonical = binding.get("canonical") or {}
    lines.append(
        f"canonical files: {canonical.get('files', 'not recorded')},"
        f" unchanged after held writes:"
        f" {str(canonical.get('unchanged_after_held_writes')).lower()}")
    for name in sorted(arithmetic.get("counts") or {}):
        lines.append(f"arithmetic {name}: {arithmetic['counts'][name]}")
    for name in sorted(arithmetic.get("category_leg_totals") or {}):
        lines.append(
            f"category legs {name}:"
            f" {arithmetic['category_leg_totals'][name]}")
    lines.append(
        f"fixture coverage: {arithmetic.get('fixture_coverage', 'not recorded')}")
    lines.append(
        f"exact coverage: {arithmetic.get('exact_coverage', 'not recorded')}")
    for event in arithmetic.get("exact_uncovered") or []:
        lines.append(f"exact uncovered {event}:"
                     f" {reasons.get(event, 'reason not recorded')}")
    lines.append(
        f"verifier failures: {binding.get('verifier_failures', 'not recorded')}")
    lines.append(
        f"verifier warnings: {binding.get('verifier_warnings', 'not recorded')}")
    lines.append(f"faults: {binding.get('faults', 'not recorded')}")
    if binding.get("held") is True:
        lines.append("held: true")
    if binding.get("judge_line"):
        lines.append(str(binding["judge_line"]))
    if binding.get("behaviour_probes") is not None:
        lines.append(
            f"behaviour probes: {binding['behaviour_probes']}")
    boundary = binding.get("import_boundary") or {}
    if boundary:
        forbidden = boundary.get("forbidden") or []
        lines.append(
            "import boundary forbidden: "
            + (", ".join(forbidden) if forbidden else "none"))
    lines.append("codes: zero")
    lines.append("booking allowed: false")
    lines.append(f"withheld: {str(binding.get('withheld', True)).lower()}")
    for limit in binding.get("limits") or []:
        lines.append(f"limit: {limit}")
    lines.append(
        f"binding sha256: {binding.get('binding_sha256', 'not recorded')}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--held-input", required=True)
    parser.add_argument("--held-output", required=True)
    parser.add_argument("--canonical", required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--expected-generation", required=True)
    parser.add_argument("--generation-record", required=True)
    parser.add_argument("--expected-inventory", required=True)
    parser.add_argument("--expected-modules", default=None)
    parser.add_argument("--census-json", default=None)
    parser.add_argument("--named-identities-json", default=None)
    parser.add_argument("--slips-document-json", default=None)
    parser.add_argument("--repository-categories", default=None)
    parser.add_argument("--binding-output", default=None)
    args = parser.parse_args(argv)
    try:
        paths = _resolve_contained_paths(
            args.repo, args.held_input, args.held_output, args.canonical)
        canonical_before = _hash_tree(paths["canonical"])
        _pinned_reexec(
            list(argv) if argv is not None else sys.argv[1:],
            paths["repo"] / "files",
            paths["held_output"] / ".held-scratch")
        expected = json.loads(Path(args.expected_inventory).read_bytes())
        inventory = _inventory_exact_inputs(
            paths["held_input"], expected, args.generation_record)
        proof = _load_generation_proof(
            paths["held_input"] / args.generation_record,
            args.expected_generation, inventory)
        expected_modules = None
        if args.expected_modules:
            expected_modules = json.loads(
                Path(args.expected_modules).read_bytes())
        binding = _bind_checkout_and_modules(
            paths["repo"], args.expected_head, args.expected_tree,
            expected_modules)
        import_boundary = _record_import_boundary(
            [name for name in sys.modules
             if name.split(".")[0] in FORBIDDEN_IMPORT_ROOTS]
            or ["held_arbiter_reflection"])
        behaviour_probes = _run_behaviour_probes()
        assertions = {}
        if args.census_json:
            assertions["arithmetic"] = _assert_arithmetic_partitions(
                json.loads(Path(args.census_json).read_bytes()))
        if args.named_identities_json:
            named = json.loads(Path(args.named_identities_json).read_bytes())
            assertions["named_identities"] = _assert_named_identities(
                named.get("rows"), named.get("expected"))
        if args.slips_document_json:
            categories = [name for name in
                          (args.repository_categories or "").split(",")
                          if name]
            assertions["slips_document"] = _cross_check_slips_document(
                json.loads(Path(args.slips_document_json).read_bytes()),
                categories)
        _assert_canonical_unchanged(
            canonical_before, _hash_tree(paths["canonical"]),
            "after held writes")
        envelope = {
            "held": True,
            "withheld": True,
            "booking_allowed": False,
            "codes": [],
            "code_count": 0,
            "generation": proof,
            "inputs": inventory,
            "canonical_before_files": len(canonical_before),
            "canonical_unchanged": True,
            "binding": binding,
            "assertions": assertions,
            "judge_line": "judge: degraded deterministic "
                          "fallback, checker absent in held "
                          "mode, not judge approval",
            "behaviour_probes": len(behaviour_probes),
            "behaviour_probe_rows": behaviour_probes,
            "import_boundary": import_boundary,
            "environment": {
                "TZ": os.environ.get("TZ"),
                "PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"),
                "PYTHONPATH": os.environ.get("PYTHONPATH"),
            },
        }
        if "arithmetic" in assertions:
            envelope["arithmetic"] = assertions["arithmetic"]
        _scan_nested_codes(envelope)
        if args.binding_output:
            written = _write_binding_two_stage(
                Path(args.binding_output), envelope, paths["canonical"],
                canonical_before, paths["held_output"])
            print(_render_binding(written), end="")
            return 0
    except HeldRefusal as fault:
        print(json.dumps({"held": True, "refused": fault.code,
                          "field": fault.field, "codes": [],
                          "code_count": 0, "booking_allowed": False},
                         sort_keys=True))
        return 2
    print(json.dumps(envelope, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
