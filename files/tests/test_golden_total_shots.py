"""Golden-check arm for Total Shots — landed 7 Dec 2026
(closeout/market-unlock) from the staged 5 Dec Total-Shots slice.

Total Shots is priced off the TRUE count (SOT + off-target + blocked,
last-5 match_statistics) with NO lambda inflation: the book-side
elevation is proven (book implied lambda exceeds counted shots by
median +3.1 shots on 2 Dec / +5.0 on 3 Dec; against actuals n=14 the
book is -6.39 mean from reality vs the model -2.37). Priced Overs are
negative-value at book lines, so the family is evaluated, never a
manufactured pick — and the cards_shots_fouls_offsides family is CUT,
so its candidates can never be selected (decide_pick + pivot
exclusions in analyze_batch6.py).

Tests the landed total_shots_pricing.py reference module against
recorded data only; no live calls; no driver import. The driver's
inline Shots loop mirrors price_shots exactly.
"""

import glob
import json
import os
import statistics
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import total_shots_pricing as tsp  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PK2 = "/home/hatch/workspace/daily-runs/2026-12-02/analysis_results/batch_6_packets.json"
PK3 = "/home/hatch/workspace/scratch/all-markets-priced-probe-2026-12-03/packets_all.json"
RECOMPUTE9 = os.path.join(HERE, "fixtures", "recompute9_total_shots.json")


def load_packets(path):
    d = json.load(open(path))
    return {p["eventId"]: p for p in d} if isinstance(d, list) else d


def median_gap(packets, use_nb=False):
    gaps, home_gaps, away_gaps = [], [], []
    for eid, p in packets.items():
        cands, _ = tsp.price_shots(p, use_nb=use_nb)
        for c in cands:
            if not c["outcome"].startswith("Over"):
                continue
            gap = c["raw"] / 100.0 - c["imp"]
            if c["market"] == tsp.TOTAL_MARKET:
                gaps.append(gap)
            elif c["market"] == tsp.HOME_MARKET:
                home_gaps.append(gap)
            elif c["market"] == tsp.AWAY_MARKET:
                away_gaps.append(gap)
    return gaps, home_gaps, away_gaps


