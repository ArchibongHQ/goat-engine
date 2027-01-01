# Test-change-reason: Peter slot 12 Option A, 1 Jan 2027. Feeling Lucky
# leaves the bookable Featured registry, twelfth row is a named
# exception until Peter names its category, hard refusal on board path.
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import featured12_builder as f

NOW = "2027-01-01T01:30:00+01:00"

class Slot12A(unittest.TestCase):
    def test_registry_twelve_rows_no_feeling_lucky(self):
        r = f.build_featured12([], NOW)
        self.assertEqual(len(r["slips"]), 12)
        keys = [s["key"] for s in r["slips"]]
        self.assertNotIn("feeling_lucky_whatsapp", keys)
        self.assertNotIn("feeling_lucky", keys)
        self.assertEqual(keys[-1], "slot12_pending_category")
        slot12 = r["slips"][-1]
        self.assertEqual(slot12["name"], "Featured Slot 12")
        self.assertEqual(slot12["status"], "NAMED_EXCEPTION")
        self.assertFalse(slot12["booking_eligible"])
        self.assertEqual(slot12["legs"], [])
        self.assertIsNone(slot12["booking_code"])
        self.assertIn("category not named", slot12["shortfall_reason"])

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

if __name__ == "__main__":
    unittest.main()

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
        for slip in (
            {"key": "slot12_pending_category", "name": "Featured Slot 12",
             "type": "named_exception", "status": "BOOKED",
             "booking_eligible": True, "legs": [self.LEG],
             "legs_count": 1, "target_legs": 0, "combined_odds": 1.7,
             "joint_hit_prob": .7, "slip_ev": .19, "code": "ABC123",
             "loadUrl": "https://sportybet.example/ABC123"},
            {"key": "steady_5", "name": "Steady 5",
             "type": "named_exception", "status": "NAMED_EXCEPTION",
             "booking_eligible": True, "legs": [self.LEG],
             "legs_count": 1, "target_legs": 5, "combined_odds": 1.7,
             "joint_hit_prob": .7, "slip_ev": .19, "code": "ABC123",
             "link": "https://sportybet.example/ABC123"},
        ):
            calls, out = self._book(dict(slip))
            self.assertEqual(calls, [], slip["key"])
            s = out["slips"][0]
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
            self.assertNotIn("ABC123", out["presentation_html"], v)
            self.assertNotIn("Feeling Lucky", out["presentation_html"], v)

class ResidualProbes(unittest.TestCase):
    LEG = ForgedRows.LEG
    def test_identity_conflict_and_concatenated_name_refuse(self):
        for extra in ({"name": "FeelingLucky"},
                      {"row_id": "featured12_slot12_pending_category",
                       "slot": 12, "section": "adopted51"},
                      {"type": "External_Dispatch"},
                      {"bookingCode": "ABC123", "href": "https://x/ABC123"}):
            slip = {"key": "steady_5", "name": "Steady 5",
                    "status": "BOOKED", "booking_eligible": True,
                    "legs": [self.LEG], "legs_count": 1,
                    "target_legs": 5, "combined_odds": 1.7,
                    "joint_hit_prob": .7, "slip_ev": .19}
            slip.update(extra)
            calls = []
            out = f.book_featured12(
                {"slips": [slip]}, lambda l: {"odds": 1.7},
                lambda c: calls.append(c) or "XYZ789", now=NOW,
                link_builder=lambda c: "https://x/" + c)
            if "bookingCode" not in extra:
                self.assertEqual(calls, [], extra)
            self.assertNotIn("ABC123", out["presentation_html"], extra)
    def test_non_dict_and_unknown_key_render_omitted(self):
        html = f.render_featured12_html({"slips": [
            None, "x", {"key": "feeling-lucky", "name": "Feeling Lucky",
            "status": "BOOKED", "booking_code": "ABC123",
            "sportybet_link": "https://sportybet.example/ABC123",
            "legs": []}]})
        self.assertNotIn("ABC123", html)
        self.assertNotIn("Feeling Lucky", html)

class SecurityRereview20270101(unittest.TestCase):
    def test_render_and_book_alias_refusal(self):
        forged = {"key": "slot12_pending_category", "name": "Featured Slot 12",
                  "status": "NAMED_EXCEPTION", "legs": [], "legs_count": 0,
                  "shortfall_reason": "Code ABC123 https://sportybet.example/ABC123"}
        html = f.render_featured12_html({"slips": [forged]})
        self.assertNotIn("ABC123", html)
        empty = {"key": "goal_rush", "name": "Goal Rush", "status": "EMPTY",
                 "legs": [], "legs_count": 0, "booking_code": "ABC123",
                 "sportybet_link": "https://evil.example/ABC123"}
        html = f.render_featured12_html({"slips": [empty]})
        self.assertNotIn("ABC123", html)
        self.assertNotIn("evil.example", html)

class NestedIdentityAndSplitCodes(unittest.TestCase):
    LEG = ForgedRows.LEG
    def test_nested_forbidden_identity_renders_no_code(self):
        for meta in ({"identity": "slot12_pending_category"},
                     {"identity": "external_dispatch"},
                     {"identity": "named_exception"},
                     {"channel": "f33ling lucky"},
                     {"channel": "f e e l i n g lucky"},
                     {"channel": "whats app only"},
                     {"identity": "sl0t12"}):
            slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "status": "BOOKED", "booking_eligible": True,
                    "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                    "combined_odds": 1.7, "joint_hit_prob": .7,
                    "slip_ev": .19, "booking_code": "ABC123", "meta": meta}
            html = f.render_featured12_html({"slips": [slip]})
            self.assertNotIn("ABC123", html, meta)
            self.assertNotIn("sportybet.com", html, meta)
    def test_split_and_unlisted_script_code_text_refused(self):
        for text in ("use abcd ef today", "use ab cdef today",
                     "use a bcdef today", "use abcd 12 today",
                     "\u13aa\u13f4\u13df123", "A\u0301BC123"):
            self.assertTrue(f._code_shaped_text(text), text)
        self.assertFalse(f._code_shaped_text(
            "Market closed before booking"))

