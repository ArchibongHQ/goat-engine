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

The owner may select the five dollar tier or the twenty dollar Plus tier.
The five dollar tier allows up to one hundred dollars of list price usage
and caps each five hour window at twenty percent of the monthly
allowance. The twenty dollar Plus tier allows up to two hundred dollars
of list price usage and has no five hour window cap. Both tiers are one
shared monthly allowance across featured models. Unused allowance
expires. There is no documented early renewal or top-up. A scoped key
stops with no overage when the allowance is used up. Budget shares, the
board reserve, per subscriber quotas, and fallback behaviour all respect
the selected tier window rule. Selecting a tier buys nothing.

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

try:
    from latest_model import LatestModelResolver
except ImportError:  # package style import in some test runners
    from files.latest_model import LatestModelResolver

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "trinity_config.json")

JOB_CATEGORIES = {
    "arbiter_judgement": "board",
    "verifier_reshaping": "board",
    "news_reshaping": "board",
    "gap_filling": "board",
    "glm_enrichment_verification": "board",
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
    "glm_enrichment_verification": "goat",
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

# The two purchase tiers the owner may select at wiring time. These values
# are the settled tier rules. A configuration that drifts from them is
# refused, so the dashboard and the router can never promise a window
# rule or a usage cap that the selected tier does not carry.
TOKEN_PASS_TIERS = (
    {
        "id": "five-dollar",
        "label": "Token Pass, five dollars a month",
        "monthly_price_usd": 5,
        "list_price_usage_cap_usd": 100,
        "window_hours": 5,
        "window_cap_fraction": 0.2,
        "shared_monthly_allowance": True,
        "unused_allowance_expires": True,
        "early_renewal_or_top_up_documented": False,
        "scoped_key_stops_with_no_overage": True,
    },
    {
        "id": "twenty-dollar-plus",
        "label": "Token Pass Plus, twenty dollars a month",
        "monthly_price_usd": 20,
        "list_price_usage_cap_usd": 200,
        "window_hours": None,
        "window_cap_fraction": None,
        "shared_monthly_allowance": True,
        "unused_allowance_expires": True,
        "early_renewal_or_top_up_documented": False,
        "scoped_key_stops_with_no_overage": True,
    },
)

DEFAULT_TOKEN_PASS_TIER = "twenty-dollar-plus"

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
    selected = config.get("selected_token_pass_tier",
                          DEFAULT_TOKEN_PASS_TIER)
    known = {tier["id"]: tier for tier in TOKEN_PASS_TIERS}
    if selected not in known:
        raise ValueError("Unknown Token Pass tier: %s" % selected)
    configured = config.get("token_pass_tiers")
    if configured is not None:
        if {tier.get("id") for tier in configured} != set(known):
            raise ValueError(
                "Both Token Pass tiers must stay selectable owner options.")
        for tier in configured:
            settled = known[tier["id"]]
            for field, value in settled.items():
                if field in ("id", "label"):
                    continue
                if tier.get(field) != value:
                    raise ValueError(
                        "Token Pass tier %s field %s drifted from the "
                        "settled tier rule." % (tier["id"], field))
    return config


def token_pass_tiers(config=None):
    """Return both selectable tiers with their plain rules."""
    configured = (config or {}).get("token_pass_tiers")
    if configured:
        return copy.deepcopy(configured)
    return copy.deepcopy(list(TOKEN_PASS_TIERS))


def selected_token_pass_tier(config=None):
    """Return the tier the owner has selected, buying nothing."""
    config = config or {}
    selected = config.get("selected_token_pass_tier",
                          DEFAULT_TOKEN_PASS_TIER)
    for tier in token_pass_tiers(config):
        if tier["id"] == selected:
            return tier
    raise ValueError("Unknown Token Pass tier: %s" % selected)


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
            "Live transport is not approved. The Token Pass purchase, "
            "whether the five dollar tier or the twenty dollar Plus "
            "tier, and key capture return to the owner at wiring time, "
            "so this router runs behind mocked transport only.")


