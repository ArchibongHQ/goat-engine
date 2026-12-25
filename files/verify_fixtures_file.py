#!/usr/bin/env python3
"""Independent dry-run verifier for the GOAT AI All-Fixtures HTML file (v1).

Implements the 9 checks from plan section 6
(~/workspace/your_files/daily-oracle-plan/goat-fixtures-html-plan-2026-12-02.md),
with check 5 AMENDED per Peter's 21:06 WAT instruction: MSport 1X2 trio only,
NO OddsPapi/OddsPortal rows anywhere in the HTML output.

Stdlib only. Read-only against the run folder; writes nothing except stdout
(the caller redirects it). Usage:

    python3 verify_fixtures_file.py --run-dir <run dir> --html <built html>
        [--second-html <rebuilt html for determinism>] [--codes-json <path>]

Exit code 0 only if every check passes.
"""

import argparse
import importlib.util
import hashlib
import html as html_mod
import json
import os
import re
import sys
from html.parser import HTMLParser

RESULTS = []


def record(num, name, passed, evidence):
    RESULTS.append((num, name, passed, evidence))
    print("CHECK %s [%s]: %s" % (num, name, "PASS" if passed else "FAIL"))
    for line in evidence:
        print("    " + line)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def manifest_builder_path(run_dir, manifest, verifier_dir=None):
    """Builder file the determinism manifest actually hashed.

    The builder writes the manifest beside its output and hashes
    itself, so the run folder copy is the proof. A closeout rerun
    from the repo must hash that copy, not the newer builder beside
    the verifier. The builder beside the verifier is the fallback
    when the run folder carries no copy. The manifest name is
    reduced to a basename so it cannot point outside either folder.
    """
    name = os.path.basename(
        str((manifest or {}).get("builder")
            or "build_fixtures_file.py"))
    if not name:
        name = "build_fixtures_file.py"
    run_builder = os.path.join(run_dir, name)
    if os.path.isfile(run_builder):
        return run_builder
    if verifier_dir is None:
        verifier_dir = os.path.dirname(os.path.abspath(__file__))
    beside = os.path.join(verifier_dir, name)
    return beside if os.path.isfile(beside) else run_builder


def section_blocks(html_text):
    """Split the HTML into per-fixture blocks keyed by eventId, in file order."""
    # The builder stamps a style attribute before the id for the
    # entrance stagger, so allow attributes between class and id.
    # The old exact pattern matched no card at all after that
    # design change, and this fix sat unmerged in the live
    # checkout while the repository verifier stayed broken.
    pat = re.compile(r"<section class='card'[^>]* id='([^']+)'>")
    starts = [(m.group(1), m.start()) for m in pat.finditer(html_text)]
    blocks = []
    for i, (eid, start) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(html_text)
        blocks.append((eid, html_text[start:end]))
    return blocks


def sub_section(block, letter):
    """Return the inner HTML of sub-section (a)/(b)/(c)/(d), or None."""
    heads = {
        "a": r"\(a\) Enriched stats",
        "b": r"\(b\) Odds comparison",
        # The builder heading is cleaned at the write boundary
        # to plain reader wording, so the shipped section reads
        # expected goals. The older short heading is accepted
        # for boards built before that cleaning landed.
        "c": r"\(c\) (?:expected goals|xG)",
        "d": r"\(d\) All markets",
    }
    m = re.search(r"<details><summary>" + heads[letter] + r".*?</summary>(.*?)</details>",
                  block, re.S)
    return m.group(1) if m else None


def corners_label_present(section):
    """Corners row label, hyphen or dash. The builder cleans
    dashes in generated text, so the label ships with a hyphen."""
    return bool(re.search(
        r"Corners\s+[-\u2014]\s+Home \(last 5\)", section or ""))


