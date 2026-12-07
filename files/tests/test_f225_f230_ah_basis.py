#!/usr/bin/env python3
"""F-225 (7 Dec 2026): Asian Handicap priced off the pure, unblended
Poisson grid while 1X2 uses the 50/50 Poisson/book blend.

Al Sadd (sr:match:73836128): the AH leg claimed raw_prob 62.7% / raw
edge +94.5, but the fixture's own blended 1X2 (H 53.6% / D 20.5% /
A 25.8%) implies P(away not-lose) = 46.3% — the two claims sum to
116.3%. The true edge is about -13. The fix re-solves the Poisson
split from the blended triple at the same total (goat_pricing.
resolve_blended_lambdas) and prices every AH line off that grid, with
an invariant check: P(home win) + P(away not-lose) = 100% per fixture.
When no grid reproduces the blend within AH_BLEND_TOLERANCE (2 pts),
AH is not priced on that fixture at all.

Run targeted only (the coordinator runs the full suite serialized):
    cd files && python3 -m unittest tests.test_f225_f230_ah_basis -v
"""
import math
import os
import unittest

from goat_pricing import AH_BLEND_TOLERANCE, resolve_blended_lambdas

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH_FILES = ["analyse_batch1.py", "analyse_batch2.py", "analyse_batch3.py",
               "analyse_batch4.py", "analyze_batch6.py", "build_batch5.py",
               "build_early_analysis.py"]


def _read(name):
    with open(os.path.join(STAGE, name), encoding="utf-8") as fh:
        return fh.read()


# ------------------------------------------------- independent references
# Factorial-based Poisson pmf + explicit 0..12 double sums — the same
# grid the batch builders' local p_1x2/margin_dist compute over. These
# share no code with goat_pricing.

def _pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _p_1x2(lh, la):
    ph = pd = pa = 0.0
    for h in range(0, 13):
        for a in range(0, 13):
            p = _pois(lh, h) * _pois(la, a)
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


def _margin_dist(lh, la):
    d = {}
    for h in range(0, 13):
        for a in range(0, 13):
            d[h - a] = d.get(h - a, 0.0) + _pois(lh, h) * _pois(la, a)
    return d


class TestPureGridReproducesTheBug(unittest.TestCase):
    """The test setup matches the Al Sadd re-derivation exactly."""

    def test_pure_grid_cover_is_62_7(self):
        # REPORT §3 step 5: λ (1.50, 1.53) -> P(d <= 0) = 62.7%.
        md = _margin_dist(1.50, 1.53)
        cover = sum(p for d, p in md.items() if d <= 0)
        self.assertAlmostEqual(cover, 0.627, delta=0.002)

    def test_blended_1x2_implies_cover_46_3(self):
        # REPORT §4: blended H 53.6 / D 20.5 / A 25.8 -> cover 46.3%.
        self.assertAlmostEqual(0.205 + 0.258, 0.463, delta=0.001)


