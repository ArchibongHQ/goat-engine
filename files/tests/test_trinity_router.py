import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import trinity_router as tr


def make_router(config_overrides=None, transport=None):
    config = tr.load_config()
    if config_overrides:
        for key, value in config_overrides.items():
            if isinstance(value, dict) and isinstance(config.get(key), dict):
                config[key].update(value)
            else:
                config[key] = value
    return tr.TrinityRouter(config=config, transport=transport or tr.MockTransport())


def request(job, **extra):
    base = {"job_type": job, "prompt": "Assess the frozen evidence.", "estimated_units": 10}
    base.update(extra)
    return base


class TestTrinityRecord(unittest.TestCase):
    def test_internal_names_and_plain_public_labels(self):
        record = tr.trinity_record()
        self.assertTrue(record["internal_names_first"])
        names = [(item["internal_name"], item["public_label"]) for item in record["operators"]]
        self.assertEqual(names, [
            ("Oracle the Father", "Original engine"),
            ("GOAT the Son", "Improved engine"),
            ("Arbiter the Holy Ghost", "Final checker"),
        ])
        for item in record["operators"]:
            self.assertNotIn("Father", item["public_label"])
            self.assertNotIn("Son", item["public_label"])
            self.assertNotIn("Holy Ghost", item["public_label"])

    def test_no_operator_holds_a_credential(self):
        for item in tr.trinity_record()["operators"]:
            self.assertFalse(item["holds_credential"])


class TestClassificationAndDefaults(unittest.TestCase):
    def test_classification_normalises_every_dimension(self):
        router = make_router()
        result = router.classify(request(
            "arbiter_judgement", difficulty="hard", latency_need="urgent",
            context_size="large", stakes="board_blocking"))
        self.assertEqual(result["job_type"], "arbiter_judgement")
        self.assertEqual(result["difficulty"], "hard")
        self.assertEqual(result["latency_need"], "urgent")
        self.assertEqual(result["context_size"], "large")
        self.assertEqual(result["stakes"], "board_blocking")
        self.assertEqual(result["budget_category"], "board")
        self.assertEqual(result["operator"], "arbiter")

    def test_unknown_job_and_bad_dimension_are_refused(self):
        router = make_router()
        with self.assertRaises(ValueError):
            router.classify(request("unknown_job"))
        with self.assertRaises(ValueError):
            router.classify(request("coding", difficulty="impossible"))

    def test_default_models_by_job(self):
        router = make_router()
        expected = {
            "arbiter_judgement": "kimi-k3.1-pro",
            "failure_maker": "glm-5.3",
            "gap_filling": "glm-5.3",
            "verifier_reshaping": "ergo-1.0",
            "news_reshaping": "deepseek-v4.1-flash",
            "report_writing": "deepseek-v4.1-flash",
            "coding": "glm-5.3",
            "subscriber_chat": "gemini",
        }
        for job, model in expected.items():
            with self.subTest(job=job):
                self.assertEqual(router.classify(request(job))["model"], model)

    def test_hard_failure_checking_uses_kimi_and_standard_uses_glm(self):
        router = make_router()
        hard = router.classify(request("failure_checker", difficulty="hard"))
        standard = router.classify(request("failure_checker", difficulty="standard"))
        self.assertEqual(hard["model"], "kimi-k3.1-pro")
        self.assertEqual(standard["model"], "glm-5.3")

    def test_bulk_verifier_and_structured_news_use_flash_and_ergo(self):
        router = make_router()
        bulk = router.classify(request("verifier_reshaping", context_size="large"))
        structured = router.classify(request("news_reshaping", structured=True))
        self.assertEqual(bulk["model"], "deepseek-v4.1-flash")
        self.assertEqual(structured["model"], "ergo-1.0")

    def test_daily_learning_report_uses_glm(self):
        router = make_router()
        self.assertEqual(router.classify(request("daily_learning_report"))["model"], "glm-5.3")

    def test_subscriber_route_switch_options(self):
        gemini = make_router()
        self.assertEqual(gemini.classify(request("subscriber_chat"))["model"], "gemini")
        token_pass = make_router({"subscriber_chat_route": "token_pass"})
        self.assertEqual(
            token_pass.classify(request("subscriber_chat"))["model"], "deepseek-v4.1-flash")
        hybrid = make_router({"subscriber_chat_route": "hybrid"})
        self.assertEqual(
            hybrid.classify(request("subscriber_chat", difficulty="hard"))["model"], "glm-5.3")
        self.assertEqual(hybrid.classify(request("subscriber_chat"))["model"], "gemini")


