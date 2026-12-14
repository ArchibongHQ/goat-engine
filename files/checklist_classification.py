"""H2: HARD/SOFT checklist classification — metadata only (14 Dec 2026).

Class mirrors the existing ``blocking`` flag in run_checklist.json exactly
(HARD = blocking, SOFT = non-blocking). This module never changes validator
behaviour; it only names the classes and checks the classification file
stays in sync with the checklist template, so a silent reclassification
(which would weaken or strengthen a gate) fails a test instead of shipping.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path=None):
    with open(path or os.path.join(HERE, "checklist_classification.json")) as f:
        return json.load(f)


def check_sync(classification=None, template=None):
    """Return a list of sync problems (empty = in sync)."""
    classification = classification or load()
    if template is None:
        with open(os.path.join(HERE, "run_checklist.json")) as f:
            template = json.load(f)
    problems = []
    by_id = {i["id"]: i for i in classification["items"]}
    template_ids = {i["id"] for i in template["items"]}
    for item in template["items"]:
        entry = by_id.get(item["id"])
        if entry is None:
            problems.append(f"{item['id']}: missing from classification")
            continue
        expected = "HARD" if item["blocking"] else "SOFT"
        if entry["class"] != expected or entry["blocking"] != item["blocking"]:
            problems.append(
                f"{item['id']}: class {entry['class']} != blocking={item['blocking']}")
        if not entry.get("owner") or not entry.get("ship_rule"):
            problems.append(f"{item['id']}: owner/ship_rule missing")
    for extra in sorted(set(by_id) - template_ids):
        problems.append(f"{extra}: in classification but not in checklist")
    for fail in classification.get("current_fails_2026_12_14", []):
        if fail["id"] not in template_ids:
            problems.append(f"current fail {fail['id']}: unknown checklist id")
        for field in ("class", "owner", "fix_by", "fix", "evidence"):
            if not fail.get(field):
                problems.append(f"current fail {fail['id']}: {field} missing")
    return problems
