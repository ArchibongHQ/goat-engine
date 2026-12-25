import copy, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aimode_gapfill as gap
import arbiter_core, google_ai_mode as gam, oracle_bucket_stats as obs
import oracle_native_plumbing as native, slim_events

def ev(**kw):
    e={"eventId":"e1","home":"Alpha","away":"Beta","league":"L",
       "kickoff_wat":"2026-12-24T20:00:00+01:00","stats":{}}
    e.update(kw); return e

class GapWiring(unittest.TestCase):
    def test_apply_writes_story_shapes_all_fields(self):
        e=ev()
        entries=[
         {"field":"corners_for_against","side":"home","value":{"for":6,"against":4,"matches":10}},
         {"field":"corners_for_against","side":"away","value":{"for":5,"against":7,"matches":10}},
         {"field":"halves","side":"home","value":{"avg_1h_goals_for":.6,"avg_2h_goals_for":.8,"avg_1h_goals_against":.4,"avg_2h_goals_against":.5,"matches":10}},
         {"field":"clean_sheets","side":"home","value":{"clean_sheet_rate":.4,"matches":10}},
         {"field":"btts_rate","side":"home","value":{"btts_rate":.6,"matches":10}},
         {"field":"home_away_splits","side":"home","value":{"home":{"gf":2},"away":{"gf":1},"matches":10}},
         {"field":"rest_congestion","side":None,"value":{"home":{"rest_days":6,"matches_last_14d":2},"away":{"rest_days":3,"matches_last_14d":4}}},
         {"field":"lineups_availability","side":None,"value":{"home":{"players":["A"]},"away":{"players":["B"]}}},
        ]
        gap.apply_gapfill(e,entries)
        ngr=e["enrichment"]["non_goal_rates"]["home"]["corners_lastxextended"]
        self.assertEqual((ngr["for_avg"],ngr["against_avg"],ngr["for_n"]),(6,4,10))
        self.assertEqual(e["enrichment"]["goal_timing_halves"]["home"]["matches"],10)
        self.assertEqual(e["oracle_stats"]["scoringConceding"]["home"]["clean_sheet_rate"],.4)
        self.assertEqual(e["oracle_stats"]["overunder"]["home"]["btts_rate"],.6)
        self.assertIn("home",e["oracle_stats"]["scoringConceding"]["home"])
        self.assertEqual(e["enrichment"]["rest_days"]["home"],6)
        self.assertEqual(e["enrichment"]["lineups"]["away"]["players"],["B"])
        trace=gap.consumption_trace(e)
        for f in ("corners_for_against","halves","clean_sheets","btts_rate","home_away_splits","rest_congestion","lineups_availability"):
            self.assertTrue(trace[f]["bucket"],f)

    def test_slim_backfill_keeps_enrichment_and_gismo_index(self):
        e=ev(enrichment={"enrichment":{"referee":{"referee":"Ref A"}},
                         "injuries":{"home":{"status":"listed"}},
                         "non_goal_rates":{"home":{"x":1}}},
             stats={"stats_season_fixtures":[{"data":{"matches":[
                 {"_id":"m1","teams":{"home":{"name":"Alpha"},"away":{"name":"Gamma"}},
                  "time":{"date":"20/12/26"},"result":{"home":2,"away":1}}]}}]})
        row=slim_events.slim_for_backfill([e])[0]
        self.assertEqual(row["enrichment"]["enrichment"]["referee"]["referee"],"Ref A")
        self.assertNotIn("stats_season_fixtures",row["stats"])
        matches=gap.extract_gismo_matches([row])
        self.assertEqual(matches[0]["home_goals"],2)
        gaps=gap.detect_gaps([row],{},{})
        self.assertFalse([g for g in gaps if g["field"]=="referee"])

    def test_stats_per_side_usable_only_thin_merge(self):
        # Direct helper contract used by apply_stats_cache.
        existing=[{"date":"2026-12-20","gf":2,"ga":1,"opponent":"Gamma","venue":"H","source":"gismo"}]
        usable=[{"date":"2026-12-20","goals_for":9,"goals_against":9,"opponent":"Gamma","venue":"H","truth":"confirmed"},
                {"date":"2026-12-13","goals_for":1,"goals_against":0,"opponent":"Delta","venue":"A","truth":"confirmed","ht_for":9,"corners_for":99},
                {"date":"2026-12-06","goals_for":8,"goals_against":8,"opponent":"Eps","venue":"H","truth":"unverifiable","context_only":True}]
        merged=gam.merge_usable_stats_rows(existing,usable)
        self.assertEqual([r["date"] for r in merged],["2026-12-20","2026-12-13"])
        self.assertEqual(merged[0]["gf"],2)  # gismo wins date
        self.assertNotIn("ht_for",merged[1]); self.assertNotIn("corners_for",merged[1])
        self.assertTrue(all(r.get("truth_gated") for r in merged[1:]))

    def test_arbiter_context_denominator_stable_none_reported(self):
        base={"statscoverage":{"weather_present":True,"elo_present":True},
              "verdict":{"coverage":{"news":1.0}},"oracle_stats":{}}
        slots=arbiter_core._coverage_slots(base,"totals",None)
        self.assertEqual(slots["context"],1.0)
        e2=copy.deepcopy(base); e2["injuries"]={"home":{"status":"none_reported","players":None,"count":None}}
        e2["referee"]={"name":"Ref A"}
        s2=arbiter_core._coverage_slots(e2,"totals",None)
        self.assertEqual(s2["context"],1.0)
        self.assertEqual(s2["injuries_evidence"],0.0)
        self.assertEqual(s2["referee_evidence"],0.5)  # identity, no usable avg sample
        replay=arbiter_core.arbiter_context_replay([base,e2])
        self.assertEqual(replay["fixtures"],2); self.assertIn("flips",replay)

    def test_bucket_truth_stamp_and_thin_merge(self):
        e=ev(stats={"ids":{"home":"1","away":"2"},
                    "recentMatchDetails":{"home":[
                        {"date":"2026-12-20","gf":2,"ga":1,"opponent":"Gamma","venue":"H","source":"gismo"},
                        {"date":"2026-12-13","gf":1,"ga":0,"opponent":"Delta","venue":"A","truth_gated":True,"source":"gapfill"},
                        {"date":"2026-12-06","gf":9,"ga":9,"opponent":"Eps","venue":"H"}],
                        "away":[]}})
        rows=obs._backfilled_rows(e["stats"],e,"home")
        self.assertEqual([r["date"] for r in rows],["2026-12-13"])
        blocks,missing,sources=obs.derive_oracle_stats(e)
        # thin gismo-like existing rows plus truth row merge by date, unmarked excluded from truth label
        unmarked=[r for r in blocks["recentMatchDetails"]["home"] if r["date"]=="2026-12-06"]
        self.assertTrue(unmarked)
        self.assertFalse(unmarked[0].get("truth_gated"))
        stamped=[r for r in blocks["recentMatchDetails"]["home"] if r["date"]=="2026-12-13"]
        self.assertTrue(stamped[0].get("truth_gated"))

    def test_native_secret_stripping_nested_signed_url(self):
        obj={"a":{"token":"x","Authorization":"Bearer y","cookie":"z",
                  "url":"https://x.test/p?signature=abc&team=Alpha",
                  "nested":[{"session_id":"s","keep":1}]}}
        out=native.strip_secret_keys(obj)
        text=json.dumps(out)
        for bad in ("Bearer","abc","session_id","cookie","token"): self.assertNotIn(bad,text)
        self.assertIn("keep",text)

    def test_gap_answers_production_apply_and_census(self):
        # Production shape: profile-derived corners entries carry
        # team, truth, and the derived binding, and the evidence
        # manifest carries the matching accepted row. A bare
        # truth block alone is self-asserted and the apply gate
        # refuses it by name; that refusal is pinned in the
        # lane806 corners contract tests, not weakened here.
        with tempfile.TemporaryDirectory() as d:
            root=os.path.join(d,"google_ai_mode")
            os.makedirs(os.path.join(root,"aimode"))
            entries=[]; manifest=[]
            for side,team,value in (
                    ("home","Alpha",{"for":6,"against":4,"matches":10}),
                    ("away","Beta",{"for":5,"against":7,"matches":10})):
                truth={"confirmed":10,"conflict":0}
                rows_hash="a"*64
                value_hash=gam._canonical_hash({
                    "eventId":"e1","field":"corners_for_against",
                    "side":side,"team":team,"value":value,
                    "truth":truth,"rows_hash":rows_hash})
                entries.append({
                    "eventId":"e1","field":"corners_for_against",
                    "side":side,"team":team,"value":value,
                    "status":"accepted","truth":truth,
                    "derived":{"kind":"profile_truth_gate",
                               "rows_hash":rows_hash,"confirmed":10,
                               "conflict":0,"value_hash":value_hash}})
                manifest.append({
                    "eventId":"e1","field":"corners_for_against",
                    "side":side,"team":team,"status":"accepted",
                    "derived_kind":"profile_truth_gate",
                    "rows_hash":rows_hash,"confirmed":10,
                    "conflict":0,"value_hash":value_hash})
            json.dump({"entries":entries},
                      open(os.path.join(root,"gapfill_answers.json"),"w"))
            json.dump({"entries":manifest},
                      open(os.path.join(
                          root,"aimode",
                          "evidence_manifest_2026-12-24.json"),"w"))
            out=gam.apply_backfill_to_events([ev()],"2026-12-24",d)
            row=out["events"][0]
            self.assertIn("corners",row["backfill_fields"])
            self.assertEqual(out["consumed"]["corners"],1)
            census=gam.census_fields(out["events"])
            self.assertEqual(census["gap_fields"]["corners_for_against"]["status"],"wired")
            self.assertEqual(census["gap_fields"]["corners_for_against"]["consumed"],1)