class TestBudgetShares(unittest.TestCase):
    def test_board_reserve_is_protected_from_subscriber_chat(self):
        router = make_router({
            "monthly_allowance_units": 100,
            "subscriber_chat_route": "token_pass",
            "per_subscriber_quota_units": 1000,
        })
        # The subscriber share is twenty units of the hundred unit allowance.
        first = router.route(request("subscriber_chat", estimated_units=20,
                                     subscriber_id="subscriber-one"))
        self.assertTrue(first["model_ran"])
        second = router.route(request("subscriber_chat", estimated_units=1,
                                      subscriber_id="subscriber-two"))
        self.assertFalse(second["model_ran"])
        self.assertEqual(second["fallback_kind"], "template")
        self.assertEqual(second["fallback_reason"], "budget_cap")
        # Board work still has its reserved share untouched.
        board = router.route(request("arbiter_judgement", estimated_units=50))
        self.assertTrue(board["model_ran"])

    def test_coding_is_leftover_only_and_capped_by_its_share(self):
        router = make_router({"monthly_allowance_units": 100})
        first = router.route(request("coding", estimated_units=5))
        self.assertTrue(first["model_ran"])
        second = router.route(request("coding", estimated_units=1))
        self.assertFalse(second["model_ran"])
        self.assertEqual(second["fallback_reason"], "budget_cap")
        self.assertEqual(second["fallback_kind"], "deterministic")

    def test_coding_cannot_touch_board_reserve_when_others_spent(self):
        router = make_router({
            "monthly_allowance_units": 100,
            "subscriber_chat_route": "token_pass",
            "per_subscriber_quota_units": 1000,
        })
        router.route(request("failure_maker", estimated_units=20))
        router.route(request("report_writing", estimated_units=5))
        router.route(request("subscriber_chat", estimated_units=20,
                             subscriber_id="subscriber-one"))
        router.route(request("arbiter_judgement", estimated_units=10))
        # Fifty five units are spent and fifty are reserved for the board,
        # so coding has no leftover even though its own share is unspent.
        coding = router.route(request("coding", estimated_units=1))
        self.assertFalse(coding["model_ran"])
        self.assertEqual(coding["fallback_reason"], "budget_cap")

    def test_report_writing_sheds_first_at_high_burn(self):
        router = make_router({"monthly_allowance_units": 100})
        router.route(request("arbiter_judgement", estimated_units=80))
        report = router.route(request("report_writing", estimated_units=1))
        self.assertFalse(report["model_ran"])
        self.assertEqual(report["fallback_reason"], "report_shed")
        self.assertEqual(report["fallback_kind"], "template")

    def test_gemini_chat_does_not_charge_the_allowance(self):
        router = make_router({"monthly_allowance_units": 100})
        result = router.route(request("subscriber_chat", estimated_units=10,
                                      subscriber_id="subscriber-one"))
        self.assertTrue(result["model_ran"])
        self.assertEqual(result["units_charged"], 0)
        self.assertEqual(router.burn_summary()["total_units"], 0)


class TestQuotasAndFallbacks(unittest.TestCase):
    def test_per_subscriber_quota_is_enforced_per_person(self):
        router = make_router({"per_subscriber_quota_units": 15})
        first = router.route(request("subscriber_chat", estimated_units=10,
                                     subscriber_id="subscriber-one"))
        self.assertTrue(first["model_ran"])
        second = router.route(request("subscriber_chat", estimated_units=10,
                                      subscriber_id="subscriber-one"))
        self.assertFalse(second["model_ran"])
        self.assertEqual(second["fallback_reason"], "subscriber_quota")
        other = router.route(request("subscriber_chat", estimated_units=10,
                                     subscriber_id="subscriber-two"))
        self.assertTrue(other["model_ran"])

    def test_cap_error_and_timeout_fall_back_honestly_without_paid_credits(self):
        for failure, reason in (("cap", "transport_cap"), ("error", "transport_error"),
                                ("timeout", "transport_timeout")):
            with self.subTest(failure=failure):
                transport = tr.MockTransport(failures={"kimi-k3.1-pro": failure})
                router = make_router(transport=transport)
                result = router.route(request("arbiter_judgement"))
                self.assertFalse(result["model_ran"])
                self.assertEqual(result["fallback_kind"], "deterministic")
                self.assertEqual(result["fallback_reason"], reason)
                self.assertFalse(result["paid_fallback_used"])
                self.assertEqual(result["units_charged"], 0)
                self.assertEqual(router.records[-1]["fallback_reason"], reason)

    def test_paid_fallback_cannot_be_enabled_in_config(self):
        config = tr.load_config()
        config["paid_fallback_enabled"] = True
        with self.assertRaises(ValueError):
            tr.TrinityRouter(config=config, transport=tr.MockTransport())

    def test_live_transport_refuses_plainly(self):
        live = tr.LiveTransport()
        with self.assertRaises(tr.LiveTransportRefused) as caught:
            live("glm-5.3", {"prompt": "hello"})
        self.assertIn("not approved", str(caught.exception))
        router = make_router(transport=live)
        with self.assertRaises(tr.LiveTransportRefused):
            router.route(request("coding"))


