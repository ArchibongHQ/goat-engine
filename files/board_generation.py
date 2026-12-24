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


def _manifest_doc(generation, run_date, early, state, reason,
                  previous=None):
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
    return doc


def begin_generation(run_dir, early=False, run_date=None,
                     reason="producer", rotate_if_promoted=False):
    """Begin or adopt the provisional generation for one pass.

    A rerun before promotion adopts the same identity, because the
    board has not been promoted yet. A rerun after promotion is new
    input for a new board generation when rotate_if_promoted is set,
    so it rotates and stale downstream artefacts mismatch.
    """
    def mutate(current):
        if current is not None:
            if rotate_if_promoted and current.get("state") == "promoted":
                generation = _new_id(run_date, early)
                return (_manifest_doc(
                    generation, run_date, early, "provisional", reason,
                    previous=current["generation_id"]), generation)
            return None, current["generation_id"]
        generation = _new_id(run_date, early)
        return (_manifest_doc(
            generation, run_date, early, "provisional", reason),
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
        conflict = find_generation_conflict(doc)
        if conflict:
            raise GenerationConflict(
                "source artefact records a generation conflict: %s"
                % conflict)
        value = generation_id(doc)
        if value:
            if not valid_generation_id(value):
                raise GenerationConflict(
                    "artefact generation identity %r is not valid"
                    % value)
            values.append(value)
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
    """Resolve identity from named run-folder artefacts."""
    docs = [load_json_doc(os.path.join(run_dir, name))
            for name in names]
    return resolve_generation(*docs, run_dir=run_dir, early=early)
