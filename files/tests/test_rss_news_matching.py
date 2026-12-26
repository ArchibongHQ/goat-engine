"""Sky producer matching: bookie display names carry suffixes news
headlines never carry (Besiktas Istanbul, AL Ahly SC (EGY),
Al Jazira (UAE), Raja Casablanca Athletic, FC Machida Zelvia).
The slug key must stay exactly as slugify makes it, because the
consumer joins on its own slugify copy. Only match phrases widen.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import rss_news


def hits_for(fixtures, title, description=""):
    index = rss_news.build_team_index(fixtures)
    item = {"title": title, "description": description, "source": "sky_sports"}
    return rss_news.match_item(item, index)


class SkyMatchingTest(unittest.TestCase):
    def test_exact_besiktas_istanbul_alias_matches_short_name(self):
        fixtures = [{"home": "Besiktas Istanbul", "away": "Eskisehirspor"}]
        self.assertEqual(
            hits_for(fixtures, "Besiktas striker ruled out with hamstring injury"),
            ["besiktas_istanbul"])

    def test_parenthetical_country_suffix_matches(self):
        fixtures = [{"home": "Ceramica Cleopatra", "away": "AL Ahly SC (EGY)"}]
        self.assertEqual(
            hits_for(fixtures, "Al Ahly confirm squad for league clash"),
            ["al_ahly_sc_egy"])

    def test_parenthetical_suffix_multiword_matches(self):
        fixtures = [{"home": "Al Jazira (UAE)", "away": "Al Dhafra SSC"}]
        self.assertEqual(
            hits_for(fixtures, "Al Jazira sign new forward"),
            ["al_jazira_uae"])

    def test_trailing_athletic_token_matches(self):
        fixtures = [{"home": "Raja Casablanca Athletic", "away": "Wydad AC"}]
        self.assertEqual(
            hits_for(fixtures, "Raja Casablanca derby team news"),
            ["raja_casablanca_athletic"])

    def test_leading_fc_token_matches(self):
        fixtures = [{"home": "FC Machida Zelvia", "away": "Kashiwa Reysol"}]
        self.assertEqual(
            hits_for(fixtures, "Machida Zelvia extend winning run"),
            ["fc_machida_zelvia"])

    def test_slug_key_unchanged(self):
        index = rss_news.build_team_index(
            [{"home": "AL Ahly SC (EGY)", "away": "Besiktas Istanbul"}])
        self.assertEqual(sorted(index), ["al_ahly_sc_egy", "besiktas_istanbul"])

    def test_ordinary_word_still_needs_capital(self):
        fixtures = [{"home": "Reading", "away": "Hope"}]
        self.assertEqual(
            hits_for(fixtures, "fans reading the hope of a late winner"), [])

    def test_different_club_sharing_prefix_does_not_match(self):
        fixtures = [{"home": "Inter", "away": "Napoli"}]
        self.assertEqual(
            hits_for(fixtures, "Inter Miami sign veteran defender"), [])

    def test_inter_miami_does_not_inherit_inter_aliases(self):
        fixtures = [{"home": "Inter Miami", "away": "Orlando City"}]
        self.assertEqual(
            hits_for(fixtures, "Inter Milan sign veteran defender"), [])

    def test_ajax_cape_town_does_not_inherit_ajax_alias(self):
        fixtures = [{"home": "Ajax Cape Town", "away": "Kaizer Chiefs"}]
        self.assertEqual(
            hits_for(fixtures, "Ajax confirm squad for league clash"), [])

    def test_reserves_side_does_not_inherit_senior_aliases(self):
        fixtures = [{"home": "Manchester United Reserves",
                     "away": "Liverpool Reserves"}]
        self.assertEqual(
            hits_for(fixtures, "Man Utd confirm squad for league clash"), [])

    def test_unrelated_headline_matches_nothing(self):
        fixtures = [{"home": "Besiktas Istanbul", "away": "AL Ahly SC (EGY)"}]
        self.assertEqual(
            hits_for(fixtures, "Arsenal transfer latest and gossip"), [])


if __name__ == "__main__":
    unittest.main()
