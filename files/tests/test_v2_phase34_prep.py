import ast
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "files"))
sys.path.insert(0, str(ROOT / "scripts"))

import v2_blend_live as blend
import v2_front_desk as desk
import v2_verifier as verifier
import rejected_grep
import consumption_ledger as ledger
import stage_run_chain


def rows(n=300, days=30, cand_better=True):
    out = []
    for i in range(n):
        outcome = 1 if i % 10 < 7 else 0
        out.append({"date": "2026-11-%02d" % (i % days + 1), "outcome": outcome,
                    "model": 0.85, "live_20_80": 0.72, "logged_35_65": 0.75,
                    "fair": 0.68, "adaptive": 0.70 if cand_better else 0.85,
                    "taken_odds": 1.60, "closing_odds": 1.55})
    return out


def test_live_arm_consumed_and_missing_strength_falls_back():
    pick = {"identity": "A|Over 2.5|yes"}
    got = blend.live_pick(pick, 0.8, 0.6)
    assert got["live_arm"] == "live_20_80" and got["live_changed"] is True
    assert abs(got["live_pick"]["chance"] - 0.64) < 1e-9
    assert got["arms"]["adaptive"] is None
    assert got["logged_arms_are_measurement_only"] is True
    strong = blend.live_pick(pick, 0.8, 0.6, source_strength=1.0)
    assert strong["live_arm"] == "adaptive"
    assert abs(strong["live_pick"]["chance"] - 0.70) < 1e-9


def test_hand_scores_and_promotion_guard_300():
    s = blend.score(rows(10, 1))
    assert s["paired_rows"] == 10 and s["closing_coverage"] == 1.0
    assert blend.evaluate_promotion(rows(299), live_clv=0.0,
                                    rollback_drill_passed=True,
                                    owner_approved=True)["promote"] is False
    ok = blend.evaluate_promotion(rows(300), live_clv=0.0,
                                  rollback_drill_passed=True, owner_approved=True)
    assert ok["promote"] is True, ok["reasons"]
    held = blend.evaluate_promotion(rows(300), live_clv=0.0)
    assert held["promote"] is False
    assert "owner_approval_missing" in held["reasons"]
    worse = blend.evaluate_promotion(rows(300, cand_better=False), live_clv=0.0,
                                     rollback_drill_passed=True, owner_approved=True)
    assert worse["promote"] is False


def test_walk_forward_no_leakage_and_beta_bounds():
    data = [{"date": "2026-11-%02d" % (d + 1), "claim": 0.85,
             "outcome": 1 if i % 10 < 6 else 0}
            for d in range(5) for i in range(20)]
    first = blend.walk_forward(data, min_rows=20)
    flipped = [dict(r, outcome=1 - r["outcome"]) if r["date"] == "2026-11-05" else r
               for r in data]
    second = blend.walk_forward(flipped, min_rows=20)
    past_a = [r["beta"] for r in first if r["date"] < "2026-11-05"]
    past_b = [r["beta"] for r in second if r["date"] < "2026-11-05"]
    assert past_a == past_b
    assert all(0 < r["beta"] < 1 for r in first if r["beta"] is not None)
    assert blend.fit_beta_correction(data[:5], min_rows=50)["ok"] is False


def leg(seconds=3600, chance=None, odds=1.8, bound=None):
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    frozen = [{"identity": "E1|Over 2.5|yes", "model_p": 0.8, "fair_p": 0.6}]
    c = 0.64 if chance is None else chance
    card = [{"identity": "E1|Over 2.5|yes", "chance": c, "odds": odds}]
    slip = [dict(card[0], kickoff=now + timedelta(seconds=seconds),
                 value=c * odds - 1, bound_odds=bound)]
    body = {"slip_id": "S1", "legs": ["E1|Over 2.5|yes"], "audited_at": now.isoformat()}
    manifest = dict(body, manifest_hash=verifier.manifest_hash(body))
    return frozen, card, slip, manifest, now


def test_verifier_pass_and_seeded_faults_zero_codes():
    assert verifier.verify_run(*leg())["verdict"] == "pass"
    for args in (leg(chance=0.70), leg(seconds=600), leg(seconds=599)):
        got = verifier.verify_run(*args)
        assert got["verdict"] == "withheld" and got["codes"] == []
    # Test-change-reason, lane 3373 on 26 Dec 2026: Peter ruled on
    # 24 Dec 2026 that drift magnitude never withholds; the booking
    # paths record and flag it. 33 percent drift must pass here.
    assert verifier.verify_run(*leg(bound=1.20))["verdict"] == "pass"
    assert verifier.verify_run(*leg(seconds=601))["verdict"] == "pass"
    frozen, card, slip, manifest, now = leg()
    manifest["slip_id"] = "tampered"
    got = verifier.verify_run(frozen, card, slip, manifest, now)
    assert got["verdict"] == "withheld" and got["codes"] == []
    assert "manifest_mismatch" in got["failures"]


