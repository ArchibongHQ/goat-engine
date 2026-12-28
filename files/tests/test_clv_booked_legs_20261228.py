"""Lane 4568 slice R2 tests: booked leg denominator, counted once."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from clv_booked_legs import recompute_booked_legs  # noqa: E402

STAMP = {("field_%d" % i): "value" for i in range(8)}


def leg(event="e1", reload_odds=2.0, booked=True, **kw):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "Home", "booked": booked,
           "reload_odds": reload_odds, "odds": 9.9}
    row.update(kw)
    return row


def closing(event="e1", odds=1.8, **kw):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "Home", "odds": odds, "usable": True,
           "retrieved_at": "2026-12-10T17:30:00Z",
           "kickoff_utc": "2026-12-10T18:00:00Z",
           "outcome_set_complete": True}
    row.update(kw)
    return row


class BookedLegsTest(unittest.TestCase):
    def test_identity_counted_once_across_slips(self):
        result = recompute_booked_legs(
            [leg(), leg(), leg()], [closing()], STAMP)
        self.assertEqual(result["coverage"],
                         {"consumed": 1, "denominator": 1})
        self.assertEqual(result["duplicate_legs_counted_once"], 2)
        self.assertAlmostEqual(result["mean_log"], math.log(2.0 / 1.8))

    def test_unbooked_named_and_excluded(self):
        result = recompute_booked_legs(
            [leg(), leg(event="e2", booked=False)], [closing()], STAMP)
        self.assertEqual(result["unbooked_rows_named"], 1)
        self.assertEqual(result["coverage"]["denominator"], 1)

    def test_reload_basis_never_built_price(self):
        result = recompute_booked_legs(
            [leg(reload_odds=None)], [closing()], STAMP)
        self.assertEqual(result["dispositions"]["reload_price_missing"], 1)
        self.assertIsNone(result["mean_log"])

    def test_backup_variant_refused(self):
        with self.assertRaises(ValueError):
            recompute_booked_legs([leg()], [closing()], STAMP,
                                  input_names=["booking_backup.json"])

    def test_dispositions_sum_and_late_and_duplicate(self):
        legs = [leg(), leg(event="e2"), leg(event="e3"), leg(event="e4")]
        rows = [closing(),
                closing(event="e2",
                        retrieved_at="2026-12-10T18:00:00Z"),
                closing(event="e3"), closing(event="e3")]
        result = recompute_booked_legs(legs, rows, STAMP)
        self.assertEqual(sum(result["dispositions"].values()), 4)
        self.assertEqual(result["dispositions"]["late_capture"], 1)
        self.assertEqual(result["dispositions"]["ambiguous_duplicate"], 1)
        self.assertEqual(result["dispositions"]["missing_closing_row"], 1)

    def test_short_stamp_refused(self):
        with self.assertRaises(ValueError):
            recompute_booked_legs([leg()], [closing()], {"a": "b"})


if __name__ == "__main__":
    unittest.main()


class HardeningTest(unittest.TestCase):
    """Lane 5150 five blockers: malformed rows never crash or consume."""

    def test_typed_identity_and_malformed_rows(self):
        cases = [
            ([leg(event=1)], [closing(event=True)]),
            ([leg(event=["e1"])], [closing()]),
            ([leg(event=None, market=None, outcome=None)],
             [closing(event=None, market=None, outcome=None)]),
            ([leg(specifier=0)], [closing(specifier="")]),
            (["not-a-dict"], [closing()]),
            ([leg()], ["not-a-dict"]),
        ]
        for legs, rows in cases:
            result = recompute_booked_legs(legs, rows, STAMP)
            self.assertEqual(result["dispositions"]["consumed"], 0)
            self.assertEqual(sum(result["dispositions"].values()),
                             result["coverage"]["denominator"])

    def test_odds_bounded_and_flags_exact(self):
        huge = 10 ** 400
        r = recompute_booked_legs([leg(reload_odds=huge)], [closing()],
                                  STAMP)
        self.assertEqual(r["dispositions"]["reload_price_missing"], 1)
        r = recompute_booked_legs([leg()], [closing(odds=huge)], STAMP)
        self.assertEqual(r["dispositions"]["closing_unusable"], 1)
        r = recompute_booked_legs([leg()],
                                  [closing(usable="false")], STAMP)
        self.assertEqual(r["dispositions"]["closing_unusable"], 1)
        for value in (None, "false"):
            r = recompute_booked_legs(
                [leg()], [closing(outcome_set_complete=value)], STAMP)
            self.assertEqual(
                r["dispositions"]["incomplete_outcome_set"], 1)
        row = closing()
        del row["outcome_set_complete"]
        r = recompute_booked_legs([leg()], [row], STAMP)
        self.assertEqual(r["dispositions"]["incomplete_outcome_set"], 1)

    def test_capture_times_are_instants(self):
        r = recompute_booked_legs(
            [leg()], [closing(retrieved_at="2026-12-10T18:30:00+01:00")],
            STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        for value in ("2026-12-10T17:30:00", 12345, "junk"):
            r = recompute_booked_legs(
                [leg()], [closing(retrieved_at=value)], STAMP)
            self.assertEqual(r["dispositions"]["late_capture"], 1)

    def test_reason_echo_and_volume_bounded(self):
        r = recompute_booked_legs(
            [leg()], [closing(usable=False,
                              unusable_reason="x" * 100000)], STAMP)
        self.assertTrue(all(len(k) <= 120
                            for k in r["unusable_reasons"]))
        r = recompute_booked_legs(
            [leg()], [closing(usable=False, unusable_reason=["x"])],
            STAMP)
        self.assertEqual(sum(r["unusable_reasons"].values()), 1)
        legs = [leg(event="e%d" % i) for i in range(300)]
        rows = [closing(event="e%d" % i, usable=False,
                        unusable_reason="reason_%d" % i)
                for i in range(300)]
        r = recompute_booked_legs(legs, rows, STAMP)
        self.assertLessEqual(len(r["unusable_reasons"]), 17)
        self.assertEqual(sum(r["unusable_reasons"].values()), 300)
        with self.assertRaises(ValueError) as caught:
            recompute_booked_legs([leg()], [closing()], STAMP,
                                  input_names=["backup" + "x" * 100000])
        self.assertLess(len(str(caught.exception)), 200)

    def test_stamp_and_input_names_strict(self):
        for bad_value in (0, False, [], {}, "  "):
            stamp = dict(STAMP, field_0=bad_value)
            with self.assertRaises(ValueError):
                recompute_booked_legs([leg()], [closing()], stamp)
        stamp = {i: "value" for i in range(8)}
        with self.assertRaises(ValueError):
            recompute_booked_legs([leg()], [closing()], stamp)
        for names in ("booking_backup.json", 12345,
                      ["old_booking.json"], ["booking_supersede.json"]):
            with self.assertRaises(ValueError):
                recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=names)
        r = recompute_booked_legs([leg()], [closing()], STAMP,
                                  input_names=["booking.json"])
        self.assertEqual(r["dispositions"]["consumed"], 1)


class Lane5162FixTest(unittest.TestCase):
    """Lane 5162 two blockers: separator variants, blank identity."""

    def test_variant_refusal_separator_choice(self):
        for name in ("booking-old.json", "old booking.json",
                     "booking.old.json", "booking-back-up.json",
                     "booking_back_up.json", "back\u200bup.json",
                     "booking.bak", "pre-verifier.json",
                     "pre_verifier.json", "super-sede.json"):
            with self.assertRaises(ValueError, msg=name):
                recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
        for name in ("booking.json", "golden.json"):
            r = recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
            self.assertEqual(r["dispositions"]["consumed"], 1, name)

    def test_blank_identity_never_joins_or_consumes(self):
        for blank in ("", " ", "  \t "):
            r = recompute_booked_legs(
                [leg(event=blank, market=blank, outcome=blank)],
                [closing(event=blank, market=blank, outcome=blank)],
                STAMP)
            self.assertEqual(r["dispositions"]["consumed"], 0)
            self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
            self.assertEqual(r["coverage"]["denominator"], 1)
        for field in ("event", "market", "outcome"):
            r = recompute_booked_legs(
                [leg(**{field: " "})], [closing(**{field: " "})], STAMP)
            self.assertEqual(r["dispositions"]["consumed"], 0, field)
        # Blank specifier and integer event identity stay lawful.
        r = recompute_booked_legs([leg(specifier="")],
                                  [closing(specifier=None)], STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        r = recompute_booked_legs([leg(event=7)], [closing(event=7)],
                                  STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)


class Lane5176FixTest(unittest.TestCase):
    """Lane 5176 two blockers: digit edged variants, invisible identity."""

    def test_variant_refusal_digit_edges_stem_and_fullwidth(self):
        for name in ("booking_old2.json", "old2026_booking.json",
                     "booking_2old.json", "booking.bak2",
                     "booking_bak2026.json", "booking_superseding.json",
                     "booking_superseded.json",
                     "booking_\uff42\uff41\uff43\uff4b\uff55\uff50.json",
                     "booking_\uff4f\uff4c\uff44.json"):
            with self.assertRaises(ValueError, msg=name):
                recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
        for name in ("booking.json", "golden.json", "holdings.json",
                     "folder.json", "bakery.json", "scaffold.json"):
            r = recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
            self.assertEqual(r["dispositions"]["consumed"], 1, name)

    def test_invisible_identity_never_joins_or_consumes(self):
        for invisible in ("\u200b", "\ufeff", "\u00ad", "\u2800",
                          "\x00", "\u200d", "\u2060"):
            r = recompute_booked_legs(
                [leg(event=invisible, market=invisible,
                     outcome=invisible)],
                [closing(event=invisible, market=invisible,
                         outcome=invisible)],
                STAMP)
            self.assertEqual(r["dispositions"]["consumed"], 0,
                             repr(invisible))
            self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
            self.assertEqual(r["coverage"]["denominator"], 1)
        # Blank specifier, honest identity and integer eventId stay lawful.
        r = recompute_booked_legs([leg(specifier="\u200b")],
                                  [closing(specifier="\u200b")], STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        r = recompute_booked_legs([leg(event=7)], [closing(event=7)],
                                  STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)


class Lane5194FixTest(unittest.TestCase):
    """Lane 5194 two blockers: split tokens, mark or filler identity."""

    def test_variant_refusal_split_tokens_and_unicode_digit_edges(self):
        for name in ("booking_o.l.d.json", "booking_o_l_d.json",
                     "booking_b.a.k.json", "booking_b_a_k.json",
                     "booking_\u24aa\u24a7\u249f.json",
                     "booking_old\u0662.json",
                     "booking_\u0662old.json",
                     "booking_o.l.d\u0662.json",
                     "booking_\u0662b.a.k.json"):
            with self.assertRaises(ValueError, msg=name):
                recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
        for name in ("booking.json", "golden.json", "holdings.json",
                     "folder.json", "bakery.json", "scaffold.json"):
            r = recompute_booked_legs([leg()], [closing()], STAMP,
                                      input_names=[name])
            self.assertEqual(r["dispositions"]["consumed"], 1, name)

    def test_mark_or_filler_identity_never_joins_or_consumes(self):
        for invisible in ("\u0301", "\ufe0f", "\u034f", "\u3164",
                          "\uffa0", "\u115f", "\u1160"):
            r = recompute_booked_legs(
                [leg(event=invisible, market=invisible,
                     outcome=invisible)],
                [closing(event=invisible, market=invisible,
                         outcome=invisible)],
                STAMP)
            self.assertEqual(r["dispositions"]["consumed"], 0,
                             repr(invisible))
            self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
            self.assertEqual(r["coverage"]["denominator"], 1)
        # A mark beside a base character, blank specifier, honest
        # identity and integer eventId stay lawful.
        r = recompute_booked_legs(
            [leg(event="e\u0301", specifier="\u0301")],
            [closing(event="e\u0301", specifier="\u0301")], STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        r = recompute_booked_legs([leg(event=7)], [closing(event=7)],
                                  STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
