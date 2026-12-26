"""Duration-balanced shard planning for the full suite runner.

Purpose: split the exact-head full suite across parallel workers
by measured module duration (falling back to test-count weight)
so no worker idles while another carries every slow module.
Planning is deterministic and pure: same modules, durations and
worker count always give the same shards, and every module lands
in exactly one shard. Nothing here selects or drops tests; the
full suite gate still runs every module.
"""
import math


def _weight(module, durations, fallback):
    """Measured seconds when valid, else the fallback weight.

    A corrupt duration cache must never break or skew the gate,
    so non-finite, negative or non-numeric values fall back.
    """
    value = (durations or {}).get(module)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value) and value > 0:
            return float(value)
    fb = (fallback or {}).get(module, 1)
    if isinstance(fb, (int, float)) and math.isfinite(fb) and fb > 0:
        return float(fb)
    return 1.0


def plan_shards(modules, jobs, durations=None, fallback=None, slow=()):
    """Greedy longest-processing-time partition of modules.

    Inputs: module names, worker count, optional measured
    durations in seconds, optional fallback weights, and module
    names registered slow (scheduled first so their shard starts
    with the long pole). Output: list of shards, each a list of
    module names, slow modules first then heaviest first.
    Raises ValueError if reconciliation fails, which would mean
    a module was dropped or duplicated.
    """
    jobs = max(1, int(jobs))
    slow_set = set(slow or ())
    ordered = sorted(
        set(modules),
        key=lambda m: (m not in slow_set,
                       -_weight(m, durations, fallback), m))
    shards = [[] for _ in range(jobs)]
    loads = [0.0] * jobs
    for module in ordered:
        index = loads.index(min(loads))
        shards[index].append(module)
        loads[index] += _weight(module, durations, fallback)
    shards = [s for s in shards if s]
    flat = [m for shard in shards for m in shard]
    if sorted(flat) != sorted(set(modules)) or len(flat) != len(set(flat)):
        raise ValueError("shard plan does not reconcile with module list")
    return shards


def validate_slow_registry(rows):
    """Return slow module names, refusing unnamed entries.

    A slow module is scheduled first only with a named owner and
    reason, so the registry is a recorded decision, never drift.
    Raises ValueError on any row missing module, owner or reason.
    """
    names = []
    for row in rows or []:
        if not isinstance(row, dict):
            raise ValueError("slow registry row is not an object")
        for field in ("module", "owner", "reason"):
            if not str(row.get(field) or "").strip():
                raise ValueError(
                    "slow registry row missing %s: %r" % (field, row))
        names.append(row["module"])
    return names
