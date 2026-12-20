"""No-shadow ledger validation.

Peter's rule is simple. A built surface is either live, live
measurement, lawful display, queued live with an owner, or blocked by
licence, time or owner. It is never left as an unnamed shadow,
record-only, display-only or built-but-unwired item.

This module validates the ledger and discovers shadow-named modules
and shadow config flags from the tree. A new shadow surface that is
not in the ledger fails validation, so the third state cannot return
silently.
"""

import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEDGER_PATH = os.path.join(HERE, "no_shadow_ledger.json")
ALLOWED_STATUSES = {
    "live",
    "live_measurement",
    "lawful_display",
    "queued_live",
    "blocked_licence",
    "blocked_time",
    "blocked_owner",
}
FORBIDDEN_STATUSES = {"shadow", "record_only", "display_only", "unwired"}
REQUIRED_FIELDS = (
    "id",
    "status",
    "surfaces",
    "live_caller_or_surface",
    "may_change",
    "owner",
    "next_step",
)


def load_ledger(path=LEDGER_PATH):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def discovered_shadow_surfaces(root=ROOT):
    """Return shadow surfaces that must be named in the ledger."""
    found = set()
    for path in glob.glob(os.path.join(root, "files", "*shadow*.py")):
        name = os.path.basename(path)
        if name == "no_shadow_ledger.py":
            continue
        found.add("files/" + name)
    if os.path.isdir(os.path.join(root, "app", "best-price-shadow")):
        found.add("app/best-price-shadow")

    slips_path = os.path.join(root, "files", "slips_config.json")
    if os.path.exists(slips_path):
        with open(slips_path, encoding="utf-8") as handle:
            slips = json.load(handle)
        categories = slips.get("categories") or slips.get("slips") or []
        if isinstance(categories, dict):
            categories = list(categories.values())
        for category in categories:
            if isinstance(category, dict) and category.get("shadow") is True:
                name = category.get("id") or category.get("name")
                if name:
                    found.add("slips_config:" + str(name))

    apwin_path = os.path.join(root, "files", "apwin_xg_config.json")
    if os.path.exists(apwin_path):
        with open(apwin_path, encoding="utf-8") as handle:
            apwin = json.load(handle)
        if apwin.get("shadow") is True:
            found.add("files/apwin_xg_config.json")
    return found


def validate_ledger(ledger, root=ROOT, discovered=None):
    """Return a list of plain-English problems. Empty means valid."""
    problems = []
    entries = ledger.get("entries") if isinstance(ledger, dict) else None
    if not isinstance(entries, list) or not entries:
        return ["The no-shadow ledger has no entries."]

    seen_ids = set()
    covered = set()
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("A no-shadow ledger entry is not an object.")
            continue
        entry_id = entry.get("id") or "<missing id>"
        if entry_id in seen_ids:
            problems.append("Ledger entry %s is duplicated." % entry_id)
        seen_ids.add(entry_id)
        for field in REQUIRED_FIELDS:
            value = entry.get(field)
            if value is None or value == "" or value == []:
                problems.append(
                    "Ledger entry %s is missing %s." % (entry_id, field))
        status = entry.get("status")
        if status in FORBIDDEN_STATUSES:
            problems.append(
                "Ledger entry %s uses forbidden status %s."
                % (entry_id, status))
        elif status not in ALLOWED_STATUSES:
            problems.append(
                "Ledger entry %s uses unknown status %s."
                % (entry_id, status))
        if status in ("queued_live", "blocked_licence", "blocked_time",
                      "blocked_owner") and not entry.get("next_step"):
            problems.append(
                "Ledger entry %s has no next step." % entry_id)
        if status and status.startswith("blocked_") \
                and not entry.get("blocker"):
            problems.append(
                "Ledger entry %s is blocked but names no blocker."
                % entry_id)
        if status == "live_measurement" and not entry.get("proof_bar"):
            problems.append(
                "Ledger entry %s is live measurement but names no proof bar."
                % entry_id)
        surfaces = entry.get("surfaces") or []
        if not isinstance(surfaces, list):
            problems.append(
                "Ledger entry %s surfaces must be a list." % entry_id)
            continue
        for surface in surfaces:
            covered.add(str(surface))
            surface_text = str(surface)
            path = surface_text
            for prefix in ("slips_config:", "context:", "servy:",
                           "oracle:"):
                if surface_text.startswith(prefix):
                    path = ""
                    break
            if "/" in path and not path.startswith("PR"):
                candidate = path
                while candidate and not os.path.exists(
                        os.path.join(root, candidate)):
                    if ":" not in candidate:
                        break
                    candidate = candidate.rsplit(":", 1)[0]
                if not candidate or not os.path.exists(
                        os.path.join(root, candidate)):
                    problems.append(
                        "Ledger entry %s names missing surface %s."
                        % (entry_id, surface))

    if discovered is None:
        discovered = discovered_shadow_surfaces(root)
    for surface in sorted(set(discovered) - covered):
        problems.append(
            "Shadow surface %s is not in the no-shadow ledger." % surface)
    return problems


def main():
    ledger = load_ledger()
    problems = validate_ledger(ledger)
    if problems:
        for problem in problems:
            print("FAIL " + problem)
        return 1
    print("no-shadow ledger: %d entries, every discovered shadow "
          "surface is classified" % len(ledger["entries"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
