#!/usr/bin/env python3
"""Seeded mutation harness with honest kill classification.

Each catalogue entry is one exact source edit plus a probe made of
labelled check calls and exactly one expected assertion label. A mutant
is killed only when the probe passes on the original code and then the
expected labelled check fails on the mutant. A crash, a timeout, a
signal death, an assertion inside production code, a setup failure or
a marker fault is a harness error, never a kill. The four states are
killed, survived, harness_error and retired_equivalent, and their
counts always sum to the specified count.

The probe runs in a harness-owned wrapper. The probe code arrives on
standard input as one JSON object with a per-run nonce. The wrapper
moves descriptor 3 to a private close-on-exec copy, closes 3 while the
probe runs, then writes exactly one JSON marker line to descriptor 3
and exits with a fixed code per outcome. Standard output and error
are diagnostic tails only and are never searched for a marker. One
selector drain loop reads the marker pipe, standard output and
standard error with per-stream quotas and rotating service order.

Run: python3 mutation_harness.py [--seed N] [--json PATH]
Exit 2 where any harness error exists, else 1 where any survivor
exists, else 0.
"""
import argparse
import ast
import collections
import json
import os
import random
import secrets
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

MARKER_LIMIT = 4096
TAIL_LIMIT = 2000
CHUNK = 8192
QUOTA_READS = 8
QUOTAS = {"marker": MARKER_LIMIT + 1, "stdout": 65536, "stderr": 65536}
WOULD_BLOCK_LIMIT = 100
GRACE = 2.0
STREAMS = ("marker", "stdout", "stderr")
OUTCOME_CODES = {"pass": 0, "probe_assert": 3, "other_exception": 4,
                 "internal_assert": 5}

