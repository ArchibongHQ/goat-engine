import json
import os
import pathlib
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import oracle_xg_plumbing as o
import xg_provenance as xgp
import story_selector as ss


class FakeProc(object):
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class T(unittest.TestCase):
    def test_src_preserved_google_ai_low(self):
        ev=[{"eventId":"1","home":"Arsenal","away":"Chelsea"}]
        c=o.apply_table(ev,{"Arsenal":{"xgf":2.1,"xga":.9,"src":"understat"},
                            "Chelsea":{"xgf":1.4,"xga":1.2,"src":"google_ai"}})
        self.assertEqual(c["fixtures_both_sides"],1)
        self.assertEqual(ev[0]["xg"]["away"]["confidence"],"low")
        self.assertEqual(ev[0]["xg"]["away"]["src"],"google_ai")
        self.assertEqual(ev[0]["xg"]["away"]["kind"],"proxy")
        self.assertFalse(ev[0]["xg"]["away"]["measured"])
        self.assertTrue(ev[0]["xg"]["away"]["low_confidence"])
        self.assertEqual(ev[0]["xg"]["away"]["weight"],0.5)
        self.assertEqual(ev[0]["xg"]["home"]["kind"],"real")
        self.assertTrue(ev[0]["xg"]["home"]["measured"])
        self.assertEqual(ev[0]["xg"]["home"]["weight"],1.0)
        self.assertEqual(c["by_src"],{"understat":1,"google_ai":1})
    def test_missing_named(self):
        ev=[{"eventId":"2","home":"A","away":"B"}]
        c=o.apply_table(ev,{})
        self.assertEqual(len(c["missing"]),2)
    def test_cap_parity(self):
        self.assertEqual(o.ACQUIRE_CAP, 40)
        self.assertEqual(o.GAPFILL_CAP, 60)
        self.assertEqual(o.ACQUIRE_CAP_ENV, "ORACLE_XG_FALLBACK_MAX_TEAMS")
        self.assertEqual(o.GAPFILL_CAP_ENV, "ORACLE_GAPFILL_XG_MAX_TEAMS")
        self.assertNotEqual(getattr(o, "CAP", None), 25)


class T2(unittest.TestCase):
    def test_bad_values_rejected(self):
        ev=[{"eventId":"3","home":"A","away":"B"}]
        c=o.apply_table(ev,{"A":{"xgf":float("nan"),"xga":1,"src":"x"},"B":{"xgf":99,"xga":-5,"src":"y"}})
        self.assertEqual(c["fixtures_both_sides"],0)
    def test_manifest_covers_lib(self):
        m=json.loads((pathlib.Path(o.TOOLS)/"HASH_MANIFEST.json").read_text())
        self.assertEqual(o.hash_manifest(),m)


class T3Malformed(unittest.TestCase):
    """Main malformed-shape tests kept in the merge union.

    Test-change-reason: main cap 25 is superseded by PR 1220 cap
    parity 40 acquire and 60 gapfill, already asserted by
    test_cap_parity; the malformed-shape tests below are main-only
    and stay verbatim in intent.
    """
    def test_apply_table_unhashable_src(self):
        ev=[{"eventId":"1","home":"Arsenal","away":"Chelsea"}]
        c=o.apply_table(ev,{"Arsenal":{"xgf":2.1,"xga":.9,"src":["fotmob"]},
                            "Chelsea":{"xgf":1.4,"xga":1.2,"src":{"x":1}}})
        self.assertEqual(c["by_src"],{"unknown":2})
    def test_apply_fd_malformed_shapes(self):
        ev=[{"eventId":"1","home":"A","away":"B"},"bad"]
        c=o.apply_football_data(ev,{"features":{"1":{"fd_home":["bad"],"fd_away":{}}}})
        self.assertEqual(c["matched"],0)
        self.assertNotIn("oracle_football_data",ev[0])
        self.assertEqual(o.apply_football_data(ev,["bad"])["matched"],0)
        self.assertEqual(o.apply_football_data(ev,{"features":["bad"]})["matched"],0)
    def test_empty_hash_manifest_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = pathlib.Path(tmp)
            (tools / "HASH_MANIFEST.json").write_text("{}")
            old = o.TOOLS
            try:
                o.TOOLS = tools
                with self.assertRaises(ValueError):
                    o.hash_manifest()
            finally:
                o.TOOLS = old