def test_verifier_zero_engine_imports():
    tree = ast.parse((ROOT / "files" / "v2_verifier.py").read_text())
    imports = [n.names[0].name for n in ast.walk(tree)
               if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert set(imports) <= {"hashlib", "json", "datetime"}


def test_front_desk_acl_confirm_rate_wat_offset(tmp_path):
    clock = [datetime(2026, 12, 19, 23, 30, tzinfo=timezone.utc).timestamp()]
    bot = desk.FrontDesk(str(tmp_path / "state.json"), readers=[2], admins=[1],
                         clock=lambda: clock[0])
    assert bot.handle(1, 99, "status")["reply"] == "Not allowed."
    assert bot.handle(2, 2, "run", "today")["ok"] is False
    today = bot.handle(3, 2, "today")
    assert "2026-12-20" in today["reply"]  # 23:30 UTC is tomorrow in WAT
    ask = bot.handle(4, 1, "run", "today")
    token = ask["needs_confirm"]
    assert bot.confirm(2, token)["ok"] is False
    assert bot.confirm(1, token)["ok"] is True
    assert bot.confirm(1, token)["ok"] is False  # single use replay
    replay = bot.handle(4, 1, "run", "today")
    assert replay.get("replayed") is True
    # Persisted offset and counters survive a restart.
    bot2 = desk.FrontDesk(str(tmp_path / "state.json"), readers=[2], admins=[1],
                          clock=lambda: clock[0])
    assert bot2.state["offset"] == 5
    for i in range(25):
        last = bot2.handle(100 + i, 2, "status")
    assert last["ok"] is False
    assert bot2.handle(200, 1, "book", "ABC123")["load_only"] is True


def test_confirm_expiry(tmp_path):
    clock = [1000.0]
    bot = desk.FrontDesk(str(tmp_path / "s.json"), admins=[1], clock=lambda: clock[0])
    token = bot.handle(1, 1, "run", "today")["needs_confirm"]
    clock[0] += 61
    assert bot.confirm(1, token)["ok"] is False


def test_examiner_workflow_hosted_fork_guard():
    text = (ROOT / ".github" / "workflows" / "v2-examiner.yml").read_text()
    assert "runs-on: ubuntu-latest" in text
    assert "contents: read" in text
    assert "persist-credentials: false" in text
    assert ("self" + "-hosted") not in text
    assert ("pull_request" + "_target") not in text
    assert "secrets." not in text
    assert "workflow_dispatch" in text
    assert "\n  pull_request:" not in text


def test_rejected_grep_clean_and_seeded(tmp_path):
    clean = [str(ROOT / "files" / "v2_blend_live.py"),
             str(ROOT / "files" / "v2_verifier.py"),
             str(ROOT / "files" / "v2_front_desk.py"),
             str(ROOT / "docs" / "v2-phase34-live.md")]
    assert rejected_grep.scan(clean) == []
    bad = tmp_path / "bad.py"
    bad.write_text("x = 'cali" + "brated'\n")
    assert rejected_grep.scan([str(bad)])


def test_verifier_rich_fixture_cannot_be_buried_and_audit_fresh():
    frozen, card, slip, manifest, now = leg()
    frozen.append({"identity": "E2|Over 1.5|yes", "model_p": 0.9,
                   "fair_p": 0.8, "markets_offered": 40})
    got = verifier.verify_run(frozen, card, slip, manifest, now)
    assert got["verdict"] == "withheld" and got["codes"] == []
    assert any(f.startswith("rich_fixture_buried") for f in got["failures"])
    frozen2, card2, slip2, manifest2, now2 = leg()
    body = {"slip_id": "S1", "legs": ["E1|Over 2.5|yes"],
            "audited_at": (now2 - timedelta(hours=2)).isoformat()}
    stale = dict(body, manifest_hash=verifier.manifest_hash(body))
    got2 = verifier.verify_run(frozen2, card2, slip2, stale, now2)
    assert got2["verdict"] == "withheld" and "audit_stale" in got2["failures"]


def test_front_desk_refuses_secrets_and_stakes(tmp_path):
    bot = desk.FrontDesk(str(tmp_path / "s.json"), readers=[2], admins=[1])
    assert bot.handle(1, 1, "config", "token abc")["ok"] is False
    assert bot.handle(2, 1, "book", "ABC123 stake 500")["ok"] is False
    assert bot.handle(3, 2, "book", "ABC123")["load_only"] is True


def test_live_cores_are_staged_and_classified():
    for name in ("v2_blend_live.py", "v2_verifier.py", "v2_front_desk.py"):
        assert name in stage_run_chain.STAGE_FILES
    assert "v2_blend_live.py" in ledger.PRICING_FILES
    assert "v2_verifier.py" in ledger.PRICING_FILES
    assert "v2_front_desk.py" in ledger.DISPLAY_FILES