class TrinityRouter:
    """Classify, budget, quota, sanitise, call, and honestly record."""

    def __init__(self, config=None, transport=None, model_resolver=None,
                 model_catalogue=None, model_evaluator=None):
        self.config = validate_config(config or load_config())
        self.transport = transport if transport is not None else MockTransport()
        # Latest model rule. The catalogue defaults to the models named
        # in configuration plus any available models the configuration
        # lists, read fresh on every call so a newer release in the
        # same family is resolved at call time with no code change.
        if model_resolver is not None:
            self.model_resolver = model_resolver
        else:
            catalogue = model_catalogue or (
                lambda: list(self.config.get("models", {}).keys())
                + list(self.config.get("available_models", [])))
            self.model_resolver = LatestModelResolver(
                catalogue=catalogue, evaluator=model_evaluator)
        self.records = []
        self._subscriber_units = {}
        self._subscriber_window = {}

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
            "fallback_kind": ("template"
                              if job in TEMPLATE_FALLBACK_JOBS
                              else "deterministic"),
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
        if job == "glm_enrichment_verification":
            # GLM handles enrichment through Google AI Mode and
            # verifies acquired data from multiple sources before
            # acceptance. Deterministic fallback decides acceptance
            # by named source agreement when the model is
            # unavailable, behind mocked transport until the Token
            # Pass purchase is approved at wiring time.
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

    def tier(self):
        """Return the selected tier. Selecting it bought nothing."""
        return selected_token_pass_tier(self.config)

    def _window_cap(self):
        """Return the window cap in units, or None with no window cap."""
        fraction = self.tier().get("window_cap_fraction")
        if fraction is None:
            return None
        return float(fraction) * self._allowance()

    def _window_records(self, now):
        hours = self.tier().get("window_hours")
        if hours is None:
            return []
        start = now - timedelta(hours=float(hours))
        return [record for record in self.records
                if start < record["at"] <= now]

    def _window_spent(self, now, category=None):
        return sum(record["units_charged"]
                   for record in self._window_records(now)
                   if category is None
                   or record["budget_category"] == category)

    def _window_category_cap(self, category):
        cap = self._window_cap()
        if cap is None:
            return None
        share = float(self.config["budget_shares"].get(category, 0))
        return share * cap

    def _budget_refusal(self, classification, units, now=None):
        """Return a refusal reason, or None when the call may proceed.

        The board reserve is protected first. Subscriber chat is capped
        at its share and can never borrow the board reserve. Report
        writing sheds first at high burn. Coding takes leftover allowance
        only, meaning its own share and whatever remains after the board
        reserve and every other category spend are honoured.
        """
        category = classification["budget_category"]
        total_spent = self._spent()
        now = now or datetime.now(timezone.utc)
        window_cap = self._window_cap()
        if window_cap is not None:
            # The selected tier window rule binds every category. The
            # board keeps first claim inside the window through its
            # window share, and no category may spend past its window
            # share into the board window reserve. Board work may use
            # window allowance other categories have not spent, up to
            # the whole window cap, exactly as it may monthly.
            if self._window_spent(now) + units > window_cap:
                return "window_cap"
            if category != "board":
                window_share_cap = self._window_category_cap(category)
                if (self._window_spent(now, category) + units
                        > window_share_cap):
                    return "window_cap"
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
        models = self.config.get("models", {})
        entry = models.get(model) or models.get(
            classification.get("model_family_base")) or {}
        multiplier = float(entry.get("unit_multiplier", 1.0))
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
        resolution = self.model_resolver.resolve(
            job, classification["model"], at=now)
        classification["model_family_base"] = classification["model"]
        classification["model"] = resolution["resolved_model"]
        classification["resolution"] = resolution
        model = resolution["resolved_model"]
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
            fraction = self.tier().get("window_cap_fraction")
            if refusal is None and quota and fraction is not None \
                    and charges_allowance:
                # The per subscriber quota is a monthly quota, so its
                # window slice is the same fraction of the quota that
                # the window cap takes from the monthly allowance.
                window_used = sum(
                    charged for at, charged
                    in self._subscriber_window.get(subscriber_key, [])
                    if now - timedelta(
                        hours=float(self.tier()["window_hours"]))
                    < at <= now)
                if window_used + units > quota * float(fraction):
                    refusal = "subscriber_quota"
        if refusal is None and charges_allowance:
            refusal = self._budget_refusal(classification, charged, now)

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
            if charges_allowance:
                self._subscriber_window.setdefault(
                    subscriber_key, []).append((now, units))
        result = {
            "model_ran": True,
            "model": model,
            "resolved_model": resolution["resolved_model"],
            "resolved_version": resolution["resolved_version"],
            "resolution_source": resolution["source"],
            "resolution_gate": resolution["gate"],
            "job_type": job,
            "budget_category": classification["budget_category"],
            "operator": classification["operator"],
            "classification": classification,
            "units_charged": charged,
            "fallback_kind": None,
            "fallback_reason": None,
            "paid_fallback_used": False,
            "token_pass_tier": self.tier()["id"],
            "reply": reply,
        }
        self._record(result, now)
        return result

    def _fallback(self, classification, reason, now):
        job = classification["job_type"]
        kind = "template" if job in TEMPLATE_FALLBACK_JOBS else "deterministic"
        resolution = classification.get("resolution") or {}
        result = {
            "model_ran": False,
            "model": classification["model"],
            "resolved_model": resolution.get(
                "resolved_model", classification["model"]),
            "resolved_version": resolution.get("resolved_version"),
            "resolution_source": resolution.get("source"),
            "resolution_gate": resolution.get("gate"),
            "job_type": job,
            "budget_category": classification["budget_category"],
            "operator": classification["operator"],
            "classification": classification,
            "units_charged": 0.0,
            "fallback_kind": kind,
            "fallback_reason": reason,
            "paid_fallback_used": False,
            "token_pass_tier": self.tier()["id"],
            "reply": None,
        }
        self._record(result, now)
        return result

    def _record(self, result, now):
        self.records.append({
            "at": now,
            "job_type": result["job_type"],
            "model": result["model"],
            "resolved_model": result.get("resolved_model"),
            "resolved_version": result.get("resolved_version"),
            "resolution_source": result.get("resolution_source"),
            "operator": result["operator"],
            "budget_category": result["budget_category"],
            "model_ran": result["model_ran"],
            "units_charged": result["units_charged"],
            "fallback_kind": result["fallback_kind"],
            "fallback_reason": result["fallback_reason"],
            "paid_fallback_used": False,
            "token_pass_tier": result.get("token_pass_tier"),
        })

    @staticmethod
    def _subscriber_key(request):
        """Hash the subscriber identity so records hold no personal data."""
        raw = str(request.get("subscriber_id") or "anonymous")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def model_versions_view(self):
        """Resolved model version per route, for the owner dashboard."""
        return self.model_resolver.dashboard_view()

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
            "token_pass_tier": self.tier(),
            "token_pass_tiers": token_pass_tiers(self.config),
            "window": self._window_summary(now),
        }
        if period_start is not None and total > 0 and now > period_start:
            elapsed = now - period_start
            rate = total / elapsed.total_seconds()
            if rate > 0:
                remaining_seconds = (allowance - total) / rate
                summary["projected_exhaustion"] = now + timedelta(
                    seconds=max(0.0, remaining_seconds))
        return summary

    def _window_summary(self, now):
        """Name the selected tier window rule and the window burn."""
        tier = self.tier()
        cap = self._window_cap()
        used = self._window_spent(now) if cap is not None else 0.0
        return {
            "hours": tier.get("window_hours"),
            "cap_fraction": tier.get("window_cap_fraction"),
            "cap_units": cap,
            "used_units": used if cap is not None else None,
            "remaining_units": (cap - used) if cap is not None else None,
            "budget_share_cap_units": {
                category: self._window_category_cap(category)
                for category in self.config.get("budget_shares", {})
            },
            "plain_rule": tier.get("plain_description"),
        }

    def _group(self, field):
        grouped = {}
        for record in self.records:
            if record["units_charged"]:
                grouped[record[field]] = (grouped.get(record[field], 0.0)
                                          + record["units_charged"])
        return grouped
