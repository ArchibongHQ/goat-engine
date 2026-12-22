"""Trinity record and Token Pass Plus router, behind mocked transport only.

The Trinity is the three operator record for this system. Oracle the Father
is the original engine and works exactly as imported. GOAT the Son is the
improved engine and must prove improvement on settled evidence. Arbiter the
Holy Ghost is the final checker, which fact-checks both analyses, chooses
the pick that aligns best with all combined data, and signs the slip
manifest, while deterministic code populates slips and books. The Trinity
names are internal first. Public copy uses the plain public labels.

This router classifies every model call by job type, difficulty, latency
need, context size, and stakes, assigns the default model for that class,
protects the board allowance reserve first, caps subscriber chat so it can
never borrow the board reserve, leaves coding the leftover allowance only,
enforces a quota for each subscriber, strips personal data and secret
shaped fields before any transport call, and falls back deterministically
or by template on cap, error, or timeout. There is no paid fallback. When
the allowance is gone, calls stop and the fallback answers, honestly
recorded as no model run. No model holds a credential, and this module
holds no credential either.

Nothing here is bought and no key is captured. The only working transport
is the mocked transport. The live transport refuses plainly until the
owner approves purchase and key capture at wiring time.
"""

import copy
import hashlib
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "trinity_config.json")

JOB_CATEGORIES = {
    "arbiter_judgement": "board",
    "verifier_reshaping": "board",
    "news_reshaping": "board",
    "gap_filling": "board",
    "failure_maker": "failure",
    "failure_checker": "failure",
    "report_writing": "report",
    "daily_learning_report": "report",
    "subscriber_chat": "subscriber_chat",
    "coding": "coding",
}

JOB_OPERATORS = {
    "arbiter_judgement": "arbiter",
    "verifier_reshaping": "goat",
    "news_reshaping": "goat",
    "gap_filling": "goat",
    "failure_maker": "goat",
    "failure_checker": "goat",
    "report_writing": "goat",
    "daily_learning_report": "goat",
    "subscriber_chat": "goat",
    "coding": "goat",
}

DIFFICULTIES = ("easy", "standard", "hard")
LATENCY_NEEDS = ("relaxed", "standard", "urgent")
CONTEXT_SIZES = ("small", "standard", "large")
STAKES = ("low", "standard", "high", "board_blocking")
OPERATORS = ("oracle", "goat", "arbiter")

# Jobs whose fallback is a fixed template answer. Every other job falls
# back to a deterministic code path. Neither fallback spends paid credits.
TEMPLATE_FALLBACK_JOBS = ("report_writing", "daily_learning_report",
                          "subscriber_chat")

DEFAULT_OPERATORS = [
    {
        "key": "oracle",
        "internal_name": "Oracle the Father",
        "public_label": "Original engine",
        "role": ("The first engine. It works exactly as imported, with "
                 "nothing changed, and gives a second complete judgement "
                 "on the same frozen evidence."),
        "holds_credential": False,
    },
    {
        "key": "goat",
        "internal_name": "GOAT the Son",
        "public_label": "Improved engine",
        "role": ("The improved engine. It must prove better analysis, "
                 "accuracy, and hit rates on settled evidence rather "
                 "than claim them."),
        "holds_credential": False,
    },
    {
        "key": "arbiter",
        "internal_name": "Arbiter the Holy Ghost",
        "public_label": "Final checker",
        "role": ("The final checker. It fact-checks and verifies both "
                 "analyses, chooses the pick that aligns best with all "
                 "combined data, signs the slip manifest, and logs every "
                 "issue it observes, while deterministic code populates "
                 "slips and books."),
        "holds_credential": False,
    },
]

_DROP_KEY_PARTS = (
    "api_key", "apikey", "password", "passwd", "secret", "authorization",
    "cookie", "credential", "private_key", "access_token", "refresh_token",
    "session_token", "bearer", "email", "phone", "subscriber_id",
    "user_id", "customer_id", "address", "date_of_birth", "dob", "bvn",
    "nin", "card_number", "account_number", "full_name", "first_name",
    "last_name",
)

_SECRET_TEXT_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}\b", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\+?\d[\d\s\-]{8,}\d"),
)


class TransportFailure(Exception):
    """A transport failure whose kind is cap, error, or timeout."""

    def __init__(self, kind, message=""):
        super().__init__(message or kind)
        self.kind = kind


class LiveTransportRefused(RuntimeError):
    """Raised when the live transport is called before owner approval."""


def load_config(path=None):
    """Load and validate the router configuration from disk."""
    with open(path or CONFIG_PATH, "r", encoding="utf-8") as handle:
        config = json.load(handle)
    validate_config(config)
    return config


