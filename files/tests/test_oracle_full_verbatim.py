import pathlib, py_compile, tempfile, unittest
from oracle_full_plumbing import FULL, verify_hashes, import_roots

class OracleFullVerbatimTest(unittest.TestCase):
    def test_409_hashes(self):
        result = verify_hashes()
        self.assertEqual(result["count"], 409)
        self.assertEqual(result["bad"], [])
    def test_python_compiles(self):
        with tempfile.TemporaryDirectory() as td:
            for path in FULL.rglob("*.py"):
                py_compile.compile(str(path), cfile=str(pathlib.Path(td) / (path.name + "c")), doraise=True)
    def test_roots_exist(self):
        for root in import_roots():
            self.assertTrue(pathlib.Path(root).exists(), root)

class Oracle409ReviewBlocksTest(unittest.TestCase):
    def test_gate_manifest_syncs_oracle_full_and_plumbing(self):
        import json
        gate = json.loads((FULL.parent / "gate_modules_manifest.json").read_text())
        synced = set(gate["modules"]) | set(gate["import_closure"])
        manifest = json.loads((FULL / "HASH_MANIFEST.json").read_text())
        want = {"oracle_full/" + e["path"] for e in manifest["files"]}
        want |= {"oracle_full/HASH_MANIFEST.json", "oracle_full_plumbing.py",
                 "oracle_full/package.json", "oracle_full/tsconfig.json"}
        want |= {f"oracle_full/{rel}/package.json" for rel in
                 ("packages/engine", "packages/llm", "packages/notify",
                  "packages/research", "packages/runtime", "packages/storage",
                  "apps/booking", "apps/bot", "apps/cli", "apps/web",
                  "apps/worker")}
        self.assertEqual(sorted(want - synced), [])
        self.assertEqual(len(gate["modules"]) + len(gate["import_closure"]),
                         len(synced))
        xg_manifest = json.loads((FULL.parent / "oracle_xg" / "HASH_MANIFEST.json").read_text())
        xg_want = {"oracle_xg/" + name for name in xg_manifest}
        xg_want |= {"oracle_xg/HASH_MANIFEST.json",
                    "oracle_xg/football_data_uk/team_map.json"}
        self.assertEqual(sorted(xg_want - synced), [])
    def test_import_roots_anti_shadow_authoritative_first(self):
        from oracle_full_plumbing import import_roots, shadow_report
        roots = import_roots()
        self.assertTrue(roots[0].endswith("oracle_imported/tools"), roots)
        self.assertTrue(roots[-1].endswith("files"), roots)
        report = shadow_report()
        # Duplicates are named and resolved to the authoritative root,
        # never silently shadowed by oracle_xg copies.
        self.assertEqual(report["football_data_features"]["winner"],
                         "oracle_imported/tools")
        self.assertIn("oracle_xg", report["football_data_features"]["shadowed"])
    def test_missing_modules_fenced_or_supplied(self):
        from oracle_full_plumbing import missing_modules
        report = missing_modules()
        self.assertEqual(report["unfenced"], [])
        for name in ("xg_source", "oracle_settlement", "test_render_ste",
                     "evidence_engine", "doctrine", "devig", "grid"):
            self.assertIn(name, report["fenced"])
        self.assertEqual(report["syntax_errors"], [])
        from oracle_full_plumbing import load_explicit
        self.assertIsNotNone(load_explicit("intel_contract"))
        for name in ("core", "oracle_indep_hygiene", "intel_contract"):
            self.assertIn(name, report["supplied_explicit_root"])
    def test_ts_deps_declared(self):
        import json
        pkg = json.loads((FULL / "package.json").read_text())
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        for name in ("@google/genai", "@anthropic-ai/sdk", "playwright",
                     "exceljs", "node-cron", "ajv", "pg",
                     "@electric-sql/pglite", "@duckdb/node-api"):
            self.assertIn(name, deps)
            self.assertNotEqual(deps[name], "*")
        for name in ("@oracle/engine", "@oracle/storage", "@oracle/runtime",
                     "@oracle/notify", "@oracle/llm", "@oracle/booking",
                     "@oracle/bot", "@oracle/research"):
            self.assertIn(name, pkg["oracleWorkspacePackages"])
            rel = pkg["oracleWorkspacePackages"][name]
            sub = json.loads((FULL / rel / "package.json").read_text())
            self.assertEqual(sub["name"], name)
        self.assertEqual(pkg["workspaces"], ["packages/*", "apps/*"])
        self.assertIn("typescript", pkg["devDependencies"])
        tsconfig = json.loads((FULL / "tsconfig.json").read_text())
        self.assertIn("@oracle/engine", tsconfig["compilerOptions"]["paths"])
        for name, rel in pkg["oracleWorkspacePackages"].items():
            sub = json.loads((FULL / rel / "package.json").read_text())
            self.assertTrue((FULL / rel / sub["main"]).exists(), name)
            for target in tsconfig["compilerOptions"]["paths"][name]:
                self.assertTrue((FULL / target).exists(), target)
    def test_import_smoke_hfpts_xg_football_data(self):
        import sys
        from oracle_full_plumbing import import_smoke
        before_path = list(sys.path)
        result = import_smoke()
        # The smoke installs anti-shadow roots only for its own
        # imports. Leaving them behind pollutes later tests, and
        # the writable oracle_xg tree must never stay importable.
        self.assertEqual(sys.path, before_path)
        self.assertEqual(result["failed"], {}, result)
        for name in ("hfpts_engine_v6", "xg_funnel", "football_data_features",
                     "stats_sidecar_features"):
            self.assertIn(name, result["ok"])
    def test_wire_hfpts_xg_football_data_plumbing(self):
        from oracle_full_plumbing import wire_hfpts_inputs
        events = [{"eventId": "sr:match:1", "home": "A", "away": "B",
                   "xg": {"home": {"xgf": 1.4, "xga": 1.1, "src": "fotmob"},
                          "away": {"xgf": 1.0, "xga": 1.3, "src": "google_ai"}},
                   "oracle_football_data": {"fd_home": {"elo": 1500}}}]
        wired, census = wire_hfpts_inputs(events)
        self.assertEqual(wired[0]["oracle_xg"]["home"]["src"], "fotmob")
        self.assertEqual(wired[0]["oracle_football_data"]["fd_home"]["elo"], 1500)
        self.assertEqual(census, {"fixtures": 1, "xg_both_sides": 1,
                                  "football_data": 1, "by_src": {"fotmob": 1, "google_ai": 1}})

    def test_wire_rejects_invalid_and_malformed(self):
        from oracle_full_plumbing import wire_hfpts_inputs
        wired, census = wire_hfpts_inputs([
            {"eventId": "1", "xg": "bad"},
            {"eventId": "2", "xg": {"home": {}, "away": {"xgf": "x", "xga": 1}}},
            "not-a-dict",
            {"eventId": "3", "xg": {"home": {"xgf": 1.2, "xga": 1.0, "src": ["bad"]},
                                    "away": {"xgf": 1.0, "xga": 1.2, "src": {"bad": 1}}}},
        ])
        self.assertEqual(census["xg_both_sides"], 1)
        self.assertEqual(census["by_src"], {"unknown": 2})
        self.assertNotIn("oracle_xg", wired[0])
        self.assertNotIn("oracle_xg", wired[1])

if __name__ == "__main__":
    unittest.main()