class GoldenTotalShots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pk2 = load_packets(PK2)
        cls.pk3 = load_packets(PK3)

    def test_mismatch_recomputed_after_fix_2dec(self):
        """After the resolved counting rule, the 2 Dec median gap must be the
        measured -0.196 (Poisson), NOT near zero: the fix is a verified count,
        not a fudge to match the book."""
        gaps, hg, ag = median_gap(self.pk2)
        self.assertEqual(len(gaps), 90, "2 Dec total-Shots Over lines")
        med = statistics.median(gaps)
        self.assertAlmostEqual(med, -0.196, delta=0.01, msg="median gap %s" % med)
        self.assertLess(med, -0.10, "residual must stay clearly negative (no fudge): %s" % med)
        self.assertAlmostEqual(statistics.median(hg), -0.287, delta=0.01)
        self.assertAlmostEqual(statistics.median(ag), 0.107, delta=0.01)

    def test_mismatch_recomputed_after_fix_3dec(self):
        gaps, hg, ag = median_gap(self.pk3)
        self.assertEqual(len(gaps), 122, "3 Dec total-Shots Over lines")
        med = statistics.median(gaps)
        self.assertAlmostEqual(med, -0.285, delta=0.01, msg="median gap %s" % med)
        self.assertLess(med, -0.10, "residual must stay clearly negative: %s" % med)

    def test_nb_refinement_moves_gap_only_slightly(self):
        """Overdispersion (Var/Mean 1.69) is real but small: NB median must
        improve on Poisson by < 0.06, proving it is a refinement, not the fix."""
        g_p, _, _ = median_gap(self.pk2, use_nb=False)
        g_n, _, _ = median_gap(self.pk2, use_nb=True)
        imp = statistics.median(g_n) - statistics.median(g_p)
        self.assertGreater(imp, 0.0)
        self.assertLess(imp, 0.06, "NB improvement %s too large to be a mere refinement" % imp)
        self.assertLess(statistics.median(g_n), -0.10, "NB median still negative: %s"
                        % statistics.median(g_n))

    def test_counting_identity_goal_attempts(self):
        """goal_attempts == SOT + off-target on the 1 Dec raw cache."""
        files = sorted(glob.glob(
            "/home/hatch/workspace/daily-runs/2026-12-01/raw/gismo/match_statistics_*.json"))
        self.assertGreater(len(files), 100)
        rows = []
        for f in files:
            d = json.load(open(f))
            data = d["doc"][0]["data"]
            vals = (data.get("statistics") or {}).get("values") or {}
            by_name = {}
            for v in vals.values():
                if isinstance(v, dict) and v.get("name"):
                    by_name.setdefault(v["name"], v.get("value") or {})

            def get(nm, side):
                x = (by_name.get(nm) or {}).get(side)
                return x if isinstance(x, (int, float)) else None
            for side in ("home", "away"):
                rows.append({"match_id": os.path.basename(f),
                             "goal_attempts_for": get("Goal attempts", side),
                             "shots_on_target_for": get("Shots on target", side),
                             "shots_off_target_for": get("Shots off target", side)})
        n, n_ok, bad = tsp.verify_counting_identity(rows)
        self.assertEqual((n, n_ok), (498, 498), "identity failures: %s" % bad)

    def test_timeline_agrees_with_stats(self):
        """Timeline shot counts == stats shot counts (bounded 100-match sample)."""
        tl_files = sorted(glob.glob(
            "/home/hatch/workspace/daily-runs/2026-12-02/raw/gismo/timeline_*.json"))[:100]
        agree = n = 0
        for f in tl_files:
            mid = os.path.basename(f)[len("timeline_"):-5]
            sf = "/home/hatch/workspace/daily-runs/2026-12-02/raw/gismo/match_statistics_%s.json" % mid
            if not os.path.exists(sf):
                continue
            d = json.load(open(f))
            evs = ((d.get("doc") or [{}])[0].get("data") or {}).get("events") or []
            tl = sum(1 for e in evs if isinstance(e, dict) and e.get("type") in
                     ("shotontarget", "shotofftarget", "shotblocked"))
            d2 = json.load(open(sf))
            data = d2["doc"][0]["data"]
            vals = (data.get("statistics") or {}).get("values") or {}
            by_name = {}
            for v in vals.values():
                if isinstance(v, dict) and v.get("name"):
                    by_name.setdefault(v["name"], v.get("value") or {})

            def get(nm, side):
                x = (by_name.get(nm) or {}).get(side)
                return x if isinstance(x, (int, float)) else None
            st = 0
            ok = True
            for side in ("home", "away"):
                ga = get("Goal attempts", side)
                if ga is None:
                    ok = False
                    break
                st += ga + (get("Shots blocked", side) or 0)
            if not ok:
                continue
            n += 1
            if tl == st:
                agree += 1
        self.assertGreater(n, 50)
        self.assertGreaterEqual(agree / n, 0.90, "timeline==stats %d/%d" % (agree, n))

    def test_pricing_sanity_and_quarantine(self):
        for eid, p in self.pk2.items():
            cands, diag = tsp.price_shots(p)
            for c in cands:
                self.assertGreaterEqual(c["raw"], 0.0)
                self.assertLessEqual(c["raw"], 100.0)
                self.assertGreater(c["imp"], 0.0)
                self.assertLess(c["imp"], 1.0)
                if c["outcome"].startswith("Over"):
                    self.assertTrue(c["inset"], "Over must be in-set: %s" % c)
                    self.assertFalse(c["under"])
                else:
                    self.assertTrue(c["under"] and not c["inset"], "Under must be out: %s" % c)
        # quarantine: n<3 on either side -> no candidates
        p = dict(self.pk2["sr:match:72201744"])
        ng_h = dict(p["ng_home"], matches_with_data=2)
        p = dict(p, ng_home=ng_h)
        cands, diag = tsp.price_shots(p)
        self.assertEqual(cands, [])
        self.assertTrue(diag["quarantined"])
        # dead records skipped: force a 0.0 outcome into EVERY Shots O/U
        # record of the copy (one record per line); none may price.
        p2 = json.loads(json.dumps(self.pk2["sr:match:72201744"]))
        for m in p2["markets"]:
            if m["name"] == tsp.TOTAL_MARKET:
                for k in list(m["outcomes"]):
                    m["outcomes"][k] = 0.0
        cands2, _ = tsp.price_shots(p2)
        self.assertEqual([c for c in cands2 if c["market"] == tsp.TOTAL_MARKET], [])

    def test_verifier_rederive(self):
        """Verifier arm re-derives every 2 Dec Shots candidate independently."""
        n = 0
        worst = 0.0
        for eid, p in self.pk2.items():
            cands, _ = tsp.price_shots(p)
            for c in cands:
                ok, rederived, diff = tsp.verify_shots_candidate(p, c)
                self.assertTrue(ok, "verifier mismatch %s vs %s on %s" % (rederived, c, eid))
                worst = max(worst, diff)
                n += 1
        self.assertGreater(n, 100, "expected >100 Shots candidates on 2 Dec")

    def test_actuals_model_closer_than_book(self):
        """n=14 actuals: model lambda is closer to reality than book lambda,
        and the model is not wildly low (mean actual-model within [-5, +1])."""
        rows = json.load(open(RECOMPUTE9))["rows"]
        self.assertEqual(len(rows), 14)
        am = statistics.mean([r["act-model"] for r in rows])
        ab = statistics.mean([r["shots_act-book"] for r in rows])
        self.assertGreaterEqual(am, -5.0)
        self.assertLessEqual(am, 1.0)
        self.assertLess(ab, am - 2.0, "book must be further from actuals than model: %s vs %s" % (ab, am))
        hm = statistics.mean([r["home_act-model"] for r in rows if r.get("home_act-model") is not None])
        hb = statistics.mean([r["home_act-book"] for r in rows if r.get("home_act-book") is not None])
        self.assertAlmostEqual(hm, 0.31, delta=0.6, msg="home model bias %s" % hm)
        self.assertLess(hb, -2.0, "home book bias %s" % hb)

    def test_no_manufactured_value(self):
        """Median Over edge must stay negative on both boards: pricing off the
        true count must not manufacture selections."""
        for pk, name in ((self.pk2, "2Dec"), (self.pk3, "3Dec")):
            edges = []
            for eid, p in pk.items():
                cands, _ = tsp.price_shots(p)
                edges += [c["edge"] for c in cands if c["outcome"].startswith("Over")]
            self.assertLess(statistics.median(edges), 0.0, "%s median edge" % name)
            pos = sum(1 for e in edges if e > 0)
            # Pin the positive-edge counts (low away-team-total lines): they
            # exist, they are NOT selections by themselves, and the away-team
            # model lambda runs +2.7 high vs actuals (n=14), so they are
            # suspect tail artefacts until the away lambda is re-proven.
            if name == "2Dec":
                self.assertEqual(pos, 45, "2 Dec positive-edge Over lines")
            else:
                self.assertEqual(pos, 53, "3 Dec positive-edge Over lines")


if __name__ == "__main__":
    unittest.main(verbosity=2)
