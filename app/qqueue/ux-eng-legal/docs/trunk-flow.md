# Q101 Trunk flow and releases, Q102 task tracking
Short-lived feature branches off main, merge queue, branch rulesets, no direct commits to main.
Release notes from Conventional Commits, semantic tags drive deploys, user-facing changelog in
plain words. Task tracking stays lightweight: GitHub Issues and Projects, fixed labels, bug
response targets by severity, support reference IDs link to issues. A separate tracker only
when there are more than three builders. Gates: merge queue and rulesets are GitHub settings,
applied at repo setup time by the owner account; this doc is the spec they must match.
