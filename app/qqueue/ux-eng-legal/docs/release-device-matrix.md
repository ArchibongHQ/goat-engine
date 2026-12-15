# Q108 Release checklist and device matrix
Devices: low-end Android, mid Android, iPhone Safari, desktop Chrome and Firefox.
Networks: throttled 3G profile and offline. One exploratory test charter per release.
Every severity 1 or 2 defect adds a regression test before the fix ships.
Release checks: WCAG gate green, never-say scan clean, flags audited for expiry, kill switches
tested, pending-payment and offline states seen on a real device, changelog written in plain words.