class FootballDataTests(unittest.TestCase):
    def test_stale_catchup_mirrors_oracle(self):
        import time
        now = time.time() * 1000
        self.assertTrue(o.fd_needs_fetch({}, now))
        self.assertFalse(o.fd_needs_fetch(
            {"at": "2999-01-01T00:00:00Z", "complete": True}, now) is False)
    def test_apply_preserves_source(self):
        events = [{"eventId": "sr:match:1", "home": "A", "away": "B"}]
        payload = {"features": {"sr:match:1": {
            "fd_home": {"xg_for": 1.5, "xg_against": 1.1, "elo": 1500},
            "fd_away": {"xg_for": 1.2, "xg_against": 1.4, "elo": 1490}}}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 1)
        self.assertEqual(events[0]["xg"]["home"]["src"], "football-data")
        self.assertEqual(events[0]["xg"]["home"]["kind"], "real")
        self.assertEqual(events[0]["xg"]["home"]["weight"], 0.5)  # written weight aligns with selector cap
        self.assertTrue(events[0]["xg"]["home"]["measured"])
        self.assertFalse(events[0]["xg"]["home"]["low_confidence"])

    def test_confirmed_aliases_seed_team_map_identity_safe(self):
        # 1 Jan 2027: three generic-word refusals split the counts,
        # verdicts 32 against Oracle applied 29. Supplied Oracle
        # code stays verbatim; plumbing seeds confirmed alias
        # entries into the run team_map the matcher tries first.
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            (fd / "team_map.json").write_text(json.dumps({
                "teams": {"E2|uid:23957": {"div": "E2",
                                            "fd_team": "AFC Wimbledon"}},
                "leagues": {}, "names": {}}), encoding="utf-8")
            added = o.seed_confirmed_fd_aliases(fd)
            self.assertEqual(added, 3)
            team_map = json.loads(
                (fd / "team_map.json").read_text(encoding="utf-8"))
            teams = team_map["teams"]
            self.assertEqual(
                teams["E2|uid:23957"]["fd_team"], "AFC Wimbledon")
            self.assertEqual(
                teams["E2|lg:24|peterborough united"]["fd_team"],
                "Peterboro")
            self.assertEqual(
                teams["E2|lg:24|bradford city fc"]["fd_team"],
                "Bradford")
            self.assertEqual(
                teams["E3|lg:25|rotherham united"]["fd_team"],
                "Rotherham")
            for key in ("E2|lg:24|peterborough united",
                        "E2|lg:24|bradford city fc",
                        "E3|lg:25|rotherham united"):
                self.assertEqual(teams[key]["how"], "plumbing-confirmed")
            # Idempotent: a second seed adds nothing and keeps bytes.
            before = (fd / "team_map.json").read_bytes()
            self.assertEqual(o.seed_confirmed_fd_aliases(fd), 0)
            self.assertEqual((fd / "team_map.json").read_bytes(), before)

    def test_seeded_aliases_match_in_oracle_matcher(self):
        # The verbatim Oracle matcher accepts the three fixtures
        # once plumbing seeds the confirmed entries. No Oracle
        # tree file is edited.
        import importlib.util
        tools = pathlib.Path(__file__).resolve().parents[1] / "oracle_xg"
        sys.path.insert(0, str(tools))
        try:
            spec = importlib.util.spec_from_file_location(
                "fd_features_probe", tools / "football_data_features.py")
            feats = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(feats)
        finally:
            sys.path.remove(str(tools))
        def row(div, team):
            return {"div": div, "team": team, "country": "ENG",
                    "key": team.lower(), "elo": 1500.0, "elo_n": 20,
                    "last_date": "2026-12-26"}
        table = {"as_of": "2027-01-01", "teams": {
            "E2|AFC Wimbledon": row("E2", "AFC Wimbledon"),
            "E2|Peterboro": row("E2", "Peterboro"),
            "E2|Wigan": row("E2", "Wigan"),
            "E2|Bradford": row("E2", "Bradford"),
            "E3|Colchester": row("E3", "Colchester"),
            "E3|Rotherham": row("E3", "Rotherham")}}
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            (fd / "team_map.json").write_text(json.dumps({
                "teams": {
                    "E2|lg:24|afc wimbledon": {
                        "div": "E2", "fd_team": "AFC Wimbledon"},
                    "E2|lg:24|wigan athletic": {
                        "div": "E2", "fd_team": "Wigan"},
                    "E3|lg:25|colchester united": {
                        "div": "E3", "fd_team": "Colchester"}},
                "leagues": {}, "names": {}}), encoding="utf-8")
            o.seed_confirmed_fd_aliases(fd)
            team_map = json.loads(
                (fd / "team_map.json").read_text(encoding="utf-8"))
        for home, away, hint in (
                ("AFC Wimbledon", "Peterborough United", "24"),
                ("Wigan Athletic", "Bradford City FC", "24"),
                ("Colchester United", "Rotherham United", "25")):
            h, a, how = feats.match_fixture(
                home, away, hint, table, team_map)
            self.assertIsNotNone(h, (home, away, how))
            self.assertIsNotNone(a, (home, away, how))
            self.assertIn("map", how)

    def test_seed_refuses_corrupt_or_missing_team_map_by_name(self):
        # Review 1 Jan 2027: corrupt map was wiped to three keys
        # and the Oracle loader then refused the file outright.
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(fd)
            (fd / "team_map.json").write_text("{corrupt",
                                              encoding="utf-8")
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(fd)
            self.assertEqual(
                (fd / "team_map.json").read_text(encoding="utf-8"),
                "{corrupt")
            (fd / "team_map.json").write_text(json.dumps(
                {"teams": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(fd)

    def test_seed_refuses_conflicting_existing_entry_by_name(self):
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            (fd / "team_map.json").write_text(json.dumps({
                "teams": {"E2|lg:24|peterborough united": {
                    "div": "E2", "fd_team": "Wrong Town"}},
                "leagues": {}, "names": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(fd)
            teams = json.loads((fd / "team_map.json").read_text(
                encoding="utf-8"))["teams"]
            self.assertEqual(
                teams["E2|lg:24|peterborough united"]["fd_team"],
                "Wrong Town")

    def test_apply_names_matched_fixture_with_invalid_values(self):
        events = [{"eventId": "sr:match:1", "home": "Alpha",
                   "away": "Beta"},
                  {"eventId": "sr:match:2", "home": "Gamma",
                   "away": "Delta"}]
        payload = {"matched": 2, "covered": 2, "features": {
            "sr:match:1": {
                "fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                "fd_away": {"xg_for": 1.2, "xg_against": 1.4}},
            "sr:match:2": {
                "fd_home": {"xg_for": 99.0, "xg_against": 1.1},
                "fd_away": {"xg_for": 1.2, "xg_against": 99.0}}}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 1)
        self.assertTrue(counts["reconciliation"]["reconciles"])
        self.assertEqual(counts["refused_fixtures"][0]["fixture"],
                         "Gamma v Delta")

    def test_seed_conflict_covers_sporty_names(self):
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            (fd / "team_map.json").write_text(json.dumps({
                "teams": {"E2|lg:24|peterborough united": {
                    "div": "E2", "fd_team": "Peterboro",
                    "sporty_names": ["Wrong Town"]}},
                "leagues": {}, "names": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(fd)

    def test_apply_reconciliation_names_every_gap(self):
        # Pre-stamped event, id-keyed feature, covered excess and
        # one invalid side must each be named, never a bare false.
        events = [
            {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
             "oracle_football_data": {"stale": True}},
            {"eventId": "sr:match:2", "id": "alt2", "home": "Gamma",
             "away": "Delta"},
            {"eventId": "sr:match:3", "home": "Epsilon",
             "away": "Zeta"}]
        payload = {"matched": 3, "covered": 5, "features": {
            "sr:match:1": {
                "fd_home": {"xg_for": 99.0, "xg_against": 1.0},
                "fd_away": {"xg_for": 1.0, "xg_against": 99.0}},
            "alt2": {
                "fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                "fd_away": {"xg_for": 1.2, "xg_against": 1.4}},
            "sr:match:3": {
                "fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                "fd_away": {"xg_for": 99.0, "xg_against": 1.4}}}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 2)
        refused = {r["fixture"] for r in counts["refused_fixtures"]}
        self.assertIn("Alpha v Beta", refused)
        self.assertNotIn("Gamma v Delta", refused)
        partial = {r["fixture"] for r in counts["partial_fixtures"]}
        self.assertIn("Epsilon v Zeta", partial)
        rec = counts["reconciliation"]
        self.assertFalse(rec["reconciles"])
        self.assertEqual(rec["gap_count"], 2)
        self.assertIn("covered_excess", rec["gap_reason"])

    def test_seed_sporty_names_shape_strict_and_ancestor_link(self):
        with tempfile.TemporaryDirectory() as td:
            fd = pathlib.Path(td)
            for names in ("Peterborough United",
                          {"Peterborough United": True}, None):
                entry = {"div": "E2", "fd_team": "Peterboro"}
                if names is not None:
                    entry["sporty_names"] = names
                (fd / "team_map.json").write_text(json.dumps({
                    "teams": {"E2|lg:24|peterborough united": entry},
                    "leagues": {}, "names": {}}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    o.seed_confirmed_fd_aliases(fd)
            real = fd / "real" / "football_data_uk"
            real.mkdir(parents=True)
            (real / "team_map.json").write_text(json.dumps(
                {"teams": {}, "leagues": {}, "names": {}}),
                encoding="utf-8")
            link = fd / "link"
            link.symlink_to(fd / "real", target_is_directory=True)
            with self.assertRaises(ValueError):
                o.seed_confirmed_fd_aliases(
                    link / "football_data_uk")

    def test_apply_unnamed_event_never_matches_none_feature(self):
        events = [{"home": "Alpha", "away": "Beta"},
                  {"home": "Gamma", "away": "Delta"}]
        payload = {"matched": 1, "covered": 1, "features": {
            None: {"fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                   "fd_away": {"xg_for": 1.2, "xg_against": 1.4}}}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 0)
        self.assertEqual(len(counts["refused_fixtures"]), 2)

    def test_apply_string_missing_identity_and_duplicate_conflict(self):
        block = {"fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                 "fd_away": {"xg_for": 1.2, "xg_against": 1.4}}
        events = [{"eventId": "None", "home": "Alpha", "away": "Beta"},
                  {"eventId": "sr:match:1", "home": "Alpha",
                   "away": "Beta"},
                  {"eventId": "sr:match:1", "home": "Gamma",
                   "away": "Delta"}]
        payload = {"matched": 2, "covered": 2, "features": {
            "None": block, "sr:match:1": block}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 0)
        for ev in events:
            self.assertNotIn("oracle_football_data", ev)
        # Refused rows name real fixtures only, no phantom rows
        # from missing-spelling feature keys, counts reconcile.
        self.assertNotIn("None v None", [r["fixture"] for r in
                                         counts["refused_fixtures"]])
        rec = counts["reconciliation"]
        self.assertEqual(rec["matched"] + rec["refused_covered"]
                         + rec["gap_count"], rec["covered"])
        if not rec["reconciles"]:
            self.assertTrue(rec["gap_reason"])
        # Malformed identity types refuse, never stamp.
        for bad in (["sr:1"], True, 1.0, {"a": 1}):
            evs = [{"eventId": bad, "home": "Alpha", "away": "Beta"}]
            c = o.apply_football_data(evs, {"covered": 1, "features": {
                str(bad): block}})
            self.assertEqual(c["matched"], 0, bad)
            self.assertNotIn("oracle_football_data", evs[0])
        # Invented refused key naming no fixture cannot close
        # a coverage gap.
        c = o.apply_football_data(
            [{"eventId": 123, "home": "Alpha", "away": "Beta"}],
            {"covered": 1, "features": {},
             "refused_covered": {"999": "invented"}})
        self.assertEqual(c["refused_fixtures"], [])
        self.assertFalse(c["reconciliation"]["reconciles"])
        self.assertEqual(c["reconciliation"]["gap_count"], 1)
        reasons = {r["reason"] for r in counts["refused_fixtures"]}
        self.assertIn("event_identity_missing", reasons)
        self.assertIn("duplicate_conflicting_fixture", reasons)

    def test_apply_identity_rule_shared_both_fields(self):
        block = {"fd_home": {"xg_for": 1.5, "xg_against": 1.1},
                 "fd_away": {"xg_for": 1.2, "xg_against": 1.4}}
        events = [
            {"eventId": "sr:valid", "id": "None",
             "home": "Alpha", "away": "Beta"},
            {"eventId": "sr:1", "home": "Alpha", "away": "Beta"},
            {"eventId": "sr:2", "id": "sr:1",
             "home": "Gamma", "away": "Delta"},
            {"eventId": " none ", "home": "Epsilon", "away": "Zeta"},
            {"eventId": "sr:3", "home": ["bad"], "away": "Beta"}]
        payload = {"matched": 3, "covered": 3, "features": {
            "None": block, "sr:1": block, "none": block,
            "sr:3": block}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 0)
        for ev in events:
            self.assertNotIn("oracle_football_data", ev)
        # Refused rows name real fixtures only, no phantom rows
        # from missing-spelling feature keys, counts reconcile.
        self.assertNotIn("None v None", [r["fixture"] for r in
                                         counts["refused_fixtures"]])
        rec = counts["reconciliation"]
        self.assertEqual(rec["matched"] + rec["refused_covered"]
                         + rec["gap_count"], rec["covered"])
        if not rec["reconciles"]:
            self.assertTrue(rec["gap_reason"])
        # Malformed identity types refuse, never stamp.
        for bad in (["sr:1"], True, 1.0, {"a": 1}):
            evs = [{"eventId": bad, "home": "Alpha", "away": "Beta"}]
            c = o.apply_football_data(evs, {"covered": 1, "features": {
                str(bad): block}})
            self.assertEqual(c["matched"], 0, bad)
            self.assertNotIn("oracle_football_data", evs[0])

    def test_apply_counts_reconcile_by_fixture_name(self):
        events = [
            {"eventId": "sr:match:1", "home": "AFC Wimbledon",
             "away": "Peterborough United"},
            {"eventId": "sr:match:2", "home": "Wigan Athletic",
             "away": "Bradford City FC"},
            {"eventId": "sr:match:3", "home": "Nowhere",
             "away": "Elsewhere"}]
        payload = {
            "matched": 1, "covered": 2,
            "features": {"sr:match:1": {
                "fd_home": {"xg_for": 1.5, "xg_against": 1.1,
                            "elo": 1500},
                "fd_away": {"xg_for": 1.2, "xg_against": 1.4,
                            "elo": 1490}}},
            "refused_covered": {
                "sr:match:2": "'Bradford City FC' differs only by "
                              "generic word(s) ['city']"}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 1)
        self.assertEqual(counts["matched_fixtures"],
                         ["AFC Wimbledon v Peterborough United"])
        self.assertEqual(counts["refused_fixtures"], [{
            "fixture": "Wigan Athletic v Bradford City FC",
            "eventId": "sr:match:2",
            "reason": "'Bradford City FC' differs only by generic "
                      "word(s) ['city']"}])
        rec = counts["reconciliation"]
        self.assertEqual(rec["covered"], 2)
        self.assertEqual(rec["matched"], 1)
        self.assertEqual(rec["refused_covered"], 1)
        self.assertTrue(rec["reconciles"])


class CloudGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        self.path = pathlib.Path(self.run_dir) / ".tmp" / "xg" / "team_xg_table.json"
        self.path.parent.mkdir(parents=True)
        self.local = {"A": {"xgf": 1.5, "xga": 1.1, "src": "understat"},
                      "B": {"xgf": 1.2, "xga": 1.3, "src": "fotmob"}}
        self.path.write_text(json.dumps(self.local), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_incoming_never_overwrites_local_named_refusal(self):
        r = o.guard_cloud_team_xg_table(self.run_dir, {})
        self.assertTrue(r["refused"])
        self.assertFalse(r["accepted"])
        self.assertEqual(r["reason"], "refused_empty_incoming_table")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         self.local)
        self.assertTrue(pathlib.Path(r["rebuild_path"]).exists())

    def test_shrinking_incoming_never_overwrites_larger_local(self):
        r = o.guard_cloud_team_xg_table(
            self.run_dir, {"A": {"xgf": 1.5, "xga": 1.1, "src": "understat"}})
        self.assertTrue(r["refused"])
        self.assertEqual(r["reason"], "refused_shrinking_incoming_table")
        self.assertEqual(r["local_rows"], 2)
        self.assertEqual(r["incoming_rows"], 1)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         self.local)
        self.assertTrue(pathlib.Path(r["rebuild_path"]).exists())

    def test_non_empty_non_shrinking_accepted_atomic_write(self):
        incoming = dict(self.local, C={"xgf": 1.4, "xga": 1.2, "src": "fotmob"})
        r = o.guard_cloud_team_xg_table(self.run_dir, incoming)
        self.assertTrue(r["accepted"])
        self.assertFalse(r["refused"])
        self.assertEqual(r["incoming_rows"], 3)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         incoming)

    def test_malformed_incoming_refused_named(self):
        r = o.guard_cloud_team_xg_table(self.run_dir, None)
        self.assertTrue(r["refused"])
        self.assertEqual(r["reason"], "refused_malformed_incoming_table")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         self.local)


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        o.write_teams_file(
            [{"home": "Team %02d" % i, "away": "Away %02d" % i}
             for i in range(50)], self.run_dir)
        xgdir = pathlib.Path(self.run_dir) / ".tmp" / "xg"
        xgdir.mkdir(parents=True, exist_ok=True)
        (xgdir / "team_xg_table.json").write_text(json.dumps(
            {"Team 00": {"xgf": 1.5, "xga": 1.1, "src": "understat"}}))
        (xgdir / "ai_mode_xg.json").write_text(json.dumps(
            {"Away 00": {"xgf": 1.2, "xga": 1.3, "src": "google_ai"}}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_transient_permission_error_retried(self):
        calls = {"n": 0}
        def runner(cmd, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError(13, "file in use")
            return FakeProc(0)
        results = o.run_oracle_chain(self.run_dir, runner=runner,
                                     retry_delay=0)
        self.assertEqual(results[0]["attempts"], 2)
        self.assertTrue(results[0]["ok"])
        self.assertEqual(results[0]["returncode"], 0)
        self.assertEqual(results[0]["exit_code"], 0)
        status = o.chain_status(results)
        self.assertTrue(status["ok"])
        self.assertEqual(status["exit_code"], 0)

    def test_exit_one_never_reported_success_stderr_surfaced(self):
        def runner(cmd, **kwargs):
            return FakeProc(1, stderr="boom exit one")
        results = o.run_oracle_chain(self.run_dir, runner=runner,
                                     retries=0, retry_delay=0)
        ran = [r for r in results if not r.get("skipped")]
        self.assertTrue(all(r["returncode"] == 1 for r in ran))
        self.assertTrue(all(r["ok"] is False for r in ran))
        self.assertTrue(any(r.get("skipped") for r in results))
        self.assertIn("boom exit one", results[-1]["stderr"])
        self.assertIn("boom exit one", results[-1]["stderr_tail"])
        status = o.chain_status(results)
        self.assertFalse(status["ok"])
        self.assertEqual(status["exit_code"], 1)
        self.assertEqual(status["returncode"], 1)
        self.assertTrue(status["failed"])

    def test_transient_result_retried_bounded(self):
        calls = {"n": 0}
        def runner(cmd, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return FakeProc(1, stderr="[WinError 32] .tmp file in use")
            return FakeProc(0)
        results = o.run_oracle_chain(self.run_dir, runner=runner,
                                     retry_delay=0)
        self.assertEqual(results[0]["attempts"], 2)
        self.assertTrue(results[0]["ok"])
        self.assertTrue(o.chain_status(results)["ok"])

    def _run_env_capture(self, runner):
        return o.run_oracle_chain(self.run_dir, runner=runner,
                                  retries=0, retry_delay=0)

    def test_env_caps_parity_and_fallback_cap_40(self):
        # Pre-cover five teams so 45 remain; fallback file must cap at 40.
        teams = o.teams_of([{"home": "Team %02d" % i,
                             "away": "Away %02d" % i}
                            for i in range(50)])
        table = {t: {"xgf": 1.5, "xga": 1.1, "src": "understat"}
                 for t in teams[:5]}
        path = pathlib.Path(self.run_dir) / ".tmp" / "xg" / "team_xg_table.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(table), encoding="utf-8")
        seen = {"env": None, "capped": None, "cmds": []}
        old_acq = os.environ.pop(o.ACQUIRE_CAP_ENV, None)
        old_gap = os.environ.pop(o.GAPFILL_CAP_ENV, None)
        try:
            def runner(cmd, **kwargs):
                name = pathlib.Path(cmd[1]).name
                seen["cmds"].append(name)
                if seen["env"] is None:
                    seen["env"] = dict(kwargs.get("env") or {})
                if name == "fetch_xg_fallback.py" and seen["capped"] is None:
                    tf = cmd[cmd.index("--teams-file") + 1]
                    seen["capped"] = pathlib.Path(tf).read_text(
                        encoding="utf-8").splitlines()
                    return FakeProc(0, stdout="1/40 teams matched")
                return FakeProc(0)
            results = self._run_env_capture(runner)
        finally:
            if old_acq is not None:
                os.environ[o.ACQUIRE_CAP_ENV] = old_acq
            if old_gap is not None:
                os.environ[o.GAPFILL_CAP_ENV] = old_gap
        self.assertTrue(o.chain_status(results)["ok"])
        self.assertEqual(seen["env"].get(o.ACQUIRE_CAP_ENV), "40")
        self.assertEqual(seen["env"].get(o.GAPFILL_CAP_ENV), "60")
        self.assertEqual(len(seen["capped"]), 40)
        self.assertIn("fetch_xg_fallback.py", seen["cmds"])

    def test_single_ai_mode_owner_switch_skips_oracle_fallback(self):
        seen = []
        def runner(cmd, **kwargs):
            seen.append(pathlib.Path(cmd[1]).name)
            return FakeProc(0)
        old = os.environ.get(o.AI_MODE_OWNER_ENV)
        try:
            os.environ[o.AI_MODE_OWNER_ENV] = o.ODDXG_AI_MODE_OWNER
            results = self._run_env_capture(runner)
        finally:
            if old is None:
                os.environ.pop(o.AI_MODE_OWNER_ENV, None)
            else:
                os.environ[o.AI_MODE_OWNER_ENV] = old
        self.assertTrue(o.chain_status(results)["ok"])
        self.assertNotIn("fetch_xg_fallback.py", seen)
        self.assertEqual(o.xg_ai_mode_owner(), o.ORACLE_AI_MODE_OWNER)


class ProducerOwnerTests(unittest.TestCase):
    def test_default_builder_owns_or_delegates_xg_queries(self):
        import aimode_pack_producer as producer
        from unittest import mock
        fake_mod = types.ModuleType("google_ai_mode")

        def fake_pack(events, date, run_dir, structured_xg=None):
            return {"tiers": [
                {"tier": "xg_all_fixtures", "queries": 1,
                 "entries": [{"eventId": "e1", "team": "A"}]},
                {"tier": "rate_fields", "queries": 0, "entries": []}]}
        fake_mod.build_cloud_query_pack = fake_pack

        events = [{"eventId": "e1", "home": "A", "away": "B"}]
        with tempfile.TemporaryDirectory() as tmp:
            old = {k: os.environ.get(k) for k in
                   ("ORACLE_FOOTBALL_DATA", "ORACLE_XG_AI_MODE_OWNER")}
            try:
                os.environ["ORACLE_FOOTBALL_DATA"] = "0"
                os.environ.pop("ORACLE_XG_AI_MODE_OWNER", None)
                xgdir = pathlib.Path(tmp) / ".tmp" / "xg"
                xgdir.mkdir(parents=True, exist_ok=True)
                (xgdir / "team_xg_table.json").write_text(json.dumps({
                    "A": {"xgf": 1.5, "xga": 1.1, "src": "understat"},
                    "B": {"xgf": 1.2, "xga": 1.3, "src": "fotmob"}}))
                with mock.patch.dict(sys.modules,
                                     {"google_ai_mode": fake_mod}), \
                        mock.patch.object(
                            o, "run_oracle_chain",
                            return_value=[
                                {"cmd": "fetch_xg_fallback.py",
                                 "returncode": 0, "ok": True,
                                 "fallback_matched": 1,
                                 "residual_teams": 1},
                                {"cmd": "build_xg_table.py",
                                 "returncode": 0, "ok": True,
                                 "table_rows": 2}]):
                    pack = producer._default_builder(
                        [dict(e) for e in events], "2026-12-30", tmp)
                self.assertEqual(pack["xg_ai_mode_owner"],
                                 o.ORACLE_AI_MODE_OWNER)
                xg_tier = [t for t in pack["tiers"]
                           if t["tier"] == "xg_all_fixtures"][0]
                self.assertEqual(xg_tier["entries"], [])
                self.assertEqual(xg_tier["queries"], 0)
                self.assertEqual(xg_tier["delegated_to"],
                                 o.ORACLE_AI_MODE_OWNER)
                status = json.loads((pathlib.Path(tmp) /
                                     "oracle_xg_chain_status.json")
                                    .read_text(encoding="utf-8"))
                self.assertTrue(status["ok"])

                os.environ[o.AI_MODE_OWNER_ENV] = o.ODDXG_AI_MODE_OWNER
                with mock.patch.dict(sys.modules,
                                     {"google_ai_mode": fake_mod}), \
                        mock.patch.object(
                            o, "run_oracle_chain",
                            return_value=[
                                {"cmd": "fetch_xg_fallback.py",
                                 "returncode": 0, "ok": True,
                                 "fallback_matched": 1,
                                 "residual_teams": 1},
                                {"cmd": "build_xg_table.py",
                                 "returncode": 0, "ok": True,
                                 "table_rows": 2}]):
                    pack = producer._default_builder(
                        [dict(e) for e in events], "2026-12-30", tmp)
                self.assertEqual(pack["xg_ai_mode_owner"],
                                 o.ODDXG_AI_MODE_OWNER)
                xg_tier = [t for t in pack["tiers"]
                           if t["tier"] == "xg_all_fixtures"][0]
                self.assertEqual(len(xg_tier["entries"]), 1)
                self.assertEqual(xg_tier["queries"], 1)
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


class ProvenanceBridgeTests(unittest.TestCase):
    def test_classify_google_ai_never_measured_even_if_kind_real(self):
        cls = xgp.classify_xg(source="google_ai", kind="real")
        self.assertEqual(cls["kind"], "proxy")
        self.assertEqual(cls["weight"], 0.5)
        self.assertEqual(cls["source"], "google_ai")
        self.assertFalse(cls["measured"])
        self.assertTrue(cls["low_confidence"])
        gismo = xgp.classify_xg(source="gismo-proxy-recent5")
        self.assertEqual((gismo["kind"], gismo["weight"]), ("proxy", 0.5))
        self.assertFalse(gismo["measured"])
        mir = xgp.classify_xg(source="mirrored")
        self.assertEqual((mir["kind"], mir["weight"]), ("mirrored", 0.25))
        self.assertFalse(mir["measured"])
        real = xgp.classify_xg(source="understat")
        self.assertEqual((real["kind"], real["weight"]), ("real", 1.0))
        self.assertTrue(real["measured"])

    def test_per_side_labels_and_story_selector_bridge(self):
        ev = [{"eventId": "e1", "home": "Arsenal", "away": "Chelsea",
               "league": "Premier League", "stats": {},
               "external": {}, "marketCount_listing": 10,
               "odds": {"markets": []}}]
        o.apply_table(ev, {
            "Arsenal": {"xgf": 2.0, "xga": 0.9, "src": "understat", "n": 10},
            "Chelsea": {"xgf": 1.2, "xga": 1.4, "src": "google_ai", "n": 8}})
        pair = ev[0]["xg"]
        self.assertEqual(pair["home"]["src"], "understat")
        self.assertEqual(pair["away"]["src"], "google_ai")
        self.assertEqual(pair["home"]["kind"], "real")
        self.assertEqual(pair["away"]["kind"], "proxy")
        feats = ss.build_features(ev[0], None, {}, {})
        self.assertEqual(feats["xg_w_home"], 1.0)
        self.assertEqual(feats["xg_w_away"], 0.5)
        self.assertEqual(feats["xg_w_used"], 0.5)
        self.assertEqual(feats["xg_kind"], "proxy")
        self.assertTrue(feats["xg_home_measured"])
        self.assertFalse(feats["xg_away_measured"])
        self.assertTrue(feats["xg_away_low_confidence"])
        self.assertTrue(feats["xg_low_confidence"])
        self.assertFalse(feats["xg_measured_pair"])
        self.assertEqual(feats["xg_source"], "understat+google_ai")

    def test_legacy_untagged_event_stays_real_full_weight(self):
        ev = {"eventId": "e2", "home": "A", "away": "B",
              "league": "Premier League", "stats": {}, "external": {},
              "marketCount_listing": 10, "odds": {"markets": []},
              "xg": {"home": {"xgf": 1.5, "xga": 1.0},
                     "away": {"xgf": 1.1, "xga": 1.3}}}
        feats = ss.build_features(ev, None, {}, {})
        self.assertEqual(feats["xg_w_used"], 1.0)
        self.assertEqual(feats["xg_kind"], "real")
        self.assertTrue(feats["xg_measured_pair"])


class SecurityPlumbingTests(unittest.TestCase):
    def test_child_env_allowlist_pythonpath_and_cap_clamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            o.write_teams_file([{"home":"A","away":"B"}], tmp)
            seen={}
            old={k:os.environ.get(k) for k in ("SECRET_TEST_TOKEN",o.ACQUIRE_CAP_ENV,o.GAPFILL_CAP_ENV)}
            os.environ["SECRET_TEST_TOKEN"]="nope"; os.environ[o.ACQUIRE_CAP_ENV]="9999"; os.environ[o.GAPFILL_CAP_ENV]="9999"
            try:
                def runner(cmd,**kw):
                    seen.setdefault("env",dict(kw.get("env") or {})); return FakeProc(0)
                o.run_oracle_chain(tmp,runner=runner,retries=0,retry_delay=0)
            finally:
                for k,v in old.items():
                    if v is None: os.environ.pop(k,None)
                    else: os.environ[k]=v
            self.assertNotIn("SECRET_TEST_TOKEN",seen["env"])
            self.assertEqual(seen["env"][o.ACQUIRE_CAP_ENV],"40")
            self.assertEqual(seen["env"][o.GAPFILL_CAP_ENV],"60")
            self.assertNotIn(str(pathlib.Path(tmp).resolve()),seen["env"]["PYTHONPATH"].split(os.pathsep))
    def test_board_date_traversal_refused_and_fd_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            results,payload=o.run_football_data([],tmp,"../../evil",runner=lambda *a,**k: FakeProc(0))
            self.assertEqual(payload,{}); self.assertTrue(any("date" in str(r).lower() for r in results))
        ev=[{"eventId":"1","home":"A","away":"B"}]
        c=o.apply_football_data(ev,{"features":{"1":{"fd_home":"bad","fd_away":[]}}})
        # Test-change-reason: main malformed-shape refusal counts a
        # block matched only with a validated side; both sides here
        # are malformed, so matched is zero, never one.
        self.assertEqual(c["matched"],0)
        self.assertEqual(c["malformed"],2)

class ReviewBlockTests(unittest.TestCase):
    def _teams(self, tmp, events=None):
        o.write_teams_file(events or [{"home": "A", "away": "B",
                                       "league": "League One"}], tmp)

    def test_fresh_no_kaggle_fbref_optional_table_loaded_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            seen = []
            def runner(cmd, **kw):
                name = pathlib.Path(cmd[1]).name
                seen.append(name)
                if name == "build_xg_table.py":
                    p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps({"A": {"xgf": 1.5, "xga": 1.1,
                                                   "src": "understat"}}))
                if name == "fetch_xg_fallback.py":
                    return FakeProc(0, stdout="1/1 teams matched")
                return FakeProc(0)
            results = o.run_oracle_chain(tmp, runner=runner, retries=0,
                                         retry_delay=0)
            self.assertNotIn("fetch_fbref.py", seen)
            fb = [r for r in results if r["cmd"] == "fetch_fbref.py"][0]
            self.assertTrue(fb.get("optional"))
            self.assertIn("fbref", fb.get("skipped", ""))
            status = o.chain_status(results)
            self.assertTrue(status["ok"], status)
            self.assertEqual(status["table_rows"], 1)
            self.assertEqual(status["fallback_matched"], 1)
            self.assertTrue(status["optional_gaps"])

    def test_build_empty_restores_larger_snapshot_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            local = {"A": {"xgf": 1.5, "xga": 1.1, "src": "understat"},
                     "B": {"xgf": 1.2, "xga": 1.3, "src": "fotmob"}}
            p.write_text(json.dumps(local))
            def runner(cmd, **kw):
                if pathlib.Path(cmd[1]).name == "build_xg_table.py":
                    p.write_text("{}")
                if pathlib.Path(cmd[1]).name == "fetch_xg_fallback.py":
                    return FakeProc(0, stdout="0/0 teams matched")
                return FakeProc(0)
            results = o.run_oracle_chain(tmp, runner=runner, retries=0,
                                         retry_delay=0)
            self.assertEqual(json.loads(p.read_text()), local)
            guards = [r for r in results if r.get("table_guard")]
            self.assertTrue(guards)
            self.assertIn("refused", guards[0]["table_guard"]["reason"])

    def test_empty_table_and_zero_fallback_never_plain_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            def runner(cmd, **kw):
                name = pathlib.Path(cmd[1]).name
                if name == "build_xg_table.py":
                    p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text("{}")
                if name == "fetch_xg_fallback.py":
                    return FakeProc(0, stdout="0/2 teams matched")
                return FakeProc(0)
            results = o.run_oracle_chain(tmp, runner=runner, retries=0,
                                         retry_delay=0)
            status = o.chain_status(results)
            self.assertFalse(status["ok"])
            self.assertEqual(status["table_rows"], 0)
            self.assertEqual(status["fallback_matched"], 0)
            self.assertIn("empty_team_xg_table", status["gaps"])
            self.assertIn("fallback_zero_matched", status["gaps"])

    def test_football_data_fresh_shrink_restored_and_asof_checked(self):
        import gzip
        with tempfile.TemporaryDirectory() as tmp:
            events = [{"eventId": "1", "home": "A", "away": "B"}]
            def runner(cmd, **kw):
                name = pathlib.Path(cmd[1]).name
                fd = pathlib.Path(tmp) / ".tmp/football_data_uk"
                if name == "fetch_football_data_uk.py":
                    with gzip.open(fd / "matches.jsonl.gz", "wt") as fh:
                        fh.write("{}\n")
                    return FakeProc(0)
                out = pathlib.Path(cmd[cmd.index("--out") + 1])
                out.write_text(json.dumps(
                    {"as_of": "2026-12-29", "matched": 1, "features": {}}))
                return FakeProc(0)
            # Force stale: seeded stamp is old relative to a far future
            # board is not used for staleness, so age the stamp file.
            fd = pathlib.Path(tmp) / ".tmp/football_data_uk"
            fd.mkdir(parents=True)
            (fd / "last_run.json").write_text(json.dumps(
                {"at": "2020-01-01T00:00:00Z", "complete": True}))
            results, payload = o.run_football_data(
                events, tmp, "2026-12-30", runner=runner)
            self.assertEqual(payload, {})
            names = [str(r) for r in results]
            self.assertTrue(any("restored_shrinking" in n for n in names), names)
            self.assertTrue(any("as_of_mismatch" in n for n in names), names)
            with gzip.open(fd / "matches.jsonl.gz", "rt") as fh:
                self.assertGreater(sum(1 for _ in fh), 1000)

    def test_gapfill_cap_wired_over_60_deferred(self):
        kept, deferred = o.enforce_gapfill_cap(list(range(61)))
        self.assertEqual(len(kept), 60)
        self.assertEqual(deferred, 1)
        import aimode_pack_producer as producer
        from unittest import mock
        fake_mod = types.ModuleType("google_ai_mode")
        fake_mod.build_cloud_query_pack = lambda e, d, r, structured_xg=None: {
            "tiers": [{"tier": "xg_all_fixtures", "queries": 61,
                       "entries": [{"team": "T%d" % i} for i in range(61)]}]}
        old = {k: os.environ.get(k) for k in
               ("ORACLE_FOOTBALL_DATA", "ORACLE_XG_CHAIN")}
        try:
            os.environ["ORACLE_FOOTBALL_DATA"] = "0"
            os.environ["ORACLE_XG_CHAIN"] = "0"
            with tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.dict(sys.modules, {"google_ai_mode": fake_mod}):
                pack = producer._default_builder(
                    [{"eventId": "1", "home": "A", "away": "B"}],
                    "2026-12-30", tmp)
        finally:
            for k, v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
        tier = pack["tiers"][0]
        self.assertEqual(len(tier["entries"]), 60)
        self.assertEqual(tier["queries"], 60)
        self.assertEqual(tier["gapfill_deferred"], 1)

    def test_lock_busy_named_and_wait_covers_steps(self):
        self.assertGreaterEqual(o.CHAIN_LOCK_WAIT_S, 5460)
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            with o._chain_lock(tmp, wait_s=1):
                results = o.run_oracle_chain(
                    tmp, runner=lambda *a, **k: FakeProc(0),
                    retries=0, retry_delay=0, lock_wait_s=0.1)
            self.assertEqual(results[0]["error"], "oracle_xg_chain_busy")
            self.assertFalse(o.chain_status(results)["ok"])

    def test_fallback_never_retried_and_tmp_marker_narrow(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            counts = {}
            def runner(cmd, **kw):
                # Understat now runs through the priming wrapper;
                # count it as the fetch_xg step it executes.
                name = ("fetch_xg.py" if "--understat-fetch" in cmd
                        else pathlib.Path(cmd[1]).name)
                counts[name] = counts.get(name, 0) + 1
                if name == "fetch_xg_fallback.py":
                    return FakeProc(1, stderr="[WinError 32] .tmp in use")
                if name == "fetch_xg.py":
                    return FakeProc(1, stderr="failed writing .tmp file")
                if name == "build_xg_table.py":
                    p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps({"A": {"xgf": 1.5, "xga": 1.1}}))
                return FakeProc(0)
            results = o.run_oracle_chain(tmp, runner=runner, retry_delay=0)
            self.assertEqual(counts["fetch_xg_fallback.py"], 1)
            self.assertEqual(counts["fetch_xg.py"], 1)

    def test_private_staging_and_norm_restores_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._teams(tmp)
            planted = pathlib.Path(tmp) / "oracle_xg"
            planted.mkdir()
            (planted / "scrape_fixtures.py").write_text("raise SystemExit(9)")
            seen = {}
            def runner(cmd, **kw):
                seen.setdefault("cmd", cmd[1])
                seen.setdefault("env", dict(kw.get("env") or {}))
                if pathlib.Path(cmd[1]).name == "build_xg_table.py":
                    p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps({"A": {"xgf": 1.5, "xga": 1.1}}))
                if pathlib.Path(cmd[1]).name == "fetch_xg_fallback.py":
                    return FakeProc(0, stdout="1/1 teams matched")
                return FakeProc(0)
            o.run_oracle_chain(tmp, runner=runner, retries=0, retry_delay=0)
            self.assertNotIn(str(o.TOOLS), seen["cmd"])
            self.assertNotIn(str(pathlib.Path(tmp).resolve()), seen["cmd"])
            for entry in seen["env"]["PYTHONPATH"].split(os.pathsep):
                self.assertNotEqual(entry, str(o.TOOLS))
                self.assertNotIn(str(pathlib.Path(tmp).resolve()), entry)
            before = list(sys.path)
            self.assertTrue(o._norm("Arsenal FC"))
            self.assertEqual(sys.path, before)
            self.assertNotIn(str(o.TOOLS), sys.path)

    def test_teams_file_preserves_league_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = o.write_teams_file([
                {"home": "A", "away": "B", "league": "League One"},
                {"home": "A", "away": "C", "league": "Cup"},
                {"home": "A", "away": "B", "league": "League One"}], tmp)
            lines = p.read_text().splitlines()
            self.assertIn("A\tLeague One", lines)
            self.assertIn("A\tCup", lines)
            self.assertIn("B\tLeague One", lines)
            self.assertEqual(lines.count("A\tLeague One"), 1)

    def test_producer_loads_table_despite_optional_and_fallback_failure(self):
        import aimode_pack_producer as producer
        from unittest import mock
        fake_mod = types.ModuleType("google_ai_mode")
        fake_mod.build_cloud_query_pack = lambda e, d, r, structured_xg=None: {
            "tiers": [{"tier": "xg_all_fixtures", "queries": 1,
                       "entries": [{"team": "C", "eventId": "1"}]}]}
        old = {k: os.environ.get(k) for k in
               ("ORACLE_FOOTBALL_DATA", "ORACLE_XG_AI_MODE_OWNER")}
        try:
            os.environ["ORACLE_FOOTBALL_DATA"] = "0"
            os.environ.pop("ORACLE_XG_AI_MODE_OWNER", None)
            with tempfile.TemporaryDirectory() as tmp:
                p = pathlib.Path(tmp) / ".tmp/xg/team_xg_table.json"
                p.parent.mkdir(parents=True)
                p.write_text(json.dumps({
                    "A": {"xgf": 1.5, "xga": 1.1, "src": "understat"},
                    "B": {"xgf": 1.2, "xga": 1.3, "src": "fotmob"}}))
                chain = [
                    {"cmd": "fetch_fbref.py", "returncode": 0, "ok": True,
                     "optional": True, "skipped": "optional_fbref_no_kaggle_csv"},
                    {"cmd": "fetch_xg_fallback.py", "returncode": 1,
                     "ok": False, "fallback_matched": 0, "residual_teams": 1},
                    {"cmd": "build_xg_table.py", "returncode": 0, "ok": True,
                     "table_rows": 2}]
                events = [{"eventId": "1", "home": "A", "away": "B"}]
                with mock.patch.dict(sys.modules, {"google_ai_mode": fake_mod}), \
                        mock.patch.object(o, "run_oracle_chain",
                                          return_value=chain):
                    pack = producer._default_builder(events, "2026-12-30", tmp)
                self.assertEqual(events[0]["xg"]["home"]["src"], "understat")
                self.assertEqual(len(pack["tiers"][0]["entries"]), 1)
                self.assertEqual(pack["xg_ai_mode_owner"],
                                 o.ODDXG_AI_MODE_OWNER)
                status = json.loads((pathlib.Path(tmp) /
                                     "oracle_xg_chain_status.json").read_text())
                self.assertTrue(status["optional_gaps"])
                self.assertIn("fallback_zero_matched", status["gaps"])
        finally:
            for k, v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_requirements_pinned_and_google_cli_owner_gate(self):
        req = (pathlib.Path(o.TOOLS).parents[1] / "requirements.txt").read_text()
        self.assertIn("playwright==", req)
        self.assertIn("pyarrow==", req)
        self.assertNotIn("playwright>=", req)
        self.assertNotIn("pyarrow>=", req)
        import google_ai_mode
        old = os.environ.get(o.AI_MODE_OWNER_ENV)
        try:
            os.environ[o.AI_MODE_OWNER_ENV] = o.ORACLE_AI_MODE_OWNER
            with tempfile.TemporaryDirectory() as tmp:
                rc = google_ai_mode.main(
                    ["--run-dir", tmp, "--date", "2026-12-30",
                     "--mode", "xg", "--offline"])
            self.assertEqual(rc, 2)
        finally:
            if old is None: os.environ.pop(o.AI_MODE_OWNER_ENV, None)
            else: os.environ[o.AI_MODE_OWNER_ENV] = old


class FootballDataTempLinkTests(unittest.TestCase):
    """Regression tests for football-data temp-file link attacks.

    Seed, snapshot and restore copies must use exclusive mkstemp
    files written through the open descriptor, never a predictable
    temp name. A symlink or hardlink planted at an old predictable
    name must therefore be ignored: the file it points at is never
    truncated or written through, and the real data still lands.
    The snapshot also lives across the fetch subprocess, so a link
    swapped in for the snapshot during fetch must be refused at
    restore time instead of being read back as the snapshot.
    """

    board_date = "2026-12-30"

    def _write_matches(self, fd, rows):
        import gzip
        with gzip.open(fd / "matches.jsonl.gz", "wt",
                       encoding="utf-8") as fh:
            for i in range(rows):
                fh.write(json.dumps({"i": i}) + "\n")

    def _read_matches(self, fd):
        import gzip
        with gzip.open(fd / "matches.jsonl.gz", "rt",
                       encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def _setup_fd(self, tmp, rows=3):
        fd = pathlib.Path(tmp) / ".tmp" / "football_data_uk"
        fd.mkdir(parents=True)
        self._write_matches(fd, rows)
        (fd / "manifest.json").write_text("{}")
        (fd / "team_map.json").write_text("{}")
        # An old stamp forces the stale catch-up fetch path.
        (fd / "last_run.json").write_text(json.dumps(
            {"at": "2020-01-01T00:00:00Z", "complete": True}))
        return fd, (fd / "matches.jsonl.gz").read_bytes()

    def _runner(self, fd, shrink=False, on_fetch=None):
        def runner(cmd, **kwargs):
            name = pathlib.Path(cmd[1]).name
            if name == "fetch_football_data_uk.py":
                if on_fetch is not None:
                    on_fetch()
                if shrink:
                    self._write_matches(fd, 1)
                return FakeProc(0)
            out = pathlib.Path(cmd[cmd.index("--out") + 1])
            out.write_text(json.dumps(
                {"as_of": self.board_date, "matched": 0, "features": {}}))
            return FakeProc(0)
        return runner

    def _plant_link(self, kind, victim, link):
        if kind == "symlink":
            try:
                os.symlink(victim, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not supported here")
        else:
            os.link(victim, link)

    def _assert_link_intact(self, kind, victim, link, victim_bytes):
        self.assertEqual(pathlib.Path(victim).read_bytes(), victim_bytes)
        if kind == "symlink":
            self.assertTrue(os.path.islink(link))
            self.assertEqual(os.readlink(link), str(victim))
        else:
            self.assertEqual(os.stat(link).st_ino,
                             os.stat(victim).st_ino)

    def test_planted_seed_temp_links_never_written_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            fd = pathlib.Path(tmp) / ".tmp" / "football_data_uk"
            fd.mkdir(parents=True)
            victim = pathlib.Path(tmp) / "victim.txt"
            victim.write_bytes(b"victim-seed\n")
            victim2 = pathlib.Path(tmp) / "victim2.txt"
            victim2.write_bytes(b"victim-seed-hardlink\n")
            names = ("matches.jsonl.gz", "manifest.json",
                     "last_run.json", "team_map.json")
            planted = {}
            for name in names:
                link = fd / (name + ".seed.tmp")
                if name == "manifest.json":
                    self._plant_link("hardlink", victim2, link)
                    planted[name] = ("hardlink", victim2, link)
                else:
                    self._plant_link("symlink", victim, link)
                    planted[name] = ("symlink", victim, link)
            results, payload = o.run_football_data(
                [{"eventId": "1", "home": "A", "away": "B"}],
                tmp, self.board_date, runner=self._runner(fd))
            self.assertEqual(payload.get("as_of"), self.board_date)
            self.assertFalse(any(
                r.get("error") == "football_data_symlink_refused"
                for r in results), results)
            for name in names:
                seeded = fd / name
                self.assertTrue(seeded.is_file(), name)
                self.assertFalse(seeded.is_symlink(), name)
                kind, target, link = planted[name]
                self._assert_link_intact(
                    kind, target, link,
                    b"victim-seed-hardlink\n" if kind == "hardlink"
                    else b"victim-seed\n")
                leftovers = {p.name for p in fd.glob(name + ".*")}
                self.assertEqual(leftovers, {name + ".seed.tmp"}, name)
            self.assertGreater(o._fd_match_count(fd / "matches.jsonl.gz"),
                               1000)

    def test_planted_restore_temp_link_never_written_through(self):
        for kind in ("symlink", "hardlink"):
            with self.subTest(kind=kind), \
                    tempfile.TemporaryDirectory() as tmp:
                fd, original = self._setup_fd(tmp)
                victim = pathlib.Path(tmp) / "victim.txt"
                victim.write_bytes(b"victim-restore\n")
                link = fd / ".matches_restore.tmp"
                self._plant_link(kind, victim, link)
                results, payload = o.run_football_data(
                    [{"eventId": "1", "home": "A", "away": "B"}],
                    tmp, self.board_date,
                    runner=self._runner(fd, shrink=True))
                self.assertEqual(payload.get("as_of"), self.board_date)
                self.assertTrue(any(r.get("restored") for r in results),
                                results)
                self.assertEqual((fd / "matches.jsonl.gz").read_bytes(),
                                 original)
                self._assert_link_intact(kind, victim, link,
                                         b"victim-restore\n")
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_restore.*")},
                    {".matches_restore.tmp"})
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_snapshot.*")},
                    set())

    def test_planted_snapshot_link_never_written_through(self):
        for kind in ("symlink", "hardlink"):
            with self.subTest(kind=kind), \
                    tempfile.TemporaryDirectory() as tmp:
                fd, original = self._setup_fd(tmp)
                victim = pathlib.Path(tmp) / "victim.txt"
                victim.write_bytes(b"victim-snapshot\n")
                link = fd / ".matches_snapshot.jsonl.gz"
                self._plant_link(kind, victim, link)
                results, payload = o.run_football_data(
                    [{"eventId": "1", "home": "A", "away": "B"}],
                    tmp, self.board_date,
                    runner=self._runner(fd, shrink=True))
                self.assertEqual(payload.get("as_of"), self.board_date)
                self.assertTrue(any(r.get("restored") for r in results),
                                results)
                self.assertEqual((fd / "matches.jsonl.gz").read_bytes(),
                                 original)
                self._assert_link_intact(kind, victim, link,
                                         b"victim-snapshot\n")
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_snapshot.*")},
                    {".matches_snapshot.jsonl.gz"})
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_restore.*")},
                    set())

    def test_snapshot_link_swapped_during_fetch_refused(self):
        # The fetch step runs as a subprocess with the data folder
        # reachable, so it can find the snapshot temp and swap a
        # link in for it. Restore must refuse that link (symlink
        # or hardlink) rather than read the victim back as the
        # snapshot, and the victim must stay untouched.
        for kind in ("symlink", "hardlink", "broken_symlink"):
            with self.subTest(kind=kind), \
                    tempfile.TemporaryDirectory() as tmp:
                fd, _original = self._setup_fd(tmp)
                victim = pathlib.Path(tmp) / "victim.txt"
                if kind != "broken_symlink":
                    victim.write_bytes(b"victim-swapped-snapshot\n")
                seen = {}

                def swap_snapshot():
                    candidates = sorted(fd.glob(".matches_snapshot.*"))
                    seen["candidates"] = [p.name for p in candidates]
                    if len(candidates) == 1:
                        candidates[0].unlink()
                        self._plant_link(
                            "symlink" if kind == "broken_symlink" else kind,
                            victim, candidates[0])

                results, payload = o.run_football_data(
                    [{"eventId": "1", "home": "A", "away": "B"}],
                    tmp, self.board_date,
                    runner=self._runner(fd, shrink=True,
                                        on_fetch=swap_snapshot))
                self.assertEqual(len(seen.get("candidates", [])), 1, seen)
                self.assertEqual(payload.get("as_of"), self.board_date)
                self.assertFalse(any(r.get("restored") for r in results),
                                 results)
                self.assertTrue(any(
                    r.get("error")
                    == "football_data_snapshot_link_refused"
                    for r in results), results)
                # The shrunk fetch result stands; the victim bytes
                # were never adopted as the restored matches file.
                self.assertEqual(self._read_matches(fd), [{"i": 0}])
                if kind == "broken_symlink":
                    self.assertFalse(victim.exists())
                else:
                    self.assertEqual(victim.read_bytes(),
                                     b"victim-swapped-snapshot\n")
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_snapshot.*")},
                    set())
                self.assertEqual(
                    {p.name for p in fd.glob(".matches_restore.*")},
                    set())


class ReviewFixes20261230(unittest.TestCase):
    def test_sofascore_real_measured(self):
        import xg_provenance
        c=xg_provenance.classify_xg(source="sofascore")
        self.assertEqual((c["kind"],c["weight"],c["measured"]),("real",1.0,True))
        ev=[{"eventId":"1","home":"A","away":"B"}]
        table={"a":{"xgf":1.4,"xga":1.1,"src":"sofascore","n":10},
               "b":{"xgf":1.2,"xga":1.3,"src":"sofascore","n":10}}
        counts=o.apply_table(ev,table)
        self.assertEqual(counts["fixtures_both_sides"],1)
        self.assertEqual(ev[0]["xg"]["home"]["weight"],1.0)
        self.assertTrue(ev[0]["xg"]["home"]["measured"])
    def test_estimated_xga_not_measured(self):
        ev=[{"eventId":"1","home":"A","away":"B"}]
        table={"a":{"xgf":1.4,"xga":1.1,"src":"fotmob","xga_src":"estimated"},
               "b":{"xgf":1.2,"xga":1.3,"src":"fotmob"}}
        o.apply_table(ev,table)
        self.assertEqual(ev[0]["xg"]["home"]["confidence"],"estimated")
        self.assertFalse(ev[0]["xg"]["home"]["measured"])
        self.assertTrue(ev[0]["xg"]["away"]["measured"])
        self.assertEqual(ev[0]["xg"]["home"]["kind"],"proxy")
        self.assertLessEqual(ev[0]["xg"]["home"]["weight"],0.5)
        import story_selector as ss2
        ev[0].update({"league":"Premier League","stats":{},
                      "external":{},"odds":{"markets":[]}})
        feats=ss2.build_features(ev[0],None,{},{})
        self.assertFalse(feats["xg_home_measured"])
        self.assertLessEqual(feats["xg_w_home"],0.5)
        self.assertFalse(feats["xg_measured_pair"])
    def test_negative_cap_disables(self):
        from unittest import mock
        with mock.patch.dict(os.environ,{"ORACLE_XG_FALLBACK_MAX_TEAMS":"-1"}):
            self.assertEqual(o._env_cap("ORACLE_XG_FALLBACK_MAX_TEAMS",40),0)
    def test_seed_hashes_enforced(self):
        self.assertTrue(o.verify_seed_hashes())

class StructuredFunnelInterpreterTests(unittest.TestCase):
    """Browser tiers must run under an interpreter with Playwright.

    Regression: 1 Jan 2027 chain ran system Python without the
    package, so Understat, FotMob and Sofascore all answered zero
    while a provisioned venv with matching Chromium sat unused.
    """

    def _fake_venv(self, root, with_playwright=True):
        venv = pathlib.Path(root) / "venv"
        (venv / "bin").mkdir(parents=True)
        python = venv / "bin" / "python"
        python.write_text("", encoding="utf-8")
        if with_playwright:
            pkg = (venv / "lib" / "python3.12" / "site-packages"
                   / "playwright")
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
        return python

    def test_oracle_python_prefers_env_candidate_with_playwright(self):
        with tempfile.TemporaryDirectory() as tmp:
            python = self._fake_venv(tmp)
            old = os.environ.get("ORACLE_XG_PYTHON")
            try:
                os.environ["ORACLE_XG_PYTHON"] = str(python)
                self.assertEqual(o.oracle_python(), str(python))
            finally:
                if old is None:
                    os.environ.pop("ORACLE_XG_PYTHON", None)
                else:
                    os.environ["ORACLE_XG_PYTHON"] = old

    def test_oracle_python_rejects_candidate_without_playwright(self):
        with tempfile.TemporaryDirectory() as tmp:
            python = self._fake_venv(tmp, with_playwright=False)
            old = os.environ.get("ORACLE_XG_PYTHON")
            try:
                os.environ["ORACLE_XG_PYTHON"] = str(python)
                self.assertNotEqual(o.oracle_python(), str(python))
            finally:
                if old is None:
                    os.environ.pop("ORACLE_XG_PYTHON", None)
                else:
                    os.environ["ORACLE_XG_PYTHON"] = old

    def test_chain_browser_steps_use_resolved_interpreter(self):
        from unittest import mock
        seen = []

        def runner(cmd, **kwargs):
            name = ("fetch_xg.py" if "--understat-fetch" in cmd
                    else pathlib.Path(cmd[1]).name)
            seen.append((cmd[0], name))
            return FakeProc(0, stdout="0/0 teams matched")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = pathlib.Path(tmp)
            xgdir = run_dir / ".tmp" / "xg"
            xgdir.mkdir(parents=True)
            (xgdir / "teams_today.txt").write_text(
                "Arsenal\tPremier League\n", encoding="utf-8")
            (xgdir / "team_xg_table.json").write_text(
                json.dumps({"Arsenal": {"xgf": 2.0, "xga": 1.0,
                                         "src": "understat"}}),
                encoding="utf-8")
            with mock.patch.dict(os.environ,
                                 {o.AI_MODE_OWNER_ENV:
                                  o.ORACLE_AI_MODE_OWNER}), \
                    mock.patch.object(o, "oracle_python",
                                      return_value="/sentinel/python"):
                o.run_oracle_chain(run_dir, runner=runner, retries=0,
                                   retry_delay=0)
        browser_steps = {"fetch_xg.py", "fetch_fotmob_xg.py",
                         "fetch_sofascore.py", "fetch_xg_fallback.py"}
        checked = {name for _, name in seen if name in browser_steps}
        self.assertEqual(checked, browser_steps)
        for interpreter, name in seen:
            if name in browser_steps:
                self.assertEqual(interpreter, "/sentinel/python", name)

    def test_child_env_defaults_browsers_path(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            cache = home / ".cache" / "ms-playwright"
            cache.mkdir(parents=True)
            staging = pathlib.Path(tmp)
            old = os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
            try:
                with mock.patch.object(pathlib.Path, "home",
                                       return_value=home):
                    env = o._child_env(staging)
            finally:
                if old is not None:
                    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = old
            self.assertEqual(env.get("PLAYWRIGHT_BROWSERS_PATH"),
                             str(cache))

    def test_understat_step_names_current_seasons(self):
        seen = []

        def runner(cmd, **kwargs):
            seen.append(list(cmd))
            return FakeProc(0, stdout="0/0 teams matched")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = pathlib.Path(tmp)
            xgdir = run_dir / ".tmp" / "xg"
            xgdir.mkdir(parents=True)
            (xgdir / "teams_today.txt").write_text(
                "Arsenal\tPremier League\n", encoding="utf-8")
            (xgdir / "team_xg_table.json").write_text(
                json.dumps({"Arsenal": {"xgf": 2.0, "xga": 1.0,
                                         "src": "understat"}}),
                encoding="utf-8")
            o.run_oracle_chain(run_dir, runner=runner,
                               board_date="2027-01-01", retries=0,
                               retry_delay=0)
        understat = seen[0]
        self.assertIn("--seasons", understat)
        seasons = understat[understat.index("--seasons") + 1:]
        self.assertEqual(seasons[:2], ["2025", "2026"])

    def test_primed_urlopen_adds_referer_and_cookie(self):
        import http.cookiejar
        import urllib.request
        jar = http.cookiejar.CookieJar()
        cookie = http.cookiejar.Cookie(
            0, "session", "abc", None, False, "understat.com", True,
            False, "/", True, False, None, False, None, None, {})
        jar.set_cookie(cookie)
        captured = {}

        def original(req, timeout=None):
            captured["referer"] = req.get_header("Referer")
            captured["cookie"] = req.get_header("Cookie")
            return FakeProc(0)

        patched = o._primed_urlopen(original, jar)
        req = urllib.request.Request(
            "https://understat.com/getLeagueData/EPL/2026")
        patched(req, timeout=5)
        self.assertEqual(
            captured["referer"],
            "https://understat.com/league/EPL/2026")
        self.assertIn("session=abc", captured["cookie"] or "")

    def test_empty_playwright_package_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            exe = root / "bin" / "python"
            exe.parent.mkdir(parents=True)
            exe.write_text("", encoding="utf-8")
            pkg = (root / "lib" / "python3.12" / "site-packages"
                   / "playwright")
            pkg.mkdir(parents=True)
            self.assertFalse(o._interpreter_has_playwright(str(exe)))
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            self.assertTrue(o._interpreter_has_playwright(str(exe)))

    def test_relative_env_interpreter_rejected(self):
        from unittest import mock
        with mock.patch.dict(os.environ,
                             {o.ORACLE_PYTHON_ENV: "relative/python"}):
            self.assertNotEqual(o.oracle_python(), "relative/python")

    def test_env_venv_symlink_judged_at_venv_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            python = self._fake_venv(str(root), with_playwright=True)
            link = root / "venv" / "bin" / "python-link"
            try:
                os.symlink(python, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not supported here")
            old = os.environ.get("ORACLE_XG_PYTHON")
            try:
                os.environ["ORACLE_XG_PYTHON"] = str(link)
                self.assertEqual(o.oracle_python(), str(link))
            finally:
                if old is None:
                    os.environ.pop("ORACLE_XG_PYTHON", None)
                else:
                    os.environ["ORACLE_XG_PYTHON"] = old

    def test_prime_seasons_union_board_and_clock(self):
        self.assertEqual(o._prime_seasons([2020, 2021], 2026),
                         [2020, 2021, 2025, 2026])
        self.assertEqual(o._prime_seasons([2025, 2026], 2026),
                         [2025, 2026])

    def test_zero_matched_tiers_name_gaps(self):
        def runner(cmd, **kwargs):
            name = ("fetch_xg.py" if "--understat-fetch" in cmd
                    else pathlib.Path(cmd[1]).name)
            if name == "fetch_xg.py":
                return FakeProc(
                    0, stderr="[xg] WARN advanced EPL/2026: bad json")
            if name in ("fetch_fotmob_xg.py", "fetch_sofascore.py"):
                return FakeProc(0, stdout="0/1 teams matched")
            if name == "build_xg_table.py":
                return FakeProc(0, stdout="1 teams")
            return FakeProc(0, stdout="1/1 teams matched")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = pathlib.Path(tmp)
            xgdir = run_dir / ".tmp" / "xg"
            xgdir.mkdir(parents=True)
            (xgdir / "teams_today.txt").write_text(
                "Arsenal\tPremier League\n", encoding="utf-8")
            (xgdir / "team_xg_table.json").write_text(
                json.dumps({"Arsenal": {"xgf": 2.0, "xga": 1.0,
                                         "src": "understat"}}),
                encoding="utf-8")
            results = o.run_oracle_chain(
                run_dir, runner=runner, board_date="2027-01-01",
                retries=0, retry_delay=0)
        gaps = o.chain_status(results)["gaps"]
        self.assertIn("understat_advanced_unavailable", gaps)
        self.assertIn("fotmob_zero_matched", gaps)
        self.assertIn("sofascore_zero_matched", gaps)

    def test_chain_status_names_playwright_gap(self):
        results = [
            {"cmd": "fetch_fotmob_xg.py", "returncode": 0, "ok": True,
             "gap": "playwright_unavailable"},
            {"cmd": "build_xg_table.py", "returncode": 0, "ok": True,
             "table_rows": 3},
        ]
        status = o.chain_status(results)
        self.assertIn("playwright_unavailable", status["gaps"])
        self.assertFalse(status["ok"])


if __name__ == "__main__":
    unittest.main()