class LeetNeighboursAndTypeBinding(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_leet_split_and_type_identity_render_no_code(self):
        for patch in ({"meta": {"channel": "fee1ing lucky"}},
                      {"meta": {"channel": "whats@pp"}},
                      {"meta": {"channel": "s10t12"}},
                      {"meta": {"a": "feel", "b": "ing lucky"}},
                      {"meta": {"slot": 12}},
                      {"type": "slot12"},
                      {"type": "slot12_pending_category"},
                      {"type": "featured_slot_12"}):
            html = f.render_featured12_html({"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, patch)
    def test_filler_and_whole_leg_code_text(self):
        for text in ("abc fans def", "abc market def",
                     "a b c market d e f", "open evil . com today",
                     "open evil%2ecom today"):
            self.assertTrue(f._code_shaped_text(text), text)
        slip = self._slip({})
        slip["legs"] = [{**self.LEG, "fixture": "ABC", "market": "DEF"}]
        html = f.render_featured12_html({"slips": [slip]})
        self.assertNotIn("<td>ABC</td>", html)

class GuidanceAliasAndDuplicates(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_guidance_alias_fixture_identity_render_no_code(self):
        for patch in ({"guidance": {"channel": "external dispatch"}},
                      {"guidance": {"channel": "fee11ng lucky only"}},
                      {"guidance": {"channel": "feelin6 lucky"}},
                      {"booking_codes": ["external dispatch"]},
                      {"link": "slot12"}, {"href": "slot 12"},
                      {"shareCode": "named exception"}):
            html = f.render_featured12_html({"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, patch)
        slip = self._slip({})
        slip["legs"] = [{**self.LEG, "fixture": "Feeling",
                         "market": "Lucky"}]
        self.assertNotIn("ABC123",
                         f.render_featured12_html({"slips": [slip]}))
    def test_duplicate_rows_and_bool_slot(self):
        slip = self._slip({})
        html = f.render_featured12_html({"slips": [slip, dict(slip)]})
        self.assertEqual(html.count("Code ABC123"), 1)
        slip2 = self._slip({"slot": True})
        self.assertNotIn("ABC123",
                         f.render_featured12_html({"slips": [slip2]}))
    def test_fragment_pair_and_double_encoding(self):
        self.assertTrue(f._code_shaped_text("abc wonderful def"))
        self.assertTrue(f._code_shaped_text(
            "open sportybet%252ecom today"))

class SplitAndDropLetter(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_split_drop_percent_alias(self):
        for patch in ({"guidance": {"a": "feel", "b": "ing lucky"}},
                      {"guidance": {"channel": "feelin lucky only"}},
                      {"guidance": {"channel": "watsapp only"}},
                      {"guidance": {"channel": "%66eeling lucky"}},
                      {"loadUrl": "https://evil.example/XYZ789"}):
            html = f.render_featured12_html({"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, patch)

class NestedAndTitlecase(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_extemal_titlecase_strip(self):
        slip = self._slip({"guidance": {"channel": "extemal dispatch"}})
        self.assertNotIn("ABC123",
                         f.render_featured12_html({"slips": [slip]}))
        self.assertTrue(f._code_shaped_text("Abc wonderful Def"))
        self.assertTrue(f._code_shaped_text("Xyzabc"))
        self.assertFalse(f._code_shaped_text("Bolton v Oxford"))

class NeighbourIdentity(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_key_value_and_neighbours(self):
        for patch in ({"guidance": {"feel": "ing lucky"}},
                      {"guidance": {"channel": "feeing lucky"}},
                      {"guidance": {"channel": "whtsapp only"}},
                      {"loadUrl": "https://evil.example/xyz789"}):
            html = f.render_featured12_html({"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, patch)
    def test_circular_guidance_refuses_fast(self):
        guidance = {}
        guidance["a"] = guidance
        guidance["b"] = guidance
        slip = self._slip({"guidance": guidance})
        self.assertTrue(f._forbidden_identity(slip))

class FillerAliasReason(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_filler_alias_reason_breadth(self):
        for patch in ({"guidance": {"a": "feel", "b": "pool",
                                     "c": "ing"}},
                      {"guidance": {"code": 987654}},
                      {"note": "XYZ789"},
                      {"shortfall_reason": "Feeling Lucky Xyzabc"},
                      {"guidance": [None] * 200000}):
            html = f.render_featured12_html({"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, str(patch)[:60])
    def test_honest_short_clubs_render(self):
        slip = self._slip({})
        slip["legs"] = [{**self.LEG, "fixture": "AS Roma v Lazio",
                         "market": "Over 1.5", "outcome": "Over 1.5"}]
        html = f.render_featured12_html({"slips": [slip]})
        self.assertIn("AS Roma v Lazio", html)
        self.assertIn("ABC123", html)

class ReviewRound9(unittest.TestCase):
    LEG = ForgedRows.LEG
    def _slip(self, patch):
        slip = {"key": "single_pick", "name": "Single Pick (Anchor)",
                "status": "BOOKED", "booking_eligible": True,
                "legs": [self.LEG], "legs_count": 1, "target_legs": 1,
                "combined_odds": 1.7, "joint_hit_prob": .7,
                "slip_ev": .19, "booking_code": "ABC123"}
        slip.update(patch)
        return slip
    def test_numeric_keyname_filler_reason_leg_alias_refuse(self):
        leg = {**self.LEG, "fixture": "XYZ789 v Bolton"}
        leg2 = {**self.LEG, "x": "AB CD EF"}
        leg3 = {**self.LEG, "sharp_record": {"a": "XYZ", "b": "789"}}
        for patch in ({"guidance": {"a": 12, "b": 34, "c": 56}},
                      {"guidance": {"XYZ": "789"}},
                      {"guidance": {"XYZ789": "x"}},
                      {"guidance": {"channel": "feel today ing lucky"}},
                      {"guidance": {"channel": "whats value app only"}},
                      {"guidance": {"channel": "slot today 12"}},
                      {"guidance": {"channel": "flng luky"}},
                      {"guidance": {"note": "XYZ today 789"}},
                      {"shortfall_reason": "AB CD EF"},
                      {"shortfall_reason": "12 34 56"},
                      {"shortfall_reason": "XYZ 789"},
                      {"shortfall_reason": "X Y Z 7 8 9"},
                      {"shortfall_reason": "abc wonderful def"},
                      {"shortfall_reason": "feel today ing lucky"},
                      {"x": "AB", "y": "CD", "z": "EF"},
                      {"legs": [leg]}, {"legs": [leg2]},
                      {"legs": [leg3]},
                      {"guidance": {"a": "feel", "b": "today",
                                    "c": "ing"}}):
            html = f.render_featured12_html(
                {"slips": [self._slip(patch)]})
            self.assertNotIn("ABC123", html, str(patch)[:70])
    def test_honest_builder_and_short_clubs_keep_code(self):
        for fixture in ("Crystal Palace v Fulham",
                        "Al Ahli v Al Nassr", "AS Roma v Lazio",
                        "RC Lens v OG Nice", "Torino v Napoli"):
            slip = self._slip({})
            slip["legs"] = [{**self.LEG, "fixture": fixture,
                             "market": "Draw No Bet",
                             "outcome": "Draw No Bet"}]
            html = f.render_featured12_html({"slips": [slip]})
            self.assertIn("ABC123", html, fixture)
            self.assertIn(fixture, html, fixture)
        slip = self._slip({})
        slip["legs"] = [{**self.LEG,
                         "oracle_pick": {"market": "Over 1.5",
                                         "outcome": "Over 1.5",
                                         "prob": .7},
                         "goat_pick": {"market": "Over 1.5",
                                       "outcome": "Over 1.5",
                                       "prob": .69}}]
        self.assertIn("ABC123",
                      f.render_featured12_html({"slips": [slip]}))
    def test_duplicate_rows_refuse_both_and_basket_codes_render(self):
        booked = self._slip({})
        empty = self._slip({"status": "EMPTY", "booking_code": None,
                            "legs": []})
        for slips in ([booked, empty], [empty, booked]):
            html = f.render_featured12_html({"slips": slips})
            self.assertNotIn("ABC123", html)
        basket = self._slip({"key": "singles_basket",
                             "name": "Singles Basket",
                             "legs": [self.LEG, self.LEG, self.LEG],
                             "booking_codes": ["ABC123", "DEF456",
                                               "GHI789"]})
        html = f.render_featured12_html({"slips": [basket]})
        for code in ("ABC123", "DEF456", "GHI789"):
            self.assertIn(code, html)


class ReviewRound10(unittest.TestCase):
    def leg(self, **extra):
        leg = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
               "outcome": "Over 1.5", "specifier": "1.5",
               "bookie_odds": 1.8, "event_id": "sr:match:1234567"}
        leg.update(extra)
        return leg

    def row(self, **extra):
        row = {"key": "single_pick", "status": "BOOKED",
               "booking_eligible": True,
               "booking_code": "ABC123", "legs": [self.leg()]}
        row.update(extra)
        return row

    def test_honest_nested_leg_blocks(self):
        for extra in (
                {"evidence_audit": {"verdict": "SUPPORTED"}},
                {"engine_selfcheck": {
                    "evidence_audit": {"verdict": "SUPPORTED"}}},
                {"arbiter_scores": {"parts": {"oracle": .7, "goat": .69}}},
                {"sharp_market_odds": {"Over 1.5": 1.8, "Under 1.5": 2.0}},
                {"reason": "strong home form"},
                {"repetition_rate": .2}):
            row = self.row(legs=[self.leg(**extra)])
            html = f.render_featured12_html({"slips": [row]})
            self.assertIn("ABC123", html, extra)
            self.assertFalse(f._forbidden_identity(row), extra)
            self.assertFalse(f._is_feeling_lucky(row), extra)

    def test_split_identity_and_structural_alias_refuse(self):
        split = self.row(legs=[self.leg(
            oracle_pick=self.leg(fixture="Feel v Bolton"),
            goat_pick=self.leg(fixture="ing Lucky v Oxford"))])
        bad_rows = [
            split,
            self.row(guidance={"singles_stake_pct": 987,
                               "accumulator_stake_pct": 654}),
            self.row(legs=[self.leg(event_id="XYZ789")]),
            self.row(legs=[self.leg(
                sharp_captured_at="XYZ market today 789")]),
            self.row(legs=[self.leg(
                fixture="ᖴᖽᖺᖽᖻ Lucky v Bolton")]),
        ]
        for row in bad_rows:
            html = f.render_featured12_html({"slips": [row]})
            self.assertNotIn("ABC123", html, row)
            calls = []
            f.book_featured12(
                {"slips": [row]}, lambda l: {"odds": 1.8},
                lambda chunk: calls.append(chunk) or "ABC123",
                now=NOW, link_builder=lambda c: "https://x/" + c)
            self.assertEqual(calls, [], row)


class ReviewRound11(unittest.TestCase):
    def leg(self, **extra):
        leg = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
               "outcome": "Over 1.5", "specifier": "1.5",
               "bookie_odds": 1.8, "event_id": "sr:match:1234567"}
        leg.update(extra)
        return leg

    def row(self, **extra):
        row = {"key": "single_pick", "status": "BOOKED",
               "booking_eligible": True,
               "booking_code": "ABC123", "legs": [self.leg()]}
        row.update(extra)
        return row

    def test_basket_bounds_and_camel_render(self):
        basket = {"key": "singles_basket", "status": "BOOKED",
                  "booking_code": "ABC123",
                  "bookingCodes": ["ABC123", "TEST02", "TEST03"],
                  "legs": [self.leg(), self.leg(), self.leg()]}
        html = f.render_featured12_html({"slips": [basket]})
        for code in ("ABC123", "TEST02", "TEST03"):
            self.assertIn(code, html)
        basket["legs"] = [self.leg()]
        html = f.render_featured12_html({"slips": [basket]})
        self.assertNotIn("TEST02", html)

    def test_structural_unicode_cross_split_refuse(self):
        for row in (
                self.row(combined_odds="XYZ789"),
                self.row(guidance="XYZ789"),
                self.row(presentation_html="XYZ789"),
                self.row(legs=[self.leg(event_id="sr:match:XYZ789")]),
                self.row(legs=[self.leg(confidence="ABC123")]),
                self.row(note="ＸＹＺ７８９"),
                self.row(legs=[self.leg(fixture="AB v Chelsea",
                                        market="CD", outcome="EF")]),
                self.row(combined_odds=123456),
                self.row(legs=[self.leg(
                    fixture="VfL Wolfsburg v RB Leipzig")]),
        ):
            html = f.render_featured12_html({"slips": [row]})
            if "Wolfsburg" in str(row):
                self.assertIn("ABC123", html, row)
            else:
                self.assertNotIn("ABC123", html, row)


class ReviewRound12(unittest.TestCase):
    def leg(self, **extra):
        leg = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
               "outcome": "Over 1.5", "specifier": "1.5",
               "bookie_odds": 1.8, "event_id": "sr:match:1234567"}
        leg.update(extra)
        return leg

    def row(self, **extra):
        row = {"key": "single_pick", "status": "BOOKED",
               "booking_eligible": True,
               "booking_code": "ABC123", "legs": [self.leg()]}
        row.update(extra)
        return row

    def test_honest_clubs_and_valid_leg_gate(self):
        for fixture in ("FC Schalke 04 v Hannover 96",
                        "IFK Göteborg v AIK Stockholm",
                        "KAA Gent v KRC Genk",
                        "1. FSV Mainz 05 v FC Augsburg",
                        "TSV 1860 Munich v FC Ingolstadt 04"):
            row = self.row(legs=[self.leg(fixture=fixture)])
            self.assertIn("ABC123",
                          f.render_featured12_html({"slips": [row]}),
                          fixture)
        for row in (self.row(legs=[]), self.row(legs=[{}]),
                    self.row(presentation_html="TEST09"),
                    self.row(legs=[self.leg(data_tier="test09")]),
                    self.row(joint_hit_prob=123456),
                    self.row(legs=[self.leg(combined_xg=123456)])):
            self.assertNotIn("ABC123",
                             f.render_featured12_html({"slips": [row]}),
                             row)
        basket = self.row(key="singles_basket", name="Singles Basket",
                          booking_codes=["ABC123", "TEST02"],
                          legs=[{}, {}])
        self.assertNotIn("TEST02",
                         f.render_featured12_html({"slips": [basket]}))

    def test_round13_honest_clubs_and_known_field_escapes(self):
        def leg(**over):
            base = {"fixture": "KAA Gent v RSC Anderlecht",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "specifier": "1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick", "section": "featured12",
                    "slot": 1, "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for fixture in ("KAA Gent v RSC Anderlecht",
                        "1. FC Köln v 1. FSV Mainz 05",
                        "Arsenal U21 v Chelsea U21"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(legs=[leg(fixture=fixture)])))
        for data_tier in ("te-st09", "test 09", "xtest09", "test09x"):
            with self.subTest(data_tier=data_tier):
                text = render(row(legs=[leg(data_tier=data_tier)]))
                self.assertNotIn("TEST09", text)
                self.assertNotIn(data_tier, text)
        for field in ("p_win", "raw_prob", "implied_probability",
                      "confidence_calibrated", "p_model_pct",
                      "weaker_engine_prob", "fair_odds", "coherence_gap",
                      "story_strength", "data_completeness",
                      "xg_sample_matches", "league_over15_rate",
                      "repetition_rate", "historical_repetition_frequency"):
            with self.subTest(field=field):
                text = render(row(legs=[leg(**{field: 123456})]))
                self.assertNotIn("TEST09", text)
                self.assertNotIn("123456", text)
        text = render(row(guidance={"bonus_adjusted_ev": 123456}))
        self.assertNotIn("TEST09", text)
        for over in ({"section": 123456},
                     {"legs": [leg(event_id=123456)]}):
            text = render(row(**over))
            self.assertNotIn("TEST09", text)
            self.assertNotIn("123456", text)

    def test_round14_basket_presentation_identity_category(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(rows):
            return f.render_featured12_html({"slips": rows})

        basket = {"key": "singles_basket", "name": "Singles Basket",
                  "row_id": "featured12_singles_basket",
                  "section": "featured12", "slot": 2,
                  "source_key": "singles_basket",
                  "type": "individual_codes", "status": "BOOKED",
                  "booking_code": "TEST09",
                  "booking_codes": ["TEST09", "TEST08"]}
        for bad in (leg(fixture="evil.example v Bolton"),
                    leg(fixture=" ", market=" ")):
            text = render([dict(basket, legs=[leg(), bad])])
            self.assertNotIn("TEST08", text)
        for over in ({"presentation_html": 123456},
                     {"presentation_html": "&#84;EST09"},
                     {"joint_hit_prob": "123 456"},
                     {"section": True}, {"name": 123456},
                     {"channel": 123456}, {"combined_odds": -123456},
                     {"legs": [leg(goat_tier_preference=123456)]}):
            with self.subTest(over=over):
                self.assertNotIn("TEST09", render([row(**over)]))
        dup = [row(), {"category": "single_pick", "status": "BOOKED",
                       "code": "TEST08", "legs": [leg()]}]
        self.assertNotIn("TEST09", render(dup))
        many = [row() for _ in range(20000)]
        self.assertNotIn("TEST09", render(many))

    def test_round15_padded_known_codes_and_honest_clubs(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for fixture in ("PSV Eindhoven v AFC Ajax",
                        "AFC Bournemouth v Brighton and Hove Albion",
                        "FC København v Brøndby IF",
                        "PFC Ludogorets v PFC CSKA Sofia",
                        "FK Partizan v FK Crvena zvezda",
                        "FC Zenit v PFC CSKA Moscow",
                        "Al Ahly v Zamalek SC",
                        "Legia Warszawa v Lech Poznań"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(legs=[leg(fixture=fixture)])))
        for data_tier in ("xxtest09x", "test09xxx", "xxxtest09",
                          "xxx-test-09", "test09 test09", "xABCDEFx",
                          "xxABCDEF", "123 456", "123-456"):
            with self.subTest(data_tier=data_tier):
                self.assertNotIn("TEST09",
                                 render(row(legs=[leg(data_tier=data_tier)])))
        for field in ("family", "xg_source", "level", "audit_status"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(**{field: "xxtest09x"})])))
        for field in ("channel", "source"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(row(**{field: "xxtest09x"})))
        self.assertNotIn("TEST09", render(row(legs=[leg(p_win="123 456")])))

    def test_round16_basket_spaced_domain_entity_duplicate(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(rows):
            return f.render_featured12_html({"slips": rows})

        basket = {"key": "singles_basket", "name": "Singles Basket",
                  "row_id": "featured12_singles_basket",
                  "section": "featured12", "slot": 2,
                  "source_key": "singles_basket",
                  "type": "individual_codes", "status": "BOOKED",
                  "booking_code": "TEST09",
                  "booking_codes": ["TEST09", "TEST08"]}
        for bad in (leg(fixture="evil . example v Bolton"),
                    leg(market="evil . example"),
                    leg(fixture="evil%2eexample v Bolton"),
                    leg(market="evil%2eexample")):
            self.assertNotIn("TEST08", render([dict(basket, legs=[leg(), bad])]))
        self.assertNotIn("TEST09", render([row(
            presentation_html="&#84EST09")]))
        for dup in ({"row_id": "featured12_single_pick"},
                    {"source_key": "single_pick"},
                    {"name": "Single Pick (Anchor)"},
                    {"id": "single_pick"},
                    {"key": "Single_Pick"},
                    {"category": "featured12:single_pick"}):
            second = dict(dup, status="BOOKED", code="TEST08",
                          booking_code="TEST08", legs=[leg()])
            with self.subTest(dup=dup):
                self.assertNotIn("TEST09", render([row(), second]))

    def test_round17_exempt_fields_scanned_padded_lowercase(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("narrative_summary", "probability_label",
                      "motivation_signal", "devig_method",
                      "literal_tier", "sharp_reason"):
            for value in ("xxABC123x", "ABC123xxx", "xxABCDEFx",
                          "ABCDEF united"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for field in ("shareCode", "share_code", "loadUrl", "url",
                      "link", "href", "sportybet_link", "booking_link",
                      "share_url", "booking_url"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(row(**{field: "xxABC123x"})))
        for data_tier in ("ABCDEF united", "united ABCDEF", "xUNITEDx",
                          "xxBOLTONxx", "ABCDEF oracle", "ABCDEF fotmob"):
            with self.subTest(data_tier=data_tier):
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(data_tier=data_tier)])))
        for value in ("abcdefg", "xabcdef", "abcdefx", "xxabcdef"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(family=value)])))
                for field in ("channel", "source"):
                    self.assertNotIn("TEST09", render(row(**{field: value})))

    def test_round18_mixed_title_padded_strict_and_link(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("family", "channel", "source", "narrative_summary",
                      "probability_label", "motivation_signal",
                      "devig_method", "literal_tier", "sharp_reason"):
            for value in ("aBcDeFg", "AbCdEfG", "abcDEFg", "ABCdefg",
                          "xAbcdef", "Abcdefx", "Abcdefg"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for field in ("shareCode", "share_code", "loadUrl", "load_url",
                      "loadURL", "url", "link", "href", "sportybet_link",
                      "sportyBetLink", "sportybetLink", "booking_link",
                      "share_url", "booking_url"):
            for value in ("Abcdefg", "https://x.example/Abcdefg"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(row(**{field: value})))

    def test_round19_honest_narrative_motivation_sharp_serve(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        honest = [
            ("narrative_summary",
             "combined expected goals 2.5; expected goals source "
             "understat; historical repetition 80%; motivation "
             "Not publicly available"),
            ("motivation_signal", "relegation battle"),
            ("motivation_signal", "champions league race"),
            ("sharp_reason", "SHARP_RECORD_MISSING"),
            ("sharp_reason", "SHARP_PROVIDER_NOT_APPROVED"),
        ]
        for field, value in honest:
            with self.subTest(field=field, value=value):
                self.assertIn("TEST09", f.render_featured12_html(
                    {"slips": [row(legs=[leg(**{field: value})])]}))

    def test_round20_split_padded_strict_and_link(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("narrative_summary", "family", "channel", "source",
                      "sharp_reason", "motivation_signal"):
            for value in ("AB-CDEFG", "ABCDE-FG", "ABCD-EFG", "ABC-DEFG",
                          "abc-defg", "Abc-Defg", "ABC.DEFG", "ABC_DEFG",
                          "abc defg", "abcd efg", "abcde fg", "ab cdefg",
                          "ABC-DEFg"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for value in ("https://x.example/ABC-DEFg",
                      "https://x.example/ABC_DEFG"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(
                    row(sportybet_link=value)))

    def test_round21_link_title_six_folded_level_senior(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for value in ("https://x.example/Abcdef",
                      "https://x.example/?shareCode=Xyzabc",
                      "https://x.example/?shareCode=Qwerty",
                      "Abcdef-g", "Abcdef_g", "Abcdef.g",
                      "Abcdéfg", "Ａｂｃｄｅｆｇ", "Abc\u200bdefg"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(link=value)))
        for level in ("Senior", "senior", "Junior", "junior"):
            with self.subTest(level=level):
                self.assertIn("TEST09", render(row(legs=[leg(level=level)])))

    def test_round22_split_exact_link_honest_narrative(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for value in ("ABC-DEF", "ABC/DEF", "ABC.DEF", "ABC_DEF",
                      "ABC DEF", "ABC--DEF", "A-B-C-D-E-F",
                      "https://x.example/ABC-DEF",
                      "https://x.example/?c=ABC-DEF"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(link=value)))
        honest = [
            ("narrative_summary",
             "combined expected goals 2.5; expected goals source "
             "understat; historical repetition 80%; motivation "
             "champions league race"),
            ("narrative_summary",
             "combined expected goals 2.5; expected goals source "
             "understat; historical repetition 80%; motivation title race"),
            ("motivation_signal", "promotion battle"),
            ("motivation_signal", "relegation battles"),
            ("motivation_signal", "survival battle"),
            ("narrative_summary", "historical repetitions 80%"),
            ("sharp_reason", "SHARP_EVENT_MISMATCH"),
            ("sharp_reason", "SHARP_MARKET_MISMATCH"),
            ("sharp_reason", "SHARP_SPECIFIER_MISMATCH"),
            ("sharp_reason", "SHARP_TARGET_MISMATCH"),
            ("sharp_reason", "SHARP_PARTITION_INCOMPLETE"),
            ("sharp_reason", "SHARP_PARTITION_UNDECLARED"),
            ("sharp_reason", "SHARP_INACTIVE"),
            ("sharp_reason", "SHARP_TIMESTAMP_MISSING"),
            ("sharp_reason", "SHARP_KICKOFF_MISSING"),
            ("sharp_reason", "SHARP_KICKOFF_MISMATCH"),
            ("sharp_reason", "SHARP_AFTER_KICKOFF"),
        ]
        for field, value in honest:
            with self.subTest(field=field, value=value):
                self.assertIn("TEST09", render(
                    row(legs=[leg(**{field: value})])))

    def test_round23_padded_outside_home_leg_free_suffix(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("provider", "bookmaker", "fixture", "market",
                      "outcome", "selection", "league", "home", "away"):
            for value in ("ABC-DEFG", "abc defg", "Abc-Defg", "ABC-DEFGH"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for field in ("narrative_summary", "level"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(row(**{field: "ABC-DEFG"})))
        for value in ("ABC-code", "ABC-link", "ABC-empty", "ABC-today",
                      "code-ABCD", "link-ABCD", "ABC-proof", "XYZ-terms",
                      "ABC-race", "ABC-title", "ABC-sharp", "ABC-not"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(
                    legs=[leg(narrative_summary=value)])))
        for value in ("https://x.example/ABC-code",
                      "https://x.example/code-ABC",
                      "https://x.example/ABC-link",
                      "https://x.example/ABC-slip",
                      "https://x.example/share-ABC"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(link=value)))
        for fixture in ("West Ham v Man City",
                        "Aston Villa v Leeds United", "AS Roma v RC Lens",
                        "OG Nice v FC Koln", "Al Ahli v Al Nassr",
                        "PSV Eindhoven v AFC Ajax",
                        "KAA Gent v RSC Anderlecht"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(legs=[leg(fixture=fixture)])))

    def test_round24_padded_date_presentation_positions(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("date", "board_date", "presentation_html",
                      "audit_verdict", "evidence_verdict",
                      "probability_label", "literal_tier", "provider",
                      "bookmaker", "home", "away"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(row(**{field: "ABC-DEFG"})))
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(**{field: "ABC-DEFG"})])))
        for field in ("date", "board_date"):
            with self.subTest(field=field):
                self.assertIn("TEST09", render(row(**{field: "2027-01-01"})))

    def test_round25_sharp_fixture_reasons_split_honest_alias(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for value in ("SHARP_FIXTURE_AMBIGUOUS", "SHARP_FIXTURE_NOT_FOUND"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(
                    row(legs=[leg(sharp_reason=value)])))
        for value in ("https://x.example/title-1",
                      "https://x.example/race-ab",
                      "https://x.example/sharp-1",
                      "https://x.example/event-1",
                      "https://x.example/after-1",
                      "https://x.example/proof-1",
                      "https://x.example/bonus-1",
                      "https://x.example/code-ab",
                      "https://x.example/link-ab",
                      "https://x.example/title-ab12",
                      "https://x.example/event-xy99",
                      "https://x.example/after-zz12"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(link=value)))
        for value in ("title 1", "title-ab12", "sharp abcde",
                      "event xy99", "race ab", "after zz12"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(narrative_summary=value)])))

    def test_round26_nested_padded_three_frag_long_suffix_mls(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for container in ("sharp_record", "arbiter_scores",
                          "goal_verifier", "evidence_audit",
                          "engine_selfcheck"):
            for field in ("date", "board_date", "presentation_html",
                          "home", "away", "provider", "bookmaker"):
                with self.subTest(container=container, field=field):
                    self.assertNotIn("TEST09", render(row(legs=[
                        leg(**{container: {field: "ABC-DEFG"}})])))
        for field in ("date", "board_date", "presentation_html",
                      "home", "away", "provider", "bookmaker"):
            with self.subTest(field=field):
                self.assertNotIn("TEST09", render(
                    row(guidance={field: "ABC-DEFG"})))
        self.assertNotIn("TEST09", render(row(legs=[leg(
            arbiter_scores={"parts": {"date": "ABC-DEFG"}})])))
        self.assertNotIn("TEST09", render(row(legs=[leg(
            engine_selfcheck={"evidence_audit": {"date": "ABC-DEFG"}})])))
        self.assertNotIn("TEST09", render(row(legs=[leg(
            sharp_record={"outcomes": {"Over": {"date": "ABC-DEFG"}}})])))
        self.assertNotIn("TEST09", render(row(legs=[leg(
            sharp_record={"date": "ABC", "board_date": "DEFG"})])))
        for value in ("AB-CD-EFG", "ABC-DE-FG", "AB-CDE-FG",
                      "abc-de-fg", "ABC-qualified", "ABC-featured",
                      "ABC-single", "ABC-steady", "ABC-basket",
                      "ABC-available", "ABC-expected", "ABC-combined",
                      "ABC-motivation", "ABC-publicly",
                      "qualified-ABC", "featured-ABC"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))
        self.assertNotIn("TEST09", render(row(legs=[leg(
            provider="AB", bookmaker="CD", level="EFG")])))
        for fixture in ("Inter Miami v LA Galaxy",
                        "New York City v New York Red Bulls",
                        "San Jose Earthquakes v Portland Timbers",
                        "Real Salt Lake v Colorado Rapids",
                        "Nashville SC v Philadelphia Union"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(
                    row(legs=[leg(fixture=fixture)])))

    def test_round27_long_honest_space_fragment_honest_markets(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field, value in (
                ("narrative_summary", "fixture ab12"),
                ("sharp_reason", "ambiguous xy99"),
                ("arbiter_reason", "fixture 1"),
                ("fixture", "Fixture AB12 v Chelsea"),
                ("market", "Ambiguous XY99"),
                ("reason", "fixture ab12"),
                ("family", "missing ab12"),
                ("source", "provider xy99")):
            with self.subTest(field=field, value=value):
                self.assertNotIn("TEST09", render(
                    row(legs=[leg(**{field: value})])))
        self.assertNotIn("TEST09", render(row(fixture="ab12")))
        self.assertNotIn("TEST09", render(row(ambiguous="xy99")))
        for market, outcome in (("Both Teams To Score", "Yes"),
                                ("Half Time/Full Time", "Home/Home"),
                                ("Win To Nil", "Yes")):
            with self.subTest(market=market):
                self.assertIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=outcome)])))
        for reason in (
                "pool exhausted at 3 lawful legs, never padded",
                "pool exhausted at 12 lawful legs, never padded",
                "live rebind left 3 lawful legs below target 5"):
            with self.subTest(reason=reason):
                self.assertIn("TEST09", render(row(
                    status="SHORT_SHIPPED", shortfall_reason=reason)))

    def test_round28_title_suffix_long_suffix_honest_clubs(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("fixture", "home", "market", "league"):
            for value in ("Abc-Home", "Abc-Away", "Abc-Draw",
                          "Abc-Over", "Abc-Under", "Abc-Clean",
                          "Abc-Goals", "Home-Abcd", "ABC-Code",
                          "ABC-Empty", "ABC-Today", "ABC-Proof",
                          "ABC-Race", "ABC-Title", "ABC-Sharp",
                          "Code-Abcd", "ABC-West", "ABC-Abcdefg",
                          "abc-defghij"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        self.assertNotIn("TEST09", render(
            row(legs=[leg(kickoff="ABC-DEFG")])))
        for fixture in ("Bodo Glimt v Molde", "Young Boys v Basel",
                        "Rapid Wien v Salzburg", "Celta Vigo v Girona",
                        "Celta Vigo v Real Betis", "Brest v Reims",
                        "PAOK v Aris", "Molde v Brann",
                        "Paris FC v Laval", "Jong PSV v Ajax",
                        "Man United v Man City"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(
                    row(legs=[leg(fixture=fixture)])))
        self.assertIn("TEST09", render(
            row(legs=[leg(market="Shots On Target")])))
        self.assertIn("TEST09", render(
            row(legs=[leg(league="Super Lig")])))
        self.assertIn("TEST09", render(row(generation_id="g1")))
        self.assertIn("TEST09", render(
            row(kickoff="2027-01-01T20:00:00+01:00")))

    def test_round29_honest_token_fragment_folded_key_bounds(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for market, outcome in (
                ("Both Teams To Score ab12", "Yes"),
                ("Half Time/Full Time ab12", "Home/Home"),
                ("Win To Nil ab12", "Yes"),
                ("Over 12.34", "Over 12.34")):
            with self.subTest(market=market):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=outcome)])))
        self.assertNotIn("TEST09", render(row(legs=[
            leg(fixture="Arsenal ab12 v Chelsea")])))
        self.assertNotIn("TEST09", render(row(**{"fixturé": "ab12"})))
        self.assertNotIn("TEST09", render(
            row(guidance={"fixture_ab12": 1})))
        for value in ("fixture a", "fixture 1234", "fixture 12.34"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))
        for reason in (
                "pool exhausted at 123456 lawful legs, never padded",
                "live rebind left 123456 lawful legs below target 654321"):
            with self.subTest(reason=reason):
                self.assertNotIn("TEST09", render(row(
                    status="SHORT_SHIPPED", shortfall_reason=reason)))
        self.assertIn("TEST09", render(row(legs=[
            leg(market="Over 10.5", outcome="Over 10.5")])))
        self.assertIn("TEST09", render(row(
            status="SHORT_SHIPPED",
            shortfall_reason="pool exhausted at 123 lawful legs, never padded")))

    def test_round30_separator_pair_generation_shape(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for field in ("fixture", "home", "market", "league"):
            for value in ("Abc/Home", "Abc Home", "AbcHome",
                          "HomeAbcd", "ABC/Code", "ABC Code",
                          "ABCCode", "CodeAbcd", "ABC/Abcdefg",
                          "ABC Abcdefg", "ABCAbcdefg", "abcDefghij",
                          "Abc/Bodo", "Abc Bodo", "AbcBodo",
                          "XYZ Bodo", "XYZBodo", "BodoXYZ",
                          "PaokXYZ", "XYZPaok", "SuperXYZ",
                          "ShotsXYZ", "Bodo 123", "Abc Glimt",
                          "AbcGlimt", "GlimtAbc"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for field in ("home", "league"):
            for value in ("Abc.Home", "ABC.Code", "ABC.Abcdefg",
                          "abc.defghij", "Abc.Bodo", "Bodo.Abc"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(
                        row(legs=[leg(**{field: value})])))
        for value in ("gTEST123", "g1TEST123", "gen-TEST123",
                      "g1-TEST123", "Abc-Home", "TEST123"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(
                    row(generation_id=value)))
                self.assertNotIn("TEST09", render(
                    row(generationId=value)))
        self.assertIn("TEST09", render(row(
            generation_id="2027-01-01-early-222846-5e7e7bff")))

    def test_round31_digit_sequence_lowercase_key_youth(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for market in ("Over 1.234", "Over 12.3", "Over 123.4",
                       "Over 1.23", "Over 0.1234", "Over 1,234",
                       "Over 12,34", "Over 1:234", "Over 1-234",
                       "Over 1/234", "Over 1_234", "Over 1.2345",
                       "Over 1234.5", "Over 10.55",
                       "anytime goalscorer ab12"):
            with self.subTest(market=market):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=market)])))
        self.assertNotIn("TEST09", render(row(legs=[
            leg(fixture="arsenal ab12 v chelsea")])))
        for value in ("fixture 1.234", "fixture and 1.234",
                      "fixture and 12.34"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))
        for patch in ({"fixture": "a"}, {"fixture": "12"},
                      {"fixture": "1234"}, {"fixture": 1234},
                      {"fixturé": "a"}, {"fixturé": "12"},
                      {"fixturé": 1234},
                      {"guidance": {"fixture": "a"}},
                      {"guidance": {"fixture": "12"}},
                      {"guidance": {"fixture": 1234}}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for market in ("Over 10.5", "Over 2.75", "Over 0.5",
                       "Asian Handicap -0.25", "Asian Handicap +1.25",
                       "1st Half Over 0.5", "Corners Over 10.5"):
            with self.subTest(market=market):
                self.assertIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=market)])))
        for fixture in ("Arsenal U15 v Chelsea U15",
                        "Arsenal U16 v Chelsea U16",
                        "Arsenal U17 v Chelsea U17",
                        "Arsenal U22 v Chelsea U22",
                        "Arsenal U24 v Chelsea U24",
                        "Bayer 04 Leverkusen v Borussia Dortmund",
                        "Schalke 04 v Hannover 96"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(legs=[
                    leg(fixture=fixture)])))
        for value in ("win probability 62.5 percent",
                      "win probability 62.50 percent",
                      "stepped to 1.19 today", "odds 1.40 today"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))

    def test_round32_honest_clubs_leagues_markets_generation(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for fixture in (
                "Al-Ahli v Al-Nassr", "Al-Hilal v Al-Ittihad",
                "Al-Sadd v Al-Duhail", "Al-Fayha v Al-Okhdood",
                "Sint-Truiden v Genk", "Lausanne-Sport v Servette",
                "Torpedo-BelAZ Zhodino v Dinamo Minsk",
                "Araz-Naxcivan v Qarabag",
                "Weston-super-Mare v Bath City",
                "FC St Pauli v Hamburger SV", "Casa Pia v Rio Ave",
                "Sao Paulo v Corinthians", "Boca Juniors v River Plate",
                "Cork City v Derry City", "Remo Stars v Shooting Stars",
                "Raja Casablanca v Wydad Casablanca", "LA Galaxy v LAFC",
                "Chicago Fire v Columbus Crew",
                "Perth Glory v Adelaide United",
                "Mohun Bagan v East Bengal",
                "The New Saints v Connah's Quay Nomads",
                "HJK Helsinki v KuPS Kuopio", "FCSB v CFR Cluj"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(legs=[
                    leg(fixture=fixture)])))
        for league in ("UEFA Champions League", "CAF Champions League",
                       "AFC Champions League Elite", "Saudi Pro League",
                       "Qatar Stars League", "UAE Pro League",
                       "League One", "J1 League", "A-League Men",
                       "UEFA Europa League", "Premier League"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(legs=[
                    leg(league=league)])))
        for market in ("Goal Range 2-3", "Odd/Even",
                       "Throw-ins Over 30.5", "Fouls Over 20.5",
                       "Goal Kicks Over 12.5", "Offsides Over 2.5"):
            with self.subTest(market=market):
                self.assertIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=market)])))
        narrative = ("combined expected goals 2.85; expected goals "
                     "source fotmob; historical repetition 62%; "
                     "motivation Not publicly available")
        self.assertIn("TEST09", render(row(legs=[
            leg(narrative_summary=narrative)])))
        for kickoff in ("2027-01-01T20:00:00.123Z",
                        "2027-01-01T20:00:00.123456+01:00"):
            with self.subTest(kickoff=kickoff):
                self.assertIn("TEST09", render(row(legs=[
                    leg(kickoff=kickoff)])))
                self.assertIn("TEST09", render(row(kickoff=kickoff)))
        for value in ("g1", "2027-01-01-early-222846-5e7e7bff",
                      "gen-20270101-0500"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(generation_id=value)))
        for field in ("fixture", "home", "market", "league"):
            for value in ("Xyzabc-Home", "Home-Xyzabc", "Xyzabc Home"):
                with self.subTest(field=field, value=value):
                    self.assertNotIn("TEST09", render(row(legs=[
                        leg(**{field: value})])))
        for value in ("ABC-DEFG", "ABC DEFG", "ABC.DEFG", "Xyzabc-Home"):
            with self.subTest(value=value):
                self.assertNotIn("TEST09", render(row(
                    generation_id=value)))
                self.assertNotIn("TEST09", render(row(
                    generationId=value)))

    def test_round33_separator_fragment_known_nested_keys(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for market in ("Over 12+34", "Over 12=34", "Over 1+234",
                       "Over 12..34", "Over 12--34", "Over 12 . 34",
                       "Over 12 - 34", "Over 1234-56", "1st ab12",
                       "U21 ab12", "1X2 ab12", "1X ab12",
                       "Over 1.5 ab12", "a b12", "ab 123"):
            with self.subTest(market=market):
                self.assertNotIn("TEST09", render(row(legs=[
                    leg(market=market, outcome=market)])))
        for patch in (
                {"legs": [leg(fixture="Arsenal 12+34 v Chelsea")]},
                {"legs": [leg(narrative_summary="12 and 34")]},
                {"legs": [leg(reason="12 and 34")]},
                {"legs": [leg(home="Arsenal 12", away="Chelsea 34")]},
                {"legs": [leg(specifier="12", outcome="Over 34")]},
                {"legs": [leg(family="12", level="34")]},
                {"legs": [leg(fixture="Arsenal a b12 v Chelsea")]},
                {"legs": [leg(family="ab12")]},
                {"legs": [leg(level="ab12")]},
                {"legs": [leg(provider="ab12")]},
                {"family": "a"}, {"family": "ab12"}, {"family": 1234},
                {"market": "ab12"}, {"home": "ab12"}, {"home": 1234},
                {"source": "ab12"}, {"channel": "a"},
                {"fixture_code": "a"}, {"fixture-code": "a"},
                {"identity_code": "a"}, {"fixture_": "ab12"},
                {"_fixture": "12"},
                {"guidance": {"market": "a"}},
                {"guidance": {"market": "ab12"}},
                {"guidance": {"fixture": {"y": "ab12"}}},
                {"legs": [leg(sharp_record={"market": "a"})]},
                {"legs": [leg(sharp_record={"x": "ab12"})]},
                {"legs": [leg(oracle_pick={"fixture": "a"})]},
                {"legs": [leg(arbiter_scores={"x": "ab12"})]},
                {"href": "https://evil.example/ab12"},
                {"url": "https://evil.example/12.34"}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for value in ("win probability 62.55 percent",
                      "probability 99.99 percent",
                      "date 01/01/2027 today", "season 2026-27 form",
                      "season 2026/27 form", "season 26/27 form",
                      "range 1.5-2.5 today",
                      "odds range 1.50-1.80 today", "form 3/5 wins"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))
        self.assertIn("TEST09", render(row(legs=[
            leg(fixture="Schalke 04 v Hannover 96")])))
        self.assertIn("TEST09", render(row(legs=[
            leg(fixture="B36 Torshavn v HB Torshavn")])))
        self.assertIn("TEST09", render(row(legs=[
            leg(market="Corners Over 12", outcome="Over 12",
                specifier="12")])))

    def test_round34_compound_list_ordinal_youth_dates_time(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"guidance": {"probability_summary": ["f"]}},
                {"guidance": {"probability_summary": [12]}},
                {"guidance": {"summary_probability": ["12"]}},
                {"legs": [leg(market="Over 12th goals",
                              outcome="Over 12th goals")]},
                {"legs": [leg(market="12th", outcome="12th")]},
                {"legs": [leg(fixture="Arsenal 12th v Chelsea")]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for patch in (
                {"legs": [leg(
                    fixture="Arsenal Under-13 v Chelsea Under-13")]},
                {"legs": [leg(league="Under-13 Premier League")]},
                {"legs": [leg(narrative_summary=
                              "dates 2027-01-01 to 2027-01-02")]},
                {"legs": [leg(fixture="Arsenal v Chelsea 20:45")]},
                {"legs": [leg(league="Kickoff 20:45")]},
                {"legs": [leg(market="1st Half Over 0.5",
                              outcome="Over 0.5")]}):
            with self.subTest(patch=patch):
                self.assertIn("TEST09", render(row(**patch)))

    def test_round35_digit_scripts_boolean_link_clubs_fair(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"legs": [leg(market="Over \u0661\u0662+\u0663\u0664",
                              outcome="Over \u0661\u0662+\u0663\u0664")]},
                {"family": True}, {"family": False}, {"home": True},
                {"channel": True}, {"guidance": {"x": True}},
                {"legs": [leg(family=True)]},
                {"url": "12/34"}, {"url": "ab/12"}, {"url": "a/b"},
                {"href": "12/34"}, {"link": "12/34"}, {"url": 1234}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for patch in (
                {"legs": [leg(fixture="Sporting CP v SL Benfica")]},
                {"legs": [leg(fixture="FC Porto v SL Benfica")]},
                {"legs": [leg(narrative_summary="fair value today")]},
                {"legs": [leg(narrative_summary="odds 1.85 fair value")]},
                {"legs": [leg(is_senior=True, thin_data=False)]}):
            with self.subTest(patch=patch):
                self.assertIn("TEST09", render(row(**patch)))

    def test_round36_alias_specifier_duplicate_honest_prose(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"bookingCode": "ab12"}, {"bookingCode": "a"},
                {"bookingCode": "1234"}, {"bookingCode": 1234},
                {"legs": [leg(specifier="ab", outcome="Over 12")]},
                {"legs": [leg(specifier="over", outcome="Over 12")]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        slot = {"key": "slot12_pending_category",
                "name": "Featured Slot 12",
                "row_id": "featured12_slot12_pending_category",
                "section": "featured12", "slot": 12,
                "source_key": "slot12_pending_category",
                "type": "named_exception", "status": "BOOKED",
                "booking_code": "TEST09", "legs": []}
        self.assertNotIn("TEST09", f.render_featured12_html(
            {"slips": [row(), slot]}))
        for value in ("season 2026-2027 form",
                      "date 2027/01/01 today",
                      "date 01-01-2027 today",
                      "range 1.5 - 2.5 today",
                      "form W3 D1 L1 today",
                      "form 3 wins from 5 today",
                      "clean sheets 3/5 today",
                      "probability 0.625 today",
                      "expected goals 1.25 against 0.85 today"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))

    def test_round37_honest_builder_and_neighbours(self):
        sys.path.insert(0, os.path.dirname(__file__))
        import test_featured12_prd_20261229 as prd
        board = f.build_featured12([prd.leg3(i) for i in range(10)],
                                   prd.NOW)
        consensus = board["slips"][5]
        self.assertEqual(consensus["key"], "consensus_8")
        self.assertFalse(f._is_feeling_lucky(consensus))
        booked = f.book_featured12(
            board, lambda leg: {"odds": leg["bookie_odds"]},
            lambda chunk: "TEST09", now=prd.NOW)
        self.assertEqual(booked["slips"][5]["booking_code"], "TEST09")

        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"legs": [leg(fixture="Arsenal \U0001e951\U0001e952 v Chelsea")]},
                {"guidance": {"x": [True]}},
                {"guidance": {"probability_summary": [True]}},
                {"generation_id": True},
                {"guidance": {"probability_summary": [["f"]]}},
                {"guidance": {"probability_summary": [[12]]}},
                {"url": "https://sportybet.com/ab/12"},
                {"generation_id": "gen-ab12"},
                {"generation_id": "2027-ab12"},
                {"generation_id": "early-ab12"},
                {"legs": [leg(market="Over 0th goals")]},
                {"legs": [leg(event_id="ab12")]},
                {"legs": [leg(model_prob="ab12")]},
                {"legs": [leg(odds="ab12")]},
                {"legs_count": True},
                {"legs": [leg(bookie_odds=True)]},
                {"legs": [leg(), "ab12"]},
                {"legs": [leg(), None]},
                {"legs": [leg(), ["ab12"]]},
                {"section": "featured12 "},
                {"section": " featured12"}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for fixture in ("GD Estoril v CD Nacional",
                        "UD Leiria v CF Os Belenenses",
                        "SK Rapid Wien v FK Austria Wien",
                        "GNK Dinamo Zagreb v HNK Hajduk Split",
                        "NK Maribor v NK Olimpija",
                        "Malmo FF v IF Elfsborg",
                        "BK Hacken v IFK Goteborg",
                        "Rosenborg BK v Viking FK",
                        "FK Bodo/Glimt v Tromso IL",
                        "Lillestrom SK v Valerenga",
                        "SK Slovan Bratislava v MSK Zilina",
                        "AEK Athens v PAOK",
                        "Arsenal v Chelsea 9:05"):
            with self.subTest(fixture=fixture):
                self.assertIn("TEST09", render(row(
                    legs=[leg(fixture=fixture)])))
        for league in ("EFL Championship", "EFL Cup", "Copa del Rey",
                       "DFB Pokal", "Kickoff 9:05"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        for value in ("fair price and closing line value",
                      "break even at 55 percent",
                      "implied probability 55 percent",
                      "expected value is positive",
                      "sharp money today",
                      "closing line value is positive",
                      "dates 2027/01/01 to 2027/01/02",
                      "kickoff 1 Jan 2027",
                      "kickoff January 1 2027",
                      "form is strong at home",
                      "both teams score often",
                      "won 3-1 today"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))

    def test_round38_specifier_shapes_and_prose(self):
        import datetime
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in ({"legs": [leg(specifier=12)]},
                      {"legs": [leg(specifier="total=123456")]},
                      {"legs": [leg(specifier="hcp=123456")]},
                      {"legs": [leg(specifier="total=12345")]},
                      {"legs": [leg(specifier=True)]},
                      {"family": datetime.datetime(2027, 1, 1)}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for specifier, outcome in (("total=1.5", "Over 1.5"),
                                   ("hcp=-0.25", "Home -0.25"),
                                   ("hcp=0:1", "Home -1"),
                                   ("hcp=1:0", "Away -1"),
                                   ("total=2.50", "Over 2.5")):
            with self.subTest(specifier=specifier):
                self.assertIn("TEST09", render(row(legs=[
                    leg(specifier=specifier, outcome=outcome)])))
        for value in ("season 2026/2027 form",
                      "clean sheets 3 from 5 today",
                      "form WWDLW today",
                      "clean sheets in 4 of last 5 today",
                      "date 1 January 2027 today",
                      "form 3 wins, 1 draw, 1 loss today",
                      "form W W D L W today",
                      "date January 1, 2027 today",
                      "clean sheets in last 5 today",
                      "form 3 wins 1 draw 1 loss today",
                      "clean sheet rate 60 percent today"):
            with self.subTest(value=value):
                self.assertIn("TEST09", render(row(legs=[
                    leg(narrative_summary=value)])))

    def test_round39_generation_pair_filler(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"generation_id": "xyz-123"},
                {"generation_id": "123-xyz"},
                {"generation_id": "123-abc"},
                {"generation_id": "12-xyz"},
                {"generation_id": "1234-xyz"},
                {"generation_id": "123-xy"},
                {"generation_id": "123_xyz"},
                {"generation_id": "123.xyz"},
                {"generation_id": "xyz-v-123"},
                {"generation_id": "xyz-x-123"},
                {"generation_id": "123-v-xyz"},
                {"generation_id": "123-vs-xyz"},
                {"generation_id": "xyz-versus-123"},
                {"legs": [leg(fixture="Abc v Home")]},
                {"legs": [leg(fixture="XYZ v Bodo")]},
                {"legs": [leg(fixture="Abc v Chelsea")]},
                {"legs": [leg(reason="Abc Home")]},
                {"legs": [leg(sharp_record={
                    "outcomes": {"Abc Home": 1.8}})]},
                {"legs": [leg(sharp_record={
                    "declared_partition": ["Abc Home"]})]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for generation in (
                "g1", "2027-01-01-early-222846-5e7e7bff",
                "550E8400-E29B-41D4-A716-446655440000",
                "01ARZ3NDEKTSV4RRFFQ69G5FAV"):
            with self.subTest(generation=generation):
                self.assertIn("TEST09", render(row(
                    generation_id=generation)))
        self.assertIn("TEST09", render(row(legs=[
            leg(fixture="St Louis City SC v DC United")])))
        self.assertIn("TEST09", render(row(legs=[
            leg(outcome="GG Yes")])))

    def test_round40_league_digits_cross_segment_identity(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea", "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick", "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for league in ("L10", "L11", "L99", "L100", "League 10",
                       "Division 10", "Group 10", "Round 10", "U10",
                       "A10"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        for patch in (
                {"legs": [leg(fixture="Whats v Chelsea"),
                          leg(fixture="App v Chelsea")]},
                {"legs": [leg(fixture="Slot v Chelsea"),
                          leg(fixture="Twelve v Chelsea")]},
                {"legs": [leg(fixture="Twelve v Chelsea"),
                          leg(fixture="Slot v Chelsea")]},
                {"legs": [leg(league="Named"), leg(league="Exception")]},
                {"legs": [leg(league="External"),
                          leg(league="Dispatch")]},
                {"shortfall_reason": "exception today",
                 "legs": [leg(fixture="Named v Chelsea")]},
                {"shortfall_reason": "what today",
                 "legs": [leg(fixture="Sapp v Chelsea")]},
                {"legs": [leg(narrative_summary="exception today"),
                          leg(fixture="Named v Chelsea")]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))

    def test_round41_cross_row_identity_fragments(self):
        def leg(fixture):
            return {"fixture": fixture, "market": "Over 1.5",
                    "outcome": "Over 1.5", "bookie_odds": 1.8}

        def row(key, name, slot, code, fixture):
            return {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key,
                    "type": "single" if key == "single_pick"
                    else "accumulator",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg(fixture)]}

        for first, second in (("Whats", "App"), ("Slot", "Twelve"),
                              ("Named", "Exception"),
                              ("External", "Dispatch"),
                              ("Feeling", "Lucky"),
                              ("App", "Whats")):
            with self.subTest(first=first, second=second):
                html = f.render_featured12_html({"slips": [
                    row("single_pick", "Single Pick (Anchor)", 1,
                        "TEST09", first + " v Chelsea"),
                    row("double_pick", "Double Pick", 4,
                        "TEST66", second + " v Chelsea")]})
                self.assertNotIn("TEST09", html)
                self.assertNotIn("TEST66", html)
        html = f.render_featured12_html({"slips": [
            row("single_pick", "Single Pick (Anchor)", 1,
                "TEST09", "Arsenal v Chelsea"),
            {"key": "slot12_pending_category",
             "name": "Featured Slot 12",
             "row_id": "featured12_slot12_pending_category",
             "section": "featured12", "slot": 12,
             "source_key": "slot12_pending_category",
             "type": "named_exception",
             "status": "NAMED_EXCEPTION", "legs": []}]})
        self.assertIn("TEST09", html)

    def test_round42_honest_builder_and_fragment_gaps(self):
        import os, sys
        sys.path.insert(0, os.path.dirname(__file__))
        import test_featured12_prd_20261229 as prd
        board = f.build_featured12(
            [prd.leg3(i, league="L%d" % (10 + i)) for i in range(20)],
            prd.NOW)
        codes = iter(["TEST%02d" % i for i in range(20)])
        calls = []
        booked = f.book_featured12(
            board, lambda leg: {"odds": leg["bookie_odds"]},
            lambda chunk: calls.append(len(chunk)) or next(codes),
            now=prd.NOW)
        by_key = {s["key"]: s for s in booked["slips"]}
        self.assertIn(5, calls)
        self.assertIn(8, calls)
        for key in ("steady_5", "consensus_8"):
            self.assertTrue(by_key[key]["booking_code"], key)
            self.assertIn(by_key[key]["booking_code"],
                          booked["presentation_html"])

        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"legs": [leg(fixture="Whats v Chelsea"),
                          leg(fixture="Named v Chelsea"),
                          leg(fixture="App v Chelsea")]},
                {"legs": [leg(fixture="Whats v Chelsea"),
                          leg(league="Slot"),
                          leg(fixture="App v Chelsea")]},
                {"legs": [leg(fixture="Feel v Chelsea"),
                          leg(fixture="Lucky v Chelsea")]},
                {"legs": [leg(fixture="Whats v Chelsea"),
                          leg(fixture="Ap v Chelsea")]},
                {"legs": [leg(league="External"),
                          leg(league="Dispatc")]},
                {"legs": [leg(league="League 1000")]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for league in ("Tier 10", "Level 10", "League-10",
                       "League 100"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))

    def test_round43_finer_splits_and_generation_fillers(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for patch in (
                {"legs": [leg(fixture="Feel v Chelsea"),
                          leg(fixture="Inglucky v Chelsea")]},
                {"legs": [leg(fixture="Feelingluck v Chelsea"),
                          leg(fixture="Y v Chelsea")]},
                {"legs": [leg(fixture="Slo v Chelsea"),
                          leg(fixture="Ttwelve v Chelsea")]},
                {"legs": [leg(fixture="Namedexcep v Chelsea"),
                          leg(fixture="Tion v Chelsea")]},
                {"legs": [leg(fixture="Externaldis v Chelsea"),
                          leg(fixture="Patch v Chelsea")]},
                {"legs": [leg(fixture="Whaats v Chelsea"),
                          leg(fixture="App v Chelsea")]},
                {"legs": [leg(fixture="Whats v Chelsea"),
                          leg(fixture="Appp v Chelsea")]},
                {"legs": [leg(sharp_record={
                    "outcomes": {"Whats": 1.8}}),
                          leg(sharp_record={
                    "outcomes": {"App": 1.8}})]},
                {"generation_id": "xyz-gen-123"},
                {"generation_id": "xyz-early-123"},
                {"generation_id": "xyz-main-123"},
                {"generation_id": "xyz-board-123"},
                {"generation_id": "123-gen-xyz"},
                {"generation_id": "xyz-a-123"},
                {"generation_id": "xyz-1-123"}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        for generation in ("g1", "gen-20270101-0500",
                           "20270101-0500"):
            with self.subTest(generation=generation):
                self.assertIn("TEST09", render(row(
                    generation_id=generation)))

    def test_round44_honest_league_abbreviations(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for league in (
                "MLS", "USA MLS", "NWSL", "USL", "USL Championship",
                "USL League One", "EPL", "NPFL", "Nigeria NPFL",
                "NPFL U19", "FA Cup", "FA WSL", "WSL", "SPL", "SPFL",
                "NNL", "NLO", "GPL", "PSL", "SA PSL", "ISL", "CSL",
                "CPL", "CONCACAF Champions Cup",
                "CONMEBOL Copa Libertadores", "Liga MX", "LaLiga2",
                "K-League", "J-League", "A-League",
                "LOI Premier Division", "EURO 2028", "AFCON",
                "WAFCON", "CHAN", "UCL", "UEL", "UECL", "UYL",
                "UWCL", "KPL", "TPL", "ZPL", "BPL", "MFL", "VPL",
                "NPL", "QSL", "MSL", "PFL", "NIFL", "COSAFA Cup",
                "CECAFA Cup", "AFF Championship", "SAFC Championship",
                "OFC Nations Cup", "FIFA World Cup", "MLS Next Pro",
                "NWSL Challenge Cup", "LigaMX", "I-League",
                "S-League", "KNVB Beker", "DFB Pokal",
                "UEFA Youth League", "EFL Championship"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        for patch in (
                {"legs": [leg(league="XYZ")]},
                {"legs": [leg(league="XYZ Cup")]},
                {"legs": [leg(league="MLS XYZ")]},
                {"legs": [leg(league="XYZ MLS")]},
                {"legs": [leg(league="Abc Cup")]},
                {"legs": [leg(league="MLS 123")]},
                {"legs": [leg(league="Whats App")]},
                {"legs": [leg(league="Named Exception")]},
                {"legs": [leg(league="MLS")], "note": "123"}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))

    def test_round45_short_splits_repeats_keys_generation(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        def pair(a, b):
            return {"legs": [leg(fixture=a + " v Chelsea"),
                             leg(fixture=b + " v Chelsea")]}

        for patch in (
                pair("F", "Eelinglucky"), pair("Fe", "Elinglucky"),
                pair("Na", "Medexception"),
                pair("Namedexcepti", "On"),
                pair("Ex", "Ternaldispatch"),
                pair("Sl", "Otttwelve"),
                pair("Whaaaats", "App"), pair("Whaaats", "App"),
                pair("Whats", "Apppp"), pair("Slooot", "Twelve"),
                pair("Slot", "Tweeelve"), pair("Whaaatss", "App"),
                pair("Named", "Exceptiooon"),
                {"legs": [leg(fixture="Fe v Chelsea"),
                          leg(fixture="Eling v Chelsea"),
                          leg(fixture="Lucky v Chelsea")]},
                {"legs": [leg(fixture="Sl v Chelsea"),
                          leg(fixture="Ott v Chelsea"),
                          leg(fixture="Twelve v Chelsea")]},
                {"legs": [leg(sharp_odds={"Feel": 1.8}),
                          leg(sharp_odds={"Inglucky": 1.8})]},
                {"legs": [leg(sharp_market_odds={"Whats": 1.8}),
                          leg(sharp_market_odds={"App": 1.8})]},
                {"generation_id": "xyz-g1-123"},
                {"generation_id": "123-g1-xyz"},
                {"generation_id": "xyz-g1-1234"}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        # Cross-row short split refuses both codes.
        other = row(key="double_pick", name="Double Pick",
                    row_id="featured12_double_pick", slot=4,
                    source_key="double_pick", type="accumulator",
                    booking_code="TEST66",
                    legs=[leg(fixture="Elinglucky v Chelsea")])
        html = f.render_featured12_html({"slips": [
            row(legs=[leg(fixture="Fe v Chelsea")]), other]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)
        # Honest controls keep serving.
        self.assertIn("TEST09", render(row(
            legs=[leg(league="MLS",
                      sharp_odds={"Over 1.5": 1.8, "Other": 2.1})],
            generation_id="g1")))
        self.assertIn("TEST09", render(row(
            legs=[leg(fixture="SL Benfica v Sporting CP",
                      league="FA Cup",
                      market="Shots on Target",
                      outcome="Over 1.5")])))

    def test_round46_country_code_leagues_single_letter_hole(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for league in (
                "ENG Premier League", "ESP LaLiga", "GER Bundesliga",
                "ITA Serie A", "FRA Ligue 1", "NED Eredivisie",
                "POR Primeira Liga", "SCO Premiership", "NGA NPFL",
                "RSA PSL", "BRA Serie A", "ARG Primera Division",
                "MEX Liga MX", "KOR K League 1", "AUS A-League Men",
                "CAN CPL", "TUR Super Lig", "CRO HNL",
                "POL Ekstraklasa", "AUT Bundesliga", "BEL Pro League",
                "DEN Superliga", "NOR Eliteserien", "SWE Allsvenskan",
                "FIN Veikkausliiga", "IRL Premier Division",
                "WAL Cymru Premier", "NIR Premiership", "LaLiga",
                "LaLiga EA Sports", "LaLiga Hypermotion", "LALIGA",
                "Spain LaLiga", "Sky Bet Championship",
                "Sky Bet League One", "Sky Bet League Two", "MTN8",
                "WSL2", "HNL", "1. HNL", "RPL", "UPL", "NB I",
                "NB1", "FKF Premier League",
                "Kenya FKF Premier League", "ZPSL", "Copa do Brasil",
                "DR Congo Linafoot", "DR Congo Ligue 1",
                "OBOS-ligaen", "SSE Airtricity League", "USA MLS",
                "FA WSL", "MTN FA Cup", "UEFA UCL", "CAF AFCON"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        for patch in (
                {"legs": [leg(league="W H A T S"),
                          leg(league="A P P")]},
                {"legs": [leg(league="W H A T"),
                          leg(league="S A P P")]},
                {"legs": [leg(league="F E E L"),
                          leg(league="I N G L U C K Y")]},
                {"legs": [leg(league="S L O T T W"),
                          leg(league="E L V E")]},
                {"legs": [leg(league="N A M E D E X C"),
                          leg(league="E P T I O N")]},
                {"legs": [leg(league="E X T E R N A L"),
                          leg(league="D I S P A T C H")]},
                {"legs": [leg(league="T E S T 0 9")]},
                {"legs": [leg(league="NG GH KE")]},
                {"legs": [leg(league="MLS EPL")]},
                {"legs": [leg(league="NG GH"), leg(league="KE")]},
                {"legs": [leg(league="T E S"),
                          leg(league="T 0 9")]},
                {"legs": [leg(league="S H A R E"),
                          leg(league="C O D E")]},
                {"legs": [leg(league="S P O R T Y"),
                          leg(league="B E T")]},
                {"legs": [leg(league="G E N 1 2 3")]},
                {"legs": [leg(league="ENG")]},
                {"legs": [leg(league="ENG ESP GER")]},
                {"legs": [leg(league="XYZ Cup")]},
                {"legs": [leg(league="ENG XYZ")]}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        other = row(key="double_pick", name="Double Pick",
                    row_id="featured12_double_pick", slot=4,
                    source_key="double_pick", type="accumulator",
                    booking_code="TEST66",
                    legs=[leg(league="A P P")])
        html = f.render_featured12_html({"slips": [
            row(legs=[leg(league="W H A T S")]), other]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)

    def test_round47_many_piece_splits_and_de_names(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        def pieces(*words):
            return {"legs": [leg(fixture=w + " v Chelsea")
                             for w in words]}

        filler = " ".join(["value"] * 11)
        six = " ".join(x + " " + filler
                       for x in ("fe", "el", "in", "gl", "uc")).strip() \
            + " ky"
        for patch in (
                pieces("Fe", "El", "I", "Nglucky"),
                pieces("Fee", "L", "I", "Nglucky"),
                pieces("Na", "Med", "Ex", "Ception"),
                pieces("Sl", "Ott", "We", "Lve"),
                pieces("Fe", "El", "In", "Gl", "Uc", "Ky"),
                pieces("Wh", "At", "Sa", "Pp"),
                pieces("Ex", "Te", "Rn", "Al", "Di", "Sp", "At", "Ch"),
                {"generation_id": six}):
            with self.subTest(patch=patch):
                self.assertNotIn("TEST09", render(row(**patch)))
        # Cross-row four-way split refuses every row.
        rows = []
        for key, name, slot, code, word in (
                ("single_pick", "Single Pick (Anchor)", 1,
                 "TEST09", "Fe"),
                ("double_pick", "Double Pick", 4, "TEST66", "El"),
                ("steady_5", "Steady 5", 5, "TEST55", "I"),
                ("value_six", "Value Six (EV+)", 7, "TEST77",
                 "Nglucky")):
            rows.append(row(
                key=key, name=name, row_id="featured12_" + key,
                slot=slot, source_key=key,
                type="single" if key == "single_pick"
                else "accumulator", booking_code=code,
                legs=[leg(fixture=word + " v Chelsea")]))
        html = f.render_featured12_html({"slips": rows})
        for code in ("TEST09", "TEST66", "TEST55", "TEST77"):
            self.assertNotIn(code, html)
        for patch in (
                {"legs": [leg(fixture="Arsenal de Madrid v Chelsea")]},
                {"legs": [leg(fixture="Real de Madrid v Chelsea")]},
                {"legs": [leg(
                    fixture="Deportivo de La Coruna v Chelsea")]},
                {"legs": [leg(market="Copa de Rey")]},
                {"legs": [leg(fixture="Elche v El Paso",
                              league="ENG Premier League",
                              market="Shots on Target")]}):
            with self.subTest(patch=patch):
                self.assertIn("TEST09", render(row(**patch)))

    def test_round48_league_joins_and_honest_names(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def render(r):
            return f.render_featured12_html({"slips": [r]})

        for league in (
                "NWFL", "NWFL Premiership", "NWFL Championship",
                "NWFL Nationwide League", "SWPL", "SWPL 2", "SWPL1",
                "FA WNL", "WNL Premier Division", "Liga BPI",
                "MLS NEXT", "JD Cymru Premier", "JD Cymru North",
                "JD Cymru South", "JD Welsh Cup", "PKO BP Ekstraklasa",
                "OTP Bank Liga", "Ligue 2 BKT", "Serie BKT",
                "ABC Motsepe League", "SuperSport HNL", "VBET UPL",
                "FNB Premiership", "Nathaniel MG Cup", "FAW Welsh Cup",
                "Taça da Liga", "ÖFB-Cup", "ÖFB Cup",
                "ÖFB Jugendliga", "FNL", "Liga II", "Liga III",
                "League1 Ontario", "League1 BC", "League1 Alberta",
                "NPL NSW", "NM Cup", "NM Cupen",
                "Première ligue de soccer du Québec",
                "Primera División de El Salvador",
                "ENG Premier League 2026/27",
                "FRA Ligue 1 McDonald's", "WAL JD Cymru Premier",
                "ENG Premier League", "NGA NPFL", "USA MLS",
                "FA WSL", "UEFA UCL", "MTN FA Cup", "LaLiga EA Sports"):
            with self.subTest(league=league):
                self.assertIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        for league in (
                "eng esp ger League", "Eng Esp Ger League",
                "ENG esp GER League", "mls epl npfl League",
                "ng gh ke League", "ENG ESP League", "mls epl League",
                "SKY EA League", "MLS1 EPL2",
                "MLS1 EPL2 NPFL3 League", "WSL2 MTN8 NB1 League",
                "SKY1 EA2 WC3 League", "sky ea wc League",
                "obos sse sky League", "FA EPL", "UEFA MLS",
                "CAF WSL", "FIFA NPFL", "NGA EPL", "ENG MLS",
                "USA EPL", "Share Code League", "Sporty Bet League",
                "T1 E2 S3 T4 League", "WhatsApp League", "WhatsApp",
                "FeelingLucky League", "MLS EPL Cup",
                "ENG ESP Premier League"):
            with self.subTest(league=league):
                self.assertNotIn("TEST09", render(row(
                    legs=[leg(league=league)])))
        # Cross-row abbreviation join refuses both codes.
        other = row(key="double_pick", name="Double Pick",
                    row_id="featured12_double_pick", slot=4,
                    source_key="double_pick", type="accumulator",
                    booking_code="TEST66",
                    legs=[leg(league="GER FRA League")])
        html = f.render_featured12_html({"slips": [
            row(legs=[leg(league="ENG ESP League")]), other]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)

    def test_round49_reversed_split_caps_club_abbreviations(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(key="single_pick", name="Single Pick (Anchor)",
                slot=1, code="TEST09", **over):
            base = {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key,
                    "type": "single" if key == "single_pick"
                    else "accumulator",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base

        # Reversed many-piece split across rows refuses both.
        html = f.render_featured12_html({"slips": [
            row(narrative_summary="cky lu"),
            row("double_pick", "Double Pick", 4, "TEST66",
                narrative_summary="ing el fe")]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)
        # Fragment caps refuse over-cap rows before pair claims.
        html = f.render_featured12_html({"slips": [
            row(generation_id=" ".join(["el"] * 201))]})
        self.assertNotIn("TEST09", html)
        rows = []
        keys = [("single_pick", "Single Pick (Anchor)", 1, "TEST09"),
                ("double_pick", "Double Pick", 4, "TEST66"),
                ("steady_5", "Steady 5", 5, "TEST55"),
                ("value_six", "Value Six (EV+)", 7, "TEST77")]
        for i in range(12):
            key, name, slot, code = keys[i % len(keys)]
            rows.append(row(key, name, slot, code,
                            generation_id=" ".join(["el"] * 167)))
        html = f.render_featured12_html({"slips": rows})
        for code in ("TEST09", "TEST66", "TEST55", "TEST77"):
            self.assertNotIn(code, html)
        # Honest club abbreviations serve.
        for fixture, league in (
                ("De Graafschap v ADO Den Haag", "NED Eerste Divisie"),
                ("El Nacional v LDU Quito", "ECU Liga Pro"),
                ("Ulsan HD v Jeonbuk Hyundai", "KOR K League 1"),
                ("Crvena Zvezda v Partizan", "SRB SuperLiga")):
            with self.subTest(fixture=fixture, league=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(fixture=fixture, league=league)])]})
                self.assertIn("TEST09", html)

    def test_round50_sharecode_invisible_honest_leagues(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(key="single_pick", name="Single Pick (Anchor)",
                slot=1, code="TEST09", **over):
            base = {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key,
                    "type": "single" if key == "single_pick"
                    else "accumulator",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base

        for league in ['RSA Betway Premiership', 'RSA MTN8', 'GHA BetPawa Premier League', 'ZAM MTN Super League', 'TAN NBC Premier League', 'UGA StarTimes Uganda Premier League', 'POL PKO BP Ekstraklasa', 'SWE OBOS Damallsvenskan', 'ITA Serie A eBay', 'ALG Ligue 1', 'ALG Ligue Professionnelle 1', 'AGO Girabola', 'JPN J1 League', 'JPN J2 League', 'JPN J1', 'JPN WE League', 'KOR WK League', 'ECU LigaPro', 'PAN LPF', 'DOM LDF', 'TRI TT Premier Football League', 'SCO FA Cup', 'Serie A 2025-2026', 'Bundesliga 2025/2026', 'Premier League 2025-2026', 'LaLiga 2025-2026', '2025-2026 Premier League', 'Türkiye Kupası', 'Ziraat Türkiye Kupası', 'RSA ABC Motsepe League']:
            with self.subTest(honest=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(league=league)])]})
                self.assertIn("TEST09", html)
        for league in ['ENG\u200bESP League', 'ENG\u200cESP League', 'ENG\u200dESP League', 'ENG\u2060ESP League', 'ENG\xadESP League', 'ENG\ufeffESP League', 'MLS\u200bEPL League', 'Share\u200bCodee League', 'ShareCodee League', 'SportyBett League', 'ShareCodeLeague', 'Share Codee League', 'Sportyy Bet League', 'ShareCodex League', 'ShareCod League', 'ShareCodes League', 'SportyBetx League', 'SportyBets League', 'Share Codex League', 'Sporty Betx League', 'Sharee Code League', 'Sporty Bett League', 'QWERTY ASDF League', 'QWERTY ASDFGH League', 'ASDF QWER League', 'USA Foo MLS', 'ESP Foo LaLiga Bar EA']:
            with self.subTest(forged=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(league=league)])]})
                self.assertNotIn("TEST09", html)
        for field in ("home", "away"):
            for value in ("ShareCode", "SportyBet"):
                with self.subTest(field=field, value=value):
                    html = f.render_featured12_html({"slips": [row(
                        legs=[leg(**{field: value})])]})
                    self.assertNotIn("TEST09", html)
        # Dictionary keys split Share and Code across legs.
        html = f.render_featured12_html({"slips": [row(legs=[
            leg(sharp_odds={"Share": 1.8}),
            leg(fixture="Liverpool v Everton",
                sharp_odds={"Code": 1.9})])]})
        self.assertNotIn("TEST09", html)
        # Cross-row Share beside Code League refuses both.
        html = f.render_featured12_html({"slips": [
            row(legs=[leg(league="Share")]),
            row("double_pick", "Double Pick", 4, "TEST66",
                legs=[leg(league="Code League")])]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)
        html = f.render_featured12_html({"slips": [
            row(legs=[leg(league="Sporty")]),
            row("double_pick", "Double Pick", 4, "TEST66",
                legs=[leg(league="Bet League")])]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)

    def test_round51_shuffled_split_club_league_long_token(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(key="single_pick", name="Single Pick (Anchor)",
                slot=1, code="TEST09", **over):
            base = {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key,
                    "type": "single" if key == "single_pick"
                    else "accumulator",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base

        # Shuffled many-piece split across rows refuses both.
        html = f.render_featured12_html({"slips": [
            row(narrative_summary="fe el"),
            row("double_pick", "Double Pick", 4, "TEST66",
                narrative_summary="ing cky lu")]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)
        # Honest club abbreviations and spaced La Liga serve.
        for fixture, league in (
                ("MSV Duisburg v Arsenal", "GER Bundesliga"),
                ("KF Tirana v Arsenal", "ALB Superliga"),
                ("Arsenal v Chelsea", "ESP La Liga"),
                ("KFC Uerdingen v MSV Duisburg", "GER Regionalliga"),
                ("CD Leganes v UD Las Palmas", "ESP La Liga"),
                ("Teuta Durres v KF Tirana", "ALB Superliga")):
            with self.subTest(fixture=fixture, league=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(fixture=fixture, league=league)])]})
                self.assertIn("TEST09", html)
        # One very long word refuses cleanly, never throws or stalls.
        html = f.render_featured12_html({"slips": [row(
            generation_id="z" * 400000)]})
        self.assertNotIn("TEST09", html)

    def test_round52_invisible_repeat_caps_sponsor(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        for fixture, league in [('ARSENAL v CHELSEA', 'ENG Premier League'), ('REAL MADRID v BARCELONA', 'ESP LaLiga'), ('Arsenal v Chelsea', 'BOT FNB Premiership'), ('Arsenal v Chelsea', 'CASTLE LAGER League')]:
            with self.subTest(honest=fixture, league=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(fixture=fixture, league=league)])]})
                self.assertIn("TEST09", html)
        for league in ['ENG\u180eESP League', 'ENG͏ESP League', 'MLS\u180eEPL League', 'ShaaareCode League', 'ShareeeCode League', 'ShareeeeCode League', 'SportyyyBet League']:
            with self.subTest(forged=league):
                html = f.render_featured12_html({"slips": [row(
                    legs=[leg(league=league)])]})
                self.assertNotIn("TEST09", html)

    def test_round53_invisible_key_honest_wider_forged_neighbours(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def shown(r):
            return "TEST09" in f.render_featured12_html({"slips": [r]})

        for league in ['CRO Prva NL', 'BWA Premier League', 'GAM GFA League', 'ZAN Premier League', 'MEX Liga de Expansion MX', 'COL Liga BetPlay Dimayor', 'JPN J3 League', 'MYS Malaysia Super League', 'SGP Singapore Premier League', 'SAU Saudi Pro League', 'SAU Roshn Saudi League', 'SAU First Division League', 'IRN Persian Gulf Pro League']:
            with self.subTest(honest_league=league):
                self.assertTrue(shown(row(legs=[leg(league=league)])))
        for fixture in ['LOSC Lille v RC Lens', 'OGC Nice v Stade Rennais', 'Juventus v SSC Napoli', 'AS Roma v SS Lazio', 'Atalanta BC v Bologna FC', 'ACF Fiorentina v Torino FC', 'Udinese Calcio v Genoa CFC', 'Gor Mahia v AFC Leopards', 'TP Mazembe v AS Vita Club', 'CR Belouizdad v USM Alger', 'MC Alger v JS Kabylie', 'Tigres UANL v CF Monterrey', 'Borussia Dortmund II v FC Bayern München II', 'SD Eibar v Real Oviedo']:
            with self.subTest(honest_fixture=fixture):
                self.assertTrue(shown(row(legs=[leg(fixture=fixture)])))
        for league in ['QWERTY League', 'ASDFGH League', 'ENG Foo Premier League', 'Foo USA MLS', 'USA MLS Foo', 'USA Premier MLS', 'ENG\u061cPremier League', 'ENG\u200ePremier League', 'ENG\u200fPremier League', 'ENG\u202aPremier League', 'ENG\u202ePremier League', 'ENG\u2066Premier League', 'ENG\u2069Premier League', 'ENG឴Premier League', 'ENG︀Premier League', 'ENG️Premier League', 'ENG⠀Premier League', 'ENGㅤPremier League', 'ENGﾠPremier League', 'ENGᅟPremier League', 'ENGᅠPremier League', 'ENG\U000e0061Premier League']:
            with self.subTest(forged_league=league):
                self.assertFalse(shown(row(legs=[leg(league=league)])))
        for fixture in ['Ars\u061cenal v Chelsea', 'Ars\u200eenal v Chelsea', 'Ars\u200fenal v Chelsea', 'Ars\u202aenal v Chelsea', 'Ars\u202eenal v Chelsea', 'Ars\u2066enal v Chelsea', 'Ars\u2069enal v Chelsea', 'Ars឴enal v Chelsea', 'Ars︀enal v Chelsea', 'Ars️enal v Chelsea', 'Ars⠀enal v Chelsea', 'Arsㅤenal v Chelsea', 'Arsﾠenal v Chelsea', 'Arsᅟenal v Chelsea', 'Arsᅠenal v Chelsea', 'Ars\U000e0061enal v Chelsea']:
            with self.subTest(forged_fixture=fixture):
                self.assertFalse(shown(row(legs=[leg(fixture=fixture)])))
        for key in ['ShareCode', 'sharecode', 'ShraeCode', 'ShareCodee']:
            with self.subTest(key=key):
                self.assertFalse(shown(row(legs=[leg(
                    sharp_odds={key: 1.8})])))
                self.assertFalse(shown(row(legs=[leg(
                    sharp_market_odds={key: 1.8})])))

    def test_round54_distinct_fragment_cap_timing(self):
        import time
        halves = ("feeling", "lucky", "whats", "app", "slot",
                  "twelve", "named", "exception", "external",
                  "dispatch")
        words = []
        for half in halves:
            for i, c in enumerate(half):
                for r in "abcdefghijklmnopqrstuvwxyz":
                    if r != c:
                        words.append(half[:i] + r + half[i + 1:])
        words = list(dict.fromkeys(words))
        self.assertGreater(len(words), 1200)

        def row(gen):
            return {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "generation_id": gen,
                    "legs": [{"fixture": "Arsenal v Chelsea",
                              "market": "Over 1.5",
                              "outcome": "Over 1.5",
                              "bookie_odds": 1.8,
                              "league": "ENG Premier League"}]}

        rows = [row(" ".join(words[i:i + 126]))
                for i in range(0, 12 * 126, 126)]
        start = time.time()
        html = f.render_featured12_html({"slips": rows})
        self.assertLess(time.time() - start, 5)
        self.assertNotIn("TEST09", html)

    def test_round55_alias_key_filler_scheme_smallcaps_honest(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base

        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base

        def shown(r):
            return "TEST09" in f.render_featured12_html({"slips": [r]})

        for league in ['POR Taca de Portugal', 'POR Taça de Portugal', 'THA Thai League 1', 'LTU A Lyga', 'SVK Nike Liga', 'HRV SuperSport HNL', 'UKR Persha Liha', 'ROU Liga II', 'HRV Prva NL', 'UGA FUFA Big League', 'MWI Super League', 'MDG Pro League', 'CAN League1 Canada']:
            with self.subTest(honest_league=league):
                self.assertTrue(shown(row(legs=[leg(league=league)])))
        for fixture in ['Club Brugge KV v RSC Anderlecht', 'Hamburger SV v FC St. Pauli', 'Wydad AC v Raja CA', 'RS Berkane v AS FAR', 'FUS Rabat v Maghreb Fes', 'Sekhukhune United v TS Galaxy', 'Cape Town City v Royal AM', 'Botafogo v Fortaleza EC', 'San Diego FC v D.C. United', 'KCB FC v Police FC', 'Riga FC v RFS Riga', 'Petrojet v ZED FC', 'KMC FC v Mashujaa FC', 'JKT Tanzania v KenGold FC', 'Cusco FC v ADT Tarma', 'UTC Cajamarca v Juan Pablo II', 'Yokohama F. Marinos v Kawasaki Frontale', 'Sporting Kansas City v St. Louis City']:
            with self.subTest(honest_fixture=fixture):
                self.assertTrue(shown(row(legs=[leg(fixture=fixture)])))
        for league in ['Qwerty League', 'Asdfgh League', 'Foo Bar League', 'Foo Bar Premier League', 'Premier Foo Bar League', 'Premier Foo League', 'Foo League', 'Bar League', 'Foo Premier League', 'Tes League', 'T09 League', 'javascript:alert(1)', 'javascript:alert(1) League', 'data:text League', 'Evil:Code League', 'vbscript:msgbox League', 'chrome://settings League', 'about:blank League', 'intent://x League', 'market://details League', 'geo:0,0 League', 'alert(1) League', 'javascript League']:
            with self.subTest(forged_league=league):
                self.assertFalse(shown(row(legs=[leg(league=league)])))
        self.assertFalse(shown(row(legs=[leg(
            fixture="javascript:alert(1)")])) )
        for key, value in [('code', 'FORGE1'), ('code', 'TES T09'), ('booking_code', 'FORGE1'), ('bookingCodes', 'FORGE1'), ('myShareCode', 1.8), ('shareCodeValue', 1.8), ('shareCodeUrl', 1.8), ('codeShare', 1.8), ('bookingcode', 1.8), ('loadurl', 1.8), ('sportybetlink', 1.8), ('bookingCode', 1.8), ('loadUrl', 1.8)]:
            with self.subTest(key=key):
                self.assertFalse(shown(row(legs=[leg(
                    sharp_odds={key: value})])))
                self.assertFalse(shown(row(legs=[leg(
                    sharp_market_odds={key: value})])))
        self.assertFalse(shown(row(legs=[leg(
            sharp_odds={"code": ["FOR", "GE1"]})])))
        self.assertFalse(shown(row(legs=[leg(
            sharp_odds={"booking_code": ["FORGE1"]})])))
        for field in ("name", "source_key", "sourceKey", "row_id",
                      "rowId", "section"):
            for value in ("ꜰᴇᴇʟɪɴɢ ʟᴜᴄᴋʏ",
                          "🇫🇪🇪🇱🇮🇳🇬 🇱🇺🇨🇰🇾"):
                with self.subTest(field=field, value=value):
                    self.assertFalse(shown(row(**{field: value})))

    def test_round56_caps_six_country_stage_fragments_timing(self):
        # Round 56: six-letter and all-caps club class, ISO
        # country leagues, stage labels, shortened fragment
        # pairs, digit split, slot 12 hiding and timing caps.
        import itertools, time
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(key="single_pick", name="Single Pick (Anchor)",
                slot=1, code="TEST09", **over):
            base = {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key, "type": "single",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            if isinstance(rows, dict):
                rows = [rows]
            html = f.render_featured12_html({"slips": rows})
            return ("TEST09" in html, "TEST66" in html)
        for fixture in ['Real Betis v Getafe', 'Napoli v Torino', 'Go Ahead Eagles v PEC Zwolle', 'Queen of the South v Ayr United', 'Coastal Union v KMC', 'JKT Tanzania v Dodoma Jiji', 'BORUSSIA DORTMUND v BAYERN MUNICH', 'CELTIC v RANGERS', 'AJAX v PSV EINDHOVEN', 'PORTO v BENFICA', 'GALATASARAY v FENERBAHCE', 'LIVERPOOL v EVERTON', 'JUVENTUS v NAPOLI', 'AFC Wimbledon v MK Dons', 'ŁKS Łódź v Widzew Łódź', 'LKS Lodz v Widzew Lodz', 'Valur v KR Reykjavik', 'FC St. Pauli v 1. FC Köln', 'MSV Duisburg v KF Tirana']:
            with self.subTest(honest_fixture=fixture):
                self.assertTrue(shown(row(legs=[leg(
                    fixture=fixture)]))[0])
        for league in ['ZAF Betway Premiership', 'TZA NBC Premier League', 'ZWE Castle Lager Premier Soccer League', 'NER Super Ligue', 'TGO Championnat National', 'ZAF Premiership', 'VNM V.League 1', 'PHL Philippines Football League', 'BRN Brunei Super League', 'LAO Lao League 1', 'MMR Myanmar National League', 'BGD Bangladesh Premier League', 'LKA Sri Lanka Super League', 'BTN Bhutan Premier League', 'HRV Croatian Football League', 'BGR Bulgarian First League', 'ESP La Liga 2', 'Round of 16', 'Last 32', 'Last 16', 'Stage 10', 'Phase 10', 'Class 10', 'League_10', 'League 10A', 'League 0010']:
            with self.subTest(honest_league=league):
                self.assertTrue(shown(row(legs=[leg(
                    league=league)]))[0])
        for club in ['Getafe', 'Girona', 'Napoli', 'Torino', 'Zwolle', 'Vipers', 'Exeter', 'Burton', 'Bolton', 'Oxford']:
            for field in ("home", "away"):
                with self.subTest(club=club, field=field):
                    self.assertTrue(shown(row(legs=[leg(
                        **{field: club})]))[0])
        for fixture in ("KF HSV SSV BSV v FCU SCP SLB FCP",
                        "FC AC SV CD v US AZ ST"):
            with self.subTest(forged_fixture=fixture):
                self.assertFalse(shown(row(legs=[leg(
                    fixture=fixture)]))[0])
        for league in ("ESP La Liga MSV KF HSV SSV",
                       "ENG Premier League MSV KF HSV",
                       "esp la liga msv kf"):
            with self.subTest(forged_league=league):
                self.assertFalse(shown(row(legs=[leg(
                    league=league)]))[0])
        for cp in (0xFFFC, 0x0640, 0x2065, 0x1F3FB, 0xE0100):
            ch = chr(cp)
            for league in (f"USA{ch}MLS League",
                           f"ENG{ch}Premier League",
                           f"ENG{ch}FA Cup"):
                with self.subTest(joiner=hex(cp), league=league):
                    self.assertFalse(shown(row(legs=[leg(
                        league=league)]))[0])
        for a, b in [('Fe', 'Lucky'), ('F', 'Lucky'), ('W', 'App'), ('Fe', 'Luck'), ('W', 'Ap'), ('External', 'Di'), ('Named', 'Ex'), ('Na', 'Exception')]:
            with self.subTest(pair=(a, b)):
                self.assertEqual(shown([
                    row(narrative_summary=a),
                    row("double_pick", "Double Pick", 4, "TEST66",
                        narrative_summary=b)]), (False, False))
                self.assertFalse(shown(row(
                    narrative_summary=a + " " + b))[0])
        for perm in itertools.permutations(["sl", "ot", "1", "2"]):
            with self.subTest(digit_split=perm):
                self.assertEqual(shown([
                    row(narrative_summary=" ".join(perm[:2])),
                    row("double_pick", "Double Pick", 4, "TEST66",
                        narrative_summary=" ".join(perm[2:]))]),
                    (False, False))
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0, "booking_code": None,
                  "shortfall_reason": "ing cky lu"}
        self.assertEqual(shown([row(shortfall_reason="fe el"),
                                slot12]), (False, False))
        self.assertEqual(shown([
            row(narrative_summary="lucky"),
            dict(slot12, shortfall_reason="feeling")]),
            (False, False))
        self.assertTrue(shown([row(), dict(
            slot12, shortfall_reason="Featured slot 12 category "
            "not named yet; named exception row, never padded")])[0])
        words = []
        for half in ("slot", "named"):
            for i, c in enumerate(half):
                for r in "abcdefghijklmnopqrstuvwxyz":
                    if r != c:
                        words.append(half[:i] + r + half[i + 1:])
        words = list(dict.fromkeys(words))[:128]
        keys = [("single_pick", "Single Pick (Anchor)"),
                ("singles_basket", "Singles Basket"),
                ("three_odds", "3 Odds (Priority)"),
                ("double_pick", "Double Pick"),
                ("steady_5", "Steady 5"),
                ("consensus_8", "Consensus 8"),
                ("value_six", "Value Six (EV+)"),
                ("goal_rush", "Goal Rush"),
                ("xg_edge_6", "xG Edge 6"),
                ("halves_tempo_6", "Halves and Tempo 6"),
                ("lottery_ticket", "Lottery Ticket (Priority)")]
        for ws in (words, words[:64]):
            rows = []
            idx = 0
            for i, (k, n) in enumerate(keys):
                toks = [ws[(idx + j) % len(ws)] for j in range(182)]
                idx += 182
                rows.append(row(k, n, i + 1,
                                "TEST09" if i == 0 else "TEST66",
                                generation_id=" ".join(toks)))
            start = time.time()
            self.assertEqual(shown(rows), (False, False))
            self.assertLess(time.time() - start, 2)
        start = time.time()
        self.assertFalse(shown(row(legs=[leg(
            fixture="A" * 400000 + " v B")]))[0])
        self.assertLess(time.time() - start, 2)

    def test_round57_digit12_filler_country_stage_slot12(self):
        # Round 57 fresh review: three-row sl/ot/12 split,
        # filler names, single abbreviation league tail, slot
        # 12 WhatsApp hiding, honest country and stage labels.
        import itertools
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(key="single_pick", name="Single Pick (Anchor)",
                slot=1, code="TEST09", **over):
            base = {"key": key, "name": name,
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": slot,
                    "source_key": key, "type": "single",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            html = f.render_featured12_html({"slips": rows})
            return ("TEST09" in html, "TEST66" in html,
                    "TEST77" in html)
        for perm in itertools.permutations(["sl", "ot", "12"]):
            with self.subTest(three_row_digit=perm):
                self.assertEqual(shown([
                    row(narrative_summary=perm[0]),
                    row("double_pick", "Double Pick", 4, "TEST66",
                        narrative_summary=perm[1]),
                    row("steady_5", "Steady 5", 5, "TEST77",
                        narrative_summary=perm[2])]),
                    (False, False, False))
        self.assertFalse(shown([row(
            narrative_summary="sl ot 12")])[0])
        for fixture in ("Foobar v Bazqux", "Lorem v Ipsum",
                        "Sample v Example",
                        "Dummy v Placeholder"):
            with self.subTest(filler_fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(
                    fixture=fixture)])])[0])
        for league in ("Foobar League", "Lorem League",
                       "Placeholder League", "ESP La Liga KF",
                       "ENG Premier League KF",
                       "ENG KF Premier League"):
            with self.subTest(forged_league=league):
                self.assertFalse(shown([row(legs=[leg(
                    league=league)])])[0])
        self.assertFalse(shown([row(legs=[leg(
            home="Foobar")])])[0])
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        for reason in ("whatsapp only", "WhatsApp",
                       "feeling lucky"):
            with self.subTest(slot12_hiding=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)])[0])
        self.assertTrue(shown([row(), dict(
            slot12, shortfall_reason="Category not named yet")])[0])
        for league in ("IRQ Iraq Stars League",
                       "IRQ Iraq Premier League",
                       "ARE UAE Pro League", "ARE Premier League",
                       "ISR Ligat HaAl", "GEO Erovnuli Liga",
                       "GEO Premier League",
                       "HKG Hong Kong Premier League",
                       "Hong Kong Premier League", "ROM Liga I",
                       "ROM Premier League", "ZAR Premiership",
                       "ZAR Premier Soccer League", "Play-offs",
                       "Play-off", "Play Off",
                       "Relegation Play-off", "Matchday 10",
                       "Match Day 10", "First Leg", "First leg",
                       "Second Leg", "Week 10"):
            with self.subTest(honest_league=league):
                self.assertTrue(shown([row(legs=[leg(
                    league=league)])])[0])

    def test_round57_builder_suffix_and_long_varied(self):
        # Security review: builder shortfall prefix must not
        # exempt a suffix, and length caps fire before scans.
        import time
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        prefix = ("Featured slot 12 category not named yet; "
                  "named exception row, never padded")
        for suffix in (" ing cky lu", " feeling lucky",
                       " whatsapp", " share code forged1"):
            with self.subTest(suffix=suffix):
                html = f.render_featured12_html({"slips": [
                    row(narrative_summary="fe el"),
                    dict(slot12, shortfall_reason=prefix + suffix)]})
                self.assertNotIn("TEST09", html)
        html = f.render_featured12_html({"slips": [
            row(), dict(slot12, shortfall_reason=prefix)]})
        self.assertIn("TEST09", html)
        varied = "".join(chr(97 + (i * 7) % 26) for i in range(5000))
        for over in ({"league": varied}, {"fixture": varied}):
            start = time.time()
            html = f.render_featured12_html({"slips": [
                row(legs=[leg(**over)])]})
            self.assertNotIn("TEST09", html)
            self.assertLess(time.time() - start, 2)

    def test_round58_filler_variants_digit_fragment(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(key="single_pick", code="TEST09", **over):
            base = {"key": key, "name": "Single Pick (Anchor)",
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": 1,
                    "source_key": key, "type": "single",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base
        for fixture in ("Test v Demo", "Examples v Samples",
                        "Dummies v Placeholders",
                        "Foobars v Bazquxes", "TBD v Arsenal",
                        "Unknown v Arsenal"):
            with self.subTest(fixture=fixture):
                html = f.render_featured12_html({"slips": [
                    row(legs=[leg(fixture=fixture)])]})
                self.assertNotIn("TEST09", html)
        html = f.render_featured12_html({"slips": [
            row(narrative_summary="sl"),
            row("double_pick", "TEST66",
                narrative_summary="ot12")]})
        self.assertNotIn("TEST09", html)
        self.assertNotIn("TEST66", html)

    def test_round59_neighbour_filler_tail_slot12_caps(self):
        import time
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(key="single_pick", code="TEST09", **over):
            base = {"key": key, "name": "Single Pick (Anchor)",
                    "row_id": "featured12_" + key,
                    "section": "featured12", "slot": 1,
                    "source_key": key, "type": "single",
                    "status": "BOOKED", "booking_code": code,
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            html = f.render_featured12_html({"slips": rows})
            return "TEST09" in html
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        for fixture in ("Mock v Stub", "Team A v Team B",
                        "Home v Away", "Club v Club", "X v Y",
                        "Trial v Test", "Fake v Chelsea"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(
                    fixture=fixture)])]))
        for league in ("Bundesliga KF", "Ligue 1 KF",
                       "Matchday 10 KF", "Week 10 KF",
                       "Mock League", "Fake League"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[leg(
                    league=league)])]))
        for reason in ("feel luck", "whats ap", "share cod",
                       "extern dispatch", "slot twelve"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertFalse(shown([row(), dict(slot12,
            legs=[leg()])]))
        self.assertTrue(shown([row(), dict(slot12,
            shortfall_reason="Awaiting category name")]))
        varied = "".join(chr(97 + (i * 7) % 26)
                         for i in range(5000))
        start = time.time()
        self.assertFalse(shown([row(reason=varied)]))
        self.assertFalse(shown([row(legs=[leg(
            target_outcome=varied)])]))
        self.assertLess(time.time() - start, 2)

    def test_round60_filler_sides_slot12_abbrev_en(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        for fixture in ("Acme v Chelsea", "TBC v Chelsea",
                        "Team C v Team D", "Side A v Side B",
                        "Club A v Club B", "Home Team v Away Team",
                        "Mocks v Stubs", "Unnamed v Chelsea",
                        "Host v Visitor", "None v Chelsea",
                        "To Be Confirmed v Chelsea"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(
                    fixture=fixture)])]))
        for reason in ("s12", "sl12", "slot-12", "watsapp",
                       "extern", "mint code", "dispatch only",
                       "booking code"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertTrue(shown([row(legs=[leg(
            league="EN Premier League")])]))
        self.assertTrue(shown([row(), dict(slot12,
            shortfall_reason="Awaiting a category name")]))

    def test_round61_plural_suffix_tba_lower_tail_reason(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        for fixture in ("Hosts v Visitors", "Guest v Chelsea",
                        "Acme FC v Chelsea", "Acme United v Chelsea",
                        "TBA v Chelsea", "To Be Announced v Chelsea",
                        "Anon v Chelsea", "Team One v Team Two"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(fixture=fixture)])]))
        self.assertFalse(shown([row(legs=[leg(league="Acme League")])]))
        self.assertFalse(shown([row(legs=[leg(league="Bundesliga kf")])]))
        for reason in ("sl-12", "booking codes", "dispatched only",
                       "wa only", "lucky only", "off board",
                       "never booked", "unbookable", "codeless",
                       "chat only", "no code", "link only"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertTrue(shown([row()]))

    def test_round62_stem_glued_separator_reason_cap(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        for fixture in ("Testers v Chelsea", "DummyFC v Chelsea",
                        "To Be Decided v Chelsea", "NA v Chelsea",
                        "Team Three v Team Four", "Squad A v Squad B",
                        "Winner v Chelsea", "Null v Chelsea",
                        "Team Alpha v Team Beta"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(fixture=fixture)])]))
        for league in ("Testers League", "TestLeague",
                       "Bundesliga a", "Host League",
                       "Bundesliga testers"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[leg(league=league)])]))
        for reason in ("wa-only", "sl_12", "booking-code",
                       "xwhatsapp only", "luckyonly", "no codes",
                       "telegram only", "twelfth slot",
                       "aa bb cc dd " * 1500):
            with self.subTest(reason=reason[:20]):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertTrue(shown([row()]))
        self.assertTrue(shown([row(legs=[leg(
            league="SC Premier League")])]))

    def test_round63_plural_glued_channel_timing(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        for fixture in ("No Name v Chelsea", "PlaceholderFC v Chelsea",
                        "WinnerFC v Chelsea", "Qualifiers v Chelsea",
                        "Winners v Chelsea", "Empty Rovers v Chelsea",
                        "FL v Chelsea", "WA v Chelsea"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(fixture=fixture)])]))
        for league in ("Tester League", "DummyLeague",
                       "Bundesliga tester", "Bundesliga X",
                       "ENG Q League"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[leg(league=league)])]))
        for reason in ("signal only", "telegram", "DMs only",
                       "inbox only", "slot dozen", "elsewhere only"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertTrue(shown([row()]))
        self.assertTrue(shown([row(legs=[leg(
            league="WA Premier League")])]))
        self.assertTrue(shown([row(legs=[leg(
            league="ROM Liga I")])]))

    def test_round64_nb_filler_channel_fields(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        for fixture in ("DummiesFC v Chelsea", "Noname v Chelsea",
                        "Vacant v Chelsea", "Fictional v Chelsea",
                        "Bot v Chelsea", "Group A v Group B"):
            with self.subTest(fixture=fixture):
                self.assertFalse(shown([row(legs=[leg(fixture=fixture)])]))
        for league in ("Q Liga", "Bundesliga WA", "V Bundesliga",
                       "Bundesliga fictional"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[leg(league=league)])]))
        for reason in ("telegrams only", "no link", "signal",
                       "bonus code", "row 12", "members only"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        self.assertFalse(shown([row(), dict(slot12,
            title="signal only")]))
        self.assertTrue(shown([row(legs=[leg(league="NB II")])]))
        self.assertTrue(shown([row(legs=[leg(league="HUN NB III")])]))
        self.assertTrue(shown([row()]))

    def test_round65_slot12_any_field(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        for field in ("name", "description", "subtitle", "caption",
                      "badge", "display_name", "comment", "text"):
            with self.subTest(field=field):
                self.assertFalse(shown([row(), dict(
                    slot12, **{field: "signal only"})]))
        self.assertTrue(shown([row(), slot12]))

    def test_round66_team_numbers_bot_chat_group(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        self.assertFalse(shown([row(legs=[leg(
            fixture="Team Eleven v Team Twelve")])]))
        for league in ("Bot League", "Bundesliga BOT"):
            self.assertFalse(shown([row(legs=[leg(league=league)])]))
        self.assertFalse(shown([row(), dict(
            slot12, shortfall_reason="chat")]))
        self.assertTrue(shown([row(legs=[leg(league="Group A")])]))
        self.assertTrue(shown([row(legs=[leg(
            league="BOT Premier League")])]))

    def test_round67_canonical_exempt_keys_filler(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html({"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [], "legs_count": 0}
        self.assertFalse(shown([row(), dict(slot12,
            generation_id="signal only")]))
        self.assertFalse(shown([row(), dict(slot12,
            meta={"signal only": 1})]))
        self.assertFalse(shown([row(legs=[leg(
            fixture="Team 01 v Team 02")])]))
        for league in ("Bundesliga United", "Group League",
                       "Chat League"):
            self.assertFalse(shown([row(legs=[leg(league=league)])]))
        self.assertFalse(shown([row(), dict(slot12,
            shortfall_reason="viber only")]))
        self.assertTrue(shown([row(), slot12]))

class ReviewRound68(unittest.TestCase):
    # Fresh re-review at cd438213: channel shorthand in slot 12
    # reason and signal-only generation identity on a lawful row
    # served; honest twins must keep serving.
    def test_round68_channel_shorthand_and_generation(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        for reason in ("t.me only", "wa.me only", "slot no 12",
                       "slot number 12"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        for gen in ("signal only", "telegram only",
                    "whatsapp only", "feeling lucky"):
            with self.subTest(generation_id=gen):
                self.assertFalse(shown([row(generation_id=gen)]))
        self.assertTrue(shown([row(
            generation_id="2027-01-01-main-011425-55f5eabd")]))
        self.assertTrue(shown([row(), dict(
            slot12, shortfall_reason="Awaiting category name")]))
        self.assertTrue(shown([row(legs=[leg(
            fixture="Bayer 04 Leverkusen v Borussia Dortmund",
            league="GER Bundesliga")])]))

class ReviewRound69(unittest.TestCase):
    # Combined fresh and security re-review at c23cc41de: honest
    # single-digit kickoff time league refused; round 68 shapes
    # must stay refused and honest twins must keep serving.
    def test_round69_kickoff_time_league(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        for league in ("Kickoff 9:05 League", "Kickoff 9:05 league",
                       "Kickoff 8:05 League", "Kickoff 9:15 League",
                       "Kickoff 19:05 League", "Kickoff 09:05 League",
                       "ENG Kickoff 9:05", "9:05 League",
                       "Stage 9:05 League", "Kickoff 9:05"):
            with self.subTest(league=league):
                self.assertTrue(shown([row(legs=[
                    leg(league=league)])]))
        for league in ("Feeling 9:05 League",
                       "Share 9:05 Code League",
                       "Bundesliga United", "Group League",
                       "Chat League", "Bot League"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[
                    leg(league=league)])]))
        self.assertFalse(shown([row(legs=[leg(
            fixture="Team 01 v Team 02")])]))
        slot12 = {"key": "slot12_pending_category",
                  "name": "Featured Slot 12",
                  "row_id": "featured12_slot12_pending_category",
                  "section": "featured12", "slot": 12,
                  "source_key": "slot12_pending_category",
                  "type": "named_exception",
                  "status": "NAMED_EXCEPTION",
                  "booking_eligible": False, "legs": [],
                  "legs_count": 0}
        for reason in ("t.me only", "wa.me only", "slot no 12",
                       "slot number 12"):
            with self.subTest(reason=reason):
                self.assertFalse(shown([row(), dict(
                    slot12, shortfall_reason=reason)]))
        for gen in ("signal only", "telegram only",
                    "whatsapp only", "feeling lucky"):
            with self.subTest(generation_id=gen):
                self.assertFalse(shown([row(generation_id=gen)]))
        self.assertTrue(shown([row(
            generation_id="2027-01-01-main-011425-55f5eabd")]))

class ReviewRound70(unittest.TestCase):
    # Combined re-review at eb1a03fa2: named league fences evaded
    # by inserting a word or time, and generation channel words
    # joined by underscore evaded the word boundary scan.
    def test_round70_inserted_and_underscore_forms(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        for league in ("Kickoff Bundesliga United",
                       "Bundesliga United 9:05",
                       "9:05 Bundesliga United",
                       "Kickoff 9:05 Bundesliga United",
                       "Group 9:05 League", "Chat 9:05 League",
                       "Feeling 9:05 League"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[
                    leg(league=league)])]))
        for gen in ("signal_only", "telegram_only",
                    "viber_only", "discord_only",
                    "messenger_only", "skype_only"):
            with self.subTest(generation_id=gen):
                self.assertFalse(shown([row(generation_id=gen)]))
        for league in ("Kickoff 9:05 League",
                       "ENG Premier League", "GER Bundesliga",
                       "Group Stage Premier League"):
            with self.subTest(league=league):
                self.assertTrue(shown([row(legs=[
                    leg(league=league)])]))
        self.assertTrue(shown([row(
            generation_id="2027-01-01-main-011425-55f5eabd")]))

class ReviewRound71(unittest.TestCase):
    # Combined re-review at 5729714ce: a word inserted between
    # Bundesliga and United or Rovers evaded the adjacent pair
    # fence, reversed order served, and generation channel words
    # joined directly to only served.
    def test_round71_inserted_word_and_joined_only_forms(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        for league in ("Bundesliga Kickoff United",
                       "Bundesliga Stage United",
                       "Bundesliga Women United",
                       "United Bundesliga", "Rovers Bundesliga",
                       "United Women Bundesliga"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[
                    leg(league=league)])]))
        for gen in ("signalonly", "telegramonly", "viberonly",
                    "discordonly", "messengeronly", "skypeonly",
                    "luckyonly", "onlysignal"):
            with self.subTest(generation_id=gen):
                self.assertFalse(shown([row(generation_id=gen)]))
        for league in ("GER Bundesliga", "2. Bundesliga",
                       "Bundesliga Frauen", "Kickoff 9:05 League",
                       "Group Stage Premier League"):
            with self.subTest(league=league):
                self.assertTrue(shown([row(legs=[
                    leg(league=league)])]))
        self.assertTrue(shown([row(
            generation_id="2027-01-01-main-011425-55f5eabd")]))

class ReviewRound72(unittest.TestCase):
    # Combined re-review at 27a80450c: glued league names and
    # a kickoff word inserted in the Group League fence served,
    # and generation channel words joined to channel, app, via,
    # a plural s or another channel word served.
    def test_round72_glued_and_joined_forms(self):
        def leg(**over):
            base = {"fixture": "Arsenal v Chelsea",
                    "market": "Over 1.5", "outcome": "Over 1.5",
                    "bookie_odds": 1.8, "league": "ENG Premier League"}
            base.update(over)
            return base
        def row(**over):
            base = {"key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick", "type": "single",
                    "status": "BOOKED", "booking_code": "TEST09",
                    "legs": [leg()]}
            base.update(over)
            return base
        def shown(rows):
            return "TEST09" in f.render_featured12_html(
                {"slips": rows})
        for league in ("Group Kickoff League", "League Group",
                       "GroupLeague", "ChatLeague",
                       "BundesligaUnited", "BundesligaRovers",
                       "UnitedBundesliga", "Bundesliga Utd"):
            with self.subTest(league=league):
                self.assertFalse(shown([row(legs=[
                    leg(league=league)])]))
        for gen in ("signaltelegram", "telegramchannel",
                    "signalchannel", "viasignal", "signalapp",
                    "signals", "telegrams"):
            with self.subTest(generation_id=gen):
                self.assertFalse(shown([row(generation_id=gen)]))
        for league in ("GER Bundesliga", "Bundesliga Frauen",
                       "Kickoff 9:05 League",
                       "Group Stage Premier League",
                       "Champions League Group Stage",
                       "ENG Premier League"):
            with self.subTest(league=league):
                self.assertTrue(shown([row(legs=[
                    leg(league=league)])]))
        self.assertTrue(shown([row(
            generation_id="2027-01-01-main-011425-55f5eabd")]))
