"""Verdicts loader must refuse to shrink a delivered board.

13 Dec 2026: live 2026-12-06/verdicts.json had been overwritten
12 Dec with a 227-row re-run shape; the next history refresh
DELETE+replaced the DB's 633 main verdicts with 227, starving the
Karpathy evaluator (2,039 picks vs pinned 2,407). The loader must
refuse a verdicts file with fewer rows than already loaded for the
same day/board_version, unless GOAT_ALLOW_VERDICTS_SHRINK=1.
"""
import os, sqlite3, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE),"karpathy-loop","c-database"))
import load_goat_history as loader

class TestShrinkGuard(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(":memory:")
        with open(loader.SCHEMA_PATH,encoding="utf-8") as f: self.con.executescript(f.read())
        self.cur=self.con.cursor()
        self.tmp=tempfile.NamedTemporaryFile("w",suffix=".json",delete=False); self.tmp.write("{}"); self.tmp.close()
    def rows(self,n): return [{"eventId":f"sr:match:{i}","market":"1X2","outcome":"1"} for i in range(n)]
    def test_shrink_refused_and_rows_kept(self):
        loader._verdict_rows(self.cur,"2026-12-06",self.rows(5),"main","delivered_and_scored",self.tmp.name,"main")
        with self.assertRaises(Exception):
            loader._verdict_rows(self.cur,"2026-12-06",self.rows(2),"main","delivered_and_scored",self.tmp.name,"main")
        n=self.cur.execute("select count(*) from verdicts where run_date='2026-12-06'").fetchone()[0]
        self.assertEqual(n,5)
    def test_growth_allowed(self):
        loader._verdict_rows(self.cur,"2026-12-06",self.rows(2),"main","delivered_and_scored",self.tmp.name,"main")
        loader._verdict_rows(self.cur,"2026-12-06",self.rows(5),"main","delivered_and_scored",self.tmp.name,"main")
        self.assertEqual(self.cur.execute("select count(*) from verdicts").fetchone()[0],5)
if __name__=="__main__": unittest.main()
