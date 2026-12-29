#!/usr/bin/env python3
"""Per-family consumption census with reader-stamp proof.

Arrival is not consumption. Data arriving from an endpoint family,
or landing on a fixture record, proves only that it arrived. A
family field counts as consumed for a fixture only when a reader
stamp names the same family, the same Sportradar event identifier
and the same field, and names the reader that read it. This is the
same separation the AI Mode census already enforces for enrichment
fields, stated once for every data family so no family can report
green on attachment counts alone.

Proof shape. An arrival row is a mapping with family, eventId and
field. A reader stamp is a mapping with family, eventId, field and
reader, plus an optional signature. A stamp that asserts its own
signature proves nothing about that signature: signed proof counts
only when a caller-supplied verifier accepts the stamp. Without a
verifier every consumed row is unsigned proof, which shows a read
happened and does not show the stamp was not forged.

Pure functions over rows the caller already holds. No fetching, no
network, no credential handling and no invented consumption. A
family with no stamp reads arrival only, in those words.
"""
from restored_endpoint_families import REGISTRY

__all__ = ["PETER_GATES", "family_consumption_census", "census_line"]

# Decisions only Peter can make. This module names them and reports
# what each one blocks. It never settles one, requests a credential
# or invents a signing key.
PETER_GATES = (
    {"gate": "hmac_signing", "owner": "Peter",
     "status": "pending_peter_decision",
     "effect": "Reader stamps stay unsigned proof until Peter "
               "settles key custody and signing, so no census can "
               "claim launch proof on stamps alone."},
    {"gate": "geonames_credentials", "owner": "Peter",
     "status": "pending_peter_decision",
     "effect": "GeoNames account and username decisions are "
               "Peter's. Weather families that geocode through "
               "GeoNames name this gate instead of assuming a "
               "credential exists."},
    {"gate": "vendor_credentials", "owner": "Peter",
     "status": "pending_peter_decision",
     "effect": "Any vendor credential a family needs is issued "
               "only on Peter's decision. A family waiting on one "
               "reads blocked by name, never as consumed."},
)


def _text(value):
    """Return stripped text, or an empty string for anything else."""
    return value.strip() if isinstance(value, str) else ""


def _key(row):
    """Identity triple of a row, or None when any part is missing.

    Family, event identifier and field must all be non-empty text.
    A row missing any part can prove neither arrival nor a read, so
    callers count it as refused rather than guessing its identity.
    """
    if not isinstance(row, dict):
        return None
    key = (_text(row.get("family")), _text(row.get("eventId")),
           _text(row.get("field")))
    return key if all(key) else None


def _applicable_gates(family, consumed_unsigned):
    """Peter gates that apply to one family row, by name.

    The HMAC gate applies wherever unsigned stamps carry the proof.
    The GeoNames gate applies to weather families, which geocode
    city names before a forecast can attach. Vendor credentials are
    named at census level, because which families need one is a
    caller fact this module does not invent.
    """
    gates = []
    if consumed_unsigned:
        gates.append("hmac_signing")
    if family.startswith("weather"):
        gates.append("geonames_credentials")
    return gates


def family_consumption_census(arrivals, reader_stamps, families=None,
                              extra_families=(),
                              signature_verifier=None):
    """Census arrival against reader-stamp consumption, per family.

    arrivals and reader_stamps are iterables of mappings in the
    proof shape stated in the module header. families defaults to
    the thirteen restored endpoint families; extra_families names
    further families explicitly, such as a weather family, so no
    family enters the census by accident. Rows naming a family
    outside that set are refused and counted, never added.
    signature_verifier, when given, is called with each stamp that
    carries a signature and must return true for signed proof; a
    rejection or an error fails closed to unsigned proof.

    Returns a mapping with one row per family (arrived, consumed,
    arrival_only, stamp_without_arrival, refused_stamps,
    consumed_unsigned, consumed_signed_verified and the Peter
    gates that apply), the refused unknown-family count, the named
    Peter gates, the gates blocking a launch claim, and
    launch_proven. Launch proof needs at least one arrival, every
    arrival consumed, no orphan stamp, and every consumed row
    signed and verified. Anything less reads unproven, with the
    blocking gate or gap named.
    """
    named = families if families is not None else REGISTRY
    known = []
    for family in named:
        # A family named twice is still one family. Counting it
        # twice would double its arrivals in the launch totals.
        if _text(family) and family not in known:
            known.append(family)
    for family in extra_families or ():
        if family not in known:
            known.append(family)
    known_set = set(known)

    arrived = {family: set() for family in known}
    refused_unknown = 0
    for row in arrivals or []:
        key = _key(row)
        if key is None or key[0] not in known_set:
            refused_unknown += 1
            continue
        arrived[key[0]].add(key)

    stamps = {family: {} for family in known}
    refused_stamps = {family: 0 for family in known}
    for row in reader_stamps or []:
        key = _key(row)
        if key is None or key[0] not in known_set:
            refused_unknown += 1
            continue
        if not _text(row.get("reader")):
            # A stamp with no named reader proves nobody read it.
            refused_stamps[key[0]] += 1
            continue
        # Keep a signed stamp over an unsigned duplicate, so proof
        # strength never depends on row order.
        held = stamps[key[0]].get(key)
        if held is None or (row.get("signature")
                            and not held.get("signature")):
            stamps[key[0]][key] = row

    family_rows = {}
    blocking = []
    total_arrived = total_consumed = 0
    for family in known:
        keys = arrived[family]
        stamp_keys = set(stamps[family])
        consumed_keys = keys & stamp_keys
        signed = 0
        for key in consumed_keys:
            row = stamps[family][key]
            if not row.get("signature") or signature_verifier is None:
                continue
            try:
                if signature_verifier(row):
                    signed += 1
            except Exception:
                # A verifier that errors proves nothing. Fail
                # closed to unsigned instead of crashing a census.
                pass
        unsigned = len(consumed_keys) - signed
        family_rows[family] = {
            "arrived": len(keys),
            "consumed": len(consumed_keys),
            "arrival_only": len(keys - stamp_keys),
            "stamp_without_arrival": len(stamp_keys - keys),
            "refused_stamps": refused_stamps[family],
            "consumed_unsigned": unsigned,
            "consumed_signed_verified": signed,
            "applicable_peter_gates": _applicable_gates(
                family, unsigned),
        }
        total_arrived += len(keys)
        total_consumed += len(consumed_keys)
        if unsigned and "hmac_signing" not in blocking:
            blocking.append("hmac_signing")

    launch_proven = bool(
        total_arrived
        and total_consumed == total_arrived
        and not blocking
        and all(not row["stamp_without_arrival"]
                and not row["refused_stamps"]
                for row in family_rows.values())
        and not refused_unknown)
    return {
        "families": family_rows,
        "refused_unknown_family": refused_unknown,
        "peter_gates": [dict(gate) for gate in PETER_GATES],
        "blocking_gates": blocking,
        "launch_proven": launch_proven,
    }


def census_line(census, family):
    """One plain line for a family, arrival and consumption apart.

    Raises KeyError for a family outside the census, so a caller
    cannot print a green line for a family nobody counted.
    """
    row = census["families"][family]
    return ("%s: arrived %d, consumed %d (signed verified %d, "
            "unsigned %d), arrival only %d, stamp without arrival %d"
            % (family, row["arrived"], row["consumed"],
               row["consumed_signed_verified"],
               row["consumed_unsigned"], row["arrival_only"],
               row["stamp_without_arrival"]))
