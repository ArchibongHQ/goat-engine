# Heartbeat + stage-lock contract — G.O.A.T. pipeline watchdog

**Status:** contract only — the signals defined here DO NOT EXIST today.
Verified 6 Dec 2026: the 6 Dec run folder has no `coordinator_heartbeat.json`,
no `stage_*.lock` file, and `acquire.py` runs enrich with
`capture_output=True` (line ~988), so enrich progress is invisible mid-stage.
Until the coordinator side of this contract is in force, the watchdog is
observe-and-log only and its decision ladder fails closed (see §4).

**Companions (landed 7 Dec 2026):** `files/pipeline_watchdog.py` (the reader),
`write_heartbeat.py` (the writer helper), `goat-pipeline-watchdog__interval@30m.md`
(the cron draft), `REPORT.md` (why alert-only).

---

## 1. The heartbeat file — what the coordinator writes

**Path:** `<run folder>/coordinator_heartbeat.json`
(e.g. `~/workspace/daily-runs/2026-12-07/coordinator_heartbeat.json`).
One file per run day, in that day's run folder — never a shared/global file,
so a stale heartbeat from yesterday can never be mistaken for today's.

**Writer:** the 01:00 run coordinator (the agent running the daily pipeline).
Every **~5 minutes** while the run is alive, from the health checks (01:00)
until delivery (06:00), including while a long stage runs — the heartbeat is
the coordinator saying "I am alive and watching", not "a stage finished".

**Write method:** atomic — write to `coordinator_heartbeat.json.tmp`, then
`os.replace` onto the real name, so the watchdog never reads a half-written
file. The helper `write_heartbeat.py` does exactly this; the coordinator may
call it or do the equivalent inline:

```
python3 files/write_heartbeat.py --run-dir <run folder> \
    --stage enrich --note "timelines 1200/9019"
```

**Fields (all required unless marked optional):**

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | int | `1` |
| `run_date` | string | `YYYY-MM-DD` (WAT date the run started) |
| `coordinator` | string | e.g. `"daily-oracle-pipeline 01:00 run"` |
| `written_at_utc` | string | ISO 8601 UTC when this beat was written |
| `written_at_wat` | string | same instant, Africa/Lagos |
| `current_stage` | string | one of `health, sweep, odds, enrich, repair, analysis, verifier` (never `booking` — the watchdog does not observe booking) |
| `stage_started_at_utc` | string | ISO 8601 UTC when the current stage started |
| `stage_lock` | string | absolute path of the stage lock file (§2) |
| `last_progress_at_utc` | string | ISO 8601 UTC of the last observed progress (same as `written_at_utc` on a plain beat; earlier if the beat is only a liveness ping while a stage is quiet) |
| `last_progress_note` | string | one line, e.g. `"timelines 1200/9019"`, `"odds pass 1: 439/621 cached"` |

**Freshness rule (watchdog side):** a heartbeat is **fresh** if
`now_utc − written_at_utc ≤ 15 min` (3 missed ~5-min beats). Older = stale.
Missing file = no signal. Unparseable file, or a file without
`written_at_utc`, = no signal (the watchdog logs the error and treats it as
missing — it never guesses).

**On coordinator death:** the file simply stops updating. That is the whole
mechanism — there is no "I am dying" message. A VM restart kills the
coordinator agent, the beats stop, and after 15 min the watchdog may treat
the coordinator as dead. (Note: on 6 Dec the resume coordinator restarted VM
processes itself after the 04:47 restart — the watchdog must not assume a
stopped beat means nothing is being done; see §4, rule 1.)

**On run end:** the coordinator writes one final beat with
`current_stage` = the last stage and a note `"run complete"` / `"WITHHELD
emitted"`, then stops. After 06:00 the watchdog is outside its window and
ignores the file anyway.

---

## 2. The per-stage flock — what the stage holder holds

**Path:** `<run folder>/stage_<stage>.lock`, one file per stage name
(`stage_sweep.lock`, `stage_odds.lock`, `stage_enrich.lock`,
`stage_repair.lock`, `stage_analysis.lock`, `stage_verifier.lock`).
Same run folder as the heartbeat — never a shared/global lock.

**Holder:** whoever actually runs the stage — the coordinator itself, or the
subprocess it launches. The holder opens the file and holds an **exclusive
`flock`** for the whole duration of the stage, and releases it when the stage
exits (success or failure). The lock file itself is never deleted mid-run;
its existence is the signal, the flock is the proof of life.

