"""Load GOAT AI credentials from the project .env — the single source of truth.

Best practices enforced here:
- ONE file: <goal-root>/.env (chmod 0600, never committed, never copied).
  Resolved as: $GOAT_ENV_FILE, else ../.env relative to this file, else the
  canonical goal-root path. Scripts work from any cwd.
- Process environment wins over the file (12-factor); the file only fills
  gaps. A var set in the process env is never overwritten by the file.
- NO value is ever printed, logged, or included in an exception message.
  Errors name the VARIABLE only, never its value.
- Strict parsing: KEY=VALUE lines, optional single/double quotes, `#`
  comments, blank lines ignored. No variable expansion, no `export`
  execution, no shell involvement — a malicious line cannot run code.

Usage:
    import goat_env
    token = goat_env.require("TELEGRAM_BOT_TOKEN")   # raises EnvError if missing/empty
    key = goat_env.get("ODDS_API_KEY")               # None if missing/empty
"""
import os

_GOAL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_ENV = os.path.join(_GOAL_ROOT, ".env")
# 23 Dec 2026: scripts copied into a run folder resolved .env to the
# run folder parent, so the accepted weather config in the canonical
# project .env was never read and weather produced zero. The docstring
# always promised this fallback. The code now keeps that promise.
_CANONICAL_ENV = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/.env")


class EnvError(RuntimeError):
    """A credential is missing from the environment. Names the var only."""


def _find_env_file(explicit=None, default=None, canonical=None):
    if explicit:
        return explicit
    override = os.environ.get("GOAT_ENV_FILE")
    if override:
        return override
    default = default or _DEFAULT_ENV
    if os.path.exists(default):
        return default
    canonical = canonical or _CANONICAL_ENV
    if os.path.exists(canonical):
        return canonical
    return default


def _parse(path):
    values = {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            if not key or not key.replace("_", "").isalnum():
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            values[key] = value
    return values


def load(env_file=None):
    """Fill os.environ from the .env for keys not already set. Returns the
    list of key NAMES loaded (never values). Missing file => no-op."""
    path = _find_env_file(env_file)
    if not os.path.exists(path):
        return []
    loaded = []
    for key, value in _parse(path).items():
        if key not in os.environ and value != "":
            os.environ[key] = value
            loaded.append(key)
    return loaded


def get(name, default=None):
    """One credential value, or default. Env file is loaded lazily on
    first use. Empty string counts as missing."""
    if name not in os.environ:
        load()
    value = os.environ.get(name)
    return value if value else default


def require(name):
    """One credential value, or EnvError naming the variable only."""
    value = get(name)
    if not value:
        raise EnvError(
            "missing credential %s: set it in the project .env (%s) "
            "or the process environment" % (name, _find_env_file()))
    return value
