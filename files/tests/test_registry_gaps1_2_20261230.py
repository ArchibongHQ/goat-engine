"""Registry gaps 1-2: search pool prefix and booked minimum."""
import json, os, sys, unittest
HERE=os.path.dirname(os.path.abspath(__file__)); FILES=os.path.dirname(HERE)
sys.path.insert(0,FILES)
import three_odds_optimizer as opt
CFG=json.load(open(os.path.join(FILES,"slips_config.json")))
CATS={c["name"]:c for c in CFG["categories"]}
def leg(eid,odds,c=80.0):
    return {"eventId":eid,"ft_over15_odds":odds,"c_hat":c,
            "p_model_pct":c,"p_market_pct":round(100.0/odds-3.0,1),
            "league":"Test League","kickoff_wat":"20:00"}
class Gaps(unittest.TestCase):
    def test_exact_search_pool_24_prefix_not_whole_pool(self):
        pool=[leg("short%d"%i,1.20,95.0) for i in range(24)]
        pool+=[leg("long1",1.50,72.0),leg("long2",1.50,72.0),
               leg("long3",1.50,72.0)]
        for name in ("three_odds","three_odds_enhanced"):
            r=opt.optimize(pool,CATS[name]["build"])
            self.assertFalse(r["book"],(name,r))
            self.assertEqual(r["legs"],[],name)
            self.assertFalse({x["eventId"] for x in r["would_be"]} &
                             {"long1","long2","long3"},name)
    def test_search_min_2_booked_min_3(self):
        # rule-map: D31 effect=floor
        self.assertEqual(opt.DEFAULTS["min_legs"],2)
        # rule-map: D31 effect=floor
        self.assertEqual(opt.DEFAULTS["booked_min_legs"],3)
        for name in ("three_odds","three_odds_enhanced"):
            cfg=CATS[name]["build"]["optimizer"]
            # rule-map: D31 effect=floor
            self.assertEqual(cfg["min_legs"],2,name)
            # rule-map: D31 effect=floor
            self.assertEqual(cfg.get("booked_min_legs",opt.DEFAULTS["booked_min_legs"]),3,name)
            two=[leg("B1",1.74,75.0),leg("B2",1.74,75.0)]
            r=opt.optimize(two,CATS[name]["build"])
            self.assertFalse(r["book"],(name,r)); self.assertEqual(r["legs"],[])
            self.assertEqual(len(r["would_be"]),2)
            # rule-map: D31 effect=floor
            self.assertTrue(any("below booked minimum 3" in f
                                for f in r["failed_tests"]),r["failed_tests"])
            three=[leg("C%d"%i,1.45,80.0) for i in range(3)]
            r=opt.optimize(three,CATS[name]["build"])
            self.assertTrue(r["book"],(name,r)); self.assertEqual(len(r["legs"]),3)
    def test_in_band_pair_extends_to_booked_triple(self):
        pool=[leg("A",1.80,77.0),leg("B",1.80,77.0),
              leg("C",1.10,76.0)]
        r=opt.optimize(pool,CATS["three_odds"]["build"])
        self.assertTrue(r["book"],r)
        self.assertEqual({x["eventId"] for x in r["legs"]},
                         {"A","B","C"})
    def test_recheck_drop_to_two_never_books(self):
        legs=[leg("C%d"%i,1.45,80.0) for i in range(3)]
        r=opt.recheck_drop(legs,["C2"],CATS["three_odds"]["build"])
        self.assertFalse(r["book"]); self.assertEqual(r["legs"],[])
if __name__=="__main__": unittest.main()
