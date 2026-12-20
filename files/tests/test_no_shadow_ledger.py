import copy
import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

import no_shadow_ledger as ledger


def test_real_ledger_classifies_every_discovered_shadow_surface():
    doc = ledger.load_ledger()
    assert ledger.validate_ledger(doc) == []
    assert len(doc["entries"]) >= 50


def test_missing_owner_fails():
    doc = copy.deepcopy(ledger.load_ledger())
    doc["entries"][0]["owner"] = ""
    problems = ledger.validate_ledger(doc, discovered=set())
    assert any("missing owner" in problem for problem in problems)


def test_blocked_entry_without_blocker_fails():
    doc = copy.deepcopy(ledger.load_ledger())
    entry = next(e for e in doc["entries"]
                 if e["status"].startswith("blocked_"))
    entry["blocker"] = None
    problems = ledger.validate_ledger(doc, discovered=set())
    assert any("names no blocker" in problem for problem in problems)


def test_unclassified_shadow_surface_fails():
    doc = ledger.load_ledger()
    problems = ledger.validate_ledger(
        doc, discovered={"files/new_shadow.py"})
    assert any("new_shadow.py" in problem for problem in problems)


def test_forbidden_third_state_status_fails():
    doc = copy.deepcopy(ledger.load_ledger())
    doc["entries"][0]["status"] = "shadow"
    problems = ledger.validate_ledger(doc, discovered=set())
    assert any("forbidden status" in problem for problem in problems)
