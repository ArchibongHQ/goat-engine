"""H2: HARD/SOFT checklist classification (14 Dec 2026).

Class mirrors the ``blocking`` flag in run_checklist.json exactly
(HARD = blocking, SOFT = non-blocking). Live doctrine (Peter override,
14 Dec 2026: global-argmax + Under allowed go live, not shadow)
reclassified NOTHING: an-no-under stays HARD, its check changed from
"banned" to "labelled and counted" in the validator/template in the
same PR. This module checks the classification file stays in sync
with the checklist template — class, owner and date on every item —
so a silent reclassification (which would weaken or strengthen a
gate) fails a test instead of shipping.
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
        if not entry.get("dated"):
            problems.append(f"{item['id']}: dated missing (owner+date required)")
        if entry["class"] == "SOFT" and not entry.get("review_by"):
            problems.append(f"{item['id']}: SOFT item has no review_by date")
    for extra in sorted(set(by_id) - template_ids):
        problems.append(f"{extra}: in classification but not in checklist")
    doctrine = classification.get("doctrine_change_2026_12_14") or {}
    if doctrine.get("hard_items_reclassified"):
        problems.append(
            "doctrine_change_2026_12_14 reclassified HARD items "
            f"{doctrine['hard_items_reclassified']} — never weaken HARD "
            "without explicit owner approval in the same PR")
    for field in ("owner", "dated", "review_by"):
        if doctrine and not doctrine.get(field):
            problems.append(f"doctrine_change_2026_12_14: {field} missing")
    for fail in classification.get("current_fails_2026_12_14", []):
        if fail["id"] not in template_ids:
            problems.append(f"current fail {fail['id']}: unknown checklist id")
        for field in ("class", "owner", "fix_by", "fix", "evidence"):
            if not fail.get(field):
                problems.append(f"current fail {fail['id']}: {field} missing")
    return problems