# (name, relative path, exact old, exact new, probe, expected label)
MUTATIONS = [
    ("swap_boundary_ge", "engine/goal_verifier.py",
     "return (chat_target - chat_selected) > SWAP_MIN_CHAT_GAIN_PTS",
     "return (chat_target - chat_selected) >= SWAP_MIN_CHAT_GAIN_PTS",
     "from engine.goal_verifier import swap_gain_ok;"
     "check('swap_boundary', not swap_gain_ok(72.0, 70.0));"
     "check('setup_above_boundary', swap_gain_ok(72.1, 70.0))",
     "swap_boundary"),
    ("swap_threshold_zero", "engine/goal_verifier.py",
     "SWAP_MIN_CHAT_GAIN_PTS = 2.0  # clauses", "SWAP_MIN_CHAT_GAIN_PTS = 0.0  # clauses",
     "from engine.goal_verifier import swap_gain_ok;"
     "check('swap_threshold', not swap_gain_ok(71.0, 70.0))",
     "swap_threshold"),
    ("midday_price_drop_returns", "midday_value_gate.py",
     '"action": "FLAG_ONLY"})\n    elif row["move_flag_15pct"]',
     '"action": "DROP"})\n    elif row["move_flag_15pct"]',
     "from datetime import datetime, timezone, timedelta;"
     "import midday_value_gate as m;"
     "leg = {'eventId': 'e1', 'market_id': '18',"
     " 'specifier': 'total=2.5', 'outcome': 'Over 2.5',"
     " 'market': 'Over/Under', 'kickoff_wat': '2026-12-14T20:00:00+01:00',"
     " 'analysed_odds': 2.0, 'raw_prob': 70.0, 'raw_edge': 10.0};"
     "live = {'markets': [{'id': '18', 'name': 'Over/Under', 'specifier': 'total=2.5',"
     " 'outcomes': {'Over 2.5': 1.4, 'Under 2.5': 3.0}}]};"
     "now = datetime(2026, 12, 14, 12, 0,"
     " tzinfo=timezone(timedelta(hours=1)));"
     "row = m.gate_leg(leg, {}, live, False, {}, {}, now);"
     "check('setup_status', row['status'] == 'edge_below_gate_live', row);"
     "check('midday_action', row['action'] == 'FLAG_ONLY', row)",
     "midday_action"),
    ("midday_implied_units", "midday_value_gate.py",
     "return inv[outcome_desc] / total * 100.0",
     "return inv[outcome_desc] / total * 10.0",
     "import midday_value_gate as m;"
     "v = m.margin_removed_implied({'A': 2.0, 'B': 2.0}, 'A');"
     "check('implied_units', abs(v - 50.0) < 1e-9, v)",
     "implied_units"),
    ("story_exact_or", "story_gate.py",
     'and _norm(v.get("outcome")) == _norm(sp.get("outcome"))',
     'or _norm(v.get("outcome")) == _norm(sp.get("outcome"))',
     "import story_gate as sg;"
     "v = {'market': 'Over/Under', 'outcome': 'Over 2.5',"
     " 'story_pick': {'market': 'Over/Under', 'outcome': 'Under 2.5'}};"
     "check('story_exact', not sg.exact_match(v))",
     "story_exact"),
    ("story_aligned_and", "story_gate.py",
     "return exact_match(v) or aligned_fallthrough(v)",
     "return exact_match(v) and aligned_fallthrough(v)",
     "import story_gate as sg;"
     "v = {'market': 'M', 'outcome': 'Home',"
     " 'story_pick': {'market': 'M', 'outcome': 'Home'}};"
     "check('story_aligned', sg.is_aligned(v))",
     "story_aligned"),
    ("news_neutral_zero", "news_ablation.py",
     "NEWS_NEUTRAL = 50.0", "NEWS_NEUTRAL = 0.0",
     "import news_ablation as na;"
     "check('news_neutral', na.NEWS_NEUTRAL == 50.0)",
     "news_neutral"),
    ("news_rank_reversed", "news_ablation.py",
     "sorted(rows, key=lambda r: -r[field])",
     "sorted(rows, key=lambda r: r[field])",
     "import news_ablation as na;"
     "bd = lambda n: {'edge': 50, 'confidence': 60, 'data': 50,"
     " 'lowvar': 50, 'news': n, 'weights': {'edge': .4,"
     " 'confidence': .2, 'data': .15, 'lowvar': .15, 'news': .1}};"
     "r = na.ablate([{'verdict': 'SELECTION', 'eventId': 'a',"
     " 'score_breakdown': bd(100)}, {'verdict': 'SELECTION',"
     " 'eventId': 'b', 'score_breakdown': bd(0)}]);"
     "top = [x for x in r['rows'] if x['rank_with_news'] == 1][0];"
     "check('news_rank', top['eventId'] == 'a', r['rows'])",
     "news_rank"),
    ("checklist_env_yes_dropped", "run_checklist.py",
     'in ("1", "true", "yes")', 'in ("1", "true")',
     "import os; os.environ['GOAT_MUT_PROBE'] = 'yes';"
     "import run_checklist as rc;"
     "check('env_yes', rc._env_flag('GOAT_MUT_PROBE'))",
     "env_yes"),
    ("telegram_under_blind", "market_register.py",
     'if o.startswith("under") or o == "u":',
     'if o.startswith("underx") or o == "ux":',
     "import build_telegram_codes_message as t;"
     "check('under_direction', t.is_under_direction("
     "{'market': 'Over/Under', 'outcome': 'U'}))",
     "under_direction"),
    ("combined_news_sign", "goat_scoring.py",
     "+ w_n * float(news))", "- w_n * float(news))",
     "import goat_scoring as gs;"
     "hi, _ = gs.combined_score(5, 60, 50, 50, 100);"
     "lo, _ = gs.combined_score(5, 60, 50, 50, 0);"
     "check('news_sign', hi > lo)",
     "news_sign"),
    ("override_reason_no_digit", "board_gate.py",
     'return bool(txt) and bool(re.search(r"\\d", txt))',
     "return bool(txt)",
     "import board_gate as bg;"
     "check('override_digit', not bg.has_override_reason("
     "{'story_override_reason': 'because reasons'}));"
     "check('setup_override_ok', bg.has_override_reason("
     "{'story_override_reason': 'xG 1.9 vs 0.4'}))",
     "override_digit"),
]

