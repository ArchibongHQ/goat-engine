# Ops drills, 17 Dec 2026 (WAT)

Owner: Peter Archibong (ArchibongHQ)

Drills run against localhost and the local pipeline, defects fixed at
cause. Times WAT. This record moves no count by itself; the parent
relabels from the proof below.

## Defects found and fixed

1. Drift: `app/qqueue/ai-security/src/secrets-rotation.mjs` existed
   only untracked in the live checkout. Main exported it from the
   barrel, so a clean checkout could not import ai-security at all.
   The file now lands in the repo. Clean worktree test went from
   module-not-found to 19 pass.
2. Q46 renderer divergence: qqueue `renderSafeMarkdown` kept a live
   anchor to any https host while chat-agent and liveproof stripped
   it. One policy now: external links are label only unless the host
   is allowlisted, own-site relative links stay live. Drill payload
   with an evil host, an img onerror and a board link passes on both
   renderers: no evil host, no img tag, board link live.
3. Q49 validator passed extra fields through and accepted blank
   fixture and market. Strict schema now: unknown fields anywhere
   reject, blanks reject, only fixture, market and confidence survive.
4. Q51 `deleteConversation` returned deleted true even when nothing
   existed. It now reports what actually happened.
5. Q63 conversion had no kill switch. Global and per-adapter switches
   now stop conversion before any quota movement. Drill: killed
   adapter and killed global both return adapter-killed, quota
   balance unchanged at 5.
6. Q48 single-use tokens lived in memory only. The store now takes a
   durable used-token file, appends and fsyncs before success, and a
   fresh store over the same file refuses the replay after restart.
   Tampered payload still fails the hash re-check.
7. Q31 report-a-problem needed operator role and the ten help
   articles were drafts inside the admin server. Articles now live in
   one shared module, published at GET /api/help on the public app,
   and signed-in users report at POST /api/support/report-problem.
   Drill: 10 published articles, anonymous 401, signed-in 201, bad
   tag 422. The separation test still holds: public app imports the
   shared module, never admin.
8. Q61 every abuse rule owner was unassigned-local. The solo operator
   is now the named owner on all five rules.
9. Supervisor kept only the public app alive, so admin stayed down
   after a VM restart. `scripts/localhost-supervisor.sh` now runs
   app 8788 and admin 8789, each restarting on its own. Admin holds
   with a clear log line when its password env is absent.
10. Q99 three different ADR 0001s in three places. All eight records
    now live in `docs/adr/` renumbered 0001 to 0008, old paths carry
    one-line pointers for one release.
11. Q100 two Definition of Done copies could drift. The pull request
    template is the one gate; the doc is now a pointer.
12. Q71 actions were tag-pinned. All five workflows now pin verified
    SHAs, app-ci and ci carry explicit contents-read permissions,
    Dependabot watches actions, pip and npm weekly, and QA uploads
    the CycloneDX SBOM as an artifact. Scan drill: 545 files,
    5 allowlisted, 30 OpenAPI paths, 47 manifests, 53 components,
    exit 0, SBOM file written.
13. Q101 merge_group trigger added to app-ci and qa. Inert until the
    merge queue is enabled in repository settings.

## Drills with measured results

- Q105 one-command setup, clean worktree, 17:40 WAT:
  `node app/beta-ops/scripts/setup-local.mjs` boots the public app on
  a scratch port, health ok mode local-beta, catalogue 30 paths,
  proof in 2776ms, exit 0. Nothing installed, zero dependencies.
- Q104 baseline gate: `files/tests/baseline.json` records zero known
  failures with owner and date. Empty input passes, one new failure
  line fails with exit 1 and names the test. CI runs the gate on the
  suite failure list.
- Q109 OpenAPI behind admin auth: anonymous 401, viewer 403, admin
  200, spec 3.1.0, 30 paths, title no longer says placeholder.
  Catalogue regenerated from the routes list.
- Q117 variance explainer at GET /api/explainer/accumulator-variance
  with the multiplication maths, plus the existing off-topic refusal
  and education replies in chat.
- Affected tests, one suite at a time under load: ops-drills 7,
  ops-security, ai-security 19, conversion 10, chat-agent and
  reviewer, 99 pass in the combined run; admin support 19 pass;
  public-app 7 pass. Security scan exit 0. Full engine suite not
  rerun in this slice; load and the green full run at a16da74 are
  the named basis, and CI plus the local gate remain the merge road.

## Still gated, exact blockers

- Q07 and Q75 real restore: the R2 repo archive exists and verified
  in bucket today, but binary download through the Cloudflare
  execute route fails (whole object stringified, invalid length).
  Restore extraction awaits the owner yes already recorded, then a
  dated restore with checksum and measured RTO closes both.
- Q82 paging, canaries, game day: supervisor and watchdog drills
  pass locally; no alert channel is wired and no page has been sent.
- Q31 rota staffing and in-window percent start at beta.
- Q48 browser card proof and vault key on staging.
- Q49 real screenshot fixtures through the vision path.
- Q51 settings surface, stored conversations, vendor deletion.
- Q57, Q100, Q101, Q102 repository settings: branch protection,
  required checks, merge queue, labels and project board are
  GitHub-side state a checkout cannot prove.
- Q17 signature, Q47 pen test and DAST, Q52 live red-team, Q53 host
  secret store, Q54 live identity, Q58 real provider fixtures,
  Q59 custody decision, Q62 live paging and counsel clock, Q77
  vendor exports, Q78 collector, Q79 live log route, Q103 contract
  and Playwright money paths, Q106 first deploy, Q108 real devices,
  Q14 phone UI and specialist review, Q19 real conversion preview
  and double opt-in email. Each stays PARTIAL or BLOCKED as audited.
