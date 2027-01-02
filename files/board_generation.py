"""One board generation identity for every final artefact.

Enrichment or merge begins a provisional generation for one pass.
Arbiter promotion adopts that identity. A later promotion from the
kept pre-Arbiter source, or a merge or enrichment rerun after a
promoted board, rotates the identity so stale downstream artefacts
cannot prove the new board. Downstream producers only carry the
identity they resolve from source artefacts and the pass manifest.
They never invent one at report, booking, checklist or delivery
time, and conflicting source identities fail closed by name.

The early and main passes share one dated run folder, so each pass
has its own manifest. A planted manifest cannot override a stamped
artefact: resolution refuses when they disagree.
"""
import fcntl
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))
GENERATION_KEYS = ("generation_id", "board_generation_id",
                   "artefact_generation_id", "artifact_generation_id")
MANIFEST_NAMES = {False: "board_generation.json",
                  True: "early_board_generation.json"}
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")


class GenerationConflict(ValueError):
    """Source artefacts do not prove one board generation."""


def generation_id(doc):
    """The generation identity stamped on one document, or None."""
    if not isinstance(doc, dict):
        return None
    values = []
    for key in GENERATION_KEYS:
        value = doc.get(key)
        if value not in (None, ""):
            values.append(str(value))
    if len(set(values)) > 1:
        raise GenerationConflict(
            "one artefact carries conflicting generation identities: %s"
            % ", ".join(sorted(set(values))))
    return values[0] if values else None


def valid_generation_id(value):
    return isinstance(value, str) and bool(_SAFE_ID.match(value))


def _manifest_path(run_dir, early=False):
    return os.path.join(run_dir, MANIFEST_NAMES[bool(early)])


def _read_manifest(run_dir, early=False):
    path = _manifest_path(run_dir, early)
    if not run_dir or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise GenerationConflict(
            "board generation manifest %s is unreadable: %s"
            % (path, exc))
    if not isinstance(doc, dict) \
            or not valid_generation_id(doc.get("generation_id")):
        raise GenerationConflict(
            "board generation manifest %s carries no valid "
            "generation identity" % path)
    if doc.get("schema") not in (None, "board-generation-v1"):
        raise GenerationConflict(
            "board generation manifest %s carries unknown schema %r"
            % (path, doc.get("schema")))
    expected_pass = "early" if early else "main"
    if doc.get("pass") not in (None, expected_pass):
        raise GenerationConflict(
            "board generation manifest %s is for the %s pass, "
            "not the %s pass" % (path, doc.get("pass"), expected_pass))
    return doc


def current_generation(run_dir, early=False):
    """Current manifest identity for one pass, or None."""
    doc = _read_manifest(run_dir, early)
    return doc["generation_id"] if doc else None


def _new_id(run_date, early=False):
    moment = datetime.now(WAT)
    date = re.sub(r"[^A-Za-z0-9._-]", "-",
                  str(run_date or moment.date().isoformat()))
    date = date.strip("._-") or moment.date().isoformat()
    stamp = moment.strftime("%H%M%S")
    return "%s-%s-%s-%s" % (
        date, "early" if early else "main", stamp,
        secrets.token_hex(4))


def _atomic_write_json(path, doc):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = "%s.tmp.%d.%s" % (path, os.getpid(), secrets.token_hex(4))
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _update_manifest(run_dir, early, mutate):
    os.makedirs(run_dir, exist_ok=True)
    path = _manifest_path(run_dir, early)
    lock_path = path + ".lock"
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        try:
            current = _read_manifest(run_dir, early)
            updated, result = mutate(current)
            if updated is not None:
                _atomic_write_json(path, updated)
            return result
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)


def universe_fingerprint(universe_ids, pass_name, run_date):
    """Stable sha256 over the sorted unique Sportradar eventIds.

    Inputs: iterable of event identities, pass name and run date.
    Output: hex digest. Empty or non-string entries are ignored, so
    the same universe in any order fingerprints identically and the
    identity can never be adopted across a changed universe.
    """
    return _universe_fingerprint(universe_ids, pass_name, run_date)