def validate_config(config):
    """Refuse any configuration that breaks a settled decision."""
    if config.get("paid_fallback_enabled"):
        raise ValueError(
            "Paid fallback is not approved. The router must fall back "
            "deterministically or by template and never spend paid credits.")
    shares = config.get("budget_shares") or {}
    if not shares or shares.get("board", 0) <= 0:
        raise ValueError("The board budget share must be reserved first.")
    if sum(shares.values()) > 1.0 + 1e-9:
        raise ValueError("Budget shares must not exceed the whole allowance.")
    route = config.get("subscriber_chat_route", "gemini")
    if route not in ("gemini", "token_pass", "hybrid"):
        raise ValueError("Unknown subscriber chat route: %s" % route)
    return config


def trinity_record(config=None):
    """Return the Trinity operator record, internal names first."""
    operators = (config or {}).get("operators") or DEFAULT_OPERATORS
    return {
        "internal_names_first": True,
        "public_copy": "plain",
        "operators": copy.deepcopy(operators),
    }


def sanitize_payload(value):
    """Strip personal data and secret shaped fields from a payload.

    Keys naming a credential, a contact detail, or a person are dropped
    with their values. Secret shaped text inside remaining strings, such
    as a key, a bearer token, an email address, or a phone number, is
    replaced before any transport call sees the payload.
    """
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered == "token" or any(part in lowered
                                         for part in _DROP_KEY_PARTS):
                continue
            cleaned[key] = sanitize_payload(item)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [sanitize_payload(item) for item in value]
    if isinstance(value, str):
        text = value
        for pattern in _SECRET_TEXT_PATTERNS:
            text = pattern.sub("[removed]", text)
        return text
    return value


class MockTransport:
    """Deterministic mocked transport. It calls nothing and spends nothing.

    Failures can be injected per model identifier as the word cap, error,
    or timeout, so cap fallback, error fallback, and timeout fallback are
    proven before any live reliance. Every call it receives is recorded
    after sanitising, which lets tests prove nothing personal or secret
    shaped reached the transport.
    """

    def __init__(self, failures=None, reply="Mocked model reply."):
        self.failures = dict(failures or {})
        self.reply = reply
        self.calls = []

    def __call__(self, model, payload):
        self.calls.append({"model": model, "payload": copy.deepcopy(payload)})
        failure = self.failures.get(model)
        if failure == "timeout":
            raise TimeoutError("Mocked transport timed out.")
        if failure in ("cap", "error"):
            raise TransportFailure(failure, "Mocked transport %s." % failure)
        return {"text": self.reply, "model": model, "mocked": True}


class LiveTransport:
    """The live transport, which refuses until wiring time approval.

    Purchase and key capture return to the owner at wiring time. Until
    that approval exists, every live call refuses plainly and no
    credential is read, held, or sent anywhere.
    """

    def __call__(self, model, payload):
        raise LiveTransportRefused(
            "Live transport is not approved. Token Pass Plus purchase and "
            "key capture return to the owner at wiring time, so this "
            "router runs behind mocked transport only.")