WRAPPER = r'''
import json, os, sys
class ProbeAssert(Exception):
    def __init__(self, label):
        self.label = label
def check(label, condition, detail=None):
    if not condition:
        if detail is not None:
            sys.stderr.write(str(detail)[:500] + "\n")
            sys.stderr.flush()
        raise ProbeAssert(label)
def main():
    payload = json.loads(sys.stdin.read())
    sys.stdin.close()
    private = os.dup(3)
    os.set_inheritable(private, False)
    os.close(3)
    for entry in os.listdir("/proc/self/fd"):
        fd = int(entry)
        if fd > 2 and fd != private:
            try:
                os.close(fd)
            except OSError:
                pass
    outcome, label, exception = "pass", None, None
    probe_src = payload.pop("probe")
    try:
        code = compile(probe_src,
                       "<probe:%s>" % payload["mutant"], "exec")
        del probe_src
        exec(code, {"check": check, "__name__": "__probe__"})
    except ProbeAssert as exc:
        outcome, label = "probe_assert", exc.label
    except AssertionError:
        outcome = "internal_assert"
    except BaseException as exc:
        outcome, exception = "other_exception", type(exc).__name__
    marker = {"schema": 1, "mutant": payload["mutant"],
              "phase": payload["phase"], "outcome": outcome,
              "label": label, "exception": exception,
              "nonce": payload["nonce"]}
    data = (json.dumps(marker, sort_keys=True) + "\n").encode()
    os.dup2(private, 3)
    view = memoryview(data)
    while view:
        view = view[os.write(3, view):]
    os.close(3)
    os.close(private)
    os._exit({"pass": 0, "probe_assert": 3, "other_exception": 4,
              "internal_assert": 5}[outcome])
main()
'''


class BoundedTail:
    """Byte tail kept as a chunk queue, discarding from the front."""

    def __init__(self, limit=TAIL_LIMIT):
        self.limit = limit
        self.chunks = collections.deque()
        self.size = 0
        self.discarded = 0

    def add(self, data):
        self.chunks.append(data)
        self.size += len(data)
        while self.size > self.limit:
            excess = self.size - self.limit
            first = self.chunks[0]
            if len(first) <= excess:
                self.chunks.popleft()
                self.size -= len(first)
                self.discarded += len(first)
            else:
                self.chunks[0] = first[excess:]
                self.size -= excess
                self.discarded += excess

    def bytes(self):
        return b"".join(self.chunks)


def assign_cursor(last_serviced, live):
    """Pure cursor assignment from last serviced name and live set.

    Returns the next live stream after the last serviced name in the
    fixed circular order, "empty" for an empty live set, or
    "no_assignment" for an explicit none. Invalid inputs refuse by
    name and assign nothing.
    """
    if last_serviced is not None and last_serviced not in STREAMS:
        raise ValueError("invalid last serviced: %r" % (last_serviced,))
    if isinstance(live, (str, bytes)) or live is None:
        raise ValueError("invalid live set: %r" % (live,))
    try:
        names = list(live)
    except TypeError:
        raise ValueError("invalid live set: %r" % (live,))
    if len(names) != len(set(names)):
        raise ValueError("duplicated live name: %r" % (names,))
    for name in names:
        if name not in STREAMS:
            raise ValueError("unknown live stream: %r" % (name,))
    if last_serviced is None:
        return "no_assignment"
    if not names:
        return "empty"
    start = STREAMS.index(last_serviced)
    for step in range(1, len(STREAMS) + 1):
        candidate = STREAMS[(start + step) % len(STREAMS)]
        if candidate in names:
            return candidate
    return "empty"  # unreachable, names is non-empty


