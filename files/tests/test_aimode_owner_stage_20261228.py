"""AI Mode acquisition owner wired into the real backfill stage, lane 4610.

Failing-first pair for the 28 December 2026 defect: the cloud answer seam
existed and nothing drove it, so evidence files were zero and expected
goals were consumed 0 of 82. These tests prove one saved job per board
date, lease claim and takeover, pacing, shard stop returns tasks by name,
verbatim answers, zero re-asked tasks on resume, a census per field, an
analysis gate that waits naming pending tasks, and a real backfill stage
call where consumed comes only from the existing apply trace.
"""

import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

if "fcntl" not in sys.modules:
    try:
        import fcntl  # noqa: F401
    except ImportError:
        _stub = types.ModuleType("fcntl")
        _stub.LOCK_EX = 2
        _stub.LOCK_SH = 1
        _stub.LOCK_UN = 8
        _stub.flock = lambda *a, **k: None
        _stub.lockf = lambda *a, **k: None
        sys.modules["fcntl"] = _stub

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aimode_owner_stage as owner  # noqa: E402
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"
FIXED_NOW = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)


def stats_answer(team, rows=6):
    matches = []
    for i in range(rows):
        matches.append({
            "date": "2026-12-%02d" % (20 - i), "opponent": "Rivals %d" % i,
            "venue": "H" if i % 2 == 0 else "A",
            "goals_for": 2, "goals_against": 1,
            "ht_for": 1, "ht_against": 0,
            "source": "https://example.com/%d" % i})
    return json.dumps({"team": team, "matches": matches})


def gismo_fixtures(home="Alpha FC", away="Beta FC"):
    matches = []
    for team in (home, away):
        for i in range(6):
            venue_home = i % 2 == 0
            matches.append({
                "_id": "%s-%d" % (team, i),
                "time": {"date": "%02d/12/26" % (20 - i)},
                "teams": {
                    "home": {"name": team if venue_home
                             else "Rivals %d" % i},
                    "away": {"name": "Rivals %d" % i
                             if venue_home else team}},
                "result": {"home": 2 if venue_home else 1,
                           "away": 1 if venue_home else 2}})
    return [{"data": {"matches": matches}}]


def xg_json_answer(query, xgf=1.42, xga=1.08):
    team = query.split(" football xG")[0].strip()
    return json.dumps({
        "team": team, "competition": "Test League 2026/27",
        "season": "2026/27", "matches_sample": 11,
        "xg_for_per_match": xgf, "xg_against_per_match": xga,
        "xg_basis": "expected_goals", "as_of": "2026-12-23",
        "source_urls": ["https://footystats.org/clubs/%s-1"
                        % team.split()[0].lower()]})


def gap_event(eid="sr:match:1", home="Alpha FC", away="Beta FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Test League", "kickoff_wat": DATE + "T20:00:00",
            "marketCount_listing": 120,
            "stats": {"error": "no docs",
                      "stats_season_fixtures": gismo_fixtures(
                          home, away)}}


def pack_of(*tiers):
    return {"tiers": [
        {"tier": name, "entries": [
            {"eventId": eid, "side": side, "query": query,
             "team": team}
            for eid, side, team, query in entries]}
        for name, entries in tiers]}


def simple_pack():
    return {"tiers": [
        {"tier": "rate_fields", "entries": [
            {"eventId": "e1", "side": "home", "query": "rate q1"}]},
        {"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e1", "side": "home", "team": "Alpha FC",
             "query": "Alpha FC football xG"},
            {"eventId": "e1", "side": "away", "team": "Beta FC",
             "query": "Beta FC football xG"}]},
        {"tier": "stats_gap_thin", "entries": [
            {"eventId": "e1", "side": "home", "team": "Alpha FC",
             "query": "Alpha FC last 10 completed matches"}]},
    ]}


