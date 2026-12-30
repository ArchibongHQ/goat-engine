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
        self.assertEqual(events[0]["xg"]["home"]["weight"], 1.0)
        self.assertTrue(events[0]["xg"]["home"]["measured"])
        self.assertFalse(events[0]["xg"]["home"]["low_confidence"])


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
        self.assertTrue(all(r["returncode"] == 1 for r in results))
        self.assertTrue(all(r["ok"] is False for r in results))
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
                if name == "fetch_xg_fallback.py":
                    tf = cmd[cmd.index("--teams-file") + 1]
                    seen["capped"] = pathlib.Path(tf).read_text(
                        encoding="utf-8").splitlines()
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
                with mock.patch.dict(sys.modules,
                                     {"google_ai_mode": fake_mod}), \
                        mock.patch.object(
                            o, "run_oracle_chain",
                            return_value=[{"cmd": "build_xg_table.py",
                                           "returncode": 0, "ok": True}]):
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
                            return_value=[{"cmd": "build_xg_table.py",
                                           "returncode": 0, "ok": True}]):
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
        self.assertEqual(c["matched"],1)

if __name__ == "__main__":
    unittest.main()