class CursorAssignment:
    """One assignment per pass. Same inputs repeat, changed refuse."""

    def __init__(self):
        self._taken = None

    def take(self, last_serviced, live):
        key = (last_serviced, frozenset(live))
        if self._taken is not None:
            if self._taken[0] == key:
                return self._taken[1]
            raise ValueError("second cursor assignment for one pass")
        result = assign_cursor(last_serviced, live)
        self._taken = (key, result)
        return result


def service_order(ready, cursor):
    """Rotation order for one ready snapshot, starting at the cursor."""
    ready = [name for name in STREAMS if name in ready]
    if cursor not in STREAMS:
        return ready
    start = STREAMS.index(cursor)
    rotated = [STREAMS[(start + i) % len(STREAMS)]
               for i in range(len(STREAMS))]
    return [name for name in rotated if name in ready]


def parse_marker(raw, mutant, phase, nonce, returncode):
    """Strict marker parse. Returns the marker dict or None."""
    if not raw or len(raw) > MARKER_LIMIT or not raw.endswith(b"\n"):
        return None
    if raw.count(b"\n") != 1 or b"\r" in raw or b"\x00" in raw:
        return None
    try:
        marker = json.loads(raw[:-1].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(marker, dict):
        return None
    if set(marker) != {"schema", "mutant", "phase", "outcome", "label",
                       "exception", "nonce"}:
        return None
    if (type(marker["schema"]) is not int or marker["schema"] != 1
            or marker["mutant"] != mutant
            or marker["phase"] != phase or marker["nonce"] != nonce):
        return None
    outcome = marker["outcome"]
    if not isinstance(outcome, str) or outcome not in OUTCOME_CODES:
        return None
    if outcome == "probe_assert":
        if not isinstance(marker["label"], str) or marker["exception"]:
            return None
    elif marker["label"] is not None:
        return None
    if outcome == "other_exception":
        if not isinstance(marker["exception"], str):
            return None
    elif marker["exception"] is not None:
        return None
    if returncode != OUTCOME_CODES[outcome]:
        return None
    return marker


def classify(original, mutant, expected_label):
    """Four-state classification from original and mutant outcomes."""
    tail = mutant.get("tail", "")
    if original.get("outcome") != "pass":
        cause = original.get("cause") or (
            "original_" + str(original.get("outcome")))
        return {"state": "harness_error", "cause": cause,
                "tail": original.get("tail", "")}
    outcome = mutant.get("outcome")
    if outcome == "pass":
        return {"state": "survived", "tail": tail}
    if outcome == "probe_assert":
        label = mutant.get("label")
        if label == expected_label:
            return {"state": "killed", "assertion": label, "tail": tail}
        if label and label.startswith("setup_"):
            return {"state": "harness_error", "cause": "setup_assertion",
                    "assertion": label, "tail": tail}
        return {"state": "harness_error", "cause": "unexpected_assertion",
                "assertion": label, "tail": tail}
    cause = mutant.get("cause") or outcome or "marker_invalid"
    return {"state": "harness_error", "cause": cause,
            "exception": mutant.get("exception"), "tail": tail}


def validate_catalogue(mutations):
    """Catalogue lint: labelled checks only, one expected label each."""
    errors = []
    for entry in mutations:
        name, probe, expected = entry[0], entry[4], entry[5]
        if not expected or not isinstance(expected, str):
            errors.append("%s: missing expected label" % name)
            continue
        if expected.startswith("setup_"):
            errors.append("%s: expected label uses setup prefix" % name)
            continue
        try:
            tree = ast.parse(probe)
        except SyntaxError:
            errors.append("%s: probe does not parse" % name)
            continue
        labels = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                errors.append("%s: bare assert in probe" % name)
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "check" and node.args
                    and isinstance(node.args[0], ast.Constant)):
                labels.append(node.args[0].value)
        if labels.count(expected) != 1:
            errors.append("%s: expected label %r raised %d times"
                          % (name, expected, labels.count(expected)))
    return errors


