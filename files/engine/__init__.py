"""engine — the G.O.A.T. engine's internal self-check (Phase 5, 10 Dec 2026).

The standalone Goal Verifier is gone. Its eleven files moved here, into
the engine, and are now engine-internal modules — not a separate checker
the daily runs call from outside. The engine's own self-check is the
public entry point: :mod:`engine_selfcheck` (one level up, in files/),
which runs these modules through the folded-in pipeline and blocks
publication when the self-check fails.

Nothing in here is a second engine: the re-derivation re-does the
engine's maths from the raw inputs (F-229 order, Skellam-inversion
first), and a missing input is a flag, never a pass. See
``engine_selfcheck.py`` for the flag, the mismatch bar, and the proof
bar.

This package deliberately imports nothing on its own: importing
``engine`` must stay cheap, and the heavy modules (goal_verifier pulls
in goat_scoring) load only when a caller imports them by name.
"""