**How to hold it (the backfill watchdog's pattern):**

```bash
cd <run folder> && flock -n stage_enrich.lock \
    python3 enrich_v2.py
# or, wrapping a longer stage:
flock -n stage_enrich.lock bash -c 'python3 acquire.py ... '
```

**How the watchdog tests it:** `flock -n <lock> true` semantics — in
`pipeline_watchdog.py` this is `fcntl.flock(fd, LOCK_EX | LOCK_NB)` on a
freshly opened fd, released immediately:
- succeeds → the lock is **free** → no stage process holds it → stage not running.
- `BlockingIOError` → the lock is **held** → a stage process is alive.
- lock file does not exist → **no signal** (the contract is not in force for
  this stage yet).

**Rules:**
- One stage, one lock. Two stages never share a lock file.
- The watchdog NEVER holds a stage lock (it only probes it) and NEVER
  deletes a lock file.
- If a stage is ever restarted (today: only the coordinator restarts), the
  restarter takes the same lock — that is what makes "coordinator already
  handling it" observable. A future auto-restart watchdog would take the
  same lock too, which is why the flock is the single-instance guard for
  the stage, not just a liveness signal.
- The lock is released automatically if the holder process dies (flock is
  released on process exit, including a VM restart) — so a dead stage
  reliably shows a free lock. That is the property the whole contract rests
  on.

---

## 3. How the watchdog reads them — the decision ladder

The watchdog runs every 30 min. For the stage the clock says should be
running (stage table in `pipeline_watchdog.py`, following the 01:00 cron),
it applies these rules IN ORDER and stops at the first that fires:

| # | Condition | Verdict |
|---|---|---|
| 1 | Heartbeat fresh (≤ 15 min) | **Coordinator alive — do nothing.** Whatever the stage looks like from outside, the coordinator owns it. (It restarted stages itself after the 04:47 VM restart on 6 Dec.) |
| 2 | Clock is inside the stage's grace period (enrich 20 min, others 10 min after stage start) | **Too early to judge — do nothing.** A long stage legitimately shows no output yet. |
| 3 | No heartbeat file AND no stage lock file | **No signals — do nothing.** The contract has not landed for this run; fail closed. |
| 4 | Stage lock held | **Stage process alive — do nothing.** (Heartbeat may be stale because the coordinator is busy mid-stage.) |
| 5 | Raw output growing (newest file in the stage's raw dir ≤ 10 min old) | **Stage producing output — do nothing.** For enrich this is `raw/gismo/` mtime/file-count growth. |
| 6 | Final output already written during this stage's window | **Stage finished — do nothing.** |
| 7 | ALL of: heartbeat stale/missing, stage lock free, no fresh growth, past grace | **ALERT.** Write one alert record + one daily-log line. Take no other action. |

**One alert per stage per run date.** Later ticks while the stage is still
dead log "still dead (alerted HH:MM)" and write no second record.

**Booking/report window (04:25–06:00):** the watchdog does not observe it at
all — no checks, no alerts. Booking is out of scope by design.

**Outside 01:00–06:00:** the watchdog exits quietly (nothing to watch).

### Detection time bound

Worst case after a stage dies: **50 min for enrich, 40 min for other stages**
= 30-min tick interval + the stage grace period (20 / 10 min). A stage that
dies just after a tick is caught at the next tick once grace has elapsed;
heartbeat staleness (15 min) is already satisfied by then, so it never adds
to the bound. Typical case is ~15–35 min. The bound is set by the cron
interval, not by the watchdog — halving the interval to 15 min would halve
it, at twice the tick cost.

---

## 4. Coordinator instruction (what the 01:00 run coordinator must do)

> **Coordinator: heartbeat + stage locks (from the night this contract lands).**
>
> 1. At run start (01:00 health checks), create the run folder's
>    `coordinator_heartbeat.json` with `current_stage: "health"` and write a
>    fresh beat every ~5 min until delivery. Use `write_heartbeat.py` or the
>    equivalent atomic write. If you cannot write the file, say so in the
>    run log — a missing heartbeat makes the watchdog blind, and a blind
>    watchdog fails closed (it will not alert).
> 2. Before starting each stage, update the heartbeat's `current_stage` and
>    `stage_started_at_utc`, and hold that stage's flock for the whole stage:
>    `flock -n stage_<stage>.lock <stage command>`. Release is automatic on
>    exit. Never run a stage without its lock.
> 3. Put a real progress note in `last_progress_note` on every beat while a
>    long stage runs (e.g. enrich: `"timelines 1200/9019"`). If a stage
>    produces no visible progress because `acquire.py` runs it with
>    `capture_output=True`, the note is the only progress signal — write it
>    from the stage's own log or cache growth, not from memory.
> 4. You — not the watchdog — own restarts. If a stage dies, restart it
>    yourself from cache under its stage flock, as you did after the 04:47
>    VM restart on 6 Dec. The watchdog only alerts; it will stay silent
>    while your heartbeat is fresh, so a restart by you never races it.
> 5. If you are yourself dying (VM restart, session cancelled), do nothing
>    special: the beats stop, the locks release on process death, and the
>    watchdog will alert within the §3 bound. The resume coordinator that
>    picks the run up must write a fresh heartbeat immediately on resume,
>    so the watchdog stands down.
> 6. Never write a heartbeat for a stage you are not running, and never hold
>    a stage lock while idle — a stale-but-held lock plus a fresh heartbeat
>    would mask a dead stage from the watchdog.

---

## 5. What must exist before auto-restart could ever be revisited

Auto-restart stays deferred (amended plan §D). It may be revisited only when
**all** of these hold:

1. This contract is in force and has run for **a week of daily runs** with
   the heartbeat + stage locks present every night (evidence, not assertion).
2. That week's evidence answers: **does coordinator death actually happen?**
   On 6 Dec the coordinator survived all six VM restarts (it is
   runtime-managed) and restarted stages itself. If a week shows the
   coordinator never dies, there is nothing for auto-restart to fix and it
   stays deferred permanently.
3. A shared-lock rule is proven in staging: any restarter (coordinator or
   watchdog) takes the **same** `stage_<stage>.lock`, and a staging test
   shows no two writers ever hold it at once — because the enrich cache
   files are non-atomic, two writers risk a corrupt cache, a rate-limit
   storm, or a duplicate booking via the non-idempotent E3 share-code call.
4. A per-stage grace period is proven (a 30-min tick mid-way through a
   20–95-min enrich stage must not read "no output yet" as dead).
5. Peter signs off on the change (amended plan §I: deferring auto-restart
   changes what he approved at ~08:01 WAT; landing the deviation needs his
   sign-off).