def _mutant_tree(mut_rel, mutated_src):
    """Temp dir mirroring files/ via symlinks, one file replaced."""
    if (os.path.isabs(mut_rel) or ".." in mut_rel.split(os.sep)
            or not mut_rel):
        raise ValueError("unsafe mutant path: %r" % (mut_rel,))
    root = tempfile.mkdtemp(prefix="goat-mutant-")
    root_real = os.path.realpath(root)
    seen = {root_real}

    def mirror(src_dir, dst_dir):
        real = os.path.realpath(src_dir)
        if real in seen:
            return
        seen.add(real)
        os.makedirs(dst_dir, exist_ok=True)
        for entry in os.listdir(src_dir):
            if entry in ("__pycache__", "tmp"):
                continue
            src = os.path.join(src_dir, entry)
            if os.path.realpath(src) == root_real:
                continue
            dst = os.path.join(dst_dir, entry)
            if os.path.isdir(src) and not os.path.islink(src):
                mirror(src, dst)
            else:
                os.symlink(src, dst)

    try:
        mirror(HERE, root)
        target = os.path.join(root, mut_rel)
        parent_real = os.path.realpath(os.path.dirname(target) or root)
        if parent_real != root_real and not parent_real.startswith(
                root_real + os.sep):
            raise ValueError(
                "mutant target escapes mutant root: %r" % (mut_rel,))
        if os.path.islink(target) or os.path.exists(target):
            os.remove(target)
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(mutated_src)
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return root


