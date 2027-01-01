"""Plumbing only around verbatim Oracle xG tools in oracle_xg/.

Oracle order restored: Understat, FotMob, Sofascore/FBref merge in
build_xg_table, Google AI Mode residual last with Oracle cap parity
(40 acquire, 60 gapfill), src google_ai low confidence. Bundle xG
validator path is bypassed for xG only.
"""
import hashlib, json, math, os, re, subprocess, sys, tempfile, time, unicodedata
from pathlib import Path
TOOLS = Path(__file__).resolve().parent / "oracle_xg"
ACQUIRE_CAP = 40
GAPFILL_CAP = 60
ACQUIRE_CAP_ENV = "ORACLE_XG_FALLBACK_MAX_TEAMS"
GAPFILL_CAP_ENV = "ORACLE_GAPFILL_XG_MAX_TEAMS"
AI_MODE_OWNER_ENV = "ORACLE_XG_AI_MODE_OWNER"
ORACLE_AI_MODE_OWNER = "oracle_xg_fallback"
ODDXG_AI_MODE_OWNER = "oddgx_aimode_owner"
CHAIN_LOCK_NAME = ".oracle_xg_chain.lock"
CHAIN_RETRIES = 2
CHAIN_RETRY_DELAY = 0.25
# Longest chain timeouts sum to about 5460s; a second caller waits
# past that instead of failing while the first chain still runs.
CHAIN_LOCK_WAIT_S = 6000.0
OPTIONAL_CHAIN_STEPS = {"fetch_fbref.py"}


def xg_ai_mode_owner():
    """Single owner of live Google AI Mode xG queries.

    Default is the verbatim Oracle fallback run by run_oracle_chain;
    set ORACLE_XG_AI_MODE_OWNER=oddgx_aimode_owner to delegate back to
    the OddxG pack owner instead (never both).
    """
    raw = str(os.environ.get(AI_MODE_OWNER_ENV)
              or ORACLE_AI_MODE_OWNER).strip().lower()
    if raw in ("oddgx", "oddgx_aimode_owner", "pack", "pack_producer"):
        return ODDXG_AI_MODE_OWNER
    return ORACLE_AI_MODE_OWNER


def oracle_chain_owns_xg_ai_mode():
    return xg_ai_mode_owner() == ORACLE_AI_MODE_OWNER


def _env_cap(name, default):
    try:
        value = int(str(os.environ.get(name, default)).strip())
    except (TypeError, ValueError):
        return default
    return min(value, default) if value >= 0 else 0


def enforce_gapfill_cap(entries, cap=None):
    """Real gapfill query cap: at most 60, env can only lower it.

    Returns (kept, deferred_count). The pack producer applies this
    to residual xG gapfill queries, so ORACLE_GAPFILL_XG_MAX_TEAMS
    is read on a live path and query 61 is never issued.
    """
    limit = _env_cap(GAPFILL_CAP_ENV, GAPFILL_CAP) if cap is None else max(0, min(int(cap), GAPFILL_CAP))
    entries = list(entries or [])
    return entries[:limit], max(0, len(entries) - limit)

_ENV_ALLOW = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TZ",
              "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR", "PATHEXT",
              "COMSPEC", "PLAYWRIGHT_BROWSERS_PATH", "SSL_CERT_FILE",
              "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
              "https_proxy", "http_proxy", "all_proxy", "HTTPS_PROXY",
              "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "no_proxy")
MAX_JSON_BYTES = 64 * 1024 * 1024


def _code_staging():
    """Fresh private copy of the verbatim Oracle tree.

    The writable run folder and its oracle_xg copy never go on
    PYTHONPATH and are never executed, so planted modules there
    cannot shadow Oracle imports. Symlink sources are refused,
    bytecode caches are not copied, and every copied file is
    hash checked against its source before any step runs.
    """
    import shutil
    staging = Path(tempfile.mkdtemp(prefix="oracle-xg-code-"))
    tools = staging / "tools"
    try:
        for dirpath, dirnames, filenames in os.walk(TOOLS):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for dirname in list(dirnames):
                if os.path.islink(os.path.join(dirpath, dirname)):
                    raise ValueError("oracle_xg symlink source refused: %s" % dirname)
            for filename in filenames:
                if filename.endswith(".pyc"):
                    continue
                src = Path(dirpath) / filename
                if src.is_symlink():
                    raise ValueError("oracle_xg symlink source refused: %s" % src)
                dst = tools / src.relative_to(TOOLS)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                if hashlib.sha256(dst.read_bytes()).digest() != hashlib.sha256(src.read_bytes()).digest():
                    raise ValueError("staged oracle_xg mismatch: %s" % dst)
        # The Understat priming wrapper lives in this plumbing file;
        # stage a hash-checked copy so the writable run folder copy
        # is never the code that executes.
        own = Path(__file__).resolve()
        staged_own = staging / "oracle_xg_plumbing.py"
        shutil.copyfile(own, staged_own)
        if hashlib.sha256(staged_own.read_bytes()).digest() != \
                hashlib.sha256(own.read_bytes()).digest():
            raise ValueError("staged plumbing mismatch: %s" % staged_own)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging


ORACLE_PYTHON_ENV = "ORACLE_XG_PYTHON"
BROWSER_CHAIN_STEPS = {"fetch_xg.py", "fetch_fotmob_xg.py",
                       "fetch_sofascore.py", "fetch_xg_fallback.py"}


def _interpreter_has_playwright(python):
    """True when the interpreter carries the playwright package.

    Checked on disk, never by importing into this process: the
    package beside the interpreter is what the subprocess sees.
    """
    exe = Path(str(python or ""))
    if not exe.is_absolute() or not exe.is_file():
        return False
    if str(exe) == sys.executable:
        # Judge the way the child sees it: user site and parent
        # path entries are stripped there, so only the standard
        # library site folders count.
        import sysconfig
        for key in ("purelib", "platlib"):
            base = sysconfig.get_path(key)
            if base and (Path(base) / "playwright"
                         / "__init__.py").is_file():
                return True
        return False
    root = exe.parent.parent
    for pattern in ("lib/python*/site-packages/playwright/__init__.py",
                    "lib/python*/dist-packages/playwright/__init__.py",
                    "Lib/site-packages/playwright/__init__.py"):
        if any(root.glob(pattern)):
            return True
    return False


def oracle_python():
    """Interpreter for verbatim Oracle subprocesses.

    Browser tiers need Playwright. The chain once ran the system
    Python without the package, so Understat, FotMob and
    Sofascore all answered zero while a provisioned venv with a
    matching Chromium sat unused. Prefer an explicit operator
    choice, then this interpreter, then known provisioned venvs,
    each only when it actually carries Playwright. Falls back to
    this interpreter, and the chain then names the gap.
    """
    candidates = []
    configured = str(os.environ.get(ORACLE_PYTHON_ENV) or "").strip()
    if configured and Path(configured).is_absolute():
        candidates.append(configured)
    candidates.append(sys.executable)
    home = Path.home()
    candidates.append(str(home / "workspace" / "tools"
                          / "google-ai-mode-venv" / "bin" / "python"))
    candidates.append(str(TOOLS.parents[1] / ".venv" / "bin" / "python"))
    candidates.append(str(home / ".venv" / "bin" / "python"))
    for candidate in candidates:
        if _interpreter_has_playwright(candidate):
            return candidate
    return sys.executable