class OwnerStateTest(unittest.TestCase):
    def test_tasks_from_pack_covers_every_tier_and_keeps_identity(self):
        tasks = owner.tasks_from_pack(simple_pack())
        self.assertEqual(len(tasks), 4)
        self.assertEqual({t["field"] for t in tasks},
                         {"xg", "stats", "rate_fields"})
        ids = [t["task_id"] for t in tasks]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("xg", [t["field"] for t in tasks])

    def test_pack_missing_fixture_identity_refused_by_name(self):
        with self.assertRaises(owner.OwnerError) as ctx:
            owner.tasks_from_pack({"tiers": [{"tier": "xg_all_fixtures",
                "entries": [{"query": "q"}]}]})
        self.assertEqual(ctx.exception.code, "task_missing_fixture_identity")

    def test_claim_blocks_second_agent_and_expired_takeover_resumes(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=1, pace_seconds=0, lease_seconds=100)
        self.assertTrue(job.claim("agent-a", 1000)["claimed"])
        self.assertFalse(job.claim("agent-b", 1000)["claimed"])
        blocked = job.claim("agent-b", 1050)
        self.assertFalse(blocked["claimed"])
        self.assertEqual(blocked["owner"], "agent-a")
        batch = job.next_batch("agent-a", 1000)["tasks"]
        self.assertEqual(len(batch), 1)
        claimed_id = batch[0]["task_id"]
        res = job.claim("agent-b", 1101)
        self.assertTrue(res["claimed"])
        self.assertTrue(res["resumed"])
        self.assertEqual(job.tasks[claimed_id]["state"], "pending")
        self.assertEqual(job.tasks[claimed_id]["reason"],
                         "owner_takeover_resume")

    def test_takeover_keeps_consumed_and_answered_records(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=1, pace_seconds=0, lease_seconds=100)
        job.claim("agent-a", 1000)
        first = job.next_batch("agent-a", 1000)["tasks"][0]["task_id"]
        job.record("agent-a", first, "answered", 1000)
        job.next_batch("agent-a", 1000)
        job.claim("agent-b", 2000)
        self.assertEqual(job.tasks[first]["state"], "answered")

    def test_pacing_named_and_next_batch_waits(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=2, pace_seconds=60, lease_seconds=300)
        job.claim("agent-a", 1000)
        first = job.next_batch("agent-a", 1000)
        self.assertEqual(len(first["tasks"]), 2)
        # Expected goals first, rate_fields last.
        self.assertTrue(all(t["field"] == "xg" for t in first["tasks"]))
        early = job.next_batch("agent-a", 1030)
        self.assertEqual(early["tasks"], [])
        self.assertEqual(early["waiting"], "pace")
        later = job.next_batch("agent-a", 1060)
        self.assertEqual(len(later["tasks"]), 2)

    def test_stop_shard_returns_claimed_tasks_pending_by_name(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=4, pace_seconds=0, lease_seconds=300)
        job.claim("agent-a", 1000)
        batch = job.next_batch("agent-a", 1000)["tasks"]
        returned = job.stop_shard("agent-a", "usage_limit", 1001)
        self.assertEqual(sorted(returned),
                         sorted(t["task_id"] for t in batch))
        for task in batch:
            self.assertEqual(job.tasks[task["task_id"]]["state"], "pending")
            self.assertEqual(job.tasks[task["task_id"]]["reason"],
                             "shard_stopped:usage_limit")
        self.assertEqual(job.census()["by_field"]["xg"]["pending"], 2)

    def test_named_reason_required_and_terminal_states_final(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=1, pace_seconds=0, lease_seconds=300)
        job.claim("agent-a", 1000)
        tid = job.next_batch("agent-a", 1000)["tasks"][0]["task_id"]
        with self.assertRaises(owner.OwnerError) as ctx:
            job.record("agent-a", tid, "unavailable_named", 1001)
        self.assertEqual(ctx.exception.code, "named_reason_required")
        job.record("agent-a", tid, "expired", 1001, reason="kickoff_buffer")
        with self.assertRaises(owner.OwnerError) as ctx:
            job.record("agent-a", tid, "pending", 1002)
        self.assertEqual(ctx.exception.code, "illegal_state_transition")
        with self.assertRaises(owner.OwnerError) as ctx:
            job.record("agent-a", tid, "nonsense", 1002)
        self.assertEqual(ctx.exception.code, "unknown_state")

    def test_pending_cannot_jump_to_consumed_without_answering(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=4, pace_seconds=0, lease_seconds=300)
        job.claim("agent-a", 1000)
        tid = job.next_batch("agent-a", 1000)["tasks"][0]["task_id"]
        job.record("agent-a", tid, "pending", 1001, reason="dropped")
        with self.assertRaises(owner.OwnerError) as ctx:
            job.record("agent-a", tid, "consumed", 1002)
        self.assertEqual(ctx.exception.code, "illegal_state_transition")

    def test_gate_waits_naming_pending_then_ready_after_terminal(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=2, pace_seconds=0, lease_seconds=300)
        job.claim("agent-a", 1000)
        gate = job.analysis_gate(1000)
        self.assertEqual(gate["state"], "wait")
        self.assertEqual(gate["pending_count"], 4)
        self.assertEqual(gate["owner"], "agent-a")
        self.assertEqual(gate["lease_expires_at"], 1300)
        first = gate["pending_tasks"][0]
        for key in ("task_id", "event_id", "field", "state"):
            self.assertIn(key, first)
        # Owner lease expired: gate names no live owner but still waits.
        expired_gate = job.analysis_gate(5000)
        self.assertIsNone(expired_gate["owner"])
        while True:
            batch = job.next_batch("agent-a", 1000)["tasks"]
            if not batch:
                break
            for task in batch:
                if task["field"] == "xg":
                    job.record("agent-a", task["task_id"], "answered", 1000)
                    job.record("agent-a", task["task_id"], "consumed", 1000)
                else:
                    job.record("agent-a", task["task_id"], "unavailable_named",
                               1000, reason="not_publicly_available")
        self.assertEqual(job.analysis_gate(1000)["state"], "ready")
        census = job.census()
        self.assertEqual(census["xg"]["consumed"], 2)
        self.assertEqual(census["by_field"]["rate_fields"]["unavailable"], 1)
        self.assertEqual(census["by_field"]["stats"]["unavailable"], 1)
        self.assertEqual(census["queued"], 4)

    def test_answered_is_not_counted_consumed(self):
        job = owner.AcquisitionOwnerJob(
            DATE, DATE, owner.tasks_from_pack(simple_pack()),
            batch_size=4, pace_seconds=0, lease_seconds=300)
        job.claim("agent-a", 1000)
        for task in job.next_batch("agent-a", 1000)["tasks"]:
            job.record("agent-a", task["task_id"], "answered", 1000)
        census = job.census()
        self.assertEqual(census["xg"]["answered"], 2)
        self.assertEqual(census["xg"]["consumed"], 0)
        self.assertEqual(job.analysis_gate(1000)["state"], "wait")


class OwnerDriveTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "job.json")

    def test_answers_verbatim_unknown_query_refused_and_block_named(self):
        asked = []

        def runner(queries):
            asked.extend(queries)
            out = {}
            for query in queries:
                if query == "Alpha FC football xG":
                    out[query] = "  {\"team\": \"Alpha FC\"} verbatim  "
                elif query == "rate q1":
                    out[query] = "Usage limit reached, try later"
            out["query nobody asked"] = "should be refused"
            return out

        res = owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-a", runner, 1000,
            batch_size=10, pace_seconds=0, lease_seconds=300,
            job_path=self.path)
        self.assertTrue(res["claimed"])
        self.assertEqual(res["answers"]["Alpha FC football xG"],
                         "  {\"team\": \"Alpha FC\"} verbatim  ")
        self.assertNotIn("query nobody asked", res["answers"])
        self.assertEqual(res["refused_unknown_queries"],
                         ["query nobody asked"])
        self.assertNotIn("rate q1", res["answers"])
        pending = {t["query"]: t
                   for t in res["census"]["by_field"]["rate_fields"]
                   ["pending_tasks"]}
        self.assertEqual(pending["rate q1"]["reason"],
                         "route_blocked_or_usage_limit")
        # Alpha answered; Beta xG and Alpha stats dropped are pending by name.
        self.assertEqual(res["census"]["xg"]["answered"], 1)
        self.assertEqual(res["census"]["xg"]["pending"], 1)
        self.assertEqual(res["gate"]["state"], "wait")
        with open(self.path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["owner"], "agent-a")

    def test_runner_exception_returns_tasks_pending_not_lost(self):
        def runner(queries):
            raise TimeoutError("shard died")

        res = owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-a", runner, 1000,
            batch_size=10, pace_seconds=0, lease_seconds=300,
            job_path=self.path)
        self.assertEqual(res["answers"], {})
        self.assertEqual(res["census"]["xg"]["pending"], 2)
        reasons = {t["reason"] for t in res["gate"]["pending_tasks"]}
        self.assertEqual(reasons, {"runner_error:TimeoutError"})

    def test_resume_saved_job_zero_answered_reasked(self):
        asked = []

        def first_runner(queries):
            asked.extend(queries)
            return {q: "answer one" for q in queries}

        res = owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-a", first_runner,
            1000, batch_size=2, pace_seconds=60, lease_seconds=100,
            max_batches=1, job_path=self.path)
        self.assertEqual(res["batches"], 1)
        answered = list(res["answers"])
        self.assertEqual(len(answered), 2)
        asked.clear()

        def second_runner(queries):
            asked.extend(queries)
            return {q: "answer two" for q in queries}

        res2 = owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-b", second_runner,
            1300, batch_size=2, pace_seconds=0, lease_seconds=300,
            job_path=self.path)
        self.assertTrue(res2["claimed"])
        self.assertTrue(res2["resumed"])
        self.assertTrue(res2["existed"])
        for query in answered:
            self.assertNotIn(query, asked)
        self.assertEqual(len(res2["answers"]), 2)
        self.assertEqual(res2["census"]["xg"]["answered"], 2)

    def test_live_lease_held_by_other_agent_returns_wait_without_asking(self):
        def runner(queries):
            raise AssertionError("runner must not be called")

        owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-a",
            lambda qs: {q: "ok" for q in qs}, 1000, batch_size=1,
            pace_seconds=0, lease_seconds=500, max_batches=1,
            job_path=self.path)
        res = owner.run_owner(
            self.dir, DATE, DATE, simple_pack(), "agent-b", runner, 1100,
            job_path=self.path)
        self.assertFalse(res["claimed"])
        self.assertEqual(res["owner"], "agent-a")
        self.assertEqual(res["gate"]["state"], "wait")

    def test_corrupt_or_mismatched_job_refused_by_name(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        with self.assertRaises(owner.OwnerError) as ctx:
            owner.run_owner(self.dir, DATE, DATE, simple_pack(), "a",
                            lambda qs: {}, 1000, job_path=self.path)
        self.assertEqual(ctx.exception.code, "unreadable_job_record")
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"schema_version": 99}, fh)
        with self.assertRaises(owner.OwnerError) as ctx:
            owner.run_owner(self.dir, DATE, DATE, simple_pack(), "a",
                            lambda qs: {}, 1000, job_path=self.path)
        self.assertEqual(ctx.exception.code, "unsupported_job_schema")
        other = owner.AcquisitionOwnerJob(
            "2026-12-25", "2026-12-25",
            owner.tasks_from_pack(simple_pack()))
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(other.to_dict(), fh)
        with self.assertRaises(owner.OwnerError) as ctx:
            owner.run_owner(self.dir, DATE, DATE, simple_pack(), "a",
                            lambda qs: {}, 1000, job_path=self.path)
        self.assertEqual(ctx.exception.code, "job_board_date_mismatch")


