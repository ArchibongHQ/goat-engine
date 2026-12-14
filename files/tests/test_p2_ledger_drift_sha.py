"""P2-3/P2-4+R24 slice: results ledger, coverage wiring, SHA gate.

Run: python3 -m unittest tests.test_p2_ledger_drift_sha (from files/)
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daily_bundle_ledger as ledger  # noqa: E402

ON = {"GOAT_BUNDLE_LEDGER": "on"}


def bundle(date="2026-12-15", market="1X2"):
    return {"date": date, "picks": [{"eventId": "sr:match:1", "market": market}]}


class TestResultsLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "bundle_ledger.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_commit_pre_kickoff_record_and_idempotent_rerun(self):
        entry, written = ledger.append_commitment(
            self.path, bundle(), committed_at="2026-12-15T05:00:00+00:00",
            env=ON, earliest_kickoff="2026-12-15T12:00:00+01:00")
        self.assertTrue(written)
        self.assertEqual(entry["kind"], "bundle_commitment")
        self.assertTrue(entry["committed_before_kickoff"])
        again, written2 = ledger.append_commitment(
            self.path, bundle(), committed_at="2026-12-15T06:00:00+00:00", env=ON)
        self.assertFalse(written2)  # identical re-run appends nothing
        self.assertEqual(again["entry_hash"], entry["entry_hash"])
        self.assertEqual(len(ledger.load_entries(self.path)), 1)

    def test_late_commitment_says_so(self):
        entry = ledger.commit(bundle(), committed_at="2026-12-15T13:00:00+01:00",
                              earliest_kickoff="2026-12-15T12:00:00+01:00")
        self.assertFalse(entry["committed_before_kickoff"])
        unknown = ledger.commit(bundle(), committed_at="2026-12-15T05:00:00+00:00")
        self.assertIsNone(unknown["committed_before_kickoff"])

    def test_changed_same_date_bundle_supersedes_visibly(self):
        e1, _ = ledger.append_commitment(self.path, bundle(), env=ON)
        e2, written = ledger.append_commitment(
            self.path, bundle(market="BTTS"), env=ON)
        self.assertTrue(written)
        self.assertEqual(e2["supersedes"], e1["entry_hash"])
        self.assertEqual(ledger.verify_chain(ledger.load_entries(self.path)), [])

    def test_results_chain_to_commitment_and_reveal(self):
        e1, _ = ledger.append_commitment(self.path, bundle(), env=ON)
        results = {"date": "2026-12-15", "settled": [{"eventId": "sr:match:1",
                                                      "won": True}]}
        r1, written = ledger.append_results(
            self.path, "2026-12-15", results,
            committed_at="2026-12-16T01:00:00+01:00", env=ON)
        self.assertTrue(written)
        self.assertEqual(r1["bundle_entry_hash"], e1["entry_hash"])
        self.assertTrue(ledger.reveal_results(r1, results))
        forged = {"date": "2026-12-15", "settled": [{"eventId": "sr:match:1",
                                                     "won": False}]}
        self.assertFalse(ledger.reveal_results(r1, forged))
        _, written2 = ledger.append_results(self.path, "2026-12-15", results, env=ON)
        self.assertFalse(written2)  # idempotent
        self.assertEqual(ledger.verify_chain(ledger.load_entries(self.path)), [])

    def test_results_without_commitment_refused(self):
        with self.assertRaises(ValueError):
            ledger.append_results(self.path, "2026-12-15", {"settled": []}, env=ON)

    def test_tamper_classes_detected(self):
        ledger.append_commitment(self.path, bundle(), env=ON)
        ledger.append_commitment(self.path, bundle("2026-12-16"), env=ON)
        ledger.append_results(self.path, "2026-12-16", {"settled": []}, env=ON)
        entries = ledger.load_entries(self.path)
        self.assertEqual(ledger.verify_chain(entries), [])
        edited = [dict(e) for e in entries]
        edited[0]["picks"] = 99
        self.assertTrue(any("entry_hash mismatch" in p
                            for p in ledger.verify_chain(edited)))
        deleted = entries[:1] + entries[2:]  # mid-chain deletion
        self.assertTrue(any("prev_hash break" in p
                            for p in ledger.verify_chain(deleted)))
        self.assertTrue(ledger.verify_chain(list(reversed(entries))))
        dup = entries + [entries[-1]]
        self.assertTrue(any("duplicate" in p for p in ledger.verify_chain(dup)))

    def test_append_refuses_broken_chain(self):
        ledger.append_commitment(self.path, bundle(), env=ON)
        lines = open(self.path).read().replace('"picks": 1', '"picks": 7')
        open(self.path, "w").write(lines)
        with self.assertRaises(ValueError):
            ledger.append_commitment(self.path, bundle("2026-12-16"), env=ON)

    def test_corrupt_line_raises_not_skips(self):
        open(self.path, "w").write('{"kind": "bundle_commitment"}\nnot json\n')
        with self.assertRaises(ValueError):
            ledger.load_entries(self.path)

    def test_signature_verification_hook(self):
        signer = lambda d: "sig:" + d.hex()[:16]  # noqa: E731
        entry = ledger.commit(bundle(), signer=signer)
        verifier = lambda d, s: s == "sig:" + d.hex()[:16]  # noqa: E731
        self.assertEqual(ledger.verify_chain([entry], verifier=verifier), [])
        bad = dict(entry, signature="sig:deadbeef")
        self.assertTrue(any("signature invalid" in p
                            for p in ledger.verify_chain([bad], verifier=verifier)))
        missing = {k: v for k, v in entry.items() if k != "signature"}
        self.assertTrue(any("missing signature" in p for p in
                            ledger.verify_chain([missing], verifier=verifier)))

    def test_cli_verify_and_reveal(self):
        ledger.append_commitment(self.path, bundle(), env=ON)
        bpath = os.path.join(self.tmp.name, "bundle.json")
        json.dump(bundle(), open(bpath, "w"))
        self.assertEqual(ledger.main(["verify", self.path]), 0)
        self.assertEqual(ledger.main(["reveal", self.path, bpath]), 0)
        json.dump(bundle(market="BTTS"), open(bpath, "w"))
        self.assertEqual(ledger.main(["reveal", self.path, bpath]), 1)


class TestCoverageWiring(unittest.TestCase):
    def test_contradiction_fails_and_honest_gap_passes(self):
        import market_coverage as mc
        bad = [{"markets_offered": ["Over/Under"],
                "evaluated_families": {"totals": {"combined_score": 70.0}},
                "selected_family": "totals", "selected_market": "Over/Under"}]
        status, evidence = mc.checklist_coverage_check(bad)
        self.assertEqual(status, "FAIL")
        self.assertIn("no candidate", evidence)
        honest = [{"markets_offered": ["Over/Under", "Anytime Goalscorer"],
                   "evaluated_families": {
                       "totals": {"combined_score": 70.0, "selected": True,
                                  "best_line": "Over 1.5"}},
                   "selected_family": "totals", "selected_market": "Over/Under"}]
        self.assertEqual(mc.checklist_coverage_check(honest)[0], "PASS")

    def test_wired_into_checklist_and_manifest(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(here, "run_checklist.py")).read()
        self.assertIn("checklist_coverage_check", src)
        self.assertNotIn("every offered family priced\")", src)
        manifest = json.load(open(os.path.join(here, "gate_modules_manifest.json")))
        self.assertIn("market_coverage.py",
                      manifest["modules"] + manifest["import_closure"])


class TestShaGate(unittest.TestCase):
    """Immutable-release SHA gate: warn-first default, refuse mode,
    audited override KPI, determinism probe."""

    def setUp(self):
        import preflight as pf
        self.pf = pf
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        self.live = os.path.join(self.tmp.name, "live")
        for d in (self.repo, self.live):
            os.makedirs(d)
            json.dump({"modules": ["a.py"], "import_closure": []},
                      open(os.path.join(d, "gate_modules_manifest.json"), "w"))
            open(os.path.join(d, "a.py"), "w").write("x = 1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _record(self):
        path, record = self.pf.record_release(self.repo, self.live)
        return record

    def test_no_release_recorded_skips_never_passes(self):
        c = self.pf.check_release_sha(self.repo, self.live, env={})
        self.assertEqual(c.status, "SKIP")

    def test_matching_release_passes_and_digest_deterministic(self):
        self._record()
        self.assertEqual(
            self.pf.check_release_sha(self.repo, self.live, env={}).status, "PASS")
        probe = self.pf.determinism_probe(self.repo, self.live)
        for first, second in probe.values():
            self.assertEqual(first, second)
        self.assertEqual(self.pf.check_determinism(self.repo, self.live).status,
                         "PASS")

    def test_drift_warns_by_default_refuses_when_armed(self):
        self._record()
        open(os.path.join(self.live, "a.py"), "w").write("x = 2  # drift\n")
        warn = self.pf.check_release_sha(self.repo, self.live, env={})
        self.assertEqual(warn.status, "WARN")  # fresh re-run not broken
        refuse = self.pf.check_release_sha(
            self.repo, self.live, env={"GOAT_SHA_GATE": "refuse"})
        self.assertEqual(refuse.status, "FAIL")
        self.assertIn("drift", " ".join(refuse.notes))

    def test_audited_override_records_and_counts_kpi(self):
        self._record()
        open(os.path.join(self.live, "a.py"), "w").write("x = 3\n")
        log = os.path.join(self.tmp.name, "sha_gate_overrides.jsonl")
        env = {"GOAT_SHA_GATE": "refuse",
               "GOAT_SHA_GATE_OVERRIDE": "hotfix pending release record",
               "GOAT_SHA_GATE_OVERRIDE_LOG": log}
        c = self.pf.check_release_sha(self.repo, self.live, env=env)
        self.assertEqual(c.status, "WARN")
        self.assertEqual(self.pf.override_kpi(log), 1)
        record = json.loads(open(log).readline())
        self.assertEqual(record["reason"], "hotfix pending release record")
        self.assertTrue(record["drift"])
        # Empty reason is not an override.
        c2 = self.pf.check_release_sha(
            self.repo, self.live,
            env={"GOAT_SHA_GATE": "refuse", "GOAT_SHA_GATE_OVERRIDE": "  ",
                 "GOAT_SHA_GATE_OVERRIDE_LOG": log})
        self.assertEqual(c2.status, "FAIL")
        self.assertEqual(self.pf.override_kpi(log), 1)

    def test_bad_mode_fails(self):
        self.assertEqual(self.pf.check_release_sha(
            self.repo, self.live, env={"GOAT_SHA_GATE": "yolo"}).status, "FAIL")


if __name__ == "__main__":
    unittest.main()