class TrinityRouter:
    """Classify, budget, quota, sanitise, call, and honestly record."""

    def __init__(self, config=None, transport=None):
        self.config = validate_config(config or load_config())
        self.transport = transport if transport is not None else MockTransport()
        self.records = []
        self._subscriber_units = {}

    # -- classification -------------------------------------------------

    def classify(self, request):
        """Classify one call and assign its default model.

        The classification names the job type, difficulty, latency need,
        context size, stakes, budget category, operator, and model. No
        human chooses a model per call. The owner approves these rules
        and the router applies them.
        """
        job = request.get("job_type")
        if job not in JOB_CATEGORIES:
            raise ValueError("Unknown job type: %r" % (job,))
        difficulty = self._dimension(request, "difficulty", DIFFICULTIES,
                                     "standard")
        latency = self._dimension(request, "latency_need", LATENCY_NEEDS,
                                  "standard")
        context = self._dimension(request, "context_size", CONTEXT_SIZES,
                                  "standard")
        stakes = self._dimension(request, "stakes", STAKES, "standard")
        operator = request.get("operator") or JOB_OPERATORS[job]
        if operator not in OPERATORS:
            raise ValueError("Unknown operator: %r" % (operator,))
        return {
            "job_type": job,
            "difficulty": difficulty,
            "latency_need": latency,
            "context_size": context,
            "stakes": stakes,
            "budget_category": JOB_CATEGORIES[job],
            "operator": operator,
            "model": self._default_model(job, difficulty, latency, context,
                                         request),
        }

    @staticmethod
    def _dimension(request, name, allowed, default):
        value = request.get(name) or default
        if value not in allowed:
            raise ValueError("Unknown %s: %r" % (name, value))
        return value

    def _default_model(self, job, difficulty, latency, context, request):
        if job == "arbiter_judgement":
            # Kimi K3.1 Pro judges. Deterministic verification runs first
            # in the caller, and deterministic fallback answers when the
            # model is unavailable or out of allowance.
            return "kimi-k3.1-pro"
        if job == "failure_maker":
            return "glm-5.3"
        if job == "failure_checker":
            # Kimi checks hard failure disputes. The checker is never the
            # same model verdict as the maker on hard cases.
            return "kimi-k3.1-pro" if difficulty == "hard" else "glm-5.3"
        if job == "gap_filling":
            return "glm-5.3"
        if job == "verifier_reshaping":
            # Ergo 1.0 reshapes structured extraction. DeepSeek V4.1
            # Flash carries bulk batches with large context.
            return "deepseek-v4.1-flash" if context == "large" else "ergo-1.0"
        if job == "news_reshaping":
            return "ergo-1.0" if request.get("structured") else "deepseek-v4.1-flash"
        if job == "report_writing":
            return "glm-5.3-flash" if latency == "urgent" else "deepseek-v4.1-flash"
        if job == "daily_learning_report":
            return "glm-5.3"
        if job == "coding":
            # GLM 5.3 codes, last in budget priority.
            return "glm-5.3"
        if job == "subscriber_chat":
            # Gemini stays the subscriber chat model for testing until
            # launch. The owner dashboard switch chooses the route, and
            # this configuration value is what that switch will write.
            route = self.config.get("subscriber_chat_route", "gemini")
            if route == "token_pass":
                return "deepseek-v4.1-flash"
            if route == "hybrid" and difficulty == "hard":
                return "glm-5.3"
            return "gemini"
        raise ValueError("Unknown job type: %r" % (job,))

    # -- allowance accounting -------------------------------------------

    def _allowance(self):
        return float(self.config.get("monthly_allowance_units", 0))

    def _spent(self, category=None):
        return sum(record["units_charged"] for record in self.records
                   if category is None
                   or record["budget_category"] == category)

    def _category_cap(self, category):
        share = float(self.config["budget_shares"].get(category, 0))
        return share * self._allowance()

    def _budget_refusal(self, classification, units):
        """Return a refusal reason, or None when the call may proceed.

        The board reserve is protected first. Subscriber chat is capped
        at its share and can never borrow the board reserve. Report
        writing sheds first at high burn. Coding takes leftover allowance
        only, meaning its own share and whatever remains after the board
        reserve and every other category spend are honoured.
        """
        category = classification["budget_category"]
        total_spent = self._spent()
        if category == "report":
            shed_at = float(self.config.get("report_shed_at_fraction", 0.8))
            if self._allowance() and total_spent / self._allowance() >= shed_at:
                return "report_shed"
        if category == "board":
            # Board work holds first claim. Its reserved share is the
            # floor, and it may use allowance other categories have not
            # spent, because protecting the board is the point of the
            # reserve. It may never exceed the whole allowance.
            if total_spent + units > self._allowance():
                return "budget_cap"
            return None
        if self._spent(category) + units > self._category_cap(category):
            return "budget_cap"
        if category == "coding":
            board_reserve = self._category_cap("board")
            leftover = self._allowance() - board_reserve - total_spent
            if units > leftover:
                return "budget_cap"
        if total_spent + units > self._allowance():
            return "budget_cap"
        return None

    def _estimate_units(self, request, classification):
        """Estimate weighted allowance units for one call."""
        if request.get("estimated_units") is not None:
            return float(request["estimated_units"])
        prompt = str(request.get("prompt") or "")
        tokens = max(1, math.ceil(len(prompt) / 4))
        model = classification["model"]
        multiplier = float((self.config.get("models", {}).get(model) or {})
                           .get("unit_multiplier", 1.0))
        return tokens * multiplier

    # -- routing ----------------------------------------------------------

    def route(self, request, now=None):
        """Route one call, or fall back honestly without spending.

        The result always names whether a model ran, which model was
        assigned, what was charged, and, on fallback, whether the
        fallback was deterministic or by template and why. Paid fallback
        is never used. A live transport refusal is raised, not hidden,
        because silently answering would pretend a live route exists.
        """
        now = now or datetime.now(timezone.utc)
        classification = self.classify(request)
        job = classification["job_type"]
        model = classification["model"]
        units = self._estimate_units(request, classification)
        # Gemini chat testing runs outside the Token Pass allowance, so
        # it charges no allowance units. Its per subscriber quota still
        # counts, and a switched Token Pass route charges its capped
        # share like every other category.
        charges_allowance = model != "gemini"
        charged = units if charges_allowance else 0.0

        refusal = None
        subscriber_key = None
        if job == "subscriber_chat":
            subscriber_key = self._subscriber_key(request)
            quota = float(self.config.get("per_subscriber_quota_units", 0))
            used = self._subscriber_units.get(subscriber_key, 0.0)
            if quota and used + units > quota:
                refusal = "subscriber_quota"
        if refusal is None and charges_allowance:
            refusal = self._budget_refusal(classification, charged)

        if refusal is not None:
            return self._fallback(classification, refusal, now)

        payload = sanitize_payload({
            "prompt": request.get("prompt") or "",
            "payload": request.get("payload") or {},
            "job_type": job,
        })
        try:
            reply = self.transport(model, payload)
        except LiveTransportRefused:
            raise
        except TimeoutError:
            return self._fallback(classification, "transport_timeout", now)
        except TransportFailure as failure:
            reason = "transport_cap" if failure.kind == "cap" else "transport_error"
            return self._fallback(classification, reason, now)

        if subscriber_key is not None:
            self._subscriber_units[subscriber_key] = (
                self._subscriber_units.get(subscriber_key, 0.0) + units)
        result = {
            "model_ran": True,
            "model": model,
            "job_type": job,
            "budget_category": classification["budget_category"],
            "operator": classification["operator"],
            "classification": classification,
            "units_charged": charged,
            "fallback_kind": None,
            "fallback_reason": None,
            "paid_fallback_used": False,
            "reply": reply,
        }
        self._record(result, now)
        return result

    def _fallback(self, classification, reason, now):
        job = classification["job_type"]
        kind = "template" if job in TEMPLATE_FALLBACK_JOBS else "deterministic"
        result = {
            "model_ran": False,
            "model": classification["model"],
            "job_type": job,
            "budget_category": classification["budget_category"],
            "operator": classification["operator"],
            "classification": classification,
            "units_charged": 0.0,
            "fallback_kind": kind,
            "fallback_reason": reason,
            "paid_fallback_used": False,
            "reply": None,
        }
        self._record(result, now)
        return result

    def _record(self, result, now):
        self.records.append({
            "at": now,
            "job_type": result["job_type"],
            "model": result["model"],
            "operator": result["operator"],
            "budget_category": result["budget_category"],
            "model_ran": result["model_ran"],
            "units_charged": result["units_charged"],
            "fallback_kind": result["fallback_kind"],
            "fallback_reason": result["fallback_reason"],
            "paid_fallback_used": False,
        })

    @staticmethod
    def _subscriber_key(request):
        """Hash the subscriber identity so records hold no personal data."""
        raw = str(request.get("subscriber_id") or "anonymous")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    # -- burn reporting ---------------------------------------------------

    def burn_summary(self, period_start=None, period_end=None, now=None):
        """Report allowance burn by job, model, and operator.

        The summary names total units, the fraction of the monthly
        allowance used, burn grouped by job, by model, by operator, and
        by budget category, the projected exhaustion moment at the
        current burn rate, and which alert thresholds have been crossed.
        The dashboard allowance monitor reads this summary. Nothing here
        spends, buys, or holds a credential.
        """
        now = now or datetime.now(timezone.utc)
        total = self._spent()
        allowance = self._allowance()
        fraction = total / allowance if allowance else 0.0
        summary = {
            "total_units": total,
            "allowance_units": allowance,
            "fraction_used": fraction,
            "by_job": self._group("job_type"),
            "by_model": self._group("model"),
            "by_operator": self._group("operator"),
            "by_budget_category": self._group("budget_category"),
            "fallback_count": sum(1 for record in self.records
                                  if not record["model_ran"]),
            "alerts_crossed": [threshold for threshold in
                               self.config.get("alert_thresholds", [])
                               if fraction >= threshold],
            "projected_exhaustion": None,
        }
        if period_start is not None and total > 0 and now > period_start:
            elapsed = now - period_start
            rate = total / elapsed.total_seconds()
            if rate > 0:
                remaining_seconds = (allowance - total) / rate
                summary["projected_exhaustion"] = now + timedelta(
                    seconds=max(0.0, remaining_seconds))
        return summary

    def _group(self, field):
        grouped = {}
        for record in self.records:
            if record["units_charged"]:
                grouped[record[field]] = (grouped.get(record[field], 0.0)
                                          + record["units_charged"])
        return grouped
