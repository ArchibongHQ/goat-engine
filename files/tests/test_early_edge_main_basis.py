"""F-319: early-pass model recalibrated onto the main-board basis.

The agent model triple was unanchored (median max |model-book|
15-22 pts, 6-11 Dec); claimed early raw edges ran median ~25 pts
and the Batch A 25-pt cap quarantined 4/4 on 11 Dec. The fix blends
toward the book exactly as the main drivers do. The cap itself is
not weakened — pinned here.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_gate
import goat_scoring as gs

# 11 Dec Sporting FC v Cartagines: agent model vs de-vigged book.
MD = dict(lh=2.53, la=1.11, ph=0.682, pd=0.171, pa=0.147,
          h1f=1.09, h1a=0.68, h2f=1.04, h2a=1.07,
          a1f=0.83, a1a=0.57, a2f=1.04, a2a=0.62,
          p1_o05=None, p2_o05=None, bhu_no_direct=0.835,
          corners=None, data=35)
BOOK = (0.42, 0.27, 0.31)


def test_cap_not_weakened():
    assert board_gate.RAW_EDGE_CAP == 25.0


def test_recalibration_shrinks_toward_book():
    out = gs.main_basis_early_model(MD, BOOK, lam_book=2.9)
    before = max(abs(MD[k] - b) for k, b in
                  zip(("ph", "pd", "pa"), BOOK))
    after = max(abs(out[k] - b) for k, b in
                zip(("ph", "pd", "pa"), BOOK))
    assert after < before * 0.6, (before, after)
    assert abs(out["ph"] + out["pd"] + out["pa"] - 1.0) < 1e-9
    assert out["basis"] == "main_basis_book_blend"
    assert out["agent_model"]["ph"] == MD["ph"]


def test_input_not_mutated_and_measured_rates_untouched():
    md = dict(MD)
    out = gs.main_basis_early_model(md, BOOK, lam_book=2.9)
    assert md == MD
    assert out["bhu_no_direct"] == MD["bhu_no_direct"]
    assert out["corners"] is None


def test_no_book_1x2_returns_flagged_unchanged():
    out = gs.main_basis_early_model(MD, None)
    assert out["ph"] == MD["ph"] and out["lh"] == MD["lh"]
    assert out["basis"] == "agent_unanchored_no_book_1x2"


def test_half_rates_coherent_with_lambdas():
    out = gs.main_basis_early_model(MD, BOOK, lam_book=2.9)
    assert abs(out["h1f"] + out["h2f"] - out["lh"]) < 0.01
    assert abs(out["a1f"] + out["a2f"] - out["la"]) < 0.01
    assert out["a1a"] == out["h1f"] and out["h1a"] == out["a1f"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