class TestResolveBlendedLambdas(unittest.TestCase):
    """The shared helper, against the Al Sadd golden case."""

    def test_al_sadd_re_solve(self):
        lh, la, dev = resolve_blended_lambdas(0.536, 0.205, 0.258, 3.03)
        # Independent re-solve (scratch sweep): λ 1.86/1.17, cover 46.7%.
        self.assertAlmostEqual(lh, 1.86, delta=0.05)
        self.assertAlmostEqual(la, 1.17, delta=0.05)
        self.assertAlmostEqual(lh + la, 3.03, delta=0.01)
        self.assertLessEqual(dev, AH_BLEND_TOLERANCE)
        grid = _p_1x2(lh, la)
        cover = grid[1] + grid[2]
        self.assertAlmostEqual(cover, 0.467, delta=0.01)
        # The invariant: blended P(home win) + re-solved P(away not-lose).
        self.assertAlmostEqual(0.536 + cover, 1.0, delta=0.01)

    def test_al_sadd_edge_flips_sign(self):
        # The claimed +94.5 raw edge was built on 62.7%; on the
        # blended-basis cover (46.7%) at the same 3.10 odds the raw EV
        # edge is +43.7 raw — and the calibrated edge (raw - 20 x odds)
        # is negative, so the leg fails the value gate.
        lh, la, _dev = resolve_blended_lambdas(0.536, 0.205, 0.258, 3.03)
        grid = _p_1x2(lh, la)
        cover = grid[1] + grid[2]
        raw_edge = cover * (3.10 - 1.0 / cover) * 100
        self.assertAlmostEqual(raw_edge, 43.7, delta=2.0)
        self.assertLess(raw_edge - 20 * 3.10, 0.0)

    def test_identity_when_blend_is_the_grid(self):
        # A blended triple that IS a Poisson triple re-solves to itself.
        ph, pd, pa = _p_1x2(1.80, 1.20)
        lh, la, dev = resolve_blended_lambdas(ph, pd, pa, 3.00)
        self.assertAlmostEqual(lh, 1.80, delta=0.05)
        self.assertAlmostEqual(la, 1.20, delta=0.05)
        self.assertLess(dev, 0.005)

    def test_unmatchable_blend_exceeds_tolerance(self):
        # A low-total triple with a draw probability no Poisson grid at
        # that total can reproduce: the gate must fire (dev > tolerance).
        _lh, _la, dev = resolve_blended_lambdas(0.35, 0.15, 0.50, 1.80)
        self.assertGreater(dev, AH_BLEND_TOLERANCE)

    def test_invariant_holds_across_realistic_blends(self):
        # 50/50 blends of Poisson triples with book triples perturbed
        # by up to +-8 pts: the re-solved grid's P(home win) must track
        # the blended P(home win) within tolerance in all but extreme
        # splits (the 504-case sweep: 6/504 over 2 pts, worst 2.51 pts
        # at an extreme 0.6/2.0 split — so the bound below is 3x the
        # measured rate, not a fit to this test's own draw).
        import random
        random.seed(7)
        over = 0
        n = 0
        for lh0 in (0.9, 1.2, 1.5, 1.8, 2.1):
            for la0 in (0.8, 1.1, 1.4, 1.7):
                pp = _p_1x2(lh0, la0)
                for _ in range(6):
                    dh = random.uniform(-0.08, 0.08)
                    dd = random.uniform(-0.05, 0.05)
                    bk = (max(0.02, pp[0] + dh), max(0.02, pp[1] + dd),
                          max(0.02, pp[2] - dh - dd))
                    s = sum(bk)
                    bk = tuple(x / s for x in bk)
                    ph = 0.5 * pp[0] + 0.5 * bk[0]
                    pd = 0.5 * pp[1] + 0.5 * bk[1]
                    pa = 0.5 * pp[2] + 0.5 * bk[2]
                    _lh, _la, dev = resolve_blended_lambdas(ph, pd, pa, lh0 + la0)
                    n += 1
                    if dev > AH_BLEND_TOLERANCE:
                        over += 1
        self.assertLessEqual(over, max(3, n // 25))

    def test_bad_inputs_raise(self):
        for bad in ((1.2, 0.2, 0.2, 2.6), (0.5, 0.5, 0.5, 2.6),
                    (0.5, 0.2, 0.3, 0.0), (0.5, 0.2, 0.3, -1.0),
                    (None, 0.2, 0.3, 2.6)):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, TypeError)):
                    resolve_blended_lambdas(*bad)


class TestBatchWiring(unittest.TestCase):
    """Each batch prices AH off the blended basis and gates on the check."""

    def test_every_batch_calls_the_resolve(self):
        for name in BATCH_FILES:
            with self.subTest(batch=name):
                self.assertIn("resolve_blended_lambdas", _read(name))

    def test_every_batch_gates_on_tolerance(self):
        for name in BATCH_FILES:
            with self.subTest(batch=name):
                self.assertIn("AH_BLEND_TOLERANCE", _read(name))

    def test_batch5_ah_block_uses_blended_margin_only(self):
        src = _read("build_batch5.py")
        start = src.index("# ---- Asian Handicap")
        end = src.index("# ---- Handicap 3-way", start)
        block = src[start:end]
        self.assertIn("md_ah.items()", block)
        self.assertNotIn("md.items()", block)
        self.assertIn("if md_ah is not None", block)

    def test_batches_1_to_4_ah_block_uses_blended_margin_only(self):
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py", "analyse_batch4.py"):
            with self.subTest(batch=name):
                src = _read(name)
                start = src.index("# Asian Handicap:")
                end = src.index("# To Qualify", start)
                block = src[start:end]
                self.assertIn("mdg_ah.items()", block)
                self.assertNotIn("mdg.items()", block)
                self.assertIn("if ah_entries and mdg_ah is not None:", block)

    def test_batch6_ah_block_uses_blended_margin_only(self):
        src = _read("analyze_batch6.py")
        start = src.index("# AH (F-225")
        end = src.index("# Totals", start)
        block = src[start:end]
        self.assertIn("md_ah.items()", block)
        self.assertNotIn("md.items()", block)
        self.assertIn("if ah_ok else None", block)

    def test_early_driver_margin_comes_from_resolve(self):
        src = _read("build_early_analysis.py")
        start = src.index("results = {}")
        end = src.index("# ---------------------------------------------------------------- candidates", start)
        block = src[start:end]
        self.assertIn("margin_dist(ah_lh, ah_la)", block)
        # Margin-based lines are gated; the ±0.5 lines (blend-direct)
        # are not.
        self.assertIn('if line in ("+1.5", "-1.5") and not r.get("ah_ok", True):', src)
        self.assertIn('if ah and r.get("ah_ok", True):', src)

    def test_every_batch_records_the_ah_basis(self):
        for name in BATCH_FILES:
            with self.subTest(batch=name):
                self.assertIn("ah_note", _read(name))


if __name__ == "__main__":
    unittest.main()