def _primed_urlopen(original, jar):
    """Transport injection for the Understat advanced endpoint.

    Oracle logic stays verbatim. The endpoint now answers the
    plain call with a non-JSON body unless the request carries
    the league page as Referer and a session cookie primed by
    visiting that page, the way a normal browser arrives. This
    wrapper adds only those two headers and delegates. A still
    non-JSON answer stays Oracle fail-open, gap named, nothing
    invented and no challenge solved or evaded.
    """
    def patched(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        match = re.search(
            r"^https://understat\.com/getLeagueData/([^/]+)/(\d+)", url)
        if match and hasattr(req, "add_header"):
            req.add_header(
                "Referer",
                "https://understat.com/league/%s/%s" % match.groups())
            jar.add_cookie_header(req)
        if timeout is None:
            return original(req)
        return original(req, timeout=timeout)
    return patched


def _prime_seasons(seasons, clock_season):
    """Board seasons plus the Oracle clock seasons, sorted."""
    return sorted(set(seasons) | {clock_season - 1, clock_season})


def _understat_fetch_main(argv):
    """Run verbatim Oracle fetch_xg with a primed session.

    Plumbing only: prime one league page visit per advanced
    league and season so the cookie jar holds a session, patch
    transport headers, then hand control to Oracle main with
    explicit current seasons. Oracle trimming, caching, file
    format and fail-open behaviour execute unchanged.
    """
    import http.cookiejar
    import urllib.request
    tools = Path(argv[0])
    seasons = [int(s) for s in argv[argv.index("--seasons") + 1:]]
    sys.path.insert(0, str(tools))
    import fetch_xg
    # Oracle advanced fetch uses its own UTC clock season, not
    # the argv seasons, so prime the union of both or priming
    # can miss the pages Oracle actually requests.
    _clock = fetch_xg.current_understat_season()
    prime_seasons = _prime_seasons(seasons, _clock)
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar))
    for slug in fetch_xg.UNDERSTAT_ADVANCED_LEAGUES:
        for season in prime_seasons:
            page = "https://understat.com/league/%s/%s" % (slug, season)
            req = urllib.request.Request(page, headers={
                "User-Agent": fetch_xg._UA})
            try:
                with opener.open(req, timeout=25) as resp:
                    resp.read(4096)
            except Exception as exc:
                print("[xg] WARN prime %s/%s: %s" % (slug, season, exc),
                      file=sys.stderr)
    urllib.request.urlopen = _primed_urlopen(
        urllib.request.urlopen, jar)
    sys.argv = ["fetch_xg.py", "--seasons"] + [str(s) for s in seasons]
    fetch_xg.main()
    return 0


def _child_env(staging):
    """Allowlisted environment for verbatim Oracle subprocesses.

    Unrelated parent secrets never reach network scrapers or
    Chromium; caps are clamped to Oracle maxima 40 and 60.
    """
    env = {k: os.environ[k] for k in _ENV_ALLOW if k in os.environ}
    env[ACQUIRE_CAP_ENV] = str(_env_cap(ACQUIRE_CAP_ENV, ACQUIRE_CAP))
    env[GAPFILL_CAP_ENV] = str(_env_cap(GAPFILL_CAP_ENV, GAPFILL_CAP))
    env[AI_MODE_OWNER_ENV] = xg_ai_mode_owner()
    if "PLAYWRIGHT_BROWSERS_PATH" not in env:
        browsers = Path.home() / ".cache" / "ms-playwright"
        if browsers.is_dir():
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)
    env["PYTHONPATH"] = str(Path(staging) / "tools") + os.pathsep + str(staging)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _atomic_write_text(path, text):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def _read_json_bounded(path):
    path = Path(path)
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("json_too_large")
    return json.loads(path.read_text(encoding="utf-8"))


def _valid_board_date(board_date):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(board_date or "")):
        return False
    try:
        from datetime import date
        date.fromisoformat(str(board_date)); return True
    except ValueError:
        return False


def _chain_lock(run_dir, wait_s=CHAIN_LOCK_WAIT_S):
    """Cross-process exclusive lock around the Oracle chain.

    Serializes the fixed temp-file steps between concurrent chain
    runs on Windows as well as POSIX (msvcrt / fcntl).
    """
    class _Lock:
        def __enter__(self_inner):
            self_inner.path = Path(run_dir) / CHAIN_LOCK_NAME
            if self_inner.path.is_symlink():
                raise OSError("chain lock symlink refused")
            self_inner.path.parent.mkdir(parents=True, exist_ok=True)
            self_inner.handle = open(self_inner.path, "a+b")
            try:
                self_inner.handle.seek(0, os.SEEK_END)
                if self_inner.handle.tell() == 0:
                    self_inner.handle.write(b"\0")
                    self_inner.handle.flush()
                self_inner.handle.seek(0)
            except OSError:
                pass
            deadline = time.monotonic() + wait_s
            while True:
                try:
                    self_inner._try_lock()
                    return self_inner
                except OSError:
                    if time.monotonic() >= deadline:
                        self_inner.handle.close()
                        raise
                    time.sleep(0.05)

        def _try_lock(self_inner):
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self_inner.handle.fileno(),
                               msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self_inner.handle.fileno(),
                            fcntl.LOCK_EX | fcntl.LOCK_NB)

        def __exit__(self_inner, exc_type, exc, tb):
            try:
                if os.name == "nt":
                    import msvcrt
                    self_inner.handle.seek(0)
                    msvcrt.locking(self_inner.handle.fileno(),
                                   msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self_inner.handle.fileno(),
                                fcntl.LOCK_UN)
            except OSError:
                pass
            finally:
                try:
                    self_inner.handle.close()
                except OSError:
                    pass
            return False
    return _Lock()


def _is_transient_error(exc):
    """PermissionError and Windows sharing/temp races are retryable."""
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, OSError):
        winerror = getattr(exc, "winerror", None)
        if winerror in (5, 32, 33):
            return True
        if getattr(exc, "errno", None) in (13, 16, 26):
            return True
    return False


def _is_transient_result(result):
    """A nonzero Oracle step whose stderr shows the fixed-tmp race."""
    if getattr(result, "returncode", 0) == 0:
        return False
    text = ((getattr(result, "stderr", "") or "") + "\n"
            + (getattr(result, "stdout", "") or "")).lower()
    markers = ("winerror 32", "winerror 33",
               "[errno 13]", "[errno 16]",
               "being used by another process")
    return any(marker in text for marker in markers)


