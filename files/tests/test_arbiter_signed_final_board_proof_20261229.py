"""Arbiter signed final board proof, failing first.

Every Arbiter signed final must reach the final board as itself:
the verdict row, the board card, the slip legs and the booked legs
all carry the exact event, market, specifier and outcome. A signed
final is never watchlisted, split, renamed or erased. The proof is
written beside board_data.json and the final acceptance gate requires
it, recomputes it from the final artefacts, and rejects a missing or
stale proof.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import board_acceptance_gate as gate  # noqa: E402
import empty_majority_gate  # noqa: E402

try:
    import arbiter_signed_final_proof as proof_mod  # noqa: E402
except ImportError:  # failing first: module does not exist yet
    proof_mod = None


DATE = "2026-12-29"
GEN = "2026-12-29-main-000001-abcd1234"


def verdict(event, market="Draw No Bet", specifier="", outcome="Home",
            odds=1.8, **extra):
    row = {"eventId": event, "home": "Home %s" % event,
           "away": "Away %s" % event, "verdict": "SELECTION",
           "market": market, "specifier": specifier, "outcome": outcome,
           "odds": odds, "confidence": 70.0, "thin_data": False,
           "slip_eligible": True,
           "labels": ["audit_weakly_supported"],
           "arbiter_final": True}
    row.update(extra)
    return row


def final_pick(event, market="Draw No Bet", specifier="", outcome="Home",
               odds=1.8, **extra):
    row = {"event_id": event, "market": market, "specifier": specifier,
           "outcome": outcome, "odds": odds, "chosen_engine": "goat",
           "odds_retrieved_at": "2026-12-29T00:00:00+01:00",
           "odds_snapshot_id": "snap-1"}
    row.update(extra)
    return row


def slip_leg(event, market="Draw No Bet", specifier="", outcome="Home",
             odds=1.8):
    return {"eventId": event, "market": market, "specifier": specifier,
            "outcome": outcome, "odds": odds,
            "gate_labels": ["audit_weakly_supported"]}


def booked_leg(event, market="Draw No Bet", specifier="", outcome="Home",
               odds=1.8):
    return {"eventId": event, "bound_market": market,
            "bound_specifier": specifier, "bound_outcome": outcome,
            "bound_odds": odds}


def clean_docs():
    rows = [
        verdict("e1"),
        verdict("e2", market="Player Shots On Target",
                specifier="player=42", outcome="Over 0.5", odds=2.0),
        verdict("e3", market="Over/Under", specifier="total=2.5",
                outcome="Over 2.5", odds=1.9),
    ]
    finals = [
        final_pick("e1"),
        final_pick("e2", market="Player Shots On Target",
                   specifier="player=42", outcome="Over 0.5", odds=2.0),
        final_pick("e3", market="Over/Under", specifier="total=2.5",
                   outcome="Over 2.5", odds=1.9),
    ]
    slips = {"slips": [
        {"name": "3 odds", "category": "three_odds",
         "legs": [slip_leg("e1"), slip_leg("e2",
                  market="Player Shots On Target", specifier="player=42",
                  outcome="Over 0.5", odds=2.0),
                  slip_leg("e3", market="Over/Under", specifier="total=2.5",
                           outcome="Over 2.5", odds=1.9)]},
        {"name": "Value Picks", "category": "value_picks",
         "legs": [slip_leg("e1")]},
    ]}
    booking = {"slips": {
        "three_odds": {
            "category": "three_odds", "code": "ABC123",
            "booked_legs": [
                booked_leg("e1"),
                booked_leg("e2", market="Player Shots On Target",
                           specifier="player=42", outcome="Over 0.5",
                           odds=2.0),
                booked_leg("e3", market="Over/Under", specifier="total=2.5",
                           outcome="Over 2.5", odds=1.9)],
            "totalOdds": 6.84, "booked_count": 3},
        "value_picks": {
            "category": "value_picks", "code": "DEF456",
            "booked_legs": [booked_leg("e1")],
            "totalOdds": 1.8, "booked_count": 1}}}
    board_data = {"header": {"counts": {"fixtures": 3, "slip_eligible": 3,
                                        "watchlist": 0, "no_bets": 0,
                                        "started": 0}},
                  "cards": [
        {"fixture_id": "e1", "market": "Draw No Bet", "specifier": "",
         "outcome": "Home", "arbiter_final": True,
         "card_label": "Slip-eligible", "slip_eligible": True,
         "watchlist_reason": None},
        {"fixture_id": "e2", "market": "Player Shots On Target",
         "specifier": "player=42", "outcome": "Over 0.5",
         "arbiter_final": True, "card_label": "Slip-eligible",
         "slip_eligible": True, "watchlist_reason": None},
        {"fixture_id": "e3", "market": "Over/Under",
         "specifier": "total=2.5", "outcome": "Over 2.5",
         "arbiter_final": True, "card_label": "Slip-eligible",
         "slip_eligible": True, "watchlist_reason": None}]}
    return {"verdicts": rows, "arbiter": {"final_picks": finals},
            "slips": slips, "booking": booking, "board_data": board_data,
            "codes": {"codes": ["ABC123", "DEF456"]},
            "report_html": "<html>Codes ABC123 DEF456</html>"}


def prove(docs=None, **extra):
    docs = docs or clean_docs()
    kwargs = {key: docs.get(key) for key in
              ("verdicts", "arbiter", "slips", "booking", "board_data",
               "codes", "report_html")}
    kwargs.setdefault("board_date", DATE)
    kwargs.setdefault("generation_id", GEN)
    kwargs.update(extra)
    return proof_mod.prove_signed_finals(**kwargs)


def codes(proof):
    return [fault["code"] for fault in proof["faults"]]


def fault_text(proof):
    return " ".join(fault["detail"] for fault in proof["faults"])


def gate_board():
    docs = clean_docs()
    rows = docs["verdicts"]
    verdicts = {"fixture_universe_event_ids": ["e1", "e2", "e3"],
                "arbiter_promoted": True, "verdicts": rows}
    slips = {"slips": []}
    for category in empty_majority_gate.ACTIVE_CATEGORIES:
        slips["slips"].append({
            "name": category, "category": category, "legs": [],
            "empty_reason": "lawful pool cannot fill this slip honestly"})
    for category in ("three_odds", "lottery_ticket", "steady_2",
                     "banker_treble"):
        row = next(r for r in slips["slips"] if r["category"] == category)
        row["legs"] = [slip_leg("e1"),
                       slip_leg("e2", market="Player Shots On Target",
                                specifier="player=42",
                                outcome="Over 0.5", odds=2.0),
                       slip_leg("e3", market="Over/Under",
                                specifier="total=2.5",
                                outcome="Over 2.5", odds=1.9)]
        row["empty_reason"] = ""
    booking = {"slips": {}}
    codes_list = []
    for index, category in enumerate((
            "three_odds", "lottery_ticket", "steady_2",
            "banker_treble")):
        code = "CODE%02d" % index
        codes_list.append(code)
        booking["slips"][category] = {
            "category": category, "code": code, "verified": True,
            "booked_count": 3, "totalOdds": 6.84,
            "booked_legs": [
                booked_leg("e1"),
                booked_leg("e2", market="Player Shots On Target",
                           specifier="player=42", outcome="Over 0.5",
                           odds=2.0),
                booked_leg("e3", market="Over/Under", specifier="total=2.5",
                           outcome="Over 2.5", odds=1.9)]}
    arbiter = {"booking_allowed": True, "withheld": False,
               "summary": {"chosen": 3, "chosen_goat": 2,
                           "chosen_oracle": 1, "reject_both": 0,
                           "deterministic_fallbacks": 0},
               "final_picks": docs["arbiter"]["final_picks"]}
    return {
        "verdicts": verdicts, "slips": slips, "booking": booking,
        "codes": {"codes": codes_list, "drops": []},
        "report_html": ("Support composition: weakly supported legs are "
                        "labelled. Codes " + " ".join(codes_list)),
        "checklist": {"validator_exit": 0,
                      "verifier_result": "PASS_LABELLED",
                      "final_gate": {"blocked": False,
                                     "nonblocking_fails": []},
                      "items": []},
        "release_gate": {"passed": True, "withheld": False},
        "arbiter": arbiter,
        "suite": {"status": "PASS", "exit_code": 0,
                  "repo_head": "a" * 40},
        "enrichment": {"coverage": {"xg": [3, 3], "weather": [3, 3],
                                    "football_data": [3, 3]}},
        "file_times": {"booking": 100, "report": 101},
        "expected_head": "a" * 40,
        "board_data": docs["board_data"],
    }


class SignedFinalBoardProofTests(unittest.TestCase):
    def setUp(self):
        if proof_mod is None:
            self.fail("arbiter_signed_final_proof module is missing")

    def test_clean_board_proves_every_signed_final_exact(self):
        docs = clean_docs()
        proof = prove(docs)
        self.assertTrue(proof["ok"], proof["faults"])
        self.assertEqual(proof["schema"],
                         "arbiter-signed-final-board-proof-v1")
        self.assertEqual(proof["signed_finals"], 3)
        self.assertEqual(proof["exact_proven"], 3)
        self.assertEqual(proof["faults"], [])
        self.assertEqual(proof["unproven_event_ids"], [])
        self.assertEqual([row["event_id"] for row in proof["finals"]],
                         ["e1", "e2", "e3"])
        for row in proof["finals"]:
            self.assertTrue(row["exact_identity_proven"], row)
            self.assertEqual(row["verdict_state"], "exact")
            self.assertEqual(row["slip_state"], "exact")
            self.assertEqual(row["booking_state"], "exact")
            self.assertEqual(row["card_state"], "exact")
        special = proof["finals"][1]
        self.assertEqual(special["identity"]["market"],
                         "Player Shots On Target")
        self.assertEqual(special["identity"]["specifier"], "player=42")
        self.assertEqual(special["identity"]["outcome"], "Over 0.5")
        self.assertIn("three_odds", special["slip_categories"])
        self.assertIn("three_odds", special["booking_categories"])
        digest = proof["proof_digest"]
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        # Order of input lists does not alter the proof digest.
        reordered = copy.deepcopy(docs)
        reordered["verdicts"].reverse()
        reordered["arbiter"]["final_picks"].reverse()
        self.assertEqual(prove(reordered)["proof_digest"], digest)

    def test_erased_signed_final_fails_on_every_surface(self):
        docs = clean_docs()
        docs["verdicts"] = [row for row in docs["verdicts"]
                            if row["eventId"] != "e1"]
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_erased_from_board", codes(proof))
        self.assertIn("e1", proof["unproven_event_ids"])
        self.assertIn("e1", fault_text(proof))

        docs = clean_docs()
        for category in docs["slips"]["slips"]:
            category["legs"] = [leg for leg in category["legs"]
                                if leg["eventId"] != "e1"]
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_erased_from_slips", codes(proof))
        self.assertEqual(proof["finals"][0]["slip_state"], "erased")

        docs = clean_docs()
        for entry in docs["booking"]["slips"].values():
            entry["booked_legs"] = [
                leg for leg in entry["booked_legs"]
                if leg["eventId"] != "e1"]
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_erased_from_booking", codes(proof))
        self.assertEqual(proof["finals"][0]["booking_state"], "erased")

        docs = clean_docs()
        docs["board_data"]["cards"] = [
            card for card in docs["board_data"]["cards"]
            if card["fixture_id"] != "e1"]
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_erased_from_board", codes(proof))
        self.assertEqual(proof["finals"][0]["card_state"], "erased")

    def test_watchlisted_signed_final_fails_on_row_and_card(self):
        docs = clean_docs()
        docs["verdicts"][0]["watchlisted"] = True
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_watchlisted", codes(proof))
        self.assertTrue(proof["finals"][0]["watchlisted"])

        docs = clean_docs()
        docs["verdicts"][0]["slip_eligible"] = False
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_not_slip_eligible", codes(proof))

        docs = clean_docs()
        docs["board_data"]["cards"][0]["card_label"] = (
            "Analysis pick (watchlist)")
        docs["board_data"]["cards"][0]["watchlist_reason"] = "stale audit"
        docs["board_data"]["cards"][0]["slip_eligible"] = False
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_watchlisted", codes(proof))
        self.assertEqual(proof["finals"][0]["card_state"], "watchlisted")

    def test_split_and_renamed_signed_final_fails(self):
        docs = clean_docs()
        docs["slips"]["slips"][0]["legs"].append(slip_leg("e1"))
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_split", codes(proof))
        self.assertEqual(proof["finals"][0]["slip_state"], "split")

        docs = clean_docs()
        for category in docs["slips"]["slips"]:
            for index, leg in enumerate(category["legs"]):
                if leg["eventId"] == "e1":
                    category["legs"][index] = slip_leg(
                        "e1", market="Over/Under", specifier="total=2.5",
                        outcome="Over 2.5")
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_split", codes(proof))
        self.assertEqual(proof["finals"][0]["slip_state"], "split")

        docs = clean_docs()
        docs["verdicts"][0]["outcome"] = "Away"
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_renamed", codes(proof))
        self.assertEqual(proof["finals"][0]["verdict_state"], "renamed")

        docs = clean_docs()
        docs["booking"]["slips"]["three_odds"]["booked_legs"].append(
            booked_leg("e1"))
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_split", codes(proof))
        self.assertEqual(proof["finals"][0]["booking_state"], "split")

    def test_incomplete_identity_and_lawful_exception(self):
        docs = clean_docs()
        docs["arbiter"]["final_picks"][0].pop("specifier")
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_incomplete_identity", codes(proof))

        docs = clean_docs()
        docs["arbiter"]["final_picks"][0]["exact_exception"] = {
            "code": "market_gone", "event_id": "e1",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "checked_at": "2026-12-29T00:00:00+01:00"}
        for category in docs["slips"]["slips"]:
            category["legs"] = [leg for leg in category["legs"]
                                if leg["eventId"] != "e1"]
        proof = prove(docs)
        self.assertTrue(proof["ok"], proof["faults"])
        self.assertEqual(proof["finals"][0]["slip_state"],
                         "lawful_exception")
        self.assertEqual(proof["finals"][0]["lawful_exception"]["code"],
                         "market_gone")

    def test_writer_atomic_and_require_raises(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, DATE)
            os.makedirs(run_dir)
            docs = clean_docs()
            path = proof_mod.write_signed_final_proof(
                run_dir, verdicts=docs["verdicts"],
                arbiter=docs["arbiter"], slips=docs["slips"],
                booking=docs["booking"], board_data=docs["board_data"],
                codes=docs["codes"], report_html=docs["report_html"])
            self.assertTrue(os.path.exists(path))
            self.assertEqual(os.listdir(run_dir),
                             ["arbiter_signed_final_proof.json"])
            with open(path, encoding="utf-8") as fh:
                written = json.load(fh)
            self.assertEqual(written["board_date"], DATE)
            self.assertEqual(written["proof_digest"],
                             prove(docs, generation_id=None)
                             ["proof_digest"])
            rec = proof_mod.require_signed_final_proof(
                verdicts=docs["verdicts"], arbiter=docs["arbiter"],
                slips=docs["slips"], booking=docs["booking"],
                board_data=docs["board_data"], codes=docs["codes"],
                report_html=docs["report_html"])
            self.assertTrue(rec["ok"])
            docs["slips"]["slips"][0]["legs"].pop()
            with self.assertRaises(proof_mod.SignedFinalProofError) as ctx:
                proof_mod.require_signed_final_proof(
                    verdicts=docs["verdicts"], arbiter=docs["arbiter"],
                    slips=docs["slips"], booking=docs["booking"],
                    board_data=docs["board_data"], codes=docs["codes"],
                    report_html=docs["report_html"])
            self.assertIn("signed final", str(ctx.exception).lower())

    def test_acceptance_gate_requires_matching_proof(self):
        board = gate_board()
        proof = proof_mod.prove_signed_finals(
            verdicts=board["verdicts"], arbiter=board["arbiter"],
            slips=board["slips"], booking=board["booking"],
            codes=board["codes"], board_data=board.get("board_data"),
            report_html=board["report_html"], board_date=DATE,
            generation_id=GEN)
        self.assertTrue(proof["ok"], proof["faults"])
        ok = gate.assess_final_board(
            **dict(board, signed_final_proof=proof,
                   require_signed_final_proof=True,
                   expected_board_date=DATE,
                   expected_generation_id=GEN))
        self.assertTrue(ok["passed"], ok["failures"])

        missing = gate.assess_final_board(
            **dict(board, require_signed_final_proof=True))
        self.assertFalse(missing["passed"])
        self.assertTrue(any("signed final board proof artefact is missing"
                            in f for f in missing["failures"]),
                        missing["failures"])

        stale = copy.deepcopy(proof)
        stale["proof_digest"] = "0" * 64
        bad = gate.assess_final_board(
            **dict(board, signed_final_proof=stale,
                   require_signed_final_proof=True))
        self.assertFalse(bad["passed"])
        self.assertTrue(any("does not match" in f and "digest" in f
                            for f in bad["failures"]), bad["failures"])

        erased = copy.deepcopy(board)
        # Remove e1 from every category's slips legs.
        for row in erased["slips"]["slips"]:
            row["legs"] = [leg for leg in row["legs"]
                           if leg["eventId"] != "e1"]
        bad = gate.assess_final_board(
            **dict(erased, require_signed_final_proof=True))
        self.assertFalse(bad["passed"])
        self.assertTrue(any(f.startswith("signed_final:")
                            and "erased" in f for f in bad["failures"]),
                        bad["failures"])

    def test_assess_run_dir_recomputes_and_requires_proof_artefact(self):
        docs = clean_docs()
        board = gate_board()
        with tempfile.TemporaryDirectory() as td:
            run_dir = os.path.join(td, DATE)
            os.makedirs(run_dir)
            to_write = {
                "verdicts.json": board["verdicts"],
                "slips.json": board["slips"],
                "booking_%s.json" % DATE: board["booking"],
                "arbiter_record.json": board["arbiter"],
                "codes.json": board["codes"],
                "board_data.json": board["board_data"],
            }
            for name, obj in to_write.items():
                with open(os.path.join(run_dir, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(obj, fh)
            with open(os.path.join(run_dir, "report.html"), "w",
                      encoding="utf-8") as fh:
                fh.write(board["report_html"])
            proof_mod.write_signed_final_proof(
                run_dir, verdicts=board["verdicts"],
                arbiter=board["arbiter"], slips=board["slips"],
                booking=board["booking"], codes=board["codes"],
                board_data=board["board_data"],
                report_html=board["report_html"])
            result = gate.assess_run_dir(
                run_dir, stage="pre_delivery", expected_head="a" * 40)
            self.assertEqual(
                [f for f in result["failures"]
                 if f.startswith("signed_final:")], [],
                result["failures"])
            # Erasing a signed final from slips without refreshing the
            # proof fails on the recomputed proof and stale digest.
            slips_path = os.path.join(run_dir, "slips.json")
            with open(slips_path, encoding="utf-8") as fh:
                slips = json.load(fh)
            for row in slips["slips"]:
                row["legs"] = [leg for leg in row.get("legs") or []
                               if leg.get("eventId") != "e1"]
            with open(slips_path, "w", encoding="utf-8") as fh:
                json.dump(slips, fh)
            result = gate.assess_run_dir(
                run_dir, stage="pre_delivery", expected_head="a" * 40)
            signed = [f for f in result["failures"]
                      if f.startswith("signed_final:")]
            self.assertTrue(signed, result["failures"])
            self.assertTrue(any("erased" in f or "split" in f
                                for f in signed), signed)
            self.assertTrue(any("does not match" in f for f in signed),
                            signed)


    def test_singles_basket_aggregate_and_singles_count_once(self):
        docs = clean_docs()
        docs["slips"]["slips"].append({
            "name": "Singles Basket", "category": "singles_basket",
            "legs": [slip_leg("e1"), slip_leg("e2",
                     market="Player Shots On Target",
                     specifier="player=42", outcome="Over 0.5",
                     odds=2.0)],
            "singles": [{"legs": [slip_leg("e1")]},
                        {"legs": [slip_leg(
                            "e2", market="Player Shots On Target",
                            specifier="player=42", outcome="Over 0.5",
                            odds=2.0)]}]})
        proof = prove(docs)
        self.assertTrue(proof["ok"], proof["faults"])
        self.assertEqual(proof["finals"][0]["slip_exact_count"], 3)
        # A genuine duplicate across two singles still splits.
        docs["slips"]["slips"][-1]["legs"] = []
        docs["slips"]["slips"][-1]["singles"].append(
            {"legs": [slip_leg("e1")]})
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_split", codes(proof))

    def test_lawful_exception_covers_missing_card_not_watchlist(self):
        docs = clean_docs()
        docs["arbiter"]["final_picks"][0]["exact_exception"] = {
            "code": "market_gone", "event_id": "e1",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "checked_at": "2026-12-29T00:00:00+01:00"}
        for category in docs["slips"]["slips"]:
            category["legs"] = [leg for leg in category["legs"]
                                if leg["eventId"] != "e1"]
        for entry in docs["booking"]["slips"].values():
            entry["booked_legs"] = [
                leg for leg in entry["booked_legs"]
                if leg["eventId"] != "e1"]
        docs["board_data"]["cards"] = [
            card for card in docs["board_data"]["cards"]
            if card["fixture_id"] != "e1"]
        proof = prove(docs)
        self.assertTrue(proof["ok"], proof["faults"])
        self.assertEqual(proof["finals"][0]["card_state"],
                         "lawful_exception")
        docs["board_data"]["cards"].append({
            "fixture_id": "e1", "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "arbiter_final": True,
            "card_label": "Analysis pick (watchlist)",
            "slip_eligible": False, "watchlist_reason": "stale"})
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_final_watchlisted", codes(proof))

    def test_omitted_surfaces_and_zero_finals_fail_closed(self):
        for surface in ("verdicts", "arbiter", "slips", "booking",
                        "board_data", "codes", "report_html"):
            docs = clean_docs()
            docs[surface] = None if surface != "report_html" else ""
            proof = prove(docs)
            self.assertFalse(proof["ok"], surface)
            self.assertIn("signed_final_surface_missing", codes(proof),
                          surface)
        docs = clean_docs()
        docs["arbiter"] = {"final_picks": []}
        for row in docs["verdicts"]:
            row["arbiter_final"] = False
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertIn("signed_finals_missing", codes(proof))
        # Direct gate call without the require flag never reports a
        # signed final pass it did not check.
        board = gate_board()
        result = gate.assess_final_board(**board)
        self.assertEqual(result["matrix"].get("signed_final"),
                         "NOT_CHECKED")
        self.assertFalse(result["metrics"]["signed_final_proof_ok"])
        # Required gate with a missing card surface fails by name.
        board = gate_board()
        board["board_data"] = None
        result = gate.assess_final_board(
            **dict(board, require_signed_final_proof=True,
                   expected_board_date=DATE, expected_generation_id=GEN))
        self.assertFalse(result["passed"])
        self.assertTrue(any(f.startswith("signed_final:")
                            for f in result["failures"]),
                        result["failures"])

    def test_tampered_proof_date_generation_and_finals_fail(self):
        board = gate_board()
        proof = proof_mod.prove_signed_finals(
            verdicts=board["verdicts"], arbiter=board["arbiter"],
            slips=board["slips"], booking=board["booking"],
            codes=board["codes"], board_data=board["board_data"],
            report_html=board["report_html"], board_date=DATE,
            generation_id=GEN)
        for mutate in (
                lambda t: t.update(finals=[]),
                lambda t: t.update(board_date="2026-12-28"),
                lambda t: t.update(generation_id="stale-generation"),
                lambda t: t.update(signed_finals=0, ok=True)):
            tampered = copy.deepcopy(proof)
            mutate(tampered)
            result = gate.assess_final_board(
                **dict(board, signed_final_proof=tampered,
                       require_signed_final_proof=True,
                       expected_board_date=DATE,
                       expected_generation_id=GEN))
            self.assertFalse(result["passed"], tampered)
            self.assertTrue(any(f.startswith("signed_final:")
                                for f in result["failures"]),
                            result["failures"])

    def test_specifier_key_is_part_of_exact_identity(self):
        docs = clean_docs()
        for category in docs["slips"]["slips"]:
            for leg in category["legs"]:
                if leg["eventId"] == "e2":
                    leg["specifier"] = "team=42"
        proof = prove(docs)
        self.assertFalse(proof["ok"])
        self.assertEqual(proof["finals"][1]["slip_state"], "split")
        # Numeric formatting of the same keyed line stays exact.
        docs = clean_docs()
        for category in docs["slips"]["slips"]:
            for leg in category["legs"]:
                if leg["eventId"] == "e3":
                    leg["specifier"] = "total=2.50"
        proof = prove(docs)
        self.assertTrue(proof["ok"], proof["faults"])

    def test_recorded_text_does_not_leak_into_proof(self):
        needle = "NEEDLE-" + "x" * 5000
        docs = clean_docs()
        docs["arbiter"]["final_picks"][0]["exact_exception"] = {
            "code": "market_gone", "event_id": "e1",
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "checked_at": "2026-12-29T00:00:00+01:00",
            "reason": needle}
        for category in docs["slips"]["slips"]:
            category["legs"] = [leg for leg in category["legs"]
                                if leg["eventId"] != "e1"]
        proof = prove(docs)
        self.assertNotIn("NEEDLE", json.dumps(proof))
        docs = clean_docs()
        for category in docs["slips"]["slips"]:
            for leg in category["legs"]:
                if leg["eventId"] == "e1":
                    leg["market"] = needle
                    leg["outcome"] = needle
        proof = prove(docs)
        self.assertNotIn("NEEDLE", json.dumps(proof))
        for fault in proof["faults"]:
            self.assertLess(len(fault["detail"]), 400)

    def test_manifest_and_source_wiring(self):
        manifest_path = os.path.join(FILES, "gate_modules_manifest.json")
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn("arbiter_signed_final_proof.py",
                      manifest["modules"])
        self.assertEqual(len(manifest["modules"]), 64)
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # Test-change-reason: frozen_booking_receipt joined closure 1 Jan 2027 PR 1309, recount 64 core, 853 closure, 918 unique.
        self.assertEqual(len(manifest["import_closure"]), 856)  # Test-change-reason: board_emit_delivery joined closure 1 Jan 2027, recount 64 core, 856 closure, 920 unique.  # Test-change-reason: board_emit63 joined closure 1 Jan 2027 stacked emit delivery branch, recount 64 core, 855 closure, 919 unique.  # dns_bootstrap shim and diagnostic joined closure 31 Dec 2026; arbiter census and ledger closure joined 31 Dec 2026
        unique = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertEqual(len(unique), 920)
        self.assertTrue(any("421 unique names" in note
                            for note in manifest["notes"]))
        with open(os.path.join(FILES, "board_acceptance_gate.py"),
                  encoding="utf-8") as fh:
            gate_source = fh.read()
        self.assertIn("import arbiter_signed_final_proof", gate_source)
        with open(os.path.join(FILES, "build_report.py"),
                  encoding="utf-8") as fh:
            report_source = fh.read()
        self.assertIn("write_signed_final_proof", report_source)


if __name__ == "__main__":
    unittest.main()