def _portable_write_json_atomic(path, payload):
    """Windows test host cannot os.open a directory for fsync."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent),
                               prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1,
                      sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class BackfillStageOwnerWiringTest(unittest.TestCase):
    def setUp(self):
        self._writer_patch = mock.patch.object(
            gam, "write_json_atomic", _portable_write_json_atomic)
        self._writer_patch.start()

    def tearDown(self):
        self._writer_patch.stop()

    def _runner(self, asked):
        def runner(queries):
            asked.extend(queries)
            out = {}
            for query in queries:
                if "last 10 completed matches" in query:
                    team = ("Alpha FC" if "Alpha FC" in query
                            else "Beta FC")
                    out[query] = stats_answer(team)
                elif "football expected goals" in query:
                    out[query] = xg_json_answer(query, 1.80, 1.00)
                else:
                    out[query] = (
                        "Referee: John Brooks. He averages 4.2 yellow "
                        "cards per match.\nAlpha FC:\n"
                        "- Jane Doe - injured (ruled out)\n"
                        "Beta FC:\nNo injuries reported.")
            return out
        return runner

    def test_stage_owner_answers_ingest_and_consumed_from_apply_trace(self):
        asked = []
        with tempfile.TemporaryDirectory() as tmp:
            result = gam.run_backfill_stage(
                [gap_event()], DATE, tmp,
                owner_runner=self._runner(asked), owner_agent="agent-a",
                owner_pace_seconds=0, live=False,
                deadline_epoch=4102444800, now=FIXED_NOW)
            self.assertTrue(asked)
            self.assertEqual(result["funnel"]["xg"]["consumed"], 2)
            self.assertEqual(result["events"][0]["xg"]["home"]["xgf"], 1.8)
            info = result["summary"]["acquisition_owner"]
            self.assertTrue(info["claimed"])
            self.assertEqual(info["owner"], "agent-a")
            self.assertGreater(info["queries_asked"], 0)
            self.assertEqual(info["census"]["xg"]["consumed"], 2)
            self.assertEqual(info["census"]["xg"]["answered"], 0)
            self.assertEqual(info["census"]["xg"]["queued"], 2)
            by_field = info["census"]["by_field"]
            self.assertEqual(by_field["stats"]["consumed"], 2)
            self.assertEqual(by_field["referee_injuries"]["consumed"], 1)
            self.assertEqual(info["reconcile"]["consumed"], 5)
            self.assertTrue(os.path.exists(info["job_path"]))
            # Answered-but-not-consumed rate fields stay on the gate by
            # name: their answers did not pass validation, so the owner
            # never counts answered as consumed.
            self.assertEqual(info["gate"]["state"], "wait")
            self.assertEqual(info["gate"]["pending_by_field"],
                             {"rate_fields": 8})
            self.assertEqual(by_field["rate_fields"]["answered"], 8)
            self.assertEqual(by_field["rate_fields"]["consumed"], 0)
            self.assertTrue(info["gate"]["pending_tasks"])
            # Second pass with no runner reports the saved job gate and
            # does not re-ask.
            again = gam.run_backfill_stage(
                [gap_event()], DATE, tmp, owner_agent="agent-a",
                live=False, deadline_epoch=4102444800, now=FIXED_NOW)
            reported = again["summary"]["acquisition_owner"]
            self.assertFalse(reported["claimed"])
            self.assertEqual(reported["owner"], "agent-a")
            self.assertEqual(reported["census"]["xg"]["consumed"], 2)

    def test_stage_no_runner_saves_pending_job_and_gate_names_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = gam.run_backfill_stage(
                [gap_event()], DATE, tmp, owner_agent="agent-a",
                live=False, deadline_epoch=4102444800, now=FIXED_NOW)
            info = result["summary"]["acquisition_owner"]
            self.assertFalse(info["claimed"])
            self.assertIsNone(info["owner"])
            self.assertEqual(info["gate"]["state"], "wait")
            self.assertTrue(info["gate"]["pending_tasks"])
            self.assertEqual(info["census"]["queued"],
                             len(info["gate"]["pending_tasks"]))
            self.assertEqual(info["census"]["xg"]["pending"], 2)
            first = info["gate"]["pending_tasks"][0]
            self.assertTrue(first["event_id"])
            self.assertTrue(first["field"])
            self.assertEqual(first["state"], "pending")
            self.assertTrue(os.path.exists(info["job_path"]))

    def test_stage_owner_live_lease_other_agent_waits_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            owner.run_owner(
                tmp, DATE, DATE,
                gam.build_cloud_query_pack(
                    [gap_event()], DATE, tmp, structured_xg={},
                    now=FIXED_NOW),
                "agent-a", lambda qs: {}, FIXED_NOW.timestamp(),
                batch_size=1, pace_seconds=0, lease_seconds=1000,
                max_batches=1)
            called = []

            def runner(queries):
                called.append(1)
                return {}

            result = gam.run_backfill_stage(
                [gap_event()], DATE, tmp, owner_runner=runner,
                owner_agent="agent-b", owner_pace_seconds=0, live=False,
                owner_lease_seconds=300, deadline_epoch=4102444800,
                now=FIXED_NOW)
            info = result["summary"]["acquisition_owner"]
            self.assertFalse(info["claimed"])
            self.assertEqual(info["owner"], "agent-a")
            self.assertEqual(info["gate"]["state"], "wait")
            self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
