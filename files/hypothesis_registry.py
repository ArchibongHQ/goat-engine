#!/usr/bin/env python3
"""Hypothesis registry for the Karpathy Loop (P1 slice 5/7, 14 Dec 2026).

One append-only JSON registry (karpathy-loop/hypothesis_registry.json).
Rejected hypotheses stay in the file forever — a rejection is evidence,
and deleting it invites re-testing the same idea as if it were new.

Rules enforced by tooling, not by memory:
* at most 3 new hypotheses per ISO week (registered_at dates);
* every entry carries a falsifier, a primary metric, multiplicity
  fields (Holm or Benjamini-Hochberg FDR, alpha, raw + adjusted p),
  and frozen-holdout fields (window, n, digest, untouched-until);
* a frozen holdout cannot be edited after freezing — changing the
  window/digest raises; register a new hypothesis instead;
* a bin_definition, when present (Venn-Abers P3-2, frozen 14 Dec 2026
  on H-2026-12-14-CAL), is digest-checked the same way: editing the
  edges, freeze date or per-bin bar after freezing fails validation —
  a changed bin definition is a new hypothesis and a new window;
* status moves registered -> testing -> kept|rejected|inconclusive;
  kept/rejected need a decision note. Nothing here promotes anything
  live: kept means eligible for owner review.

CLI:
  python3 hypothesis_registry.py validate [path]
  python3 hypothesis_registry.py list [path]
  python3 hypothesis_registry.py add entry.json [path]
"""
import hashlib
import json
import os
import stat
import sys
import tempfile
from datetime import date

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "karpathy-loop", "hypothesis_registry.json")
STATUSES = ("registered", "testing", "kept", "rejected", "inconclusive")
MAX_PER_WEEK = 3
REQUIRED = ("id", "title", "hypothesis", "falsifier", "status",
            "registered_at", "primary_metric", "multiplicity", "holdout")