def _run_probe(tree, mutant, phase, probe, timeout=120.0):
    """Run one probe through the wrapper and drain all three streams.

    The result names unserviced streams where a deadline stop cut a
    pass short. Timeout, signal death and marker faults return a
    named cause, never a kill-shaped outcome.
    """
    nonce = secrets.token_hex(16)
    payload = json.dumps({"mutant": mutant, "phase": phase,
                          "nonce": nonce, "probe": probe}).encode()
    marker_r, marker_w = os.pipe()
    env = {"PATH": os.environ.get("PATH", ""),
           "PYTHONDONTWRITEBYTECODE": "1"}

    def pin_marker():
        os.dup2(marker_w, 3)

    # Pin the marker write end to descriptor 3 in the child. Where 3
    # is free here, pin it here and pass 3. Where a stranger holds 3,
    # pass both descriptors and duplicate over 3 in the child only,
    # so the stranger descriptor here is never closed or reused.
    try:
        os.fstat(3)
        pass_fds = (marker_w, 3)
        pinned_here = False
    except OSError:
        os.dup2(marker_w, 3)
        pass_fds = (3,)
        pinned_here = True
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", WRAPPER], cwd=tree, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, pass_fds=pass_fds,
            preexec_fn=pin_marker, start_new_session=True)
    finally:
        if pinned_here:
            os.close(3)
    os.close(marker_w)
    try:
        proc.stdin.write(payload)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    fds = {"marker": marker_r, "stdout": proc.stdout.fileno(),
           "stderr": proc.stderr.fileno()}
    for fd in fds.values():
        os.set_blocking(fd, False)
    tails = {"stdout": BoundedTail(), "stderr": BoundedTail()}
    marker_buf = bytearray()
    marker_overflow = False
    discarded = {"marker": 0, "stdout": 0, "stderr": 0}
    services = {name: 0 for name in STREAMS}
    would_block = {name: 0 for name in STREAMS}
    read_errors = {}
    open_streams = set(STREAMS)
    cut_streams = []
    unserviced = []
    timed_out = False
    deadline = time.monotonic() + timeout
    grace_deadline = None
    cursor = "marker"
    selector = selectors.DefaultSelector()
    for name in STREAMS:
        selector.register(fds[name], selectors.EVENT_READ, name)
    try:
        while True:
            now = time.monotonic()
            exited = proc.poll() is not None
            if not timed_out and now >= deadline:
                timed_out = True
                grace_deadline = now + GRACE
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass
            if timed_out and grace_deadline is not None:
                if now >= grace_deadline:
                    if proc.poll() is None:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            pass
                        proc.wait()
                    cut_streams = sorted(open_streams)
                    break
                if exited and not open_streams:
                    break
                # Escalate halfway through grace if still alive.
                if (not exited
                        and now >= deadline + GRACE / 2):
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
            if exited and not open_streams:
                break
            if exited and grace_deadline is None and not timed_out:
                grace_deadline = now + GRACE
            if (exited and grace_deadline is not None and not timed_out
                    and now >= grace_deadline):
                cut_streams = sorted(open_streams)
                break
            limit = deadline
            if grace_deadline is not None:
                limit = min(limit, grace_deadline) if not timed_out \
                    else grace_deadline
            wait = max(0.0, min(limit - now, 0.05))
            if not open_streams:
                time.sleep(wait)
                continue
            events = selector.select(wait)
            ready = [key.data for key, _ in events
                     if key.data in open_streams]
            serviced = []
            for name in service_order(ready, cursor):
                if time.monotonic() >= deadline and not timed_out:
                    unserviced = [n for n in ready if n not in serviced]
                    break
                services[name] += 1
                serviced.append(name)
                quota = QUOTAS[name]
                reads = 0
                got = 0
                while reads < QUOTA_READS and got < quota:
                    try:
                        chunk = os.read(fds[name],
                                        min(CHUNK, quota - got))
                    except BlockingIOError:
                        would_block[name] += 1
                        if would_block[name] > WOULD_BLOCK_LIMIT:
                            read_errors[name] = "would_block_limit"
                            open_streams.discard(name)
                        break
                    except InterruptedError:
                        continue
                    except OSError as exc:
                        read_errors[name] = type(exc).__name__
                        chunk = b""
                    reads += 1
                    if not chunk:
                        open_streams.discard(name)
                        try:
                            selector.unregister(fds[name])
                        except Exception:
                            pass
                        break
                    got += len(chunk)
                    if name == "marker":
                        room = MARKER_LIMIT + 1 - len(marker_buf)
                        if room > 0:
                            marker_buf.extend(chunk[:room])
                        if len(chunk) > room:
                            marker_overflow = True
                            discarded["marker"] += len(chunk) - max(room, 0)
                    else:
                        tails[name].add(chunk)
            if serviced:
                cursor = CursorAssignment().take(
                    serviced[-1], set(open_streams))
                if cursor in ("empty", "no_assignment"):
                    cursor = "marker"
    finally:
        selector.close()
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        returncode = proc.wait()
        for fd in fds.values():
            try:
                os.close(fd)
            except OSError:
                pass
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except Exception:
                pass
    discarded["stdout"] = tails["stdout"].discarded
    discarded["stderr"] = tails["stderr"].discarded
    tail_bytes = tails["stderr"].bytes() or tails["stdout"].bytes()
    tail = tail_bytes.decode("utf-8", "replace")[-500:]
    result = {"returncode": returncode, "tail": tail,
              "discarded": discarded, "services": services,
              "would_block": would_block, "cut_streams": cut_streams,
              "unserviced": unserviced, "read_errors": read_errors,
              "marker_eof": "marker" not in open_streams
              and "marker" not in cut_streams,
              "outcome": None, "label": None, "exception": None,
              "cause": None}
    if timed_out:
        result.update(outcome="timeout", cause="timeout",
                      timeout_limit=timeout)
        return result
    if returncode is not None and returncode < 0:
        result.update(outcome="signal_death", cause="signal_death",
                      signal=-returncode)
        return result
    if read_errors or marker_overflow:
        result.update(outcome="marker_invalid", cause="marker_invalid")
        return result
    marker = parse_marker(bytes(marker_buf), mutant, phase, nonce,
                          returncode)
    if marker is None:
        result.update(outcome="marker_invalid", cause="marker_invalid")
        return result
    result.update(outcome=marker["outcome"], label=marker["label"],
                  exception=marker["exception"])
    return result


