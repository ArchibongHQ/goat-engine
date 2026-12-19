#!/usr/bin/env python3
"""Offline tests for the Owner C staged dedup designs.

Run: python3 -m unittest test_dedup_stage -v
No network. No engine import. Backfills stay paused.
"""
import os
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import accel_dedup_stage as D


def leg(eid="sr:match:1", market="Over/Under", spec="total=2.5",
        outcome="Over 2.5", mid="18"):
    return {"eventId": eid, "market": market, "specifier": spec,
            "outcome": outcome, "market_id": mid}


class TestPrefetchPlan(unittest.TestCase):
    def test_one_fetch_per_unique_event_across_slips(self):
        legs = [leg(), leg(), leg(outcome="Under 2.5"),
                leg(eid="sr:match:2"), leg(eid="sr:match:2",
                                           market="Both Teams To Score",
                                           spec="", outcome="Yes")]
        plan = D.prefetch_plan(legs)
        self.assertEqual(plan["fetch"], ["sr:match:1", "sr:match:2"])
        self.assertEqual(plan["counts"]["leg_instances"], 5)
        self.assertEqual(plan["counts"]["unique_legs"], 4)
        self.assertEqual(plan["counts"]["unique_events"], 2)
        self.assertEqual(plan["counts"]["duplicate_leg_instances"], 1)

    def test_exact_triple_identity_market_id_is_not_identity(self):
        # Same triple, reassigned market id: one leg.
        plan = D.prefetch_plan([leg(mid="18"), leg(mid="999")])
        self.assertEqual(plan["counts"]["unique_legs"], 1)
        # Name differs only in case: a different leg, still one fetch.
        plan = D.prefetch_plan([leg(), leg(market="over/under")])
        self.assertEqual(plan["counts"]["unique_legs"], 2)
        self.assertEqual(plan["fetch"], ["sr:match:1"])
        # Specifier differs: a different leg.
        plan = D.prefetch_plan([leg(), leg(spec="total=3.5",
                                           outcome="Over 3.5")])
        self.assertEqual(plan["counts"]["unique_legs"], 2)

    def test_187_to_81_shape(self):
        # The 16 Dec shape from REPORT.md: 187 leg instances on
        # 81 unique events. Fetch count is the unique event count.
        legs = []
        for i in range(187):
            legs.append(leg(eid=f"sr:match:{i % 81}",
                            outcome=f"Over {1.5 + (i // 81)}"))
        plan = D.prefetch_plan(legs)
        self.assertEqual(len(plan["fetch"]), 81)
        self.assertEqual(plan["counts"]["leg_instances"], 187)

    def test_cap_counts_unique_uncached_events_only(self):
        # The staged fix for the backfill candidate cap: duplicate
        # legs must not eat cap slots.
        legs = [leg()] * 29 + [leg(eid="sr:match:2"),
                               leg(eid="sr:match:3")]
        plan = D.prefetch_plan(legs, cap=2)
        self.assertEqual(plan["fetch"], ["sr:match:1", "sr:match:2"])
        self.assertEqual(plan["capped_out"], ["sr:match:3"])

    def test_cached_and_unresolved_are_counted_not_fetched(self):
        legs = [leg(), leg(eid="sr:match:2"), leg(eid="")]
        plan = D.prefetch_plan(legs, cached=["sr:match:1"])
        self.assertEqual(plan["fetch"], ["sr:match:2"])
        self.assertEqual(plan["counts"]["cached_events"], 1)
        self.assertEqual(plan["counts"]["unresolved_legs"], 1)

    def test_resolve_runs_once_per_unique_leg(self):
        calls = []

        def resolve(one_leg):
            calls.append(one_leg["eventId"])
            return "sr:match:9"

        plan = D.prefetch_plan([leg(eid=""), leg(eid=""),
                                leg(eid="", outcome="Under 2.5")],
                               resolve=resolve)
        self.assertEqual(len(calls), 2)
        self.assertEqual(plan["fetch"], ["sr:match:9"])

    def test_order_is_first_seen(self):
        legs = [leg(eid="sr:match:3"), leg(eid="sr:match:1"),
                leg(eid="sr:match:3", outcome="Under 2.5")]
        self.assertEqual(D.prefetch_plan(legs)["fetch"],
                         ["sr:match:3", "sr:match:1"])

    def test_stats_keep_rate_limited_apart_from_fetched(self):
        plan = D.prefetch_plan([leg(), leg(eid="sr:match:2")])
        stats = D.prefetch_stats(plan, fetched=1, errors=0,
                                 rate_limited=1)
        self.assertEqual(stats["fetched"], 1)
        self.assertEqual(stats["rate_limited"], 1)

    def test_bad_cap_rejected(self):
        with self.assertRaises(ValueError):
            D.prefetch_plan([leg()], cap=-1)


def ev(eid, home="Alpha", away="Beta", tourney="League One",
       category="England", venue="Alpha Park"):
    return {"eventId": eid, "home_name": home, "away_name": away,
            "tournament_name": tourney, "category_name": category,
            "venue_name": venue}