def _universe_fingerprint(universe_ids, pass_name, run_date):
    ids = sorted({str(value).strip() for value in (universe_ids or [])
                  if str(value or "").strip()})
    payload = json.dumps(
        {"pass": str(pass_name or ""), "run_date": str(run_date or ""),
         "event_ids": ids},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _manifest_doc(generation, run_date, early, state, reason,
                  previous=None, fingerprint=None, fixture_count=None):
    doc = {
        "schema": "board-generation-v1",
        "generation_id": generation,
        "run_date": str(run_date or ""),
        "pass": "early" if early else "main",
        "state": state,
        "reason": str(reason or ""),
        "updated_at_wat": datetime.now(WAT).isoformat(),
    }
    if previous and previous != generation:
        doc["previous_generation_id"] = previous
    if fingerprint:
        doc["universe_fingerprint"] = fingerprint
    if fixture_count is not None:
        doc["fixture_count"] = int(fixture_count)
    return doc


def begin_generation(run_dir, early=False, run_date=None,
                     reason="producer", rotate_if_promoted=False,
                     universe_ids=None, universe_fingerprint=None):
    """Begin or adopt the provisional generation for one pass.

    A rerun before promotion adopts the same identity only when the
    input universe fingerprint matches, because the board has not
    been promoted yet. A changed universe, a legacy manifest with no
    fingerprint, or a rerun after promotion when rotate_if_promoted
    is set rotates to a new identity so stale downstream artefacts
    mismatch. Failure behaviour: manifest read errors raise
    GenerationConflict; nothing is silently restamped.
    """
    ids = None
    if universe_ids is not None:
        ids = [str(value).strip() for value in universe_ids
               if str(value or "").strip()]
    fingerprint = universe_fingerprint
    if fingerprint is None and ids is not None:
        fingerprint = _universe_fingerprint(
            ids, "early" if early else "main", run_date)
    fixture_count = len(set(ids)) if ids is not None else None

    def mutate(current):
        if current is not None:
            if rotate_if_promoted and current.get("state") == "promoted":
                generation = _new_id(run_date, early)
                return (_manifest_doc(
                    generation, run_date, early, "provisional", reason,
                    previous=current["generation_id"],
                    fingerprint=fingerprint,
                    fixture_count=fixture_count), generation)
            if fingerprint is not None:
                existing = current.get("universe_fingerprint")
                if existing != fingerprint:
                    generation = _new_id(run_date, early)
                    prior_reason = (reason if not existing
                                    else "universe changed")
                    return (_manifest_doc(
                        generation, run_date, early, "provisional",
                        prior_reason, previous=current["generation_id"],
                        fingerprint=fingerprint,
                        fixture_count=fixture_count), generation)
            return None, current["generation_id"]
        generation = _new_id(run_date, early)
        return (_manifest_doc(
            generation, run_date, early, "provisional", reason,
            fingerprint=fingerprint, fixture_count=fixture_count),
            generation)
    return _update_manifest(run_dir, early, mutate)


def promote_generation(run_dir, early=False, run_date=None,
                       source_doc=None, kept_source=False,
                       reason="arbiter promotion"):
    """Mark the Arbiter promoted generation and return its identity.

    First promotion adopts the provisional identity from the source
    envelope or manifest. Promotion from the kept pre-Arbiter source
    is a new board generation, so it always rotates. When no source
    or manifest identity exists, promotion creates the identity at
    the one point where the final board is decided.
    """
    conflict = find_generation_conflict(source_doc)
    if conflict:
        raise GenerationConflict(
            "source artefact records a generation conflict: %s"
            % conflict)
    source_id = generation_id(source_doc)
    if source_id is not None and not valid_generation_id(source_id):
        raise GenerationConflict(
            "source artefact generation identity %r is not valid"
            % source_id)

    def mutate(current):
        current_id = current["generation_id"] if current else None
        if kept_source:
            generation = _new_id(run_date, early)
            return (_manifest_doc(
                generation, run_date, early, "promoted", reason,
                previous=current_id or source_id), generation)
        if source_id and current_id and source_id != current_id:
            raise GenerationConflict(
                "Arbiter source generation %s does not match the "
                "current %s generation %s; refusing to promote a "
                "mixed board" % (
                    source_id, "early" if early else "main",
                    current_id))
        generation = source_id or current_id or _new_id(
            run_date, early)
        if current is not None \
                and current_id == generation \
                and current.get("state") == "promoted":
            return None, generation
        return (_manifest_doc(
            generation, run_date, early, "promoted", reason,
            previous=(current or {}).get("previous_generation_id")),
            generation)
    return _update_manifest(run_dir, early, mutate)


def find_generation_conflict(value, path="document"):
    """First truthy generation_conflict anywhere inside a record.

    A conflict nested in a check, census, item, correction row
    or booking entry is still a recorded conflict for the whole
    artefact. Clean proof must never be derived beside it.
    Returns a plain path and value string, or None.
    """
    stack = [(value, path)]
    while stack:
        current, current_path = stack.pop()
        if isinstance(current, dict):
            conflict = current.get("generation_conflict")
            if conflict:
                return "%s.generation_conflict: %s" % (
                    current_path, conflict)
            for key in sorted(current, key=str, reverse=True):
                stack.append((current[key],
                              "%s.%s" % (current_path, key)))
        elif isinstance(current, (list, tuple)):
            for index in range(len(current) - 1, -1, -1):
                stack.append((current[index],
                              "%s[%d]" % (current_path, index)))
    return None


def _entry_code(entry):
    """Code carried by one entry, including in its load link."""
    if not isinstance(entry, dict):
        return None
    if entry.get("code"):
        return str(entry["code"])
    for key in ("loadUrl", "load_url", "share_url", "url"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            match = re.search(r"[?&](?:shareCode|code)=([^&#]+)",
                              value)
            if match:
                return match.group(1)
            if "sportybet" in value.lower():
                return value
    return None


def _exempt_identity(value, exempt_names):
    normalised = str(value or "").strip().lower().replace(
        " ", "_")
    return bool(normalised) and (
        normalised in exempt_names
        or normalised in ("overnight", "nonsenior",
                          "strongest_early")
        or normalised.startswith("early_"))


def _entry_exempt(name, entry, exempt_names):
    """Early exemption only when every identity field agrees."""
    identities = [name, entry.get("category"),
                  entry.get("display_name"), entry.get("title"),
                  entry.get("name")]
    present = [value for value in identities
               if str(value or "").strip()
               and not str(value).strip().isdigit()]
    return bool(present) and all(
        _exempt_identity(value, exempt_names)
        for value in present)


def stale_preserved_entries(entries, current_generation,
                            exempt=()):
    """Preserved coded entries not proven for current generation.

    Early pass entries may lawfully carry the early generation
    beside a main board, so early and never-rebook categories
    are exempt only when key, category and display name all
    agree on the exempt identity. Any other preserved coded
    entry whose generation differs from current, including an
    absent value, is stale provenance that must not sit beside
    a clean top level stamp. A load link carrying a code counts
    as a coded entry even when the code field is empty.
    """
    exempt_names = {str(name).strip().lower().replace(" ", "_")
                    for name in exempt or ()}
    stale = []
    items = entries.items() if isinstance(entries, dict) else (
        ((entry.get("category") or entry.get("display_name")
          or index), entry)
        for index, entry in enumerate(entries or [])
        if isinstance(entry, dict))
    for name, entry in items:
        if not isinstance(entry, dict) or not _entry_code(entry):
            continue
        if _entry_exempt(name, entry, exempt_names):
            continue
        try:
            value = generation_id(entry)
        except GenerationConflict:
            value = None
        if value != current_generation:
            stale.append(str(name))
    return stale


def _code_parts(value):
    """Code parts from a stored codes map value in any shape.

    Stored forms are a plain code, one comma joined string of
    separate single codes, a list of codes, and a dictionary
    carrying a code field.
    """
    if value in (None, ""):
        return []
    if isinstance(value, dict):
        return _code_parts(value.get("code"))
    if isinstance(value, (list, tuple)):
        parts = []
        for item in value:
            parts.extend(_code_parts(item))
        return parts
    return [part.strip() for part in str(value).split(",")
            if part.strip()]


def stale_codes_map(codes_map, slips, current_generation,
                    exempt=()):
    """Codes map entries with no proven slips entry behind them.

    Every non-empty code in the user facing codes map must be
    matched by a slips entry carrying that same code with the
    current generation, or with an agreed early exemption.
    """
    exempt_names = {str(name).strip().lower().replace(" ", "_")
                    for name in exempt or ()}
    stale = []
    for display, code in (codes_map or {}).items():
        parts = _code_parts(code)
        if not parts:
            continue
        for part in parts:
            proven = False
            for entry in slips or []:
                if not isinstance(entry, dict):
                    continue
                if _entry_code(entry) != part:
                    continue
                if _exempt_identity(display, exempt_names) and \
                        _entry_exempt(display, entry,
                                      exempt_names):
                    proven = True
                    break
                try:
                    value = generation_id(entry)
                except GenerationConflict:
                    value = None
                if value == current_generation:
                    proven = True
                    break
            if not proven:
                stale.append(str(display))
                break
    return stale


def conflict_in_files(run_dir, names):
    """First recorded conflict in named carried record files.

    Conflict only scan for records whose generation may lawfully
    differ from the current board, such as an early pass entry
    carried into a main booking. Identity is not resolved here.
    """
    return conflict_in_paths(
        [os.path.join(run_dir, name) for name in names])


def conflict_in_paths(paths):
    """First recorded conflict in named carried record paths."""
    seen = set()
    for path in paths:
        absolute = os.path.abspath(path)
        if absolute in seen:
            continue
        seen.add(absolute)
        doc = load_json_doc(path)
        conflict = find_generation_conflict(
            doc, os.path.basename(path))
        if conflict:
            return conflict
    return None


def resolve_generation(*docs, run_dir=None, early=False):
    """Resolve one identity from source docs and the pass manifest.

    Returns None for a legacy board with no identity anywhere.
    Conflicting stamped artefacts, or a stamped artefact beside a
    different manifest identity, raise GenerationConflict.
    """
    values = []
    for doc in docs:
        value = _doc_identity(doc)
        if value:
            values.append(value)
    return _resolve_identities(values, run_dir=run_dir,
                               early=early)


def _doc_identity(doc):
    """Generation identity of one document, or None.

    A recorded conflict anywhere inside the document and an
    invalid identity both raise GenerationConflict, exactly as
    resolve_generation always judged them.
    """
    conflict = find_generation_conflict(doc)
    if conflict:
        raise GenerationConflict(
            "source artefact records a generation conflict: %s"
            % conflict)
    value = generation_id(doc)
    if value and not valid_generation_id(value):
        raise GenerationConflict(
            "artefact generation identity %r is not valid"
            % value)
    return value


def _resolve_identities(values, run_dir=None, early=False):
    """Resolve extracted identities against the pass manifest."""
    distinct = sorted(set(values))
    if len(distinct) > 1:
        raise GenerationConflict(
            "final artefacts carry conflicting generation "
            "identities: %s" % ", ".join(distinct))
    manifest_id = current_generation(run_dir, early) if run_dir else None
    if distinct and manifest_id and distinct[0] != manifest_id:
        raise GenerationConflict(
            "artefact generation %s does not match the current %s "
            "generation %s; refresh every artefact from one board "
            "generation" % (
                distinct[0], "early" if early else "main",
                manifest_id))
    # The manifest corroborates a stamped source artefact. It
    # never creates identity by itself, because a stale or copied
    # manifest must not stamp unstamped artefacts as one board.
    return distinct[0] if distinct else None


def refresh_enrichment_identity(run_dir, early=False,
                                previous_generation=None,
                                generation=None):
    """Refresh enrichment identity after Arbiter rotation.

    Kept-source Arbiter promotion creates a new board generation
    from the same enrichment input. The enrichment summary and
    coverage record still carry the previous generation, while a
    fresh enrichment rerun would rotate again and describe new
    input. This named refresh updates only records stamped with
    the previous generation, records that previous generation as
    provenance, and refuses a record stamped with any other
    generation. Unstamped legacy records stay unstamped.
    """
    if not run_dir or not previous_generation or not generation \
            or previous_generation == generation:
        return []
    names = (("early_enrichment_summary.json",
              "early_coverage_v2.json") if early else
             ("enrichment_summary.json", "coverage_v2.json"))
    # Validate every record before writing any record. A third
    # generation in coverage must not leave the summary already
    # restamped, because that wedges every retry.
    pending = []
    for name in names:
        path = os.path.join(run_dir, name)
        doc = load_json_doc(path)
        if doc is None:
            continue
        conflict = find_generation_conflict(doc, name)
        if conflict:
            raise GenerationConflict(
                "enrichment artefact records a generation "
                "conflict: %s" % conflict)
        existing = generation_id(doc)
        if existing is None or existing == generation:
            continue
        if existing != previous_generation:
            raise GenerationConflict(
                "enrichment artefact %s carries generation %s, "
                "not previous generation %s; refusing to refresh "
                "it into generation %s" % (
                    name, existing, previous_generation, generation))
        pending.append((name, path, doc))
    refreshed = []
    for name, path, doc in pending:
        strip_generation_keys(doc)
        doc["generation_id"] = generation
        doc["previous_generation_id"] = previous_generation
        doc["generation_refresh"] = (
            "Arbiter kept-source promotion reused the same "
            "enrichment input for the new board generation")
        _atomic_write_json(path, doc)
        refreshed.append(name)
    return refreshed


def validate_enrichment_refresh(run_dir, early=False,
                                previous_generation=None,
                                generation=None):
    """Refuse third-generation enrichment before Arbiter rotation.

    Kept-source promotion must validate summary and coverage
    before the manifest rotates. Otherwise a refusal after
    rotation leaves the manifest and summary in different
    generations and every retry rotates again into a wedge.
    The generation argument is the identity the refresh would
    write. Before rotation that identity does not exist yet, so
    callers pass a placeholder that no record can carry, and any
    record stamped with neither previous nor placeholder is a
    third generation.
    """
    if not run_dir or not previous_generation:
        return []
    names = (("early_enrichment_summary.json",
              "early_coverage_v2.json") if early else
             ("enrichment_summary.json", "coverage_v2.json"))
    checked = []
    for name in names:
        doc = load_json_doc(os.path.join(run_dir, name))
        if doc is None:
            continue
        conflict = find_generation_conflict(doc, name)
        if conflict:
            raise GenerationConflict(
                "enrichment artefact records a generation "
                "conflict: %s" % conflict)
        existing = generation_id(doc)
        if existing is None or existing == previous_generation \
                or existing == generation:
            checked.append(name)
            continue
        raise GenerationConflict(
            "enrichment artefact %s carries generation %s, "
            "not previous generation %s; refusing Arbiter "
            "kept-source promotion before rotation" % (
                name, existing, previous_generation))
    return checked


def strip_generation_keys(doc):
    """Remove every generation identity key from a copied document."""
    if isinstance(doc, dict):
        for key in GENERATION_KEYS:
            doc.pop(key, None)
    return doc


def stamp_document(doc, generation):
    """Stamp one document, refusing a conflicted target.

    A target that already records a generation conflict, at top
    level or nested inside it, must never receive a clean stamp
    beside that conflict.
    """
    if not isinstance(doc, dict) or not generation:
        return doc
    conflict = find_generation_conflict(doc)
    if conflict:
        raise GenerationConflict(
            "refusing to stamp a conflicted artefact: %s" % conflict)
    if not valid_generation_id(generation):
        raise GenerationConflict(
            "generation identity %r is not valid" % generation)
    existing = generation_id(doc)
    if existing and existing != generation:
        raise GenerationConflict(
            "artefact already carries generation %s, not %s"
            % (existing, generation))
    strip_generation_keys(doc)
    doc["generation_id"] = generation
    return doc


def stamp_from_sources(doc, *sources, run_dir=None, early=False):
    """Stamp a downstream document from its source artefacts."""
    generation = resolve_generation(
        *sources, run_dir=run_dir, early=early)
    return stamp_document(doc, generation)


def load_json_doc(path):
    """Load one JSON object for identity resolution, or None."""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise GenerationConflict(
            "artefact %s is unreadable while resolving generation "
            "identity: %s" % (path, exc))
    return doc if isinstance(doc, dict) else None


def resolve_from_files(run_dir, names, early=False):
    """Resolve identity from named run-folder artefacts.

    One artefact at a time, 2 Jan 2027: loading every named
    document whole at once held the 74 megabyte Arbiter
    record beside verdicts and slips in memory and the
    checklist was killed by the memory limit, exit 137,
    leaving no fresh checklist fingerprint. Identity and
    conflict extraction need one document, so each document
    is released before the next loads and peak memory is
    the largest single artefact, never the sum.
    """
    values = []
    for name in names:
        doc = load_json_doc(os.path.join(run_dir, name))
        value = _doc_identity(doc)
        del doc
        if value:
            values.append(value)
    return _resolve_identities(values, run_dir=run_dir,
                               early=early)


BOARD_FILES = {False: ("verdicts.json", "slips.json"),
               True: ("early_verdicts.json", "early_slips.json")}


def _first_text(doc, keys):
    if not isinstance(doc, dict):
        return ""
    for key in keys:
        value = doc.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def _book_as_identity(leg):
    """Exact booking triple the booker binds, canonicalised."""
    book_as = leg.get("bookAs") or leg.get("booking_as") or {}
    if isinstance(book_as, (list, tuple)):
        values = [str(v).strip() for v in book_as]
        return tuple((values + ["", "", ""])[:3])
    if not isinstance(book_as, dict):
        return ("", "", "")
    return (
        _first_text(book_as, ("market_name", "market",
                              "market_id", "marketId")),
        _first_text(book_as, ("specifier", "line")),
        _first_text(book_as, ("selection_desc", "outcome",
                              "selection_name", "selection")),
    )


def _leg_content_identity(leg):
    """Booking identity of one leg, never its price.

    Odds drift never changes the selected fixture, market,
    specifier or outcome, so price and confidence stay out of
    the fingerprint. The exact booking triple, the market
    identifier, the teams and the kickoff stay in, because the
    booker binds that identity and a change to any of them is
    a different leg. Returns None for a malformed leg so the
    fingerprint refuses instead of hashing a partial identity.
    """
    if not isinstance(leg, dict):
        return None
    identity = (
        _first_text(leg, ("eventId", "event_id", "fixture_id",
                          "fixtureId", "id")),
        _first_text(leg, ("home", "home_team")),
        _first_text(leg, ("away", "away_team")),
        _first_text(leg, ("kickoff_wat", "kickoff", "kickoff_utc",
                          "start_time")),
        _first_text(leg, ("market", "market_name", "marketName")),
        _first_text(leg, ("specifier", "line", "specifier_line")),
        _first_text(leg, ("outcome", "outcome_name",
                          "selection_name", "selection")),
        _first_text(leg, ("market_id", "marketId")),
        _book_as_identity(leg),
    )
    if not identity[0] or not (identity[4] or identity[8][0]) \
            or not (identity[6] or identity[8][2]):
        return None
    return identity


def _verdict_content_identity(row):
    """Selection identity of one verdict row, or None.

    Top-level verdict fields are the selection the board
    carries, so they win over any nested leg. The booking
    triple on the row is part of the identity. A selection
    without a fixture, market or outcome is malformed and
    refuses the fingerprint; a No bet row needs its fixture
    and its reason.
    """
    if not isinstance(row, dict):
        return None
    event_id = _first_text(
        row, ("eventId", "event_id", "fixture_id", "fixtureId",
              "id"))
    if not event_id:
        return None
    verdict = _first_text(
        row, ("verdict", "status", "decision")).upper().replace(
            " ", "_").replace("-", "_")
    if verdict in ("SELECT", "PICK"):
        verdict = "SELECTION"
    elif verdict in ("NOBET", "NO_BET"):
        verdict = "NO_BET"
    if verdict not in ("SELECTION", "NO_BET"):
        return None
    leg = None
    if _first_text(row, ("market", "market_name", "outcome",
                         "selection_name")) or row.get("bookAs"):
        leg = row
    else:
        for key in ("leg", "selection_leg", "pick_leg"):
            if isinstance(row.get(key), dict):
                leg = row[key]
                break
    identity = None
    if leg is not None:
        merged = dict(leg)
        for key in ("eventId", "home", "away", "kickoff_wat",
                    "kickoff"):
            if not merged.get(key) and row.get(key):
                merged[key] = row[key]
        identity = _leg_content_identity(merged)
    if verdict == "SELECTION" and identity is None:
        return None
    reason_fields = tuple(
        _first_text(row, (key,))
        for key in ("no_bet_reason", "no_bet_reason_code",
                    "reason_code", "exclusion_reason", "reason"))
    if verdict == "NO_BET" and not any(reason_fields):
        return None
    return (
        event_id,
        verdict,
        identity or (),
        reason_fields,
        _first_text(row, ("arbiter_chosen_engine",
                          "chosen_engine", "source_engine")),
        _first_text(row, ("slip_eligible", "eligible")),
    )


def _slip_content_identity(slip, fallback_category=None):
    """One slip identity in written leg order, or None.

    The stable category wins over the display name, so an
    achieved-odds rename keeps the identity and a category
    change under one display name changes it. Singles
    sub-slips keep their written order. A shipped Singles
    Basket sub-slip carries only legs, metrics and a metrics
    line, so it inherits the parent slip's category instead
    of failing the whole board fingerprint. Standing-code
    slips stay in, because the booker does not skip a
    standing-code slip that is present in the slips file.
    """
    if not isinstance(slip, dict):
        return None
    category = (_first_text(slip, ("category", "key", "name"))
                or fallback_category)
    if not category:
        return None
    legs = slip.get("legs") or []
    if not isinstance(legs, list):
        return None
    identities = []
    for leg in legs:
        identity = _leg_content_identity(leg)
        if identity is None:
            return None
        identities.append(identity)
    singles = []
    for sub in slip.get("singles") or []:
        if isinstance(sub, dict) and isinstance(
                sub.get("legs"), list):
            sub_identity = _slip_content_identity(
                sub, fallback_category=category)
            if sub_identity is None:
                return None
            singles.append(sub_identity)
        else:
            identity = _leg_content_identity(sub)
            if identity is None:
                return None
            singles.append(identity)
    return (category, tuple(identities), tuple(singles))


def _slip_identity_leg_count(identity):
    """Count every leg in one slip identity, singles included."""
    count = len(identity[1])
    for single in identity[2]:
        if len(single) == 3 and isinstance(single[1], tuple) \
                and isinstance(single[2], tuple):
            count += _slip_identity_leg_count(single)
        else:
            count += 1
    return count


def _board_identity_fingerprint(verdicts_doc, slips_doc,
                                schema, require_legs=True):
    if isinstance(verdicts_doc, dict):
        rows = verdicts_doc.get("verdicts")
    else:
        rows = verdicts_doc
    if isinstance(slips_doc, dict):
        slip_rows = slips_doc.get("slips")
    else:
        slip_rows = slips_doc
    if not isinstance(rows, list) or not rows \
            or not isinstance(slip_rows, list) or not slip_rows:
        return None
    verdict_identities = []
    for row in rows:
        identity = _verdict_content_identity(row)
        if identity is None:
            return None
        verdict_identities.append(identity)
    verdict_identities.sort(key=repr)
    slip_identities = []
    leg_count = 0
    for slip in slip_rows:
        identity = _slip_content_identity(slip)
        if identity is None:
            return None
        slip_identities.append(identity)
        leg_count += _slip_identity_leg_count(identity)
    if require_legs and leg_count < 1:
        return None
    slip_identities.sort(key=repr)
    canonical = json.dumps(
        {"schema": schema,
         "verdicts": verdict_identities,
         "slips": slip_identities},
        sort_keys=True, separators=(",", ":"),
        ensure_ascii=False)
    return {
        "schema": schema,
        "sha256": hashlib.sha256(
            canonical.encode("utf-8")).hexdigest(),
        "verdicts": len(verdict_identities),
        "slips": len(slip_identities),
        "legs": leg_count,
    }


def board_content_fingerprint(verdicts_doc, slips_doc):
    """Canonical content fingerprint of one board, or None.

    Raw byte hashes cannot bind every governing record, because
    the report build rewrites slips.json after the Arbiter
    producer wrote it and volatile stamps change bytes without
    changing the board. This fingerprint hashes the sorted
    selection identities and the slip identities in written
    order, so every producer that judged the same board stamps
    the same value and a copied record that judged other
    selections refuses. An empty board, a mapping-shaped
    collection, or any malformed row returns None, so callers
    fail closed instead of stamping a partial identity. A board
    whose slips carry zero legs also returns None: booking and
    composition refuse a zero-leg board by name.
    """
    return _board_identity_fingerprint(
        verdicts_doc, slips_doc, "board-content-v3",
        require_legs=True)


def board_judgment_fingerprint(verdicts_doc, slips_doc):
    """Fingerprint of a board a gate actually judged, or None.

    Producer stamping binds the record to the exact judged
    board. A lawful late rebuild can leave every slip honestly
    empty because every kickoff has passed the bookable cutoff;
    the render still judged real verdict rows and all slip
    category rows, and it must stamp the real identity of that
    board instead of failing as if no board existed. The
    zero-leg judgment uses its own schema so it can never equal
    a bookable board fingerprint, and it still refuses an empty
    or malformed board. booking content fingerprint stays
    strict and returns None for every zero-leg board.
    """
    fingerprint = board_content_fingerprint(verdicts_doc, slips_doc)
    if fingerprint is not None:
        return fingerprint
    return _board_identity_fingerprint(
        verdicts_doc, slips_doc, "board-judgment-v1",
        require_legs=False)


def board_content_fingerprint_files(run_dir, early=False):
    """Content fingerprint from the board files on disk.

    Returns None when either board file is missing or
    unreadable, so callers fail closed instead of stamping a
    fingerprint for a board that does not exist.
    """
    names = BOARD_FILES[bool(early)]
    docs = []
    for name in names:
        path = os.path.join(run_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                docs.append(json.load(fh))
        except (OSError, ValueError):
            return None
    return board_content_fingerprint(docs[0], docs[1])


def bind_record_to_final_board(run_dir, record_name, early=False):
    """Bind one governing record to the final board on disk.

    The Arbiter producer stamps a provisional fingerprint from
    its own slips, then the report build or the early merge
    rebuild writes the final slips. The final producer calls
    this after that write. The record, the verdicts and the
    slips must all already carry the same generation identity;
    only then is the fingerprint restamped from the final
    board. A missing record, a missing generation, or a
    generation mismatch leaves the record untouched and
    returns False, so composition refuses it by name. This
    never invents a generation and never moves a record onto
    another board generation.
    """
    names = BOARD_FILES[bool(early)]
    docs = {}
    for name in (record_name, names[0], names[1]):
        try:
            with open(os.path.join(run_dir, name),
                      encoding="utf-8") as fh:
                docs[name] = json.load(fh)
        except (OSError, ValueError):
            return False
        if not isinstance(docs[name], dict):
            return False
    generations = set()
    for name in (record_name, names[0], names[1]):
        value = None
        for key in GENERATION_KEYS:
            raw = docs[name].get(key)
            if isinstance(raw, str) and raw.strip():
                value = raw.strip()
                break
        if not value:
            return False
        generations.add(value)
    if len(generations) != 1:
        return False
    fingerprint = board_content_fingerprint(
        docs[names[0]], docs[names[1]])
    if fingerprint is None:
        return False
    record = docs[record_name]
    record["board_content_fingerprint"] = fingerprint
    path = os.path.join(run_dir, record_name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return True