def summarize(results, seed=0):
    counts = {"killed": 0, "survived": 0, "harness_error": 0,
              "retired_equivalent": 0}
    for result in results:
        counts[result["state"]] += 1
    denom = counts["killed"] + counts["survived"]
    exit_code = 2 if counts["harness_error"] else (
        1 if counts["survived"] else 0)
    return {"kind": "mutation_harness", "seed": seed,
            "specified": len(results), "mutants": len(results),
            "killed": counts["killed"], "survived_count": counts["survived"],
            "survived": [r["mutation"] for r in results
                         if r["state"] == "survived"],
            "harness_errors": counts["harness_error"],
            "retired": counts["retired_equivalent"],
            "errors": ["%s: %s" % (r["mutation"], r.get("cause"))
                       for r in results if r["state"] == "harness_error"],
            "kill_rate": round(counts["killed"] / denom, 4) if denom else None,
            "exit_code": exit_code, "results": results}


def run(seed=0, mutations=None, timeout=120.0):
    catalogue = list(MUTATIONS if mutations is None else mutations)
    random.Random(seed).shuffle(catalogue)
    results = []
    lint = validate_catalogue(catalogue)
    lint_by_name = {}
    for error in lint:
        lint_by_name.setdefault(error.split(":", 1)[0], error)
    for entry in catalogue:
        name, rel, old, new, probe, expected = entry[:6]
        if name in lint_by_name:
            results.append({"mutation": name, "module": rel,
                            "state": "harness_error",
                            "cause": "catalogue_lint",
                            "tail": lint_by_name[name]})
            continue
        try:
            with open(os.path.join(HERE, rel), encoding="utf-8") as fh:
                src = fh.read()
        except OSError as exc:
            results.append({"mutation": name, "module": rel,
                            "state": "harness_error",
                            "cause": "anchor_unreadable",
                            "tail": type(exc).__name__})
            continue
        found = src.count(old)
        if found != 1:
            results.append({"mutation": name, "module": rel,
                            "state": "harness_error",
                            "cause": "anchor_found_%d" % found,
                            "tail": "anchor found %d times in %s"
                            % (found, rel)})
            continue
        original = _run_probe(HERE, name, "original", probe,
                              timeout=timeout)
        if original["outcome"] != "pass":
            verdict = classify(original, original, expected)
            results.append({"mutation": name, "module": rel,
                            "state": "harness_error",
                            "cause": verdict["cause"],
                            "tail": original["tail"]})
            continue
        try:
            tree = _mutant_tree(rel, src.replace(old, new))
        except (ValueError, OSError) as exc:
            results.append({"mutation": name, "module": rel,
                            "state": "harness_error",
                            "cause": "mutant_tree_refused",
                            "tail": "%s: %s" % (type(exc).__name__, exc)})
            continue
        try:
            mutant = _run_probe(tree, name, "mutant", probe,
                                timeout=timeout)
        finally:
            shutil.rmtree(tree, ignore_errors=True)
        verdict = classify(original, mutant, expected)
        result = {"mutation": name, "module": rel,
                  "state": verdict["state"], "tail": verdict["tail"],
                  "killed": verdict["state"] == "killed"}
        for key in ("cause", "assertion", "exception"):
            if verdict.get(key):
                result[key] = verdict[key]
        if mutant.get("timeout_limit") is not None:
            result["timeout_limit"] = mutant["timeout_limit"]
        results.append(result)
    return summarize(results, seed=seed)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    report = run(seed=args.seed)
    for result in report["results"]:
        print("%s %s (%s)%s" % (
            result["state"].upper(), result["mutation"],
            result["module"],
            " " + result["cause"] if result.get("cause") else ""))
    print("counts: specified %d killed %d survived %d harness_error %d "
          "retired_equivalent %d"
          % (report["specified"], report["killed"],
             report["survived_count"], report["harness_errors"],
             report["retired"]))
    print("mutation kill rate: %s (killed over killed plus survived)"
          % report["kill_rate"])
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