def chain_status(results):
    """Truthful aggregate, never plain ok on an empty result.

    Optional FBref gaps are named but do not discard a built table.
    An empty final table, unknown table rows, a failed non-optional
    step, or a fallback that matched zero of a nonzero residual are
    named gaps and make ok false.
    """
    results = list(results or [])
    failed, optional_gaps, gaps = [], [], []
    table_rows = None
    fallback_matched = None
    residual_teams = None
    for item in results:
        name = item.get("cmd")
        if item.get("table_rows") is not None:
            table_rows = item.get("table_rows")
        if name == "fetch_xg_fallback.py":
            fallback_matched = item.get("fallback_matched")
            residual_teams = item.get("residual_teams")
        rc = item.get("returncode")
        is_optional = bool(item.get("optional")) or name in OPTIONAL_CHAIN_STEPS
        if item.get("gap") and item["gap"] not in gaps:
            gaps.append(item["gap"])
        if item.get("skipped"):
            optional_gaps.append({"cmd": name, "gap": item.get("skipped")})
        elif item.get("ok") is False or rc != 0 or rc is None:
            entry = {"cmd": name, "returncode": rc,
                     "stderr_tail": item.get("stderr_tail", ""),
                     "error": item.get("error")}
            if is_optional:
                optional_gaps.append(dict(entry, gap="optional_step_failed"))
            else:
                failed.append(entry)
    if not any(r.get("cmd") == "build_xg_table.py" for r in results):
        gaps.append("missing_final_build")
    if table_rows is None:
        gaps.append("table_rows_unknown")
    elif table_rows == 0:
        gaps.append("empty_team_xg_table")
    if residual_teams:
        if not fallback_matched:
            gaps.append("fallback_zero_matched")
    ok = bool(results) and not failed and not gaps
    last = results[-1] if results else {}
    exit_code = 0 if ok else 1
    for item in failed:
        rc = item.get("returncode")
        if isinstance(rc, int) and rc != 0:
            exit_code = rc
            break
    return {"ok": ok, "steps": len(results), "failed": failed,
            "optional_gaps": optional_gaps, "gaps": gaps,
            "table_rows": table_rows,
            "fallback_matched": fallback_matched,
            "residual_teams": residual_teams,
            "exit_code": exit_code,
            "returncode": exit_code if not ok else 0,
            "last_returncode": last.get("returncode"),
            "stderr_tail": last.get("stderr_tail", "") if last else ""}

_NORM_FN = None
_NORM_STAGING = None