IDS = {"home_team": "t:alpha", "away_team": "t:beta",
       "tournament": "tr:1", "category": "c:eng",
       "venue": "v:alpha"}


class TestEntityDedupQueue(unittest.TestCase):
    def test_fetch_one_infer_the_rest_with_provenance(self):
        q = D.EntityDedupQueue([ev("e1"), ev("e2"), ev("e3")])
        self.assertEqual(q.next_fetch_batch(10), ["e1"])
        q.record_fetched("e1", IDS)
        rows = q.infer_ready()
        self.assertEqual([r["eventId"] for r in rows], ["e2", "e3"])
        for row in rows:
            self.assertEqual(row["provenance"], "inferred")
            self.assertFalse(row["fetched"])
            self.assertEqual(row["ids"]["home_team"], "t:alpha")
            self.assertEqual(
                row["sources"]["home_team"]["inferred_from_eventId"],
                "e1")
        self.assertEqual(q.counts()["fetched"], 1)
        self.assertEqual(q.counts()["inferred"], 2)

    def test_home_and_away_share_the_team_registry(self):
        q = D.EntityDedupQueue([
            ev("e1"),
            ev("e2", home="Beta", away="Alpha", venue="Beta Park")])
        q.record_fetched("e1", IDS)
        # Beta and Alpha are known as teams from e1. Only the venue
        # is unknown, so e2 still queues until a fetch teaches it.
        self.assertEqual(q.event_state("e2"), "queued_unknown")
        batch = q.next_fetch_batch(5)
        self.assertEqual(batch, ["e2"])

    def test_name_clash_fails_closed_and_revokes_inference(self):
        q = D.EntityDedupQueue([
            ev("e1"), ev("e2"),
            ev("e3", home="Alpha", away="Gamma", venue="Other Park")])
        q.record_fetched("e1", IDS)
        rows = q.infer_ready()
        self.assertEqual([r["eventId"] for r in rows], ["e2"])
        # e3 teaches a second Alpha id. The name now clashes.
        result = q.record_fetched("e3", {
            "home_team": "t:alpha-other", "away_team": "t:gamma",
            "tournament": "tr:1", "category": "c:eng",
            "venue": "v:other"})
        self.assertEqual(len(result["clashes"]), 1)
        self.assertEqual(result["clashes"][0]["name"], "Alpha")
        # The earlier inference from Alpha is revoked, and e2 is
        # back in the fetch queue. It is never inferred again.
        self.assertEqual(result["revoked"], ["e2"])
        self.assertEqual(q.event_state("e2"), "queued_clash")
        self.assertEqual(q.infer_ready(), [])
        self.assertIn("e2", q.next_fetch_batch(5))

    def test_spelling_variant_is_unknown_not_matched(self):
        q = D.EntityDedupQueue([ev("e1"), ev("e2", home="ALPHA")])
        q.record_fetched("e1", IDS)
        self.assertEqual(q.event_state("e2"), "queued_unknown")

    def test_missing_name_queues_never_infers(self):
        q = D.EntityDedupQueue([ev("e1"), ev("e2", venue="")])
        q.record_fetched("e1", IDS)
        self.assertEqual(q.event_state("e2"), "queued_missing_name")
        self.assertEqual(q.infer_ready(), [])

    def test_greedy_batch_prefers_events_that_teach_more(self):
        q = D.EntityDedupQueue([
            ev("e1"), ev("e2", home="Gamma", away="Delta",
                         tourney="League Two", category="Scotland",
                         venue="Gamma Park")])
        # Both teach five new names. Tie breaks on eventId.
        self.assertEqual(q.next_fetch_batch(1), ["e1"])
        q.record_fetched("e1", IDS)
        self.assertEqual(q.next_fetch_batch(1), ["e2"])

    def test_record_is_idempotent_and_conflict_raises(self):
        q = D.EntityDedupQueue([ev("e1")])
        q.record_fetched("e1", IDS)
        again = q.record_fetched("e1", IDS)
        self.assertEqual(again, {"clashes": [], "revoked": []})
        with self.assertRaises(ValueError):
            q.record_fetched("e1", dict(IDS, home_team="t:other"))

    def test_state_round_trip_and_atomic_save(self):
        q = D.EntityDedupQueue([ev("e1"), ev("e2")])
        q.record_fetched("e1", IDS)
        q.infer_ready()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            D.save_state_atomic(path, q.to_state())
            self.assertFalse(os.path.exists(path + ".tmp"))
            q2 = D.EntityDedupQueue([ev("e1"), ev("e2")])
            q2.load_state(D.load_state(path))
        self.assertEqual(q2.event_state("e1"), "fetched")
        self.assertEqual(q2.event_state("e2"), "inferred")
        self.assertEqual(q2.counts(), q.counts())

    def test_duplicate_event_id_rejected(self):
        with self.assertRaises(ValueError):
            D.EntityDedupQueue([ev("e1"), ev("e1")])


def fx(fid, season="s:2026", home="t:1", away="t:2", prev="m:99",
       families=None):
    row = {"fixture_id": fid, "season_id": season,
           "home_team_id": home, "away_team_id": away,
           "previous_match_id": prev}
    if families is not None:
        row["families"] = families
    return row