def holdout_digest(window, n, source):
    blob = json.dumps({"window": window, "n": n, "source": source},
                      sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


def bin_definition_digest(definition):
    """SHA-256 of a frozen bin definition, digest field excluded.
    Must agree with venn_abers_bins.definition_digest."""
    defn = {k: v for k, v in (definition or {}).items() if k != "digest"}
    blob = json.dumps(defn, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


ENV_PATH = "GOAT_HYPOTHESIS_REGISTRY"


def candidate_paths(run_dir=None, env=None):
    """Where the registry may live, in order. The module is copied
    flat into each daily run folder but karpathy-loop/ is not, so the
    module-relative DEFAULT_PATH alone died FileNotFoundError on the
    14 Dec board. Search: explicit env override, the run folder,
    beside this module (repo/live files layout)."""
    env = os.environ if env is None else env
    paths = []
    if env.get(ENV_PATH):
        paths.append(env[ENV_PATH])
    if run_dir:
        paths.append(os.path.join(run_dir, "karpathy-loop",
                                  "hypothesis_registry.json"))
    paths.append(DEFAULT_PATH)
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def resolve_path(run_dir=None, env=None):
    """First existing registry path, or None."""
    for p in candidate_paths(run_dir, env):
        if os.path.exists(p):
            return p
    return None


def load(path=DEFAULT_PATH):
    if not os.path.exists(path):
        raise FileNotFoundError(
            "hypothesis registry not found at %s -- searched path "
            "does not exist; set %s or place the file at "
            "karpathy-loop/hypothesis_registry.json beside the "
            "module / in the run folder (fail-loud: an absent "
            "registry must never read as zero hypotheses)"
            % (path, ENV_PATH))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_resolved(run_dir=None, env=None):
    """(registry, path, searched). Fail-loud when absent everywhere:
    FileNotFoundError naming every searched path."""
    searched = candidate_paths(run_dir, env)
    path = resolve_path(run_dir, env)
    if path is None:
        raise FileNotFoundError(
            "hypothesis registry not found; searched: %s -- set %s "
            "or sync karpathy-loop/hypothesis_registry.json into "
            "the run folder (fail-loud, never zero hypotheses by "
            "default)" % (", ".join(searched), ENV_PATH))
    return load(path), path, searched


def _write_registry_atomic(path, data):
    """Write registry bytes to path through an exclusive temp inode.

    Inputs: target path and the exact bytes to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created here; save
    creates the parent folder before calling, as it did before.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".hypothesis-registry-",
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


def save(registry, path=DEFAULT_PATH):
    """Store the registry JSON at path, creating its parent folder.

    Inputs: registry mapping and target path. Outputs: none.
    Failure behaviour: the payload is serialised first, so a
    serialisation error leaves the old file untouched, and the
    write itself goes through _write_registry_atomic.
    """
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    data = (json.dumps(registry, indent=1, sort_keys=True)
            + "\n").encode("utf-8")
    _write_registry_atomic(path, data)


def _iso_week(iso_date):
    y, w, _ = date.fromisoformat(iso_date).isocalendar()
    return (y, w)


def validate(registry):
    errors = []
    entries = registry.get("hypotheses")
    if not isinstance(entries, list):
        return ["registry.hypotheses must be a list"]
    seen, per_week = set(), {}
    for e in entries:
        eid = e.get("id", "<missing id>")
        for field in REQUIRED:
            if not e.get(field) and e.get(field) != 0:
                errors.append("%s: missing %s" % (eid, field))
        if eid in seen:
            errors.append("%s: duplicate id" % eid)
        seen.add(eid)
        if e.get("status") not in STATUSES:
            errors.append("%s: bad status %r" % (eid, e.get("status")))
        if e.get("status") in ("kept", "rejected") and not e.get("decision"):
            errors.append("%s: %s needs a decision note"
                          % (eid, e.get("status")))
        try:
            week = _iso_week(e["registered_at"])
            per_week[week] = per_week.get(week, 0) + 1
        except Exception:
            errors.append("%s: registered_at not an ISO date" % eid)
        mult = e.get("multiplicity") or {}
        if mult.get("method") not in ("holm", "bh_fdr", "none_single"):
            errors.append("%s: multiplicity.method must be holm|bh_fdr|"
                          "none_single" % eid)
        if mult.get("method") in ("holm", "bh_fdr") and not mult.get("family_id"):
            errors.append("%s: multiplicity.family_id required" % eid)
        hold = e.get("holdout") or {}
        for field in ("frozen", "window", "n", "digest", "untouched_until"):
            if field not in hold:
                errors.append("%s: holdout.%s required" % (eid, field))
        if hold.get("frozen") and hold.get("digest") != holdout_digest(
                hold.get("window"), hold.get("n"), hold.get("source")):
            errors.append("%s: frozen holdout digest mismatch — holdout "
                          "was edited after freezing" % eid)
        bins = e.get("bin_definition")
        if bins is not None:
            edges = bins.get("edges") or []
            if (len(edges) < 2 or edges[0] != 0.0 or edges[-1] != 1.0
                    or any(b <= a for a, b in zip(edges, edges[1:]))):
                errors.append("%s: bin_definition.edges must strictly "
                              "increase from 0.0 to 1.0" % eid)
            if len(bins.get("labels") or []) != len(edges) - 1:
                errors.append("%s: bin_definition.labels must name "
                              "every bin" % eid)
            if not isinstance(bins.get("min_per_occupied_bin"), int) \
                    or bins["min_per_occupied_bin"] < 1:
                errors.append("%s: bin_definition.min_per_occupied_bin "
                              "must be a positive int" % eid)
            try:
                date.fromisoformat(bins["frozen_at"])
            except Exception:
                errors.append("%s: bin_definition.frozen_at not an "
                              "ISO date" % eid)
            if bins.get("digest") != bin_definition_digest(bins):
                errors.append("%s: bin_definition digest mismatch — "
                              "bins were edited after freezing; register "
                              "a new hypothesis instead" % eid)
    for week, count in sorted(per_week.items()):
        if count > MAX_PER_WEEK:
            errors.append("week %s-W%02d: %d hypotheses > cap %d"
                          % (week[0], week[1], count, MAX_PER_WEEK))
    return errors


def add(registry, entry):
    """Append one entry, enforcing the weekly cap. Returns registry."""
    candidate = {"hypotheses": list(registry.get("hypotheses", [])) + [entry]}
    errors = validate(candidate)
    if errors:
        raise ValueError("; ".join(errors))
    registry["hypotheses"] = candidate["hypotheses"]
    return registry


def freeze_holdout(entry, window, n, source, untouched_until):
    hold = entry.setdefault("holdout", {})
    if hold.get("frozen"):
        raise ValueError("%s: holdout already frozen; register a new "
                         "hypothesis instead of editing it" % entry.get("id"))
    hold.update({"frozen": True, "window": window, "n": n,
                 "source": source, "untouched_until": untouched_until,
                 "digest": holdout_digest(window, n, source)})
    return entry


def holm_adjust(pvals):
    """Holm step-down adjusted p-values, input order preserved."""
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    adj, running = [0.0] * len(pvals), 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(pvals) - rank) * pvals[i])
        adj[i] = min(1.0, running)
    return adj


def bh_adjust(pvals):
    """Benjamini-Hochberg FDR q-values, input order preserved."""
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    adj, running = [0.0] * len(pvals), 1.0
    for rank in range(len(pvals) - 1, -1, -1):
        i = order[rank]
        running = min(running, pvals[i] * len(pvals) / (rank + 1))
        adj[i] = min(1.0, running)
    return adj


def adjust_family(registry, family_id):
    """Fill adjusted_p for every entry in a multiplicity family."""
    members = [e for e in registry["hypotheses"]
               if (e.get("multiplicity") or {}).get("family_id") == family_id
               and e["multiplicity"].get("p_value") is not None]
    if not members:
        return []
    method = members[0]["multiplicity"]["method"]
    pvals = [e["multiplicity"]["p_value"] for e in members]
    adjusted = holm_adjust(pvals) if method == "holm" else bh_adjust(pvals)
    for entry, adj in zip(members, adjusted):
        entry["multiplicity"]["adjusted_p"] = round(adj, 6)
    return members


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "validate"
    if cmd == "add":
        entry = json.load(open(argv[1], encoding="utf-8"))
        path = argv[2] if len(argv) > 2 else DEFAULT_PATH
        registry = load(path)
        add(registry, entry)
        save(registry, path)
        print("added %s" % entry["id"])
        return 0
    path = argv[1] if len(argv) > 1 else DEFAULT_PATH
    registry = load(path)
    if cmd == "list":
        for e in registry["hypotheses"]:
            print("%s  %-12s %s  %s" % (e["id"], e["status"],
                                        e["registered_at"], e["title"]))
        return 0
    errors = validate(registry)
    for err in errors:
        print("ERROR:", err)
    print("%d hypotheses, %d errors" % (len(registry["hypotheses"]),
                                        len(errors)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