class TestPrivacyStripping(unittest.TestCase):
    def test_personal_and_secret_fields_never_reach_transport(self):
        transport = tr.MockTransport()
        router = make_router(transport=transport)
        router.route(request(
            "subscriber_chat", subscriber_id="subscriber-one",
            payload={
                "email": "person@example.com",
                "phone": "+234 800 000 0000",
                "api_key": "sk-secretvalue",
                "authorization": "Bearer abcdefghijklmnop",
                "nested": {"password": "hunter2", "note": "mail person@example.com"},
                "evidence": "frozen bucket row",
            }))
        sent = repr(transport.calls)
        for leaked in ("person@example.com", "sk-secretvalue", "hunter2",
                       "subscriber-one", "Bearer abcdefghijklmnop", "+234"):
            self.assertNotIn(leaked, sent)
        self.assertIn("frozen bucket row", sent)

    def test_sanitiser_scrubs_secret_shaped_text(self):
        cleaned = tr.sanitize_payload({"prompt": "key sk-1234567890abcdef and a@b.co"})
        self.assertNotIn("sk-1234567890abcdef", cleaned["prompt"])
        self.assertNotIn("a@b.co", cleaned["prompt"])


class TestBurnTracking(unittest.TestCase):
    def test_burn_by_job_model_and_operator_with_projection(self):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        now = start + timedelta(days=10)
        router = make_router({"monthly_allowance_units": 1000})
        router.route(request("arbiter_judgement", estimated_units=100), now=now)
        router.route(request("failure_maker", estimated_units=50), now=now)
        summary = router.burn_summary(period_start=start, period_end=start + timedelta(days=30),
                                      now=now)
        self.assertEqual(summary["total_units"], 150)
        self.assertEqual(summary["by_job"]["arbiter_judgement"], 100)
        self.assertEqual(summary["by_model"]["glm-5.3"], 50)
        self.assertEqual(summary["by_operator"]["arbiter"], 100)
        self.assertEqual(summary["by_operator"]["goat"], 50)
        self.assertAlmostEqual(summary["fraction_used"], 0.15)
        # Fifteen units a day on average exhausts a thousand units in about
        # sixty six days from the period start, so after the period ends.
        self.assertGreater(summary["projected_exhaustion"], start + timedelta(days=30))

    def test_projection_and_alerts_when_burn_is_fast(self):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        now = start + timedelta(days=10)
        router = make_router({"monthly_allowance_units": 200})
        router.route(request("arbiter_judgement", estimated_units=150), now=now)
        summary = router.burn_summary(period_start=start, period_end=start + timedelta(days=30),
                                      now=now)
        self.assertLess(summary["projected_exhaustion"], start + timedelta(days=30))
        self.assertIn(0.5, summary["alerts_crossed"])
        self.assertIn(0.75, summary["alerts_crossed"])

    def test_config_shares_sum_to_the_whole_allowance(self):
        config = tr.load_config()
        self.assertAlmostEqual(sum(config["budget_shares"].values()), 1.0)
        self.assertGreater(config["budget_shares"]["board"],
                           config["budget_shares"]["subscriber_chat"])
        self.assertFalse(config["paid_fallback_enabled"])
        self.assertFalse(config["live_transport_enabled"])
        self.assertEqual(config["subscriber_chat_route"], "gemini")


if __name__ == "__main__":
    unittest.main()