if __name__=="__main__": unittest.main()

class EvidenceValidation(unittest.TestCase):
    def _ingest(self, payload):
        d=tempfile.mkdtemp(); evd=os.path.join(d,"ev"); os.makedirs(evd)
        json.dump(payload,open(os.path.join(evd,"cloud-x.json"),"w"))
        events=[ev()]
        out=gam.ingest_evidence(events,"2026-12-24",d,evd)
        return d,events,out
    def test_doubtful_not_out_and_suspicious_quarantined(self):
        d,events,out=self._ingest({"answered_wat":"2026-12-24T10:00:00+01:00","fixtures":[{"fixture":"Alpha vs Beta","referee":"Ref A",
            "home_out":["Out One"],"home_doubtful":["Doubt One"],
            "away_out":["Susp One"],"away_doubtful":[],
            "identity_suspicious_injuries":["Susp One"]}]})
        applied=gam.apply_backfill_to_events(events,"2026-12-24",d)
        inj=applied["events"][0]["injuries"]
        self.assertEqual(inj["home"]["players"],["Out One"])
        self.assertEqual(inj["home"]["doubtful"],["Doubt One"])
        self.assertEqual(inj["away"]["players"],[])
        self.assertTrue(any("suspicious" in str(r.get("still_missing_reason"))
                            for r in out["records"]))
    def test_referee_conflict_quarantines_both_and_range_not_consumed(self):
        d,events,out=self._ingest({"answered_wat":"2026-12-24T10:00:00+01:00","fixtures":[
            {"fixture":"Alpha vs Beta","referee":"Ref A","yellow_avg_text":"3.00 to 3.25"},
            {"fixture":"Alpha vs Beta","referee":"Ref B","yellow_avg":4.0,"yellow_sample":20}]})
        applied=gam.apply_backfill_to_events(events,"2026-12-24",d)
        self.assertFalse(applied["events"][0].get("referee"))
        self.assertTrue(any("conflicting_referee" in str(r.get("still_missing_reason"))
                            for r in out["records"]))
    def test_profile_rows_truth_gated_corners_consumed(self):
        rows=[]
        gismo=[]
        for i,(date,opp,gf,ga) in enumerate([
            ("2026-12-20","Gamma",2,1),("2026-12-13","Delta",1,0),
            ("2026-12-06","Eps",3,1),("2026-11-29","Zeta",0,0),
            ("2026-11-22","Eta",2,2),("2026-11-15","Theta",1,1)]):
            rows.append({"date":date,"opponent":opp,"venue":"H","goals_for":gf,
                         "goals_against":ga,"ht_for":1,"ht_against":0,
                         "corners_for":6,"corners_against":4})
            gismo.append({"date":date,"home":"Alpha","away":opp,
                          "home_goals":gf,"away_goals":ga})
        d=tempfile.mkdtemp(); evd=os.path.join(d,"ev"); os.makedirs(evd)
        json.dump({"answered_wat":"2026-12-24T10:00:00+01:00","fixtures":[{"fixture":"Alpha vs Beta","profiles":[
            {"team":"Alpha","matches":rows,
             "summary":{"corners_for":6,"corners_against":4,"corners_sample":6}}]}]},
            open(os.path.join(evd,"cloud-p.json"),"w"))
        event=ev(stats={"gismo_matches_index":gismo})
        out=gam.ingest_evidence([event],"2026-12-24",d,evd)
        applied=gam.apply_backfill_to_events([event],"2026-12-24",d)
        row=applied["events"][0]
        ngr=row["enrichment"]["non_goal_rates"]["home"]["corners_lastxextended"]
        self.assertEqual(ngr["for_avg"],6.0)
        self.assertIn("corners",row["backfill_fields"])
