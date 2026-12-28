"""Lane 119: second review of lane 114 plus channel wording.

The second review probes the fixed lane 114 head for exact
value damage, entity handling, withheld fallback, final byte
proof and pinning test honesty. Channel text for Telegram and
WhatsApp then gets the same full-word cleaner and scan as the
report document, with exact codes and load links preserved.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reader_wording


class SecondReviewBlockerTests(unittest.TestCase):
    def test_reader_attr_name_inside_quoted_value_is_not_an_attr(self):
        # A reader attribute name inside another attribute value
        # is data, not markup. Cleaning it corrupted the exact
        # load link byte for byte.
        doc = ("<a href=\"https://x.test/load?title=WAT&code=AB12\" "
               "title='Kickoff WAT'>07:00 WAT</a>"
               "<p data-note=\"title=WAT pts\">plain</p>")
        cleaned = reader_wording.clean_and_scan(doc, "report")
        self.assertIn(
            "href=\"https://x.test/load?title=WAT&code=AB12\"",
            cleaned)
        self.assertIn("data-note=\"title=WAT pts\"", cleaned)
        self.assertIn("title='Kickoff Nigerian time'", cleaned)
        self.assertIn("07:00 Nigerian time", cleaned)

    def test_input_value_is_reader_text_hidden_value_is_not(self):
        doc = ("<input value='07:00 WAT pts'>"
               "<input type='hidden' value='WAT_pts'>"
               "<input type='password' value='WAT'>"
               "<option value='WAT' label='pts'>x</option>")
        cleaned = reader_wording.clean_and_scan(doc, "report")
        self.assertIn("value='07:00 Nigerian time points'", cleaned)
        self.assertIn("value='WAT_pts'", cleaned)
        self.assertIn("value='WAT'", cleaned)
        self.assertIn("label='points'", cleaned)

    def test_placeholder_shaped_recorded_text_survives(self):
        doc = "<p>marker \x000\x00 and code AB12CD at 07:00 WAT</p>"
        cleaned = reader_wording.clean_and_scan(doc, "report")
        self.assertEqual(cleaned.count("AB12CD"), 1, cleaned)
        self.assertIn("marker 0 and code", cleaned)
        self.assertIn("07:00 Nigerian time", cleaned)

    def test_more_exact_file_names_and_paths_survive(self):
        doc = ("<p>closing_sweep_ticks.jsonl data.yaml report.pdf "
               "files/oracle_imported/tools at 07:00 WAT</p>")
        cleaned = reader_wording.clean_and_scan(doc, "report")
        for exact in ("closing_sweep_ticks.jsonl", "data.yaml",
                      "report.pdf", "files/oracle_imported/tools"):
            self.assertIn(exact, cleaned)
        self.assertIn("Nigerian time", cleaned)


class ChannelWordingTests(unittest.TestCase):
    def test_channel_clean_plain_full_words_exact_values(self):
        text = ("Board 07:00 WAT, edge +3 pts, lb_ev 0.05, xG 10, "
                "category lottery_ticket, EV+ Six code AB12CD load "
                "https://x.test/load?code=AB12CD&src=pts file "
                "run_checklist.py Fish &amp; Chips <tag> "
                "one &#8212; two")
        cleaned = reader_wording.clean_and_scan_channel(
            text, "telegram")
        for exact in ("EV+ Six", "AB12CD",
                      "https://x.test/load?code=AB12CD&src=pts",
                      "run_checklist.py"):
            self.assertIn(exact, cleaned)
        self.assertIn("07:00 Nigerian time", cleaned)
        self.assertIn("+3 points", cleaned)
        self.assertIn("cautious value margin", cleaned)
        self.assertIn("expected goals 10", cleaned)
        self.assertIn("lottery ticket", cleaned)
        # Plain channel text is not HTML: ampersand and angle
        # brackets stay plain, never escaped entities.
        self.assertIn("Fish & Chips <tag>", cleaned)
        self.assertIn("one - two", cleaned)
        self.assertEqual(
            reader_wording.scan_channel_text(cleaned, "telegram"),
            [])
        self.assertEqual(
            reader_wording.clean_channel_text(cleaned), cleaned)

    def test_channel_scan_names_tokens_and_dashes(self):
        findings = reader_wording.scan_channel_text(
            "07:00 WAT +3 pts word\u2014word code AB12CD",
            "whatsapp")
        tokens = {f["token"] for f in findings}
        self.assertEqual(tokens, {"WAT", "pts", "banned dash"})
        self.assertTrue(all(f["surface"] == "whatsapp"
                            for f in findings))

    def test_telegram_builder_cleans_recorded_reason(self):
        import build_telegram_codes_message as bcm
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "codes.json"), "w") as f:
                json.dump({"codes": {"3 odds": "XYZ123",
                                     "xG 10": ""},
                           "slips": [
                               {"category": "three_odds",
                                "name": "3 odds", "code": "XYZ123",
                                "legs": [{"home": "Home",
                                          "away": "Away",
                                          "market": "Over/Under",
                                          "outcome": "Over 1.5",
                                          "specifier": "1.5",
                                          "odds": 1.5}],
                                "combined_odds": 1.5,
                                "hit_rate": 0.7},
                               {"category": "xg_10", "name": "xG 10",
                                "legs": [], "combined_odds": None,
                                "empty_reason":
                                    "lb_ev thin at 07:00 WAT, "
                                    "+3 pts, xg missing."}]}, f)
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump({"slips": []}, f)
            with open(os.path.join(run, "verdicts.json"), "w") as f:
                json.dump({"verdicts": []}, f)
            text = bcm.build(run, "2026-12-25")
        self.assertIn("XYZ123", text)
        self.assertEqual(
            reader_wording.scan_channel_text(text, "telegram",
                              exact_values=["XYZ123"]), [],
            text)
        self.assertNotIn("WAT", text)
        # The builder prints its own plain empty reason for
        # this category, in full words, and never the raw
        # recorded shorthand.
        self.assertIn("Expected Goals 10", text)
        self.assertNotIn("lb_ev", text)

    def test_whatsapp_payloads_clean_and_keep_codes(self):
        import create_whatsapp_jobs as cw
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "2026-12-25")
            os.makedirs(run)
            with open(os.path.join(run, "codes.json"), "w") as f:
                json.dump({"codes": {"3 odds": "XYZ123",
                                     "xG 10": ""},
                           "slips": [
                               {"category": "3 odds", "code": "XYZ123",
                                "legs": 2, "combined_odds": 3.1},
                               {"category": "xG 10", "code": "",
                                "empty_reason":
                                    "lb_ev thin at 07:00 WAT."}]}, f)
            with open(os.path.join(run, "verdicts.json"), "w") as f:
                json.dump({"verdicts": [
                    {"eventId": "sr:match:1",
                     "verdict": "SELECTION"}]}, f)
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump({"slips": []}, f)
            with open(os.path.join(run, "report.html"), "w") as f:
                f.write("<html/>\n")
            with open(os.path.join(
                    run, "all_fixtures_2026-12-25.html"), "w") as f:
                f.write("<html/>\n")
            board = cw.build_board_payload(run, "2026-12-25", False)
            fixtures = cw.build_fixtures_payload(
                run, "2026-12-25", revised=True)
            withheld = cw.build_fixtures_payload(
                run, "2026-12-25",
                withheld_reason="Withheld at 07:00 WAT, +3 pts.")
            notice = os.path.join(
                run, "all_fixtures_withheld_2026-12-25.txt")
            with open(notice, encoding="utf-8") as f:
                notice_text = f.read()
            main_path = cw.write_main_chat_package(
                run, "2026-12-25", False)
            with open(main_path, encoding="utf-8") as f:
                main_text = f.read()
        for name, text in (("board", board["delivery_text"]),
                           ("fixtures", fixtures["delivery_text"]),
                           ("withheld", withheld["delivery_text"]),
                           ("main", main_text)):
            self.assertEqual(
                reader_wording.scan_channel_text(text, "whatsapp",
                                  exact_values=["XYZ123"]),
                [], name + ": " + text)
        self.assertIn("XYZ123", board["delivery_text"])
        self.assertIn("Nigerian time", board["delivery_text"])
        # The withheld notice file bytes are the sent bytes, so
        # the ledger hash binds the cleaned text actually sent.
        self.assertEqual(notice_text,
                         withheld["delivery_text"])

    def test_feeling_lucky_message_cleans_reason(self):
        import send_feeling_lucky as sfl
        slip = {"date": "2026-12-25", "total_odds": 2.5,
                "legs": [{"home": "Home", "away": "Away",
                          "market": "Over/Under",
                          "outcome": "Over 1.5", "odds": 1.5,
                          "value_edge": 6.0, "confidence": 70,
                          "reason": "lb_ev strong at 07:00 WAT, "
                                    "+3 pts, xg rising."}]}
        text = sfl.build_message(
            slip, {"code": "XYZ123", "totalOdds": 2.5,
                   "booked": 1, "requested": 1})
        self.assertIn("XYZ123", text)
        self.assertEqual(
            reader_wording.scan_channel_text(text, "whatsapp",
                                  exact_values=["XYZ123"]), [],
            text)
        self.assertIn("Nigerian time", text)

    def test_cosmetic_disclosure_cleans_check_codes(self):
        # The disclosure rides on Telegram text and captions at
        # send time, after the producer boundary, so its own
        # producer must clean it or a check code carrying a
        # banned token reaches the channel.
        import withheld_page
        text = withheld_page.cosmetic_disclosure([
            {"id": "acq-xg-fresh", "blocking": False,
             "status": "FAIL"},
            {"id": "rep-fixtures", "blocking": False,
             "status": "PENDING"}])
        self.assertEqual(
            reader_wording.scan_channel_text(text, "telegram"), [],
            text)
        self.assertIn("expected goals", text)
        self.assertIn("rep-fixtures PENDING", text)

    def test_feeling_lucky_payload_cleans_source_file(self):
        import create_whatsapp_jobs as cw
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "2026-12-25")
            os.makedirs(run)
            with open(os.path.join(
                    run, "feeling_lucky_code.json"), "w") as f:
                json.dump({"code": "XYZ123"}, f)
            path = os.path.join(run, "feeling_lucky_message.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("Feeling Lucky 07:00 WAT, code XYZ123, "
                        "+3 pts.\n")
            payload = cw.build_feeling_lucky_payload(
                run, "2026-12-25")
            with open(path, encoding="utf-8") as f:
                sent = f.read()
        self.assertEqual(payload["delivery_text_source"], path)
        self.assertEqual(
            reader_wording.scan_channel_text(sent, "whatsapp",
                              exact_values=["XYZ123"]), [],
            sent)
        self.assertIn("XYZ123", sent)
        self.assertIn("Nigerian time", sent)


class ReviewBlockerTests(unittest.TestCase):
    def test_multiply_encoded_entities_clean_stably(self):
        once = reader_wording.clean_and_scan_channel(
            "Fish &amp;amp; Chips at 07:00 &amp;#87;AT, "
            "one &amp;#8212; two", "telegram")
        twice = reader_wording.clean_and_scan_channel(
            once, "telegram")
        self.assertEqual(once, twice)
        self.assertIn("Fish & Chips", once)
        self.assertIn("07:00 Nigerian time", once)
        self.assertIn("one - two", once)
        findings = reader_wording.scan_channel_text(
            "at 07:00 &amp;#87;AT", "telegram")
        self.assertEqual({f["token"] for f in findings}, {"WAT"})

    def test_path_prefix_false_mask_does_not_hide_shorthand(self):
        cleaned = reader_wording.clean_and_scan_channel(
            "see profiles/WAT at 07:00", "telegram")
        self.assertNotIn("WAT", cleaned)
        self.assertIn("Nigerian time", cleaned)

    def test_checkbox_value_exact_meta_description_reader(self):
        doc = ("<meta name='description' "
               "content='Board 07:00 WAT +3 pts'>"
               "<input type='checkbox' value='WAT_pts'>"
               "<input type='submit' value='Send WAT'>")
        cleaned = reader_wording.clean_and_scan(doc, "report")
        self.assertIn(
            "content='Board 07:00 Nigerian time +3 points'",
            cleaned)
        self.assertIn("value='WAT_pts'", cleaned)
        self.assertIn("value='Send Nigerian time'", cleaned)

    def test_withheld_notice_wording_failure_falls_back(self):
        import create_whatsapp_jobs as cw
        from unittest import mock
        real = cw._clean_channel
        calls = []

        def flaky(text, surface="whatsapp", exact_values=()):
            calls.append(text)
            if len(calls) == 1:
                raise reader_wording.ReaderWordingError(
                    "probe failure")
            return real(text, surface, exact_values)

        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "2026-12-25")
            os.makedirs(run)
            with mock.patch.object(cw, "_clean_channel", flaky):
                payload = cw.build_fixtures_payload(
                    run, "2026-12-25",
                    withheld_reason="Withheld, recorded detail.")
            notice = os.path.join(
                run, "all_fixtures_withheld_2026-12-25.txt")
            with open(notice, encoding="utf-8") as f:
                notice_text = f.read()
        self.assertEqual(payload["delivery_text"], notice_text)
        self.assertIn("withheld", payload["delivery_text"])
        self.assertNotIn("recorded detail",
                         payload["delivery_text"])
        self.assertEqual(
            reader_wording.scan_channel_text(
                payload["delivery_text"], "whatsapp"), [])

    def test_caption_cleans_and_keeps_named_code(self):
        import send_telegram
        caption = send_telegram.clean_caption(
            "Board 07:00 WAT code XYZ123 load "
            "https://www.sportybet.com/ng/?shareCode=XYZ123 "
            "+3 pts")
        self.assertIn("XYZ123", caption)
        self.assertIn("shareCode=XYZ123", caption)
        self.assertIn("Nigerian time", caption)
        self.assertIn("+3 points", caption)

    def test_split_report_cleans_recorded_reason(self):
        import no_bet_split_report as split
        board = {"fixtures": [{
            "home": "Home", "away": "Away", "event_id": "1",
            "goat_card": {"decision": "no_bet"},
            "oracle_card": {"decision": "pick",
                            "market": "Over/Under",
                            "outcome": "Over 1.5"},
            "record": {"chosen_engine": "oracle",
                       "reason": "lb_ev thin at 07:00 WAT, "
                                 "+3 pts"}}]}
        text, splits = split.build_report_text(
            board, "2026-12-25")
        self.assertEqual(len(splits), 1)
        self.assertEqual(
            reader_wording.scan_channel_text(text, "telegram"),
            [], text)
        self.assertIn("Nigerian time", text)

    def test_exact_list_cannot_mask_shorthand(self):
        cleaned = reader_wording.clean_and_scan_channel(
            "Board 07:00 WAT, +3 pts, xG rising, code XYZ123",
            "telegram",
            exact_values=["WAT", "pts", "xG", "XYZ123"])
        self.assertIn("Nigerian time", cleaned)
        self.assertIn("+3 points", cleaned)
        self.assertIn("expected goals rising", cleaned)
        self.assertIn("code XYZ123", cleaned)

    def test_caption_code_label_without_link_keeps_code(self):
        import send_telegram
        caption = send_telegram.clean_caption(
            "Board 07:00 WAT, SportyBet code: XYZ123, +3 pts")
        self.assertIn("code: XYZ123", caption)
        self.assertIn("Nigerian time", caption)
        self.assertIn("+3 points", caption)

    def test_residual_panel_shorthand_is_banned_and_cleaned(self):
        # Second review blocker: touched report panels still
        # carried short forms the banned list omitted, so a
        # scan zero proved less than it claimed.
        text = ("Engine weight w-hat 0.2, 95% CI [0.1, 0.3], "
                "Brier diff -0.01, log-loss diff 0.02, "
                "R12 sample bars, top5 tier, blend vs market, "
                "de-vigged close, gain 0.03 nats")
        findings = reader_wording.scan_channel_text(
            text, "report")
        tokens = {f["token"] for f in findings}
        self.assertTrue(
            {"w-hat", "CI", "diff", "log-loss", "R12",
             "top5", "vs", "de-vigged", "nats"} <= tokens,
            findings)
        cleaned = reader_wording.clean_and_scan_channel(
            text, "report")
        for plain in ("learned engine weight",
                      "confidence interval",
                      "Brier difference",
                      "log loss difference",
                      "sample size requirements",
                      "top five tier",
                      "against market",
                      "with bookmaker margin removed close",
                      "natural log units"):
            self.assertIn(plain, cleaned)

    def test_information_panel_prints_plain_words(self):
        import build_report
        with tempfile.TemporaryDirectory() as run:
            record = {
                "overall": {
                    "w_hat": 0.2, "w_ci": [0.1, 0.3],
                    "w_hat_prior": 0.1, "brier_diff": -0.01,
                    "brier_diff_ci": [-0.02, 0.0],
                    "logloss_diff": 0.02,
                    "logloss_diff_ci": [0.0, 0.04]},
                "by_tier": {"top5": {
                    "n": 10, "w_hat": 0.2, "w_ci": [0.1, 0.3],
                    "brier_diff": -0.01,
                    "brier_diff_ci": [-0.02, 0.0],
                    "logloss_diff": 0.02,
                    "clv_coverage": 0.9,
                    "clv_mean_log": 0.01}},
                "claims_recommendation": {},
                "r12_bars": {"days_met": False,
                             "picks_met": False},
                "n_primary": 10, "days_primary": 3}
            with open(os.path.join(
                    run, "information_test.json"), "w") as f:
                json.dump(record, f)
            panel = build_report._information_test_html(run)
        cleaned = reader_wording.clean_and_scan(panel, "report")
        for plain in ("Learned engine weight",
                      "confidence interval",
                      "top five leagues",
                      "Sample size requirements"):
            self.assertIn(plain, cleaned)
        for short in ("w-hat", " CI ", " diff ", "diff,",
                      "R12", "top5"):
            self.assertNotIn(short, cleaned)

    def test_exact_banned_code_masks_only_code_occurrence(self):
        cleaned = reader_wording.clean_and_scan_channel(
            "SportyBet code: diff. Brier diff here, top5 tier.",
            "telegram", exact_values=["diff"])
        self.assertIn("code: diff", cleaned)
        self.assertIn("Brier difference here", cleaned)
        self.assertIn("top five tier", cleaned)
        findings = reader_wording.scan_channel_text(
            "SportyBet code: diff. Brier diff here.",
            "telegram", exact_values=["diff"])
        self.assertEqual(
            [f["token"] for f in findings], ["diff"], findings)

    def test_exact_banned_code_formats(self):
        link = ("https://www.sportybet.com/ng/?shareCode=diff"
                "&c=web")
        long_cancelled = (
            "Cancelled codes, do not use: "
            + "; ".join(
                "Slip %d code: WAT%03d" % (i, i)
                for i in range(8))
            + "; Steady 5 code: diff. These codes are "
              "cancelled or superseded. Do not load them.")
        cases = (
            "Steady 5 diff " + link,
            "Steady 5 diff\n" + link,
            "Steady 5 diff - " + link,
            "Steady 5 diff: " + link,
            "Steady 5 diff, " + link,
            "Steady 5 (diff) " + link,
            "Steady 5 diff | " + link,
            long_cancelled,
            "Reissued code: wat999 (reissue of code: diff).",
            "Codes\ndiff\nBold 10 XYZ123",
            "Codes\r\ndiff\r\nBold 10 XYZ123",
        )
        for text in cases:
            cleaned = reader_wording.clean_and_scan_channel(
                text, "telegram", exact_values=["diff"])
            self.assertIn("diff", cleaned, text)
            self.assertNotIn("difference", cleaned, text)
        labelled = ("SportyBet code: diff " + link
                    + " Brier diff favours the engine.")
        cleaned = reader_wording.clean_and_scan_channel(
            labelled, "telegram", exact_values=["diff"])
        self.assertIn("code: diff", cleaned)
        self.assertIn("Brier difference favours", cleaned)
        findings = reader_wording.scan_channel_text(
            labelled, "telegram", exact_values=["diff"])
        self.assertEqual(
            [f["token"] for f in findings], ["diff"], labelled)
        for prose in ("diff in Brier score favours the engine.",
                      "Evidence: diff favours the engine.",
                      "The cancelled fixture shows diff in "
                      "Brier score."):
            cleaned = reader_wording.clean_and_scan_channel(
                prose, "telegram", exact_values=["diff"])
            self.assertIn("difference", cleaned, prose)
            findings = reader_wording.scan_channel_text(
                prose, "telegram", exact_values=["diff"])
            self.assertEqual(
                [f["token"] for f in findings], ["diff"], prose)

    def test_prose_beside_unrelated_link_still_scans(self):
        unrelated = "https://example.com/report"
        for text in (
                "Brier diff here " + unrelated,
                unrelated + " Brier diff here",
                "Brier diff: " + unrelated,
                unrelated + ": diff in Brier score"):
            cleaned = reader_wording.clean_and_scan_channel(
                text, "telegram", exact_values=["diff"])
            self.assertIn("difference", cleaned, text)
            findings = reader_wording.scan_channel_text(
                text, "telegram", exact_values=["diff"])
            self.assertEqual(
                [f["token"] for f in findings], ["diff"], text)

    def test_case_families_and_estimated_arrival_are_banned(self):
        text = (
            "DIFF NATS TOP5 MIN MAX VS PTS XG ETA. "
            "Vs Pts Ev Llm Roi Npa Ppg Wdl Clv Utc Srl Ci "
            "Wat Eta eta.")
        cleaned = reader_wording.clean_and_scan_channel(
            text, "telegram")
        for words in (
                "Difference", "Natural log units", "Top five",
                "Minimum", "Maximum", "Against", "Points",
                "Expected goals", "Estimated arrival time",
                "Value margin", "Language model",
                "Return on stakes", "Not publicly available",
                "Points per game", "Wins, draws and losses",
                "Closing line value",
                "Coordinated Universal Time",
                "Simulated reality league",
                "Confidence interval", "Nigerian time",
                "estimated arrival time"):
            self.assertIn(words, cleaned)
        self.assertEqual(
            reader_wording.scan_channel_text(cleaned, "telegram"),
            [])

    def test_harm_full_word_is_not_shorthand(self):
        cleaned = reader_wording.clean_and_scan_channel(
            "HARM was checked. Harm and harm are full words.",
            "telegram")
        self.assertEqual(
            cleaned,
            "harm was checked. Harm and harm are full words.")
        self.assertEqual(
            reader_wording.scan_channel_text(cleaned, "telegram"),
            [])
    def test_report_exact_codes_cover_every_printed_code(self):
        import build_report
        exact = build_report._report_exact_codes(
            {"3 odds": "NEW111"},
            {"slips": [{"code": "NEW222"}],
             "cancelled_codes": [
                 {"category": "Bold 10", "code": "DIFF11"}]},
            {"slips": [{"category": "NONSENIOR",
                        "code": "TOP511"}],
             "codes": {"Overnight": "NATS11"}},
            [("3 odds", "DEVIG1")])
        for code in ("NEW111", "NEW222", "DIFF11", "TOP511",
                     "NATS11", "DEVIG1"):
            self.assertIn(code, exact)
        banner = (
            "<li>3 odds SportyBet code: <b>DEVIG1</b></li>"
            "<p>Non senior code: TOP511 beside its link.</p>")
        cleaned = reader_wording.clean_and_scan(
            banner, "report", exact_values=exact)
        self.assertIn("<b>DEVIG1</b>", cleaned)
        self.assertIn("code: TOP511", cleaned)

    def test_capitalised_residual_forms_are_banned(self):
        cleaned = reader_wording.clean_and_scan_channel(
            "Min -6, Max +12, Devig result, Nb corners, "
            "Diff here, Nats there, Top5 tier, DEVIG note.",
            "telegram")
        self.assertIn("Minimum -6", cleaned)
        self.assertIn("Maximum +12", cleaned)
        self.assertIn("Bookmaker margin removal result", cleaned)
        self.assertIn("Negative binomial corners", cleaned)
        self.assertIn("Difference here", cleaned)
        self.assertIn("Natural log units there", cleaned)
        self.assertIn("Top five tier", cleaned)
        self.assertIn("Bookmaker margin removal note", cleaned)

    def test_lower_and_unhyphenated_forms_are_banned(self):
        findings = reader_wording.scan_channel_text(
            "nb corners, devig result, min -6, max +12",
            "telegram")
        self.assertEqual(
            {f["token"] for f in findings},
            {"nb", "devig", "min", "max"}, findings)
        cleaned = reader_wording.clean_and_scan_channel(
            "nb corners, devig result, min -6, max +12",
            "telegram")
        self.assertIn("negative binomial corners", cleaned)
        self.assertIn("bookmaker margin removal result", cleaned)
        self.assertIn("minimum -6", cleaned)
        self.assertIn("maximum +12", cleaned)

    def test_negative_binomial_corners_model_name_restored(self):
        import build_report
        with tempfile.TemporaryDirectory() as run:
            record = {"slices": {
                "calibration_ladder": {
                    "families": {}, "n_primary": 10,
                    "days_primary": 3,
                    "learned_blend_weight": {"w_hat": 0.0}},
                "nb_corners": {"fixtures_recorded": 12}}}
            with open(os.path.join(
                    run, "p1_shadow_report.json"), "w") as f:
                json.dump(record, f)
            panel = build_report.p1_shadow_section(run_dir=run)
        cleaned = reader_wording.clean_and_scan(panel, "report")
        self.assertIn(
            "negative binomial corners model and Dixon-Coles "
            "probability spaces", cleaned)
        self.assertNotIn("Note: corners", cleaned)
        self.assertIn(
            "negative binomial corners 12 fixtures", cleaned)
        self.assertNotIn("nb corners", cleaned)


if __name__ == "__main__":
    unittest.main()
