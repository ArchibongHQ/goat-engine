"""Trinity change four tests: Arbiter issue logging.

Every issue kind joins the failure queue with maker and checker
separation. Board blocking severity routes to instant auto repair.
Protected areas stop for Peter approval. Settled outcomes fill once.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import arbiter_issues as issues

MAKER = {"id": "maker-1", "model": "glm-5.3"}
CHECKER = {"id": "checker-1", "model": "kimi-k3.1-pro"}


def make(**kw):
    base = dict(
        engine="oracle", kind="odds_anomaly",
        taxonomy_class="price_error", fixture_id="sr:match:123",
        market={"market": "Over/Under", "specifier": "2.5",
                "outcome": "Over"},
        evidence_ids=["bucket:2026-12-21:ev1", "price:analysed"],
        severity="degraded_quality", changed_choice=False,
        detail="Analysed price moved with no evidence to explain it.",
        maker=MAKER, checker=CHECKER, board_date="2026-12-21")
    base.update(kw)
    return issues.make_issue(**base)


def test_issue_record_names_every_required_field():
    issue = make()
    assert issue["engine"] == "oracle"
    assert issue["fixture_id"] == "sr:match:123"
    assert issue["market_identity"] == {
        "market": "Over/Under", "specifier": "2.5", "outcome": "Over"}
    assert issue["evidence_ids"]
    assert issue["severity"] == "degraded_quality"
    assert issue["changed_arbiter_choice"] is False
    assert issue["taxonomy_class"] == "price_error"
    assert issue["handoff"]["route"] == "daily_failure_queue"
    assert issue["handoff"]["maker"] == MAKER
    assert issue["handoff"]["checker"] == CHECKER
    assert issue["settled_outcome"] is None
    assert issue["issue_id"]


def test_every_issue_kind_and_taxonomy_class_is_accepted():
    for kind in issues.ISSUE_KINDS:
        assert make(kind=kind)["kind"] == kind
    for taxonomy_class in issues.FAILURE_TAXONOMY:
        assert make(taxonomy_class=taxonomy_class)[
            "taxonomy_class"] == taxonomy_class
    assert len(issues.FAILURE_TAXONOMY) == 10


def test_board_blocking_routes_to_instant_auto_repair():
    issue = make(severity="board_blocking",
                 taxonomy_class="booking_failure")
    assert issue["handoff"]["route"] == "instant_auto_repair"


def test_protected_area_stops_for_peter_even_when_board_blocking():
    issue = make(severity="board_blocking",
                 touches=("arbiter_behaviour",))
    assert issue["handoff"]["route"] == "peter_approval_stop"


def test_maker_and_checker_separation_is_enforced():
    for maker, checker in ((MAKER, MAKER),
                           (MAKER, {"id": "other", "model": "glm-5.3"})):
        try:
            make(maker=maker, checker=checker)
        except ValueError:
            pass
        else:
            raise AssertionError("maker checked its own work")


def test_invalid_records_are_refused_loudly():
    bad = (dict(engine="bookmaker"), dict(kind="vibes"),
           dict(taxonomy_class="bad_luck"), dict(severity="urgent"),
           dict(evidence_ids=[]), dict(fixture_id=""),
           dict(market={"market": "Over/Under"}),
           dict(changed_choice="yes"), dict(touches=("weather",)))
    for override in bad:
        try:
            make(**override)
        except ValueError:
            continue
        raise AssertionError("invalid issue accepted: %r" % (override,))


def test_enqueue_dedupes_the_same_observation():
    queue = []
    first = issues.enqueue_issue(queue, make())
    second = issues.enqueue_issue(queue, make())
    assert first["queued"] is True
    assert second == {"queued": False, "reason": "already_in_queue",
                      "issue_id": first["issue_id"]}
    assert len(queue) == 1


def test_settled_outcome_fills_once_and_never_rewrites():
    issue = make()
    settled = issues.record_settled_outcome(issue, {
        "settled": True, "issue_confirmed": True,
        "chosen_pick_won": False, "rejected_pick_won": True})
    assert settled["settled_outcome"]["issue_confirmed"] is True
    assert issue["settled_outcome"] is None
    try:
        issues.record_settled_outcome(settled, {
            "settled": True, "issue_confirmed": False})
    except ValueError:
        pass
    else:
        raise AssertionError("settled outcome was rewritten")


def test_unsettled_outcome_is_refused():
    try:
        issues.record_settled_outcome(
            make(), {"settled": False, "issue_confirmed": True})
    except ValueError:
        pass
    else:
        raise AssertionError("unsettled outcome accepted")