class TestLivescoreUnits(unittest.TestCase):
    def test_season_families_once_per_season(self):
        plan = D.livescore_units([fx("f1"), fx("f2", home="t:3",
                                              away="t:4", prev="m:98"),
                                  fx("f3", season="s:2025")])
        keys = [u["key"] for u in plan["units"]]
        self.assertEqual(keys.count("livescore|referee|s:2026"), 1)
        self.assertEqual(keys.count("livescore|topcards|s:2026"), 1)
        self.assertEqual(keys.count("livescore|referee|s:2025"), 1)
        referee = [u for u in plan["units"]
                   if u["key"] == "livescore|referee|s:2026"][0]
        self.assertEqual(referee["waiters"], ["f1", "f2"])

    def test_h2h_pair_is_unordered_inside_one_season(self):
        plan = D.livescore_units([
            fx("f1", families=["h2h"]),
            fx("f2", home="t:2", away="t:1", families=["h2h"]),
            fx("f3", season="s:2025", families=["h2h"])])
        keys = sorted(u["key"] for u in plan["units"])
        self.assertEqual(keys, ["livescore|h2h|s:2025|t:1:t:2",
                                "livescore|h2h|s:2026|t:1:t:2"])

    def test_squad_once_per_team_per_season(self):
        plan = D.livescore_units([
            fx("f1", families=["squad"]),
            fx("f2", away="t:3", families=["squad"])])
        keys = sorted(u["key"] for u in plan["units"])
        self.assertEqual(keys, ["livescore|squad|s:2026|t:1",
                                "livescore|squad|s:2026|t:2",
                                "livescore|squad|s:2026|t:3"])

    def test_player_stats_once_per_previous_match(self):
        plan = D.livescore_units([
            fx("f1", families=["player_stats"]),
            fx("f2", families=["player_stats"])])
        self.assertEqual(len(plan["units"]), 1)
        self.assertEqual(plan["units"][0]["waiters"], ["f1", "f2"])

    def test_missing_ids_are_unresolved_never_guessed(self):
        plan = D.livescore_units([fx("f1", season="", home="")])
        self.assertEqual(plan["units"],
                         [u for u in plan["units"]
                          if u["family"] == "player_stats"])
        self.assertGreater(plan["counts"]["unresolved"], 0)

    def test_self_pair_is_unresolved(self):
        plan = D.livescore_units([fx("f1", away="t:1",
                                     families=["h2h"])])
        self.assertEqual(plan["units"], [])
        self.assertEqual(plan["counts"]["unresolved"], 1)

    def test_done_units_are_not_planned_again(self):
        first = D.livescore_units([fx("f1")])
        done = [u["key"] for u in first["units"]]
        second = D.livescore_units([fx("f1"), fx("f2")], done=done)
        self.assertEqual(second["counts"]["already_done_units"],
                         len(done))
        self.assertEqual(second["counts"]["todo_units"], 0)


class TestUnitClaims(unittest.TestCase):
    def test_one_owner_at_a_time(self):
        claims = D.UnitClaims()
        self.assertTrue(claims.claim("k1", "job-a", now=100))
        self.assertFalse(claims.claim("k1", "job-b", now=101))
        self.assertTrue(claims.claim("k1", "job-a", now=102))

    def test_expired_lease_can_be_taken(self):
        claims = D.UnitClaims()
        claims.claim("k1", "job-a", now=100, lease_s=60)
        self.assertFalse(claims.claim("k1", "job-b", now=159))
        self.assertTrue(claims.claim("k1", "job-b", now=161))

    def test_done_is_final_and_release_frees(self):
        claims = D.UnitClaims()
        claims.claim("k1", "job-a", now=0)
        claims.complete("k1", "job-a")
        self.assertFalse(claims.claim("k1", "job-b", now=10 ** 9))
        claims.claim("k2", "job-a", now=0)
        claims.release("k2", "job-a")
        self.assertTrue(claims.claim("k2", "job-b", now=1))

    def test_complete_by_wrong_owner_raises(self):
        claims = D.UnitClaims()
        claims.claim("k1", "job-a", now=0)
        with self.assertRaises(ValueError):
            claims.complete("k1", "job-b")

    def test_state_round_trip(self):
        claims = D.UnitClaims()
        claims.claim("k1", "job-a", now=0)
        claims.claim("k2", "job-a", now=0)
        claims.complete("k2", "job-a")
        again = D.UnitClaims(claims.to_state())
        self.assertFalse(again.claim("k2", "job-b", now=1))
        self.assertFalse(again.claim("k1", "job-b", now=1))


class TestStagingSafety(unittest.TestCase):
    def test_module_has_no_network_or_process_surface(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "accel_dedup_stage.py")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        imports = [ln.strip() for ln in source.splitlines()
                   if ln.startswith(("import ", "from "))]
        self.assertEqual(imports, ["import json", "import os"])
        for banned in ("eval(", "exec(", "pickle."):
            self.assertNotIn(banned, source)


if __name__ == "__main__":
    unittest.main()