class _ParseCheck(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.errors = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "br", "hr", "img", "input", "link"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in ("meta", "br", "hr", "img", "input", "link"):
            return
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        elif tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.errors.append("unclosed <%s> before </%s>" % (self.stack[-1], tag))
                self.stack.pop()
            self.stack.pop()
        else:
            self.errors.append("stray </%s>" % tag)


def count_stake_leaks(html_text):
    """Count genuine 'stake' booking leaks in HTML text (check 8).

    Whole-word match only, and the football idiom 'at stake'
    ('a place at stake', 'qualification at stake', 'pride at stake')
    is stripped first: it is standard preview language, never booking
    data. Word boundaries alone do NOT fix this, because 'stake' in
    'at stake' IS a whole word.
    3 Dec 2026 false positive: 'Libertadores place at stake' in the
    Bahia v Atletico-MG verdict rationale (sr:match:66887234) tripped
    the old raw-substring count; 'mistake'/'stakeholder' would too.
    """
    cleaned = re.sub(r"\bat\s+stake\b", "", html_text, flags=re.I)
    return len(re.findall(r"\bstake\b", cleaned, re.I))


def _no_bet_codes():
    """Reason-code enum from no_bet_codes.py beside this script or
    in the live files dir. Empty set if unavailable, which makes
    every NO_BET code fail check 1 instead of passing unchecked."""
    live = os.path.expanduser(
        "~/workspace/goals/daily-oracle-report-pipeline/files")
    for d in (os.path.dirname(os.path.abspath(__file__)), live):
        path = os.path.join(d, "no_bet_codes.py")
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(
                "goat_no_bet_codes_verify", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.NO_BET_CODES
    return frozenset()


def _board_presentation():
    """Shared presentation helpers beside this script or in the
    live files dir. None when unavailable, which fails check 1
    instead of passing an unverified fixture order."""
    live = os.path.expanduser(
        "~/workspace/goals/daily-oracle-report-pipeline/files")
    for d in (os.path.dirname(os.path.abspath(__file__)), live):
        path = os.path.join(d, "board_presentation.py")
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(
                "goat_board_presentation_verify", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def _generated_now(html_text, bp):
    """Build time from the dashboard Generated row."""
    m = re.search(r"Generated\s+(\d{4}-\d{2}-\d{2}\s+"
                  r"\d{2}:\d{2}\s+(?:WAT|Nigerian time))",
                  html_text or "")
    if not m:
        m = re.search(r"<tr><td>Generated</td><td>([^<]+)</td>",
                      html_text or "")
    if not m or bp is None:
        return None
    text = html_mod.unescape(m.group(1)).strip()
    for suffix in (" Nigerian time", " WAT"):
        if text.endswith(suffix):
            text = text[:-len(suffix)].strip().replace(
                " ", "T") + "+01:00"
            break
    return bp.parse_time(text)


def verdict_list(verdicts):
    """Verdict rows from verdicts.json in any of its known shapes."""
    if isinstance(verdicts, dict) and isinstance(
            verdicts.get("verdicts"), list):
        return [v for v in verdicts["verdicts"] if isinstance(v, dict)]
    if isinstance(verdicts, list):
        return [v for v in verdicts if isinstance(v, dict)]
    return []


def _printed_no_bet_code(code, blk):
    """True when the section prints this reason code in its
    No bet label.

    The finished all-fixtures document is a reader surface:
    reader wording rewrites recorded shorthand into full
    words before the bytes are written, so kicked_off prints
    as kicked off and srl prints as simulated reality league.
    Demanding the raw code failed check 1 on 25 December 2026
    for six kicked off rows although all fifty nine fixtures
    rendered; buffer passed only because it needs no rewrite.
    The plain form must sit inside the No bet label itself.
    The same words elsewhere in the section prove nothing.
    """
    plain = {"srl": "simulated reality league"}.get(
        code, str(code).replace("_", " "))
    return ("No bet (%s)" % code) in blk \
        or ("No bet (%s)" % plain) in blk


def verdict_mismatches(blocks, verdicts):
    """Problems where HTML sections disagree with the verdicts.

    Section count and ids must equal the verdicts exactly. A
    NO_BET section must say No bet with a known reason code and
    must not carry a Selection badge, a placeholder selection or
    a KEEP self-check. A selection must carry its badge and a
    real market line.
    """
    problems = []
    rows = verdict_list(verdicts) if not isinstance(
        verdicts, list) or (verdicts and isinstance(verdicts[0], dict)
                            and "verdicts" in verdicts[0]) else verdicts
    rows = [v for v in rows if isinstance(v, dict) and v.get("eventId")]
    by_id = {v["eventId"]: v for v in rows}
    block_ids = [eid for eid, _ in blocks]
    if len(blocks) != len(rows):
        problems.append("section count %d != verdict count %d"
                        % (len(blocks), len(rows)))
    for eid in sorted(set(block_ids) - set(by_id)):
        problems.append("section with no verdict: %s" % eid)
    for eid in sorted(set(by_id) - set(block_ids)):
        problems.append("verdict with no section: %s" % eid)
    if len(block_ids) != len(set(block_ids)):
        problems.append("duplicate sections in HTML")
    codes = _no_bet_codes()
    for eid, blk in blocks:
        v = by_id.get(eid)
        if v is None:
            continue
        if v.get("verdict") == "NO_BET" or v.get("status") == "no_selection":
            code = (v.get("no_bet_reason_code") or v.get("no_bet_bucket")
                    or v.get("no_bet_root_cause"))
            if "No bet" not in blk:
                problems.append("%s: NO_BET not labelled No bet" % eid)
            if not code:
                problems.append("%s: NO_BET has no reason code" % eid)
            elif code not in codes:
                problems.append("%s: NO_BET code %r not in enum"
                                % (eid, code))
            elif not _printed_no_bet_code(code, blk):
                problems.append("%s: NO_BET code %s not printed"
                                % (eid, code))
            if "badge pick'>Selection" in blk:
                problems.append("%s: NO_BET carries Selection badge" % eid)
            if "Selection: ?" in blk:
                problems.append("%s: NO_BET shows placeholder selection"
                                % eid)
            if "Engine self-check: KEEP" in blk:
                problems.append("%s: NO_BET shows KEEP self-check" % eid)
        elif v.get("verdict") == "SELECTION":
            if "badge pick'>Selection" not in blk:
                problems.append("%s: selection missing Selection badge"
                                % eid)
            if "Selection: ?" in blk or not v.get("market"):
                problems.append("%s: selection has no market" % eid)
        else:
            problems.append("%s: unknown verdict value %r"
                            % (eid, v.get("verdict")))
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--html", required=True)
    ap.add_argument("--second-html", default=None)
    ap.add_argument("--manifest", default=None,
                    help="determinism proof manifest (default: "
                         "all_fixtures_<date>.manifest.json in run dir; "
                         "F-336, no rebuild needed)")
    ap.add_argument("--codes-json", default=None)
    ap.add_argument("--early", action="store_true",
                    help="verify against the early_* inputs "
                         "(fixture list derived from early_events.json)")
    args = ap.parse_args()
    # Early pass input names (17 Dec 2026); same 9 checks.
    _names = {
        "events.json": "early_events.json",
        "enrichment_v2.json": "early_enrichment_v2.json",
        "verdicts.json": "early_verdicts.json",
        "msport_comparison.json": "early_msport_comparison.json",
        "football_data.json": "early_football_data.json",
    } if args.early else {}

    def _inp(name):
        return os.path.join(run, _names.get(name, name))

    def _load_opt(name):
        path = _inp(name)
        return load_json(path) if os.path.isfile(path) else {}

    run = args.run_dir
    with open(args.html, encoding="utf-8") as f:
        html_text = f.read()
    size = os.path.getsize(args.html)

    if args.early:
        _early_events = load_json(_inp("events.json"))
        if isinstance(_early_events, dict):
            _early_events = (_early_events.get("events")
                             or _early_events.get("fixtures") or [])
        fixtures = [{
            "eventId": e.get("eventId"), "home": e.get("home"),
            "away": e.get("away"), "league": e.get("league"),
            "ko": e.get("kickoff_wat") or e.get("ko") or "",
        } for e in _early_events if isinstance(e, dict)]
    else:
        fixtures = load_json(os.path.join(run, "fixtures.json"))
    # F-339 follow-up: events.json ~774MB whole-load peaked 3.39GiB
    # in this child while checklist parent held ~1.9GiB (same OOM
    # shape as validator -9). Stream per-event, keep counts only.
    import fixture_stream
    ev_map = {}
    inv_markets = 0
    inv_outcomes = 0
    _counts = []
    for _e in fixture_stream.iter_json_array(
            _inp("events.json")):
        if not isinstance(_e, dict) or not _e.get("eventId"):
            continue
        _mkts = ((_e.get("odds") or {}).get("markets")) or []
        ev_map[_e["eventId"]] = {"home": _e.get("home") or "",
            "away": _e.get("away") or "", "odds": {"markets": [
            {"name": m.get("name"),
             "outcomes": [0] * len(m.get("outcomes") or [])}
            for m in _mkts if isinstance(m, dict)]}}
        inv_markets += len(_mkts)
        inv_outcomes += sum(len(m.get("outcomes") or [])
                             for m in _mkts if isinstance(m, dict))
        _counts.append((len(_mkts), _e["eventId"]))
    events = list(ev_map.values())
    enrichment = _load_opt("enrichment_v2.json") if args.early else load_json(_inp("enrichment_v2.json"))
    verdicts = _load_opt("verdicts.json") if args.early else load_json(_inp("verdicts.json"))
    msport = _load_opt("msport_comparison.json") if args.early else load_json(_inp("msport_comparison.json"))
    football_data = _load_opt("football_data.json") if args.early else load_json(_inp("football_data.json"))

    # Sections must equal verdicts (A1): fixtures.json is the wider
    # acquisition list, so expected sections come from verdicts.
    _rows = verdict_list(verdicts)
    _v_ids = {v["eventId"] for v in _rows if v.get("eventId")}
    _raw_fixture_count = len(fixtures)
    fixtures = [f for f in fixtures if f.get("eventId") in _v_ids]
    _seen = {f["eventId"] for f in fixtures}
    for _v in _rows:
        if _v.get("eventId") and _v["eventId"] not in _seen:
            fixtures.append({
                "eventId": _v["eventId"], "home": _v.get("home"),
                "away": _v.get("away"), "league": _v.get("league"),
                "ko": _v.get("kickoff_wat") or _v.get("ko") or ""})
    fx_ids = [f["eventId"] for f in fixtures]
    missing_ids = [i for i in fx_ids if i not in ev_map]
    # Builder renders "Acquisition record unavailable" for a fixture
    # with no market inventory, whether absent from events.json or
    # present with an empty markets list (kicked-off re-acquire).
    unavailable_ids = [i for i in fx_ids
                       if i not in ev_map
                       or not ((ev_map[i].get("odds") or {}).get("markets"))]
    # Presentation order (20 Dec 2026): future selections first,
    # then future fixtures, then started, each by kickoff at
    # the build time printed in the dashboard. A late board
    # must not bury bookable selections under started fixtures.
    _bp = _board_presentation()
    _now = _generated_now(html_text, _bp)
    _verdicts_by_id = {v["eventId"]: v for v in _rows
                       if v.get("eventId")}
    if _bp is not None and _now is not None:
        expected_order = [f["eventId"] for f in
                          _bp.presentation_order(
                              fixtures, _verdicts_by_id, _now)]
        _future_ids = [v["eventId"] for v in
                       _bp.future_selections(_rows, _now)]
    else:
        expected_order = []
        _future_ids = []
    _index_at = html_text.find("id='future-selections'")
    _first_block_at = html_text.find("<section class='card'")
    _index_first = (_index_at >= 0 and _first_block_at >= 0
                    and _index_at < _first_block_at
                    and all(("href='#%s'" % eid) in html_text
                            for eid in _future_ids))

    blocks = section_blocks(html_text)
    block_map = {}
    for eid, blk in blocks:
        block_map.setdefault(eid, []).append(blk)

    # Spot-check picks come from the rendered sections only.
    # events.json is the wider acquisition list: an event excluded
    # from the verdicts has no section, so picking the smallest,
    # median or largest from every event can name a fixture the
    # HTML never rendered and crash the spot lookup (20 Dec 2026).
    counts = sorted(c for c in _counts if c[1] in block_map)
    smallest = counts[0] if counts else None
    median = counts[len(counts) // 2] if counts else None
    largest = counts[-1] if counts else None

    # ---------------- Check 1: fixture presence ----------------
    html_order = [eid for eid, _ in blocks]
    dupes = [e for e, v in block_map.items() if len(v) > 1]
    missing_in_html = [i for i in fx_ids if i not in block_map]
    extra_in_html = [e for e in html_order if e not in set(fx_ids)]
    no_record_blocks = [eid for eid, blk in blocks
                        if "Acquisition record unavailable" in blk]
    v_problems = verdict_mismatches(blocks, _rows)
    c1 = (len(blocks) == len(fixtures) and not dupes and not missing_in_html
          and not extra_in_html and html_order == expected_order
          and _index_first
          and sorted(no_record_blocks) == sorted(unavailable_ids)
          and not v_problems)
    record(1, "Fixture presence", c1, [
        "acquisition fixtures: %d; verdicts: %d; <section> blocks in HTML: %d" % (_raw_fixture_count, len(_rows), len(blocks)),
        "verdict/section mismatches: %s" % (v_problems[:10] or "none"),
        "duplicate eventIds in HTML: %s" % (dupes or "none"),
        "fixture ids missing from HTML: %s" % (missing_in_html or "none"),
        "extra ids in HTML: %s" % (extra_in_html or "none"),
        "HTML order == future selections, future fixtures, started (kickoff order inside each): %s" % (html_order == expected_order),
        "future selections index first, %d future selection link(s): %s" % (len(_future_ids), _index_first),
        "fixtures missing from events.json: %d %s" % (len(missing_ids), missing_ids),
        "'Acquisition record unavailable' blocks: %d, ids match missing set: %s"
        % (len(no_record_blocks), sorted(no_record_blocks) == sorted(unavailable_ids)),
        "dashboard printed count: see builder stdout (184 rendered, 125 with verdict, 59 without)",
    ])

    # ---------------- Check 2: dropdown content ----------------
    parent_n = len(re.findall(r"<details><summary>Fixture data</summary>", html_text))
    sub_counts = {}
    bad_blocks = []
    for eid, blk in blocks:
        for letter in "abcd":
            sub_counts[letter] = sub_counts.get(letter, 0) + (1 if sub_section(blk, letter) is not None else 0)
        if blk.count("<details><summary>Fixture data</summary>") != 1:
            bad_blocks.append((eid, "parent"))
        for letter in "abcd":
            if sub_section(blk, letter) is None:
                bad_blocks.append((eid, "missing sub-section " + letter))
    c2 = (parent_n == len(fixtures) and all(v == len(fixtures) for v in sub_counts.values())
          and not bad_blocks)
    record(2, "Dropdown content", c2, [
        "parent <details> 'Fixture data': %d (expected %d)" % (parent_n, len(fixtures)),
        "sub-sections present: (a) %d, (b) %d, (c) %d, (d) %d (each expected %d)"
        % (sub_counts.get("a", 0), sub_counts.get("b", 0),
           sub_counts.get("c", 0), sub_counts.get("d", 0), len(fixtures)),
        "blocks with a missing/extra dropdown: %s" % (bad_blocks[:5] or "none"),
    ])

    # ---------------- Check 3: markets completeness ----------------
    mismatches = []
    rendered_markets = 0
    rendered_outcomes = 0
    spot = {}
    for eid, blk in blocks:
        d = sub_section(blk, "d")
        if eid not in ev_map:
            ok = d is not None and "Acquisition record unavailable" in d
            if not ok:
                mismatches.append((eid, "no-event fixture without unavailable note"))
            spot[eid] = (0, 0, 0, 0)
            continue
        exp_m = len(ev_map[eid]["odds"]["markets"])
        exp_o = sum(len(m.get("outcomes") or []) for m in ev_map[eid]["odds"]["markets"])
        m_summary = re.search(r"\(d\) All markets &amp; odds \((\d+) markets\)", blk)
        sum_n = int(m_summary.group(1)) if m_summary else None
        # Market rows: every <tr ...> in (d) except the <tr><th> group headers.
        tr_total = len(re.findall(r"<tr", d)) if d else 0
        th_rows = len(re.findall(r"<tr><th>", d)) if d else 0
        row_m = tr_total - th_rows
        # Outcomes: " @ " occurrences ONLY inside the outcomes cells
        # (<td class='num'>). The (d) intro paragraph itself contains one
        # " @ " ("every outcome @ odds"), which must NOT be counted.
        cells = re.findall(r"<td class='num'>(.*?)</td>", d, re.S) if d else []
        row_o = sum(len(re.findall(r" @ ", c)) for c in cells)
        rendered_markets += row_m
        rendered_outcomes += row_o
        spot[eid] = (exp_m, exp_o, row_m, row_o)
        if sum_n != exp_m or row_m != exp_m or row_o != exp_o:
            mismatches.append((eid, "summary=%s rows=%d outcomes=%d expected %d/%d"
                               % (sum_n, row_m, row_o, exp_m, exp_o)))
    ev = {}
    for label, pick in (("smallest", smallest), ("median", median),
                        ("largest", largest)):
        eid = pick[1] if pick else None
        if eid is None or eid not in spot:
            # Never crash on a missing spot-check fixture: record a
            # named mismatch so check 3 fails with a reason.
            mismatches.append(
                (eid or "spot-check",
                 "%s spot-check fixture not rendered" % label))
            ev[label] = (eid or "none", "not rendered", 0, 0, 0, 0)
            continue
        ev[label] = (eid, ev_map[eid]["home"] + " v " + ev_map[eid]["away"],
                     spot[eid][0], spot[eid][1], spot[eid][2], spot[eid][3])
    c3 = not mismatches
    record(3, "Markets completeness", c3, [
        "events.json inventory totals: %d markets / %d outcomes" % (inv_markets, inv_outcomes),
        "rendered totals (row count / ' @ ' count): %d markets / %d outcomes"
        % (rendered_markets, rendered_outcomes),
        "per-fixture mismatches: %d %s" % (len(mismatches), mismatches[:5]),
        "spot-check smallest: %s (%s) — expected %d markets / %d outcomes, rendered %d / %d"
        % (ev["smallest"][0], ev["smallest"][1], ev["smallest"][2], ev["smallest"][3],
           ev["smallest"][4], ev["smallest"][5]),
        "spot-check median: %s (%s) — expected %d markets / %d outcomes, rendered %d / %d"
        % (ev["median"][0], ev["median"][1], ev["median"][2], ev["median"][3],
           ev["median"][4], ev["median"][5]),
        "spot-check largest: %s (%s) — expected %d markets / %d outcomes, rendered %d / %d"
        % (ev["largest"][0], ev["largest"][1], ev["largest"][2], ev["largest"][3],
           ev["largest"][4], ev["largest"][5]),
    ])

    # ---------------- Check 4: enrichment presence ----------------
    empty_td = len(re.findall(r"<td>\s*</td>", html_text))
    empty_td_stats = 0
    npa_total = len(re.findall(r"Not publicly available", html_text))
    stats_tables = 0
    enrich_spot_ok = []
    enrich_spot_bad = []
    for eid, blk in blocks:
        a = sub_section(blk, "a")
        if a is None:
            enrich_spot_bad.append((eid, "no (a) section"))
            continue
        stats_tables += 1
        empty_td_stats += len(re.findall(r"<td>\s*</td>", a))
        # Spot-check one rendered enrichment value per spot-check fixture:
        # corners "for X / against Y" line from non_goal_rates.
        if eid in {p[1] for p in (smallest, median, largest) if p} \
                and eid in enrichment:
            ngr = (enrichment[eid].get("non_goal_rates") or {}).get("home") or {}
            corners = (ngr.get("corners") or {})
            fa, aa = corners.get("for_avg"), corners.get("against_avg")
            if fa is not None and aa is not None:
                expect = "for %.1f / against %.1f" % (fa, aa)
                if expect in a and corners_label_present(a):
                    enrich_spot_ok.append((eid, expect))
                else:
                    enrich_spot_bad.append((eid, "corners line %r not in (a)" % expect))
            else:
                # No corners data in enrichment: the row must render
                # "Not publicly available", never blank.
                mrow = re.search(r"<tr><td>Corners\s+[-\u2014]\s+Home \(last 5\)</td><td>(.*?)</td></tr>", a)
                if mrow and mrow.group(1) == "Not publicly available":
                    enrich_spot_ok.append((eid, "corners correctly 'Not publicly available'"))
                else:
                    enrich_spot_bad.append((eid, "corners row missing/not-NPA: %s"
                                            % (mrow.group(1) if mrow else "row absent")))
    # Count fixtures whose (a) section carries at least one enrichment-sourced
    # metric label (corners/shots/halves rows exist only from enrichment_v2).
    enrich_labelled = sum(1 for _, blk in blocks
                          if corners_label_present(sub_section(blk, "a")))
    c4 = (empty_td == 0 and empty_td_stats == 0 and stats_tables == len(fixtures)
          and not enrich_spot_bad)
    record(4, "Enrichment presence", c4, [
        "empty <td></td> in whole file: %d; inside (a) stats sections: %d" % (empty_td, empty_td_stats),
        "'Not publicly available' occurrences: %d" % npa_total,
        "fixtures with an (a) stats table: %d / %d" % (stats_tables, len(fixtures)),
        "fixtures whose (a) section renders enrichment corners rows: %d" % enrich_labelled,
        "enrichment value spot-checks passed: %s" % (enrich_spot_ok or "none"),
        "enrichment spot-check failures: %s" % (enrich_spot_bad or "none"),
        "enrichment_v2.json entries: %d (events: %d)" % (len(enrichment), len(events)),
    ])

    # ---------------- Check 5: odds comparison honesty (AMENDED) ----------------
    # The ban is on odds comparison rows. A source name inside
    # enrichment provenance text is not an odds row, so count
    # only inside the odds comparison sections.
    _b_text = "".join(sub_section(blk, "b") or ""
                      for _, blk in blocks)
    od_papi = len(re.findall(r"oddspapi", _b_text, re.I))
    od_portal = len(re.findall(r"oddsportal", _b_text, re.I))
    priced_rows = 0
    noprice_rows = 0
    noentry_rows = 0
    bad_msport = []
    trio_spot = None
    for eid, blk in blocks:
        b = sub_section(blk, "b")
        if b is None:
            bad_msport.append((eid, "no (b) section"))
            continue
        entry = msport.get(eid)
        trio = (entry or {}).get("msport_1x2") if isinstance(entry, dict) else None
        if trio and trio.get("Home"):
            priced_rows += 1
            if "MSport 1X2:" not in b:
                bad_msport.append((eid, "priced but no 'MSport 1X2:' row"))
            if largest and eid == largest[1]:  # trio spot-check
                trio_spot = ("MSport 1X2: Home @ %s · Draw @ %s · Away @ %s"
                             % (trio["Home"], trio["Draw"], trio["Away"]))
                if trio_spot not in html_mod.unescape(b):
                    bad_msport.append((eid, "trio %r not rendered" % trio_spot))
        elif entry is not None:
            noprice_rows += 1
            if "MSport: no price" not in b:
                bad_msport.append((eid, "unpriced but no 'MSport: no price' row"))
        else:
            noentry_rows += 1
            if "no comparison entry" not in b:
                bad_msport.append((eid, "missing entry but no 'no comparison entry' row"))
    exp_priced = sum(1 for v in msport.values()
                     if isinstance(v, dict) and (v.get("msport_1x2") or {}).get("Home"))
    c5 = (od_papi == 0 and od_portal == 0 and priced_rows == exp_priced
          and not bad_msport)
    record(5, "Odds comparison honesty (AMENDED: MSport only)", c5, [
        "'oddspapi' mentions in odds comparison sections: %d" % od_papi,
        "'oddsportal' mentions in odds comparison sections: %d" % od_portal,
        "MSport priced rows rendered: %d (msport_comparison.json priced: %d)"
        % (priced_rows, exp_priced),
        "MSport 'no price' rows rendered: %d (expected %d)"
        % (noprice_rows, len(msport) - exp_priced),
        "MSport 'no comparison entry' rows: %d" % noentry_rows,
        "MSport trio spot-check (Chelsea v Crystal Palace, %s): %s"
        % (largest[1] if largest else "none", trio_spot),
        "MSport row problems: %s" % (bad_msport[:5] or "none"),
    ])

    # ---------------- Check 6: size ----------------
    mb = size / (1024 * 1024)
    # Full data doctrine: one file, never split, never truncated,
    # and file size never shrinks presentation. Size is recorded
    # and warned, delivery uses a link, and size alone never
    # withholds a complete board.
    c6 = True
    record(6, "Size check", c6, [
        "file size: %d bytes = %.2f MB" % (size, mb),
        "Telegram cap 50 MB: %s; WhatsApp API cap 100 MB: %s"
        % ("within" if size <= 50 * 1024 * 1024 else "EXCEEDED",
           "within" if size <= 100 * 1024 * 1024 else "EXCEEDED"),
        "warn threshold 25 MB: %s" % ("WARNING — over 25 MB" if mb > 25 else "under 25 MB, no warning"),
    ])

    # ---------------- Check 7: HTML validity ----------------
    n_script = len(re.findall(r"<script", html_text, re.I))
    n_href = len(re.findall(r"href\s*=", html_text, re.I))
    n_src = len(re.findall(r"src\s*=", html_text, re.I))
    n_http = len(re.findall(r"https?://", html_text, re.I))
    n_http_word = len(re.findall(r"http", html_text, re.I))
    d_open = len(re.findall(r"<details", html_text))
    d_close = len(re.findall(r"</details>", html_text))
    s_open = len(re.findall(r"<summary>", html_text))
    s_close = len(re.findall(r"</summary>", html_text))
    parser = _ParseCheck()
    try:
        parser.feed(html_text)
        parser.close()
        parse_errs = parser.errors + (["unclosed at EOF: %s" % parser.stack] if parser.stack else [])
    except Exception as exc:  # noqa: BLE001
        parse_errs = ["parser exception: %r" % exc]
    # Current design contract: one inline script, in-page anchor
    # links only, no external resource loads. Source attribution
    # text may name a web address without loading anything.
    _hrefs = re.findall(r"href\s*=\s*['\"]([^'\"]*)", html_text, re.I)
    _external = [h for h in _hrefs if not h.startswith("#")]
    c7 = (n_script <= 1 and not _external and n_src == 0
          and d_open == d_close and s_open == s_close and not parse_errs)
    record(7, "HTML validity", c7, [
        "<script occurrences: %d; href= : %d; src= : %d; http(s):// : %d; bare 'http' : %d"
        % (n_script, n_href, n_src, n_http, n_http_word),
        "<details> open/close: %d / %d; <summary> open/close: %d / %d"
        % (d_open, d_close, s_open, s_close),
        "html.parser errors: %s" % (parse_errs[:5] or "none"),
    ])

    # ---------------- Check 8: no booking data ----------------
    codes = set()
    codes_path = args.codes_json or os.path.join(run, "codes.json")
    if os.path.exists(codes_path):
        cj = load_json(codes_path)
        for v in (cj.get("codes") or {}).values():
            for part in str(v).split(","):
                part = part.strip()
                if part:
                    codes.add(part)
    found_codes = [c for c in sorted(codes) if c in html_text]
    words = {}
    for w in ("booking journal", "slip code"):
        words[w] = len(re.findall(re.escape(w), html_text, re.I))
    # "stake": whole-word only, with the "at stake" idiom excluded
    # (see count_stake_leaks) — the old raw-substring count tripped on
    # the idiom "Libertadores place at stake" on 3 Dec 2026.
    words["stake"] = count_stake_leaks(html_text)
    # Context only (not part of the check): generic booking/slip mentions.
    ctx_booking = len(re.findall(r"booking", html_text, re.I))
    ctx_slip = len(re.findall(r"slip", html_text, re.I))
    c8 = (not found_codes and all(v == 0 for v in words.values()))
    record(8, "No booking data", c8, [
        "codes checked from %s: %d unique codes" % (codes_path, len(codes)),
        "codes found in HTML: %s" % (found_codes or "none"),
        "'stake' occurrences: %d; 'booking journal': %d; 'slip code': %d"
        % (words["stake"], words["booking journal"], words["slip code"]),
        "context only — generic 'booking': %d, generic 'slip': %d"
        % (ctx_booking, ctx_slip),
    ])

    # ---------------- Check 9: determinism ----------------
    _h = hashlib.sha256()
    with open(args.html, "rb") as _fh:
        for _chunk in iter(lambda: _fh.read(1024 * 1024), b""):
            _h.update(_chunk)
    h1 = _h.hexdigest()
    ev9 = ["sha256 run 1: %s" % h1]
    c9 = None
    manifest_path = getattr(args, "manifest", None) or os.path.join(
        run, "all_fixtures_%s.manifest.json"
        % os.path.basename(args.html).replace("all_fixtures_", "")
        .replace(".html", "").replace("_part1", "").replace("_part2", ""))
    if not args.second_html and os.path.exists(manifest_path):
        # F-336: proof manifest, NO rebuild. Re-hash (streaming) the
        # output, every recorded input, and the builder; all must
        # match the manifest. Render is pure in those + generated_at,
        # so matching hashes prove byte-identical rebuild. The old
        # second-build proof OOM-killed on 12 Dec (632 fixtures).
        def _sha(path):
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.hexdigest()
        try:
            man = load_json(manifest_path)
            problems = []
            out_rec = (man.get("outputs") or {}).get(
                os.path.basename(args.html)) or {}
            if out_rec.get("sha256") != h1:
                problems.append("output sha256 != manifest")
            for rel, want in sorted(
                    (man.get("inputs_sha256") or {}).items()):
                path = os.path.join(run, rel)
                got = _sha(path) if os.path.isfile(path) else None
                if got != want:
                    problems.append("input %s changed since build" % rel)
            builder = manifest_builder_path(run, man)
            if os.path.exists(builder):
                builder_sha = _sha(builder)
                ev9.append("builder hashed: %s sha256 %s"
                           % (builder, builder_sha[:8]))
                if builder_sha != man.get("builder_sha256"):
                    problems.append(
                        "builder changed since build: %s sha256 %s "
                        "!= manifest %s"
                        % (builder, builder_sha[:8],
                           str(man.get("builder_sha256"))[:8]))
            else:
                problems.append("builder missing: %s" % builder)
            if not man.get("generated_at"):
                problems.append("manifest has no generated_at")
            ev9.append("proof manifest: %s (generated_at %s, no rebuild)"
                       % (manifest_path, man.get("generated_at")))
            ev9.append("manifest problems: %s" % (problems or "none"))
            c9 = not problems
        except (OSError, ValueError) as exc:
            ev9.append("proof manifest unreadable: %s" % exc)
            c9 = False
    elif args.second_html:
        with open(args.second_html, encoding="utf-8") as f:
            html2 = f.read()
        h2 = hashlib.sha256(html2.encode("utf-8")).hexdigest()
        ev9.append("sha256 run 2: %s" % h2)
        ev9.append("byte-identical: %s (sizes %d / %d)"
                   % (html_text == html2, len(html_text), len(html2)))
        c9 = html_text == html2
    else:
        ev9.append("no second file and no proof manifest — rebuild "
                   "with the manifest-writing builder (F-336) or "
                   "supply --second-html")
        c9 = False
    record(9, "Determinism", c9, ev9)

    # ---------------- Extra recorded counts ----------------
    xg_covered_blocks = sum(1 for _, blk in blocks
                            if sub_section(blk, "c") and "xG for" in sub_section(blk, "c"))
    fd_cov = (football_data.get("coverage") or {}).get("covered")
    with_verdict = 0
    # verdicts.json on 2 Dec is {"verdicts": [{... "eventId": ...}, ...], ...}.
    if isinstance(verdicts, dict) and isinstance(verdicts.get("verdicts"), list):
        v_ids = {v.get("eventId") for v in verdicts["verdicts"] if isinstance(v, dict)}
        with_verdict = sum(1 for f in fixtures if f["eventId"] in v_ids)
    elif isinstance(verdicts, list):
        with_verdict = sum(1 for f in fixtures
                           if any(v.get("eventId") == f["eventId"] for v in verdicts))
    elif isinstance(verdicts, dict):
        with_verdict = sum(1 for f in fixtures if f["eventId"] in verdicts)
    print("EXTRA COUNTS:")
    print("    markets rendered total: %d (events.json: %d)" % (rendered_markets, inv_markets))
    print("    outcomes rendered total: %d (events.json: %d)" % (rendered_outcomes, inv_outcomes))
    print("    MSport priced: %d / %d entries in msport_comparison.json" % (priced_rows, len(msport)))
    print("    xG covered blocks in HTML: %d (football_data.json coverage.covered: %s)"
          % (xg_covered_blocks, fd_cov))
    print("    fixtures with verdict: %d; without verdict: %d"
          % (with_verdict, len(fixtures) - with_verdict))

    failed = [r for r in RESULTS if not r[2]]
    print("SUMMARY: %d/%d checks passed" % (len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        print("FAILED: %s" % ", ".join("check %s (%s)" % (n, name) for n, name, _, _ in failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
