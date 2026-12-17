# DORA-lite, monthly

Five numbers, reviewed monthly. Quality leads: agent speed can look
like progress while quality slips. Calculator:
`app/qqueue/ux-eng-legal/src/engineering.mjs` (`dora`).

Inputs and where each comes from:

- Deploy frequency: production deploys per day. No production host
  yet, so this is zero until launch. Merges are not deploys.
- Lead time: median hours from first commit on a branch to merge.
  From git history once branch data is kept; not yet computed.
- Change-failure rate: failed changes over total changes. A change
  fails when it needs a revert or an urgent fix. Git history gives a
  floor: reverts counted, urgent fixes need a label to count.
- Time to restore: mean hours from incident start to service back.
  Needs the incident log; none recorded yet.
- Escaped defects: bugs found after merge, by severity. Needs the
  issue labels in the task-tracking doc.

Baseline from git history, 17 Nov to 17 Dec 2026 (local checkout,
behind origin, so a floor not a total): 1,652 commits, 489 merges,
365 pull-request merges, 456 fix commits, 292 feat commits, 6
reverts, 0 tags. Revert floor for change failure: 6 of 365 merged
pull requests, about 1.6 percent, before urgent fixes are counted.

Do not report merge counts as deploy frequency. The first real
deploy starts the clock.