def _norm(name):
    """Oracle normalise loaded from a private staged copy.

    The parent sys.path and sys.modules are restored exactly, so
    the writable Oracle tree never stays importable afterwards.
    """
    global _NORM_FN, _NORM_STAGING
    if _NORM_FN is None:
        import importlib.util
        staging = _code_staging()
        tools = staging / "tools"
        before_path = list(sys.path)
        before_modules = set(sys.modules)
        try:
            sys.path.insert(0, str(tools))
            spec = importlib.util.spec_from_file_location(
                "_oracle_xg_scrape_fixtures_private",
                str(tools / "scrape_fixtures.py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            _NORM_FN = module.normalise
            _NORM_STAGING = staging
        except Exception:
            import shutil
            shutil.rmtree(staging, ignore_errors=True)
            return None
        finally:
            sys.path[:] = before_path
            for mod_name in set(sys.modules) - before_modules:
                sys.modules.pop(mod_name, None)
    try:
        return _NORM_FN(str(name or ""))
    except Exception:
        return None
def _key(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())
def teams_of(events):
    seen, out = set(), []
    for ev in events or []:
        for side in ("home", "away"):
            t = str((ev or {}).get(side) or "").strip()
            if t and _key(t) not in seen:
                seen.add(_key(t)); out.append(t)
    return out
def team_league_pairs(events):
    """Unique (team, league) pairs; same team in two leagues stays twice."""
    seen, out = set(), []
    for ev in events or []:
        league = str((ev or {}).get("league") or (ev or {}).get("leagueName")
                     or (ev or {}).get("tournament") or "").strip()
        league = league.replace(chr(9), " ").replace(chr(10), " ")
        for side in ("home", "away"):
            team = str((ev or {}).get(side) or "").strip()
            team = team.replace(chr(9), " ").replace(chr(10), " ")
            if team and (_key(team), _key(league)) not in seen:
                seen.add((_key(team), _key(league)))
                out.append((team, league))
    return out
def write_teams_file(events, run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "teams_today.txt"
    lines = [team + (chr(9) + league if league else "")
             for team, league in team_league_pairs(events)]
    _atomic_write_text(p, chr(10).join(lines) + chr(10))
    return p
def run_oracle_chain(run_dir, runner=subprocess.run, board_date=None,
                     retries=CHAIN_RETRIES, retry_delay=CHAIN_RETRY_DELAY,
                     lock_wait_s=CHAIN_LOCK_WAIT_S):
    """Run verbatim Oracle tools in Oracle order from private staging.

    FBref is a named optional tier when no Kaggle CSV seed exists.
    The table is snapshotted before the chain and guarded after
    every build: an empty or shrinking build never replaces a
    larger table. Fallback queries are never retried, because a
    retry would spend the 40 team acquire cap twice. A busy lock
    is a named result, never an uncaught exception.
    """
    run_dir = Path(run_dir)
    teams = run_dir / ".tmp" / "xg" / "teams_today.txt"
    if board_date and not _valid_board_date(board_date):
        return [{"cmd": "run_oracle_chain", "returncode": 2, "exit_code": 2,
                 "ok": False, "error": "invalid_board_date",
                 "stderr_tail": "invalid_board_date", "attempts": 0}]
    staging = _code_staging()
    tools = staging / "tools"
    try:
        env = _child_env(staging)
        acquire_cap = _env_cap(ACQUIRE_CAP_ENV, ACQUIRE_CAP)
        owner = xg_ai_mode_owner()
        team_lines = []
        if teams.exists():
            team_lines = [line for line in
                          teams.read_text(encoding="utf-8").splitlines()
                          if line.strip()]
        team_names = []
        seen_names = set()
        for line in team_lines:
            name = line.split("\t", 1)[0].strip()
            if name and _key(name) not in seen_names:
                seen_names.add(_key(name))
                team_names.append(name)
        python = oracle_python()
        # Explicit current seasons: the Oracle default season list
        # ends at 2024, so a bare invocation would silently serve
        # stale form as current. Season starts in August.
        if board_date:
            from datetime import date as _date
            _bd = _date.fromisoformat(str(board_date))
            _cur = _bd.year if _bd.month >= 8 else _bd.year - 1
        else:
            import datetime as _dt
            _now = _dt.datetime.now()
            _cur = _now.year if _now.month >= 8 else _now.year - 1
        cmds = [
            [python, str(staging / "oracle_xg_plumbing.py"),
             "--understat-fetch", str(tools),
             "--seasons", str(_cur - 1), str(_cur)],
            [python, str(tools / "fetch_fotmob_xg.py"),
             "--teams-file", str(teams)]
            + (["--date", str(board_date)] if board_date else [])
            + ["--out", str(run_dir / ".tmp" / "xg" / "fotmob_xg.json")],
            [python, str(tools / "fetch_sofascore.py"),
             "--xg-teams", ",".join(team_names),
             "--xg-out", str(run_dir / ".tmp" / "xg" / "sofascore_xg.json")],
            [sys.executable, str(tools / "fetch_fbref.py")],
            [sys.executable, str(tools / "build_xg_table.py")],
        ]
        if owner == ORACLE_AI_MODE_OWNER:
            cmds.extend([
                [python, str(tools / "fetch_xg_fallback.py"),
                 "--teams-file", str(teams),
                 "--residual-from",
                 str(run_dir / ".tmp" / "xg" / "team_xg_table.json"),
                 "--out", str(run_dir / ".tmp" / "xg" / "ai_mode_xg.json")],
                [sys.executable, str(tools / "build_xg_table.py")],
            ])
        (run_dir / ".tmp" / "kaggle").mkdir(parents=True, exist_ok=True)
        timeouts = {"fetch_fotmob_xg.py": 1500,
                    "fetch_xg_fallback.py": 900,
                    "build_xg_table.py": 180}
        results = []
        try:
            lock_ctx = _chain_lock(run_dir, wait_s=lock_wait_s)
            lock_ctx.__enter__()
        except OSError as exc:
            return [{"cmd": "run_oracle_chain", "returncode": None,
                     "exit_code": 1, "ok": False,
                     "error": "oracle_xg_chain_busy",
                     "stderr_tail": "oracle_xg_chain_busy: %s" % exc,
                     "attempts": 0, "table_rows": _table_counts(
                         load_table(run_dir))}]
        try:
            snapshot = load_table(run_dir)
            for cmd in cmds:
                name = ("fetch_xg.py" if "--understat-fetch" in cmd
                        else Path(cmd[1]).name)
                if name == "fetch_fbref.py":
                    kaggle = run_dir / ".tmp" / "kaggle"
                    has_csv = any(
                        kaggle.glob("fbref*/players_data_light-*.csv"))
                    if not has_csv:
                        results.append({
                            "cmd": name, "returncode": 0, "exit_code": 0,
                            "ok": True, "optional": True,
                            "skipped": "optional_fbref_no_kaggle_csv",
                            "stderr_tail": "", "attempts": 0})
                        continue
                residual_count = None
                queried = []
                if name == "fetch_xg_fallback.py":
                    table = load_table(run_dir)
                    valid = [k for k, v in table.items()
                             if isinstance(v, dict)
                             and isinstance(v.get("xgf"), (int, float))
                             and not isinstance(v.get("xgf"), bool)
                             and isinstance(v.get("xga"), (int, float))
                             and not isinstance(v.get("xga"), bool)
                             and 0.05 <= v["xgf"] <= 3.75
                             and 0.05 <= v["xga"] <= 3.75]
                    covered = {_key(k) for k in valid} | {
                        _key(_norm(k) or "") for k in valid}
                    residual_lines = []
                    residual_names = []
                    for line in team_lines:
                        team = line.split("\t", 1)[0].strip()
                        if (_key(team) in covered
                                or _key(_norm(team) or "") in covered):
                            continue
                        if _key(team) not in {_key(x)
                                              for x in residual_names}:
                            residual_names.append(team)
                            residual_lines.append(line)
                    residual_count = len(residual_names)
                    queried = residual_names[:acquire_cap]
                    capped = (run_dir / ".tmp" / "xg"
                              / "teams_fallback_capped.txt")
                    _atomic_write_text(
                        capped,
                        "\n".join(residual_lines[:acquire_cap]) + "\n")
                    cmd[cmd.index("--teams-file") + 1] = str(capped)
                attempts = 0
                last_result = None
                # Fallback spends live queries: one attempt only.
                max_attempts = 1 if name == "fetch_xg_fallback.py" else max(
                    1, int(retries) + 1)
                while attempts < max_attempts:
                    attempts += 1
                    try:
                        r = runner(cmd, cwd=str(run_dir), env=env,
                                   capture_output=True, text=True,
                                   timeout=timeouts.get(name, 900))
                    except Exception as exc:
                        if (_is_transient_error(exc)
                                and attempts < max_attempts):
                            time.sleep(max(0.0, retry_delay))
                            continue
                        last_result = {
                            "cmd": name, "returncode": None,
                            "exit_code": None, "ok": False,
                            "error": type(exc).__name__,
                            "stderr": ("%s: %s" % (type(exc).__name__, exc))[-500:],
                            "stderr_tail": ("%s: %s" % (type(exc).__name__, exc))[-500:],
                            "attempts": attempts}
                        break
                    rc = r.returncode
                    stderr = getattr(r, "stderr", "") or ""
                    stdout = getattr(r, "stdout", "") or ""
                    last_result = {
                        "cmd": name, "returncode": rc, "exit_code": rc,
                        "ok": rc == 0, "stderr": stderr[-500:],
                        "stderr_tail": stderr[-500:],
                        "stdout_tail": stdout[-300:],
                        "attempts": attempts}
                    if name in OPTIONAL_CHAIN_STEPS:
                        last_result["optional"] = True
                    # Named gaps, never silent zeros: the board
                    # proceeds on remaining tiers, weight zero. A
                    # tier that delivered data carries no gap.
                    _m = re.search(r"(\d+)/(\d+) teams matched", stdout)
                    _matched = int(_m.group(1)) if _m else None
                    _asked = int(_m.group(2)) if _m else None
                    if _matched is not None:
                        last_result["matched"] = _matched
                        last_result["asked"] = _asked
                    _zero = (_matched == 0 and bool(_asked))
                    if name == "fetch_xg.py" and (
                            "WARN advanced" in stderr
                            or "WARN advanced" in stdout):
                        last_result["gap"] = \
                            "understat_advanced_unavailable"
                    elif name == "fetch_fotmob_xg.py" and _zero:
                        last_result["gap"] = "fotmob_zero_matched"
                    elif name == "fetch_sofascore.py" and _zero:
                        last_result["gap"] = "sofascore_zero_matched"
                    elif name in BROWSER_CHAIN_STEPS and (
                            _zero or rc != 0) and (
                            not _interpreter_has_playwright(python)
                            or "Playwright not installed" in stderr
                            or "Playwright not installed" in stdout
                            or "No module named 'playwright'" in stderr
                            or 'No module named "playwright"' in stderr):
                        last_result["gap"] = "playwright_unavailable"
                    if (rc != 0 and _is_transient_result(r)
                            and attempts < max_attempts):
                        time.sleep(max(0.0, retry_delay))
                        continue
                    break
                if name == "fetch_xg_fallback.py" and last_result is not None:
                    stdout = last_result.get("stdout_tail", "")
                    match = re.search(r"(\d+)\s*/\s*(\d+)\s+teams matched",
                                      stdout)
                    if match:
                        matched = int(match.group(1))
                    else:
                        ai_path = run_dir / ".tmp" / "xg" / "ai_mode_xg.json"
                        ai_table = {}
                        if ai_path.exists():
                            try:
                                ai_table = _read_json_bounded(ai_path)
                            except Exception:
                                ai_table = {}
                        ai_keys = {_key(k) for k in ai_table} if isinstance(
                            ai_table, dict) else set()
                        matched = sum(1 for team in queried
                                      if _key(team) in ai_keys
                                      or _key(_norm(team) or "") in ai_keys)
                    last_result["fallback_matched"] = matched
                    last_result["residual_teams"] = residual_count
                    last_result["queried_teams"] = len(queried)
                if name == "build_xg_table.py" and last_result is not None:
                    built = load_table(run_dir)
                    built_rows = _table_counts(built)
                    snapshot_rows = _table_counts(snapshot)
                    if snapshot_rows > built_rows:
                        # Wire the cloud table guard on the chain
                        # path: it refuses the shrinking built
                        # table by name, then the snapshot is
                        # restored under any new built rows.
                        guard = guard_cloud_team_xg_table(run_dir, snapshot)
                        merged = dict(snapshot)
                        merged.update({k: v for k, v in built.items()
                                       if _table_counts({k: v}) == 1})
                        _write_table_atomic(
                            run_dir / ".tmp" / "xg" / "team_xg_table.json",
                            merged)
                        reason = ("refused_empty_built_table"
                                  if built_rows == 0
                                  else "refused_shrinking_built_table")
                        last_result["table_guard"] = {
                            "reason": reason,
                            "snapshot_rows": snapshot_rows,
                            "built_rows": built_rows,
                            "restored_rows": _table_counts(merged),
                            "guard_reason": guard.get("reason")}
                        built = merged
                    last_result["table_rows"] = _table_counts(built)
                    snapshot = built
                if last_result is not None:
                    results.append(last_result)
            return results
        finally:
            lock_ctx.__exit__(None, None, None)
    finally:
        import shutil as _sh
        _sh.rmtree(staging, ignore_errors=True)

def load_table(run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    if not p.exists(): return {}
    try: d = _read_json_bounded(p)
    except Exception: return {}
    return d if isinstance(d, dict) else {}


def _table_counts(table):
    if not isinstance(table, dict):
        return 0
    return sum(1 for v in table.values() if isinstance(v, dict)
               and isinstance(v.get("xgf"), (int, float))
               and not isinstance(v.get("xgf"), bool)
               and isinstance(v.get("xga"), (int, float))
               and not isinstance(v.get("xga"), bool)
               and math.isfinite(v["xgf"]) and math.isfinite(v["xga"])
               and 0.05 <= v["xgf"] <= 3.75 and 0.05 <= v["xga"] <= 3.75)


def _write_table_atomic(path, table):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(table, ensure_ascii=False, sort_keys=True)
    _atomic_write_text(path, data)


def guard_cloud_team_xg_table(run_dir, incoming, incoming_path=None):
    """Refuse empty/shrinking cloud team_xg_table over a larger local one.

    An empty or smaller incoming table never overwrites a larger
    local table. Refusal is named and the local table is left intact;
    the rebuild path remains the verbatim Oracle build_xg_table.py.
    Atomic write happens only for a non-empty, non-shrinking table.
    """
    table_path = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    rebuild_path = TOOLS / "build_xg_table.py"
    result = {
        "path": str(table_path),
        "rebuild_path": str(rebuild_path),
        "rebuild_command": [sys.executable, str(rebuild_path)],
        "accepted": False, "refused": True,
        "reason": None, "local_rows": 0, "incoming_rows": 0,
    }
    if incoming_path is not None and (isinstance(incoming, (str, os.PathLike))
                                      or incoming is None):
        try:
            incoming = _read_json_bounded(incoming_path)
        except Exception as exc:
            result["reason"] = "refused_unreadable_incoming_table"
            result["detail"] = "%s: %s" % (type(exc).__name__, exc)
            return result
    elif isinstance(incoming, (str, os.PathLike)):
        try:
            incoming = _read_json_bounded(incoming)
        except Exception as exc:
            result["reason"] = "refused_unreadable_incoming_table"
            result["detail"] = "%s: %s" % (type(exc).__name__, exc)
            return result
    local = load_table(run_dir)
    local_rows = _table_counts(local)
    incoming_rows = _table_counts(incoming)
    result["local_rows"] = local_rows
    result["incoming_rows"] = incoming_rows
    if not isinstance(incoming, dict):
        result["reason"] = "refused_malformed_incoming_table"
        return result
    if incoming_rows == 0:
        result["reason"] = "refused_empty_incoming_table"
        return result
    if local_rows > incoming_rows:
        result["reason"] = "refused_shrinking_incoming_table"
        return result
    _write_table_atomic(table_path, incoming)
    result.update({"accepted": True, "refused": False, "reason": None})
    return result


def apply_table(events, table):
    """Read team_xg_table into event xg bucket, src + provenance preserved."""
    import xg_provenance
    by_key = {}
    if not isinstance(table, dict):
        table = {}
    for k, v in table.items():
        if isinstance(v, dict):
            by_key[_key(k)] = v
            n = _norm(k)
            if n: by_key[_key(n)] = v
    counts = {"fixtures": 0, "fixtures_both_sides": 0, "by_src": {},
              "by_kind": {}, "missing": [], "malformed": 0}
    for ev in events or []:
        counts["fixtures"] += 1
        if not isinstance(ev, dict):
            counts["malformed"] += 1; continue
        pair = dict(ev.get("xg") or {}) if isinstance(ev.get("xg"), dict) else {}
        filled = 0
        for side in ("home", "away"):
            row = by_key.get(_key(ev.get(side))) or by_key.get(_key(_norm(ev.get(side)) or "")) or {}
            xgf, xga = row.get("xgf"), row.get("xga")
            if (isinstance(xgf, (int, float)) and not isinstance(xgf, bool) and isinstance(xga, (int, float)) and not isinstance(xga, bool) and math.isfinite(xgf) and math.isfinite(xga) and 0.05 <= xgf <= 3.75 and 0.05 <= xga <= 3.75):
                src = row.get("src") if isinstance(row.get("src"), str) and row.get("src") else "unknown"
                cls = xg_provenance.classify_xg(source=src)
                kind = cls["kind"]
                measured = bool(cls.get("measured"))
                low_conf = bool(cls.get("low_confidence"))
                weight = cls["weight"]; reason = cls["reason"]
                if row.get("xga_src") == "estimated":
                    # League-mean xGA: proxy tier, never measured.
                    confidence = "estimated"; measured = False
                    kind = "proxy"; weight = min(weight, 0.5)
                    low_conf = True
                    reason = "estimated xGA (league mean), proxy weight"
                elif low_conf:
                    confidence = "low"
                elif kind == "real":
                    confidence = "measured"
                elif kind == "mirrored":
                    confidence = "mirrored"
                else:
                    confidence = "estimated"
                pair[side] = {"xgf": float(xgf), "xga": float(xga),
                              "n": row.get("n"), "src": src,
                              "div": row.get("div"),
                              "confidence": confidence,
                              "kind": kind, "xg_kind": kind,
                              "weight": weight,
                              "measured": measured,
                              "low_confidence": low_conf,
                              "provenance_reason": reason,
                              "xga_src": row.get("xga_src"), "fetched_at": row.get("fetched_at")}
                counts["by_src"][src] = counts["by_src"].get(src, 0) + 1
                counts["by_kind"][kind] = counts["by_kind"].get(kind, 0) + 1
                filled += 1
            else:
                counts["missing"].append({"eventId": ev.get("eventId"),
                                          "side": side, "team": ev.get(side)})
        if pair:
            ev["xg"] = pair
            if filled == 2:
                ev["oracle_xg"] = pair
                if not isinstance(ev.get("statscoverage"), dict):
                    ev["statscoverage"] = {}
                ev["statscoverage"]["xg_present"] = True
        if filled == 2: counts["fixtures_both_sides"] += 1
    return counts


def hash_manifest():
    """Hash Oracle .py files with POSIX keys, tolerant of Windows CRLF.

    Oracle blobs mix LF and CRLF line endings (the manifest hashes
    each committed blob exactly), while core.autocrlf checkout can
    materialize CRLF for LF blobs. Hash the working bytes or their
    LF-normalized form, whichever matches the untouched manifest;
    any real edit matches neither and fails the manifest check.
    """
    try:
        expected_map = _read_json_bounded(TOOLS / "HASH_MANIFEST.json")
    except Exception as exc:
        raise ValueError("oracle_xg hash manifest unreadable, "
                         "refused: %s" % type(exc).__name__) from exc
    if not isinstance(expected_map, dict) or not expected_map:
        raise ValueError("empty or malformed oracle_xg hash "
                         "manifest refused")
    out = {}
    for p in sorted(TOOLS.rglob("*.py")):
        raw = p.read_bytes()
        h_raw = hashlib.sha256(raw).hexdigest()
        h_lf = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
        rel = p.relative_to(TOOLS).as_posix()
        expected = expected_map.get(rel)
        out[rel] = expected if expected in (h_raw, h_lf) else h_lf
    return out

# Football-data verbatim adoption, Peter ruling 30 Dec 2026 commercial risk his.
# Plumbing only: stale catch-up decision mirrors Oracle footballDataFresh.ts
# (20h max age, 3h incomplete retry), slate in, features out, fd source kept.
def fd_needs_fetch(stamp, now_ms):
    try:
        from datetime import datetime
        at = datetime.fromisoformat(str((stamp or {}).get("at")).replace("Z", "+00:00")).timestamp() * 1000
    except Exception:
        return True
    age_h = (now_ms - at) / 3600000
    if age_h < 0: return True
    if (stamp or {}).get("complete") is False and age_h >= 3: return True
    return age_h >= 20

def _fd_match_count(path):
    """Rows in matches.jsonl.gz, or -1 when unreadable."""
    import gzip
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return sum(1 for line in fh if line.strip())
    except Exception:
        return -1

def verify_seed_hashes():
    """SEED_HASHES.json must match shipped football-data seed bytes."""
    seed_dir = TOOLS / "football_data_uk"
    manifest = seed_dir / "SEED_HASHES.json"
    if manifest.is_symlink() or not manifest.is_file():
        return False
    try:
        hashes = json.loads(manifest.read_text())
    except Exception:
        return False
    # A truncated hash file must not pass while unchecked seeds ride
    # along: exactly the four shipped seed files, no more, no fewer.
    if not isinstance(hashes, dict) or {
            Path(str(rel)).name for rel in hashes} != {
            "matches.jsonl.gz", "manifest.json", "last_run.json",
            "team_map.json"} or len(hashes) != 4:
        return False
    for rel, want in hashes.items():
        name = Path(str(rel)).name
        f = seed_dir / name
        if f.is_symlink() or not f.is_file():
            return False
        if hashlib.sha256(f.read_bytes()).hexdigest() != want:
            return False
    return True


# Confirmed football-data alias entries seeded by plumbing into
# the run copy of team_map.json, the map the verbatim Oracle
# matcher already tries first. Oracle code is never edited.
# Each entry is division and league scoped, and the fd_team name
# was verified present in recent division rows on 1 Jan 2027:
# Peterboro and Bradford in E2, Rotherham in E3, all with rows
# through 26 Dec 2026. The generic-word refusal stays in force
# for every unconfirmed name.
CONFIRMED_FD_ALIASES = (
    {"key": "E2|lg:24|peterborough united", "div": "E2",
     "fd_team": "Peterboro", "sporty_names": ["Peterborough United"]},
    {"key": "E2|lg:24|bradford city fc", "div": "E2",
     "fd_team": "Bradford", "sporty_names": ["Bradford City FC"]},
    {"key": "E3|lg:25|rotherham united", "div": "E3",
     "fd_team": "Rotherham", "sporty_names": ["Rotherham United"]},
)

def seed_confirmed_fd_aliases(fd_dir):
    """Merge confirmed alias entries into the run team_map copy.

    Returns how many entries were added. Existing entries are
    never overwritten, a second seed adds nothing, and a symlinked
    team_map refuses by raising ValueError. The supplied Oracle
    seed tree is never written.
    """
    fd_dir = Path(fd_dir)
    if any(part.is_symlink()
           for part in [fd_dir] + list(fd_dir.parents)):
        raise ValueError("football_data_team_map_dir_symlink_refused")
    path = fd_dir / "team_map.json"
    if path.is_symlink():
        raise ValueError("football_data_team_map_symlink_refused")
    if not path.is_file():
        raise ValueError("football_data_team_map_missing")
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("football_data_team_map_oversize")
    try:
        team_map = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        # Never wipe a corrupt map to three keys: the Oracle
        # loader would refuse that file and learned mappings
        # would vanish silently. Refuse by name, file untouched.
        raise ValueError("football_data_team_map_corrupt")
    if not isinstance(team_map, dict) \
            or not isinstance(team_map.get("teams"), dict) \
            or not isinstance(team_map.get("leagues"), dict):
        raise ValueError("football_data_team_map_shape_refused")
    teams = team_map["teams"]
    added = 0
    for alias in CONFIRMED_FD_ALIASES:
        existing = teams.get(alias["key"])
        if existing is not None:
            names = existing.get("sporty_names") \
                if isinstance(existing, dict) else None
            if not isinstance(existing, dict) \
                    or existing.get("fd_team") != alias["fd_team"] \
                    or existing.get("div") != alias["div"] \
                    or not isinstance(names, list) \
                    or not all(isinstance(n, str) for n in names) \
                    or alias["sporty_names"][0] not in names:
                raise ValueError(
                    "football_data_alias_conflict:" + alias["key"])
            continue
        teams[alias["key"]] = {
            "div": alias["div"], "fd_team": alias["fd_team"],
            "how": "plumbing-confirmed",
            "sporty_names": list(alias["sporty_names"])}
        added += 1
    if added:
        _atomic_write_text(path, json.dumps(team_map))
    return added

def run_football_data(events, run_dir, board_date, runner=subprocess.run):
    """Seed database, stale catch-up fetch, features join. Fail-open named.

    A fresh folder has no raw CSV seed, so stale catch-up runs the
    fetch anyway and snapshot restores the seeded matches file if
    the rebuild shrinks or fails. The snapshot identity recorded
    at creation is verified before restore, so a symlink or
    hardlink swapped in during fetch is refused by name. A
    features payload whose as_of is not the board date is
    discarded by name.
    """
    import shutil, time
    if not _valid_board_date(board_date):
        return [{"cmd": "run_football_data", "error": "invalid_board_date",
                 "returncode": 2}], {}
    run_dir = Path(run_dir); root = run_dir / ".tmp"
    fd = root / "football_data_uk"
    if fd.is_symlink() or root.is_symlink():
        return [{"cmd": "run_football_data",
                 "error": "football_data_symlink_refused",
                 "returncode": 2}], {}
    if not verify_seed_hashes():
        return [{"cmd": "run_football_data",
                 "error": "football_data_seed_hash_mismatch",
                 "returncode": 2}], {}
    fd.mkdir(parents=True, exist_ok=True)
    for n in ("matches.jsonl.gz", "manifest.json", "last_run.json", "team_map.json"):
        src = TOOLS / "football_data_uk" / n
        if (fd / n).is_symlink():
            return [{"cmd": "run_football_data",
                     "error": "football_data_symlink_refused",
                     "returncode": 2}], {}
        if src.exists() and not (fd / n).exists():
            _fd, _tmp = tempfile.mkstemp(dir=str(fd), prefix=n + ".")
            try:
                with os.fdopen(_fd, "wb") as _out, open(src, "rb") as _in:
                    shutil.copyfileobj(_in, _out)
                os.replace(_tmp, fd / n)
            except BaseException:
                try: os.unlink(_tmp)
                except OSError: pass
                raise
    stamp = {}
    try:
        stamp = json.loads((fd / "last_run.json").read_text())
    except Exception:
        pass
    results = []
    staging = _code_staging()
    try:
        tools = staging / "tools"
        if fd_needs_fetch(stamp, time.time() * 1000):
            matches = fd / "matches.jsonl.gz"
            before = _fd_match_count(matches) if matches.exists() else -1
            _sfd, _snap = tempfile.mkstemp(dir=str(fd), prefix=".matches_snapshot.")
            snapshot = Path(_snap)
            # Record the snapshot file identity from the exclusive
            # descriptor. Restore later requires the same device
            # and inode with a single link, so a symlink or
            # hardlink swapped in during fetch, or an extra
            # hardlink to the snapshot itself, is never read back
            # as the snapshot.
            _snap_stat = os.fstat(_sfd)
            _snap_id = (_snap_stat.st_dev, _snap_stat.st_ino)
            had_snapshot = matches.exists() and not matches.is_symlink()
            if had_snapshot:
                with os.fdopen(_sfd, "wb") as _out, open(matches, "rb") as _in:
                    shutil.copyfileobj(_in, _out)
            else:
                os.close(_sfd)
            fetch_rc = None
            try:
                r = runner([sys.executable,
                            str(tools / "fetch_football_data_uk.py"),
                            "--data-root", str(root), "--budget-s", "540"],
                           cwd=str(run_dir), env=_child_env(staging),
                           capture_output=True, text=True, timeout=600)
                fetch_rc = r.returncode
                results.append({"cmd": "fetch_football_data_uk.py",
                                "returncode": fetch_rc,
                                "matches_before": before})
            except Exception as exc:
                results.append({"cmd": "fetch_football_data_uk.py",
                                "error": type(exc).__name__,
                                "matches_before": before})
            after = _fd_match_count(matches) if matches.exists() else -1
            _needs_restore = had_snapshot and (fetch_rc != 0
                                               or after < before)
            _snapshot_intact = False
            if _needs_restore:
                try:
                    _st = os.lstat(snapshot)
                    _snapshot_intact = (
                        (_st.st_dev, _st.st_ino) == _snap_id
                        and _st.st_nlink == 1
                        and not snapshot.is_symlink())
                except OSError:
                    _snapshot_intact = False
            if _needs_restore and not _snapshot_intact:
                results.append({
                    "cmd": "fetch_football_data_uk.py",
                    "error": "football_data_snapshot_link_refused",
                    "matches_before": before, "matches_after": after,
                    "restored": False})
            if _needs_restore and _snapshot_intact and not matches.is_symlink():
                _fd, _restore_tmp = tempfile.mkstemp(dir=str(fd), prefix=".matches_restore.")
                try:
                    with os.fdopen(_fd, "wb") as _out, open(snapshot, "rb") as _in:
                        shutil.copyfileobj(_in, _out)
                    os.replace(_restore_tmp, matches)
                except BaseException:
                    try: os.unlink(_restore_tmp)
                    except OSError: pass
                    raise
                results.append({
                    "cmd": "fetch_football_data_uk.py",
                    "error": "restored_shrinking_football_data_matches",
                    "matches_before": before, "matches_after": after,
                    "restored": True})
            # lexists, not exists: a broken symlink swapped in for
            # the snapshot is still removed, never left behind.
            if os.path.lexists(snapshot):
                snapshot.unlink()
        slate = root / "football_data_slate.json"
        slate_events = [dict(e, leagueId=e.get("leagueId")
                             or e.get("tournament_id")) for e in events]
        _atomic_write_text(slate, json.dumps({"events": slate_events}))
        # Seed confirmed aliases after any catch-up fetch, right
        # before the verbatim features matcher reads the run map.
        try:
            results.append({
                "cmd": "seed_confirmed_fd_aliases",
                "added": seed_confirmed_fd_aliases(fd)})
        except Exception as exc:
            results.append({
                "cmd": "seed_confirmed_fd_aliases",
                "error": type(exc).__name__})
        out = fd / ("features_%s.json" % board_date)
        features_rc = None
        try:
            r = runner([sys.executable,
                        str(tools / "football_data_features.py"),
                        "--data-root", str(root), "--slate", str(slate),
                        "--as-of", str(board_date), "--out", str(out)],
                       cwd=str(run_dir), env=_child_env(staging),
                       capture_output=True, text=True, timeout=300)
            features_rc = r.returncode
            results.append({"cmd": "football_data_features.py",
                            "returncode": features_rc,
                            "stdout_tail": (r.stdout or "")[-300:]})
        except Exception as exc:
            results.append({"cmd": "football_data_features.py",
                            "error": type(exc).__name__})
        payload = {}
        if features_rc == 0:
            try:
                payload = _read_json_bounded(out)
            except Exception:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            elif payload.get("as_of") != str(board_date):
                results.append({
                    "cmd": "football_data_features.py",
                    "error": "football_data_as_of_mismatch",
                    "as_of": payload.get("as_of"),
                    "board_date": str(board_date)})
                payload = {}
            else:
                results[-1]["matched"] = payload.get("matched")
                results[-1]["as_of"] = payload.get("as_of")
        return results, payload
    finally:
        shutil.rmtree(staging, ignore_errors=True)

def apply_football_data(events, payload):
    """Merge fd blocks into events, source football-data preserved.

    Malformed payload, features, event and side shapes are rejected
    by name in counts and never crash; matched counts only a block
    with at least one validated side, so a malformed block never
    stamps oracle_football_data or coverage on the event.
    """
    import xg_provenance
    feats = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(feats, dict):
        feats = {}
    if not isinstance(events, (list, tuple)):
        events = []
    counts = {"fixtures": len(events), "matched": 0, "by_src": {},
              "malformed": 0, "matched_fixtures": [],
              "refused_fixtures": [], "partial_fixtures": []}
    matched_keys = set()
    refused_keys = set()
    # One shared identity rule for scan, refusal and lookup.
    # Both identity fields normalise the same way, missing
    # value spellings are missing in any case, and a conflicting
    # duplicate key in either field refuses before any stamp.
    _missing_spellings = {"", "none", "null", "undefined", "nan"}
    def _identity(ev):
        keys, missing = [], False
        for field in ("eventId", "id"):
            raw = ev.get(field)
            if raw is None:
                continue
            if isinstance(raw, bool) or not isinstance(raw, (str, int)):
                missing = True
                continue
            key = str(raw).strip()
            if key.lower() in _missing_spellings:
                missing = True
            elif key not in keys:
                keys.append(key)
        return keys, missing
    def _fixture_name(ev):
        return "%s v %s" % (ev.get("home"), ev.get("away"))
    _names_by_key = {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        keys, _missing = _identity(ev)
        for key in keys:
            _names_by_key.setdefault(key, set()).add(
                (str(ev.get("home")), str(ev.get("away"))))
    _conflict_keys = {k for k, v in _names_by_key.items()
                      if len(v) > 1}
    fd_cls = xg_provenance.classify_xg(source="football-data")
    for ev in events or []:
        if not isinstance(ev, dict):
            counts["malformed"] += 1; continue
        _keys, _missing = _identity(ev)
        if not isinstance(ev.get("home"), str) \
                or not isinstance(ev.get("away"), str) \
                or not ev.get("home").strip() \
                or not ev.get("away").strip():
            counts["malformed"] += 1
            refused_keys.update(_keys)
            counts["refused_fixtures"].append({
                "fixture": _fixture_name(ev),
                "eventId": _keys[0] if _keys else None,
                "reason": "event_name_malformed"})
            continue
        if _missing or not _keys:
            counts["malformed"] += 1
            refused_keys.update(_keys)
            counts["refused_fixtures"].append({
                "fixture": _fixture_name(ev),
                "eventId": None,
                "reason": "event_identity_missing"})
            continue
        if any(k in _conflict_keys for k in _keys):
            counts["malformed"] += 1
            refused_keys.update(_keys)
            counts["refused_fixtures"].append({
                "fixture": _fixture_name(ev),
                "eventId": _keys[0],
                "reason": "duplicate_conflicting_fixture"})
            continue
        block = None
        for _key in _keys:
            if _key in feats:
                block = feats.get(_key)
                break
        if not isinstance(block, dict):
            if block is not None: counts["malformed"] += 1
            continue
        validated = {}
        for side in ("home", "away"):
            fd_side = block.get("fd_" + side)
            if not isinstance(fd_side, dict):
                if fd_side is not None: counts["malformed"] += 1
                continue
            xgf, xga = fd_side.get("xg_for"), fd_side.get("xg_against")
            if (isinstance(xgf, (int, float)) and not isinstance(xgf, bool)
                    and isinstance(xga, (int, float))
                    and not isinstance(xga, bool)
                    and math.isfinite(xgf) and math.isfinite(xga)
                    and 0.05 <= xgf <= 3.75 and 0.05 <= xga <= 3.75):
                validated[side] = (float(xgf), float(xga), fd_side.get("elo"))
        if not validated:
            continue
        if len(validated) < 2:
            counts["partial_fixtures"].append({
                "fixture": "%s v %s" % (ev.get("home"),
                                        ev.get("away")),
                "eventId": ev.get("eventId"),
                "reason": "one_side_values_invalid_or_missing"})
        matched_keys.update(_keys)
        ev["oracle_football_data"] = {
            k: v for k, v in block.items()
            if isinstance(k, str) and (isinstance(v, (str, int, float, bool))
                                       or v is None
                                       or (isinstance(v, dict) and len(v) <= 64))}
        if not isinstance(ev.get("statscoverage"), dict):
            ev["statscoverage"] = {}
        ev["statscoverage"]["football_data"] = True
        counts["matched"] += 1
        counts["matched_fixtures"].append(
            "%s v %s" % (ev.get("home"), ev.get("away")))
        counts["by_src"]["football-data"] = \
            counts["by_src"].get("football-data", 0) + 1
        if not isinstance(ev.get("xg"), dict):
            ev["xg"] = {}
        for side, (xgf, xga, elo) in validated.items():
            if side not in ev["xg"]:
                ev["xg"][side] = {"xgf": xgf, "xga": xga,
                                  "src": "football-data",
                                  "confidence": "measured", "elo": elo,
                                  "kind": fd_cls["kind"],
                                  "xg_kind": fd_cls["kind"],
                                  "weight": min(fd_cls["weight"], 0.5),
                                  "measured": bool(fd_cls["measured"]),
                                  "low_confidence": bool(fd_cls["low_confidence"]),
                                  "provenance_reason": fd_cls["reason"]}
    # Counts reconcile by fixture name: covered fixtures are the
    # matched names plus the refused covered names, so a split
    # like verdicts 32 against Oracle applied 29 can never hide
    # behind bare totals again.
    refused = payload.get("refused_covered") if isinstance(
        payload, dict) else None
    by_id = {}
    for ev in events or []:
        if isinstance(ev, dict):
            for _k in _identity(ev)[0]:
                by_id.setdefault(_k, ev)
    matched_ids = matched_keys
    if isinstance(refused, dict):
        for eid in sorted(refused, key=str):
            _ek = str(eid).strip() if isinstance(
                eid, (str, int)) and not isinstance(eid, bool) else None
            if _ek is None or _ek.lower() in _missing_spellings \
                    or _ek in matched_keys or _ek in refused_keys:
                continue
            ev = by_id.get(_ek)
            if not ev:
                continue
            refused_keys.update(_identity(ev)[0])
            refused_keys.add(_ek)
            counts["refused_fixtures"].append({
                "fixture": "%s v %s" % (ev.get("home"), ev.get("away")),
                "eventId": eid, "reason": refused[eid]})
    # A fixture the Oracle matched but whose values failed
    # validation is named here, never a silent count gap.
    for eid in sorted(feats, key=str):
        _ek = str(eid).strip() if isinstance(
            eid, (str, int)) and not isinstance(eid, bool) else None
        if _ek is None or _ek.lower() in _missing_spellings:
            continue
        if _ek not in matched_ids and _ek not in refused_keys:
            ev = by_id.get(_ek)
            if not ev:
                continue
            refused_keys.update(_identity(ev)[0])
            refused_keys.add(_ek)
            counts["refused_fixtures"].append({
                "fixture": "%s v %s" % (ev.get("home"), ev.get("away")),
                "eventId": eid,
                "reason": "matched_values_invalid_or_malformed"})
    covered = payload.get("covered") if isinstance(payload, dict) else None
    if not isinstance(covered, int) or isinstance(covered, bool):
        covered = counts["matched"] + len(counts["refused_fixtures"])
    gap = covered - counts["matched"] - len(counts["refused_fixtures"])
    counts["reconciliation"] = {
        "covered": covered,
        "matched": counts["matched"],
        "refused_covered": len(counts["refused_fixtures"]),
        "partial": len(counts["partial_fixtures"]),
        "gap_count": gap,
        "gap_reason": ("covered_excess_unnamed_by_payload"
                       if gap > 0 else
                       "refused_exceeds_covered" if gap < 0
                       else None),
        "reconciles": gap == 0}
    return counts


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--understat-fetch":
        raise SystemExit(_understat_fetch_main(sys.argv[2:]))
    raise SystemExit("oracle_xg_plumbing: no direct mode")
