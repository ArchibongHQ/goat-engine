# Test-change-reason: Signed Final 4 superseding the placeholder,
# 1 Jan 2027. Feeling Lucky leaves the bookable Featured registry
# and stays WhatsApp only, slot 12 is the Signed Final 4
# accumulator, and the old placeholder identity refuses as an
# unknown or mismatched row. Refusal is row level in this Python
# builder, never whole board poisoning.
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import featured12_builder as f

NOW = "2027-01-01T01:30:00+01:00"

class Slot12A(unittest.TestCase):
    def test_registry_twelve_rows_no_feeling_lucky(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. The empty twelfth row is a lawful EMPTY
        # accumulator row, not a named exception placeholder.
        r = f.build_featured12([], NOW)
        self.assertEqual(len(r["slips"]), 12)
        keys = [s["key"] for s in r["slips"]]
        self.assertNotIn("feeling_lucky_whatsapp", keys)
        self.assertNotIn("feeling_lucky", keys)
        self.assertNotIn("slot12_pending_category", keys)
        self.assertEqual(keys[-1], "signed_final_4")
        slot12 = r["slips"][-1]
        self.assertEqual(slot12["name"], "Signed Final 4")
        self.assertNotIn("Featured Slot 12",
                         [s["name"] for s in r["slips"]])
        self.assertEqual(slot12["type"], "accumulator")
        self.assertEqual(slot12["status"], "EMPTY")
        self.assertEqual(slot12["target_legs"], 4)
        self.assertFalse(slot12["booking_eligible"])
        self.assertEqual(slot12["legs"], [])
        self.assertEqual(slot12["legs_count"], 0)
        self.assertIsNone(slot12["booking_code"])
        self.assertIn("below minimum legs 0/3",
                      slot12["shortfall_reason"])

    def test_signed_final_4_empty_and_booked_render(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. Render was checked first: without reload
        # proof fields the booked row serves its identity and
        # status but the code and link stay withheld, because
        # render sets booking_reload_exact False with no records.
        # With a reload record naming the row, code and exact
        # legs, the actual code and rebuilt link serve.
        empty = f.build_featured12([], NOW)["slips"][-1]
        self.assertEqual(empty["row_id"],
                         "featured12_signed_final_4")
        self.assertEqual(empty["section"], "featured12")
        self.assertEqual(empty["slot"], 12)
        self.assertEqual(empty["source_key"], "signed_final_4")
        self.assertEqual(empty["key"], "signed_final_4")
        self.assertEqual(empty["name"], "Signed Final 4")
        self.assertEqual(empty["status"], "EMPTY")
        self.assertEqual(empty["legs"], [])
        self.assertIsNone(empty["booking_code"])
        legs = [{"event_id": "sr:match:%d" % (11 + i),
                 "fixture": "Team %d v Team %d" % (i, i + 5),
                 "market": "Over/Under", "outcome": "Over 1.5",
                 "specifier": "1.5", "bookie_odds": 1.6,
                 "league": "ENG Premier League"}
                for i in range(4)]
        booked = {"key": "signed_final_4", "name": "Signed Final 4",
                  "row_id": "featured12_signed_final_4",
                  "section": "featured12", "slot": 12,
                  "source_key": "signed_final_4",
                  "type": "accumulator", "status": "BOOKED",
                  "primary_state": "bookable",
                  "booking_eligible": True, "legs": legs,
                  "legs_count": 4, "target_legs": 4,
                  "combined_odds": 6.55, "joint_hit_prob": .2,
                  "slip_ev": .31, "booking_code": "TEST44"}
        html = f.render_featured12_html({"slips": [dict(booked)]})
        self.assertIn("Signed Final 4", html)
        self.assertIn("Status BOOKED", html)
        self.assertNotIn("Code TEST44", html)
        self.assertNotIn("shareCode=TEST44", html)
        board = {"generation_id": "gen-signed-final-4",
                 "slips": [dict(booked)],
                 "reload_records": [{
                     "category": "featured12_signed_final_4",
                     "code": "TEST44",
                     "generation_id": "gen-signed-final-4",
                     "booking_reload_exact": True,
                     "legs": legs}]}
        html = f.render_featured12_html(board)
        self.assertIn("Signed Final 4", html)
        self.assertIn("Code TEST44", html)
        self.assertIn("shareCode=TEST44", html)
        self.assertNotIn("Featured Slot 12", html)
        self.assertNotIn("slot12_pending_category", html)

    def test_namespace_identity_every_row(self):
        r = f.build_featured12([], NOW)
        row_ids = [s["row_id"] for s in r["slips"]]
        self.assertEqual(len(set(row_ids)), 12)
        self.assertTrue(all(x.startswith("featured12_") for x in row_ids))
        self.assertEqual(r["presentation_order"], row_ids)
        for i, s in enumerate(r["slips"], 1):
            self.assertEqual(s["section"], "featured12")
            self.assertEqual(s["slot"], i)
            self.assertEqual(s["source_key"], s["key"])
            self.assertEqual(s["row_id"], "featured12_" + s["key"])

    def test_forged_feeling_lucky_never_mints_links_renders(self):
        leg = {"event_id": "sr:match:1", "fixture": "A v B",
               "market": "Over/Under", "outcome": "Over 1.5",
               "specifier": "", "bookie_odds": 1.7, "model_prob": .7}
        for key in ("feeling_lucky_whatsapp", "feeling_lucky",
                    "featured12_feeling_lucky_whatsapp"):
            board = {"slips": [{"key": key, "name": "Feeling Lucky",
                     "type": "external_dispatch", "status": "BOOKED",
                     "booking_eligible": True, "legs": [leg],
                     "legs_count": 1, "target_legs": 1,
                     "combined_odds": 1.7, "joint_hit_prob": .7,
                     "slip_ev": .19, "booking_code": "ABC123",
                     "sportybet_link": "https://sportybet.example/ABC123"}]}
            calls = []
            out = f.book_featured12(
                board, lambda l: {"odds": 1.7},
                lambda chunk: calls.append(chunk) or "XYZ789",
                now=NOW, link_builder=lambda c: "https://x/" + c)
            self.assertEqual(calls, [], key)
            slip = out["slips"][0]
            self.assertIsNone(slip["booking_code"], key)
            self.assertEqual(slip["booking_codes"], [], key)
            self.assertFalse(slip.get("sportybet_link"), key)
            self.assertEqual(out["booking_codes"], [], key)
            self.assertEqual(slip["shortfall_reason"],
                             "FEELING_LUCKY_BOARD_REFUSED", key)
            self.assertNotIn("ABC123", out["presentation_html"], key)
            self.assertNotIn("XYZ789", out["presentation_html"], key)
            self.assertNotIn("sportybet.example", out["presentation_html"], key)

    def test_render_strips_forged_code_and_link(self):
        board = {"slips": [{"key": "feeling_lucky_whatsapp",
                 "name": "Feeling Lucky", "status": "BOOKED",
                 "legs": [], "legs_count": 0, "target_legs": 5,
                 "combined_odds": 10, "joint_hit_prob": .6,
                 "slip_ev": .1, "booking_code": "ABC123",
                 "sportybet_link": "https://sportybet.example/ABC123"}]}
        html = f.render_featured12_html(board)
        self.assertNotIn("ABC123", html)
        self.assertNotIn("sportybet.example", html)

class ForgedRows(unittest.TestCase):
    LEG = {"event_id": "sr:match:1", "fixture": "A v B",
           "market": "Over/Under", "outcome": "Over 1.5",
           "specifier": "", "bookie_odds": 1.7, "model_prob": .7}
    def _book(self, slip):
        calls = []
        out = f.book_featured12(
            {"slips": [slip]}, lambda l: {"odds": 1.7},
            lambda chunk: calls.append(chunk) or "XYZ789",
            now=NOW, link_builder=lambda c: "https://x/" + c)
        return calls, out
    def test_forged_slot12_never_mints_links_renders_code(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. The placeholder identity now refuses as
        # an unknown row, and a named_exception type on a lawful
        # row refuses as an identity mismatch. Neither mints,
        # links or renders a code.
        for slip, refusal in (
            ({"key": "slot12_pending_category", "name": "Featured Slot 12",
             "type": "named_exception", "status": "BOOKED",
             "booking_eligible": True, "legs": [self.LEG],
             "legs_count": 1, "target_legs": 0, "combined_odds": 1.7,
             "joint_hit_prob": .7, "slip_ev": .19, "code": "ABC123",
             "loadUrl": "https://sportybet.example/ABC123"},
             "UNKNOWN_FEATURED_ROW_REFUSED"),
            ({"key": "steady_5", "name": "Steady 5",
             "row_id": "featured12_steady_5",
             "section": "featured12", "slot": 5,
             "source_key": "steady_5",
             "type": "named_exception", "status": "NAMED_EXCEPTION",
             "booking_eligible": True, "legs": [self.LEG],
             "legs_count": 1, "target_legs": 5, "combined_odds": 1.7,
             "joint_hit_prob": .7, "slip_ev": .19, "code": "ABC123",
             "link": "https://sportybet.example/ABC123"},
             "ROW_IDENTITY_MISMATCH_REFUSED"),
        ):
            calls, out = self._book(dict(slip))
            self.assertEqual(calls, [], slip["key"])
            s = out["slips"][0]
            self.assertEqual(s["shortfall_reason"], refusal,
                             slip["key"])
            for field in ("booking_code", "code", "loadUrl", "link",
                          "sportybet_link"):
                self.assertFalse(s.get(field), (slip["key"], field))
            self.assertNotIn("ABC123", out["presentation_html"])
            self.assertNotIn("sportybet.example", out["presentation_html"])
    def test_feeling_spelling_variants_refused_and_omitted(self):
        variants = [
            {"key": "feeling-lucky-whatsapp"},
            {"key": "feeling lucky whatsapp"},
            {"key": "featured12:feeling_lucky_whatsapp"},
            {"key": "steady_5", "rowId": "featured12_feeling_lucky_whatsapp"},
            {"key": "steady_5", "sourceKey": "feeling_lucky_whatsapp"},
            {"key": "steady_5", "name": "Feeling Lucky (WhatsApp)"},
        ]
        for v in variants:
            slip = {"name": "Feeling Lucky", "status": "BOOKED",
                    "booking_eligible": True, "legs": [self.LEG],
                    "legs_count": 1, "target_legs": 1,
                    "combined_odds": 1.7, "joint_hit_prob": .7,
                    "slip_ev": .19, "booking_code": "ABC123",
                    "code": "ABC123",
                    "sportybet_link": "https://sportybet.example/ABC123"}
            slip.update(v)
            calls, out = self._book(slip)
            self.assertEqual(calls, [], v)
            self.assertEqual(out["slips"][0]["shortfall_reason"],
                             "FEELING_LUCKY_BOARD_REFUSED", v)
            self.assertNotIn("ABC123", out["presentation_html"], v)
            self.assertNotIn("Feeling Lucky", out["presentation_html"], v)

# Test-change-reason: coordinator structural convergence
# decision 1 Jan 2027, reversible by Peter exact words, never
# Peter approval. Lexical round tests that refused honest free
# text by spelling are removed because that is no longer the
# contract. Refusal binds to row identity, actual code or link
# presence, and allowlisted construction; those tests remain.
# Test-change-reason: Signed Final 4 superseding the placeholder
# also binds here. The lawful row below carries reload proof,
# because descriptive text serves escaped bound by reload proof
# and a code never serves on a bare boolean claim.

class StructuralConvergence(unittest.TestCase):
    # Coordinator decision 1 Jan 2027, reversible by Peter exact
    # words, never Peter approval: stop the lexical spelling
    # chase. Refusal binds to row identity, actual board code or
    # link presence, and allowlisted construction. Honest free
    # text in league, reason, fixture and generation survives
    # unless it carries a real Feeling Lucky identity, code or
    # link. Python refusal is row level, so a lawful row beside
    # a refused row still serves.
    def _row(self, **over):
        base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "row_id": "featured12_single_pick",
                "section": "featured12", "slot": 1,
                "source_key": "single_pick", "type": "single",
                "status": "BOOKED", "primary_state": "bookable",
                "booking_code": "TEST09", "legs_count": 1,
                "target_legs": 1,
                "legs": [{"event_id": "sr:match:1",
                          "fixture": "Arsenal v Chelsea",
                          "market": "Over 1.5", "outcome": "Over 1.5",
                          "specifier": "1.5", "bookie_odds": 1.8,
                          "league": "ENG Premier League"}]}
        base.update(over)
        return base
    def _render(self, rows):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. Reload records name each row identity,
        # its actual code and its exact legs, which is the only
        # way a lawful code serves in Python render.
        records = [{"category": r.get("row_id"),
                    "code": r.get("booking_code"),
                    "generation_id": "gen-structural",
                    "booking_reload_exact": True,
                    "legs": r.get("legs") or []}
                   for r in rows if isinstance(r, dict)]
        return f.render_featured12_html(
            {"generation_id": "gen-structural", "slips": rows,
             "reload_records": records})
    def _shown(self, rows):
        return "TEST09" in self._render(rows)
    def test_free_text_spellings_serve(self):
        for league in ("GroupLeague", "ChatLeague", "BundesligaUnited",
                       "League Group", "Kickoff 9:05pm League",
                       "Feeling Lucky League", "WhatsApp League",
                       "Signal Only League"):
            leg = dict(self._row()["legs"][0], league=league)
            with self.subTest(league=league):
                self.assertTrue(self._shown([self._row(legs=[leg])]))
        for gen in ("signalonly", "signal_only", "telegramchannel",
                    "feeling lucky", "whatsapp only", "slot 12"):
            with self.subTest(generation_id=gen):
                self.assertTrue(self._shown(
                    [self._row(generation_id=gen)]))
        for reason in ("t.me only", "slot no 12", "whatsapp only",
                       "GroupLeague shortfall", "x" * 600):
            with self.subTest(reason=reason[:20]):
                html = self._render([
                    self._row(status="EMPTY", booking_code=None,
                              legs=[], shortfall_reason=reason)])
                self.assertIn(reason[:60], html)
        leg = dict(self._row()["legs"][0],
                   fixture="BAN v ANA", market="Feeling Lucky Market")
        self.assertTrue(self._shown([self._row(legs=[leg])]))
        forged_link = self._row(sportybet_link=
            "https://www.sportybet.com/ng/?shareCode=TEST99")
        html = self._render([forged_link])
        self.assertIn("TEST09", html)
        self.assertNotIn("TEST99", html)
    def test_real_identity_code_link_refuse(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. The placeholder row refuses on its own
        # and renders no row, while the lawful row beside it
        # still serves its code in Python render.
        for over in ({"key": "feeling_lucky"},
                     {"key": "feeling-lucky-whatsapp"},
                     {"source_key": "feeling_lucky"},
                     {"row_id": "featured12_feeling_lucky"},
                     {"name": "Feeling Lucky"},
                     {"slot": 12},
                     {"section": "whatsapp"},
                     {"shareCode": "TEST99"},
                     {"nested": {"booking_code": "TEST99"}}):
            with self.subTest(over=list(over)):
                row = self._row(**over)
                html = self._render([row])
                self.assertNotIn("TEST99", html)
                if "nested" not in over:
                    self.assertNotIn("TEST09", html)
        slot12 = self._row(key="slot12_pending_category",
                           name="Featured Slot 12", slot=12,
                           source_key="slot12_pending_category",
                           row_id="featured12_slot12_pending_category",
                           type="named_exception",
                           booking_code="TEST88")
        html = self._render([self._row(), slot12])
        self.assertIn("Code TEST09", html)
        self.assertNotIn("TEST88", html)
        self.assertNotIn("Featured Slot 12", html)

    def test_structural_rereview_identity_code_link_parity(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. Identity is exact on every surface, a
        # code shaped fixture leg is descriptive text that
        # serves escaped bound by reload proof, basket codes
        # never exceed cleaned legs, a disagreeing bookingCode
        # refuses, and a placeholder row carrying only a share
        # code or link refuses that row only, never the lawful
        # row beside it.
        for over in ({"key": "SINGLE_PICK"},
                     {"key": "featured12_single_pick"},
                     {"bookingCode": "TEST99"}):
            with self.subTest(over=list(over)):
                self.assertFalse(self._shown([self._row(**over)]))
        leg = dict(self._row()["legs"][0], fixture="TEST99 v Chelsea")
        html = self._render([self._row(legs=[leg])])
        self.assertIn("Code TEST09", html)
        self.assertIn("TEST99 v Chelsea", html)
        basket = self._row(
            key="singles_basket", name="Singles Basket", slot=2,
            source_key="singles_basket",
            row_id="featured12_singles_basket",
            type="individual_codes",
            booking_codes=["TEST09", "TEST99"],
            legs=[self._row()["legs"][0], leg])
        html = self._render([basket])
        self.assertNotIn("TEST99", html)
        for over in ({"shareCode": "TEST99"},
                     {"sportybet_link":
                      "https://www.sportybet.com/ng/?shareCode=TEST99"},
                     {"bookingCode": "TEST99"},
                     {"booking_codes": ["TEST99"]}):
            slot12 = self._row(
                key="slot12_pending_category",
                name="Featured Slot 12", slot=12,
                source_key="slot12_pending_category",
                row_id="featured12_slot12_pending_category",
                type="named_exception", status="EMPTY",
                booking_code=None, legs=[], **over)
            with self.subTest(slot12=list(over)):
                html = self._render([self._row(), slot12])
                self.assertIn("Code TEST09", html)
                self.assertNotIn("TEST99", html)
                self.assertNotIn("Featured Slot 12", html)

    def test_structural_rereview2_confusable_and_alias_parity(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. A code token that folds to an actual
        # code in leg text is a code claim and serves no code;
        # descriptive honest text serves escaped bound by
        # reload proof. Fullwidth TEST99 fails the Python leg
        # identity shape, so render withholds code and leg,
        # matching JS where fullwidth folds to TEST99 and
        # refuses. Cyrillic lookalikes also fold to TEST99 in
        # JS and refuse there, but the Python leg fence is
        # identity shape only and the ASCII remainder passes
        # it, so Cyrillic serves on this Python surface as
        # observed. That is a named surface difference, not a
        # parity claim. Disagreeing basket code fields refuse,
        # and the placeholder claimed by category alone with a
        # share code refuses that row only.
        fullwidth = "\uff34\uff25\uff33\uff34\uff19\uff19 v Chelsea"
        leg = dict(self._row()["legs"][0], fixture=fullwidth)
        html = self._render([self._row(legs=[leg])])
        self.assertNotIn("TEST09", html, fullwidth)
        self.assertNotIn(fullwidth, html, fullwidth)
        cyrillic = "\u0422\u0415ST99 v Chelsea"
        leg = dict(self._row()["legs"][0], fixture=cyrillic)
        html = self._render([self._row(legs=[leg])])
        self.assertIn("Code TEST09", html, cyrillic)
        self.assertIn(cyrillic, html, cyrillic)
        basket = self._row(
            key="singles_basket", name="Singles Basket", slot=2,
            source_key="singles_basket",
            row_id="featured12_singles_basket",
            type="individual_codes",
            booking_codes=["TEST09"], bookingCodes=["TEST99"])
        html = self._render([basket])
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST99", html)
        slot12 = {"category": "slot12_pending_category",
                  "status": "NAMED_EXCEPTION",
                  "shareCode": "TEST99"}
        html = self._render([self._row(), slot12])
        self.assertIn("Code TEST09", html)
        self.assertNotIn("TEST99", html)
        self.assertTrue(self._shown([self._row()]))

    def test_structural_rereview3_invisible_and_slot_claim(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. An invisible character inside a code
        # shaped leg token is descriptive text and serves
        # escaped bound by reload proof, and a slot number
        # alone with a share code refuses that row only.
        for fixture in ("TEST\u200b99 v Chelsea",
                        "TEST\u00ad99 v Chelsea"):
            leg = dict(self._row()["legs"][0], fixture=fixture)
            html = self._render([self._row(legs=[leg])])
            self.assertIn("Code TEST09", html, fixture)
            self.assertIn(fixture, html, fixture)
        slot12 = {"slot": 12, "status": "NAMED_EXCEPTION",
                  "shareCode": "TEST99"}
        html = self._render([self._row(), slot12])
        self.assertIn("Code TEST09", html)
        self.assertNotIn("TEST99", html)
        self.assertTrue(self._shown([self._row()]))

    def test_structural_rereview4_fold_and_slot_claim_parity(self):
        # Test-change-reason: Signed Final 4 superseding the
        # placeholder. Variation selectors, bidi controls, tags
        # and Hangul fillers inside a code shaped leg token are
        # descriptive text and serve escaped bound by reload
        # proof, and the placeholder claimed by any identity
        # spelling or a string slot number with a share code
        # refuses that row only, never the lawful row beside it.
        for fixture in ("TEST\ufe0f99 v Chelsea",
                        "TEST\u202e99 v Chelsea",
                        "TEST\U000e006199 v Chelsea",
                        "TEST\u316499 v Chelsea"):
            leg = dict(self._row()["legs"][0], fixture=fixture)
            html = self._render([self._row(legs=[leg])])
            self.assertIn("Code TEST09", html, fixture)
            self.assertIn(fixture, html, fixture)
        for claim in ({"category": "Featured Slot 12"},
                      {"source_key": "featured_slot_12"},
                      {"slug": "Featured-Slot-12"},
                      {"name": "featured slot 12"},
                      {"slot": "12"}):
            slot12 = dict(claim, status="NAMED_EXCEPTION",
                          shareCode="TEST99")
            html = self._render([self._row(), slot12])
            self.assertIn("Code TEST09", html, claim)
            self.assertNotIn("TEST99", html, claim)
        self.assertTrue(self._shown([self._row()]))

if __name__ == "__main__":
    unittest.main()
