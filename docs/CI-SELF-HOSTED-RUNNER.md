# Self-hosted runner on the VM: standard CI road

Decision (29 Dec 2026): standard method permanently. Small pull
requests, draft first with affected tests, ready triggers the full
4-shard suite, merge queue, cancel superseded runs, path filters
for documentation. GitHub holds code only, never deployment.

## Why self-hosted
GitHub-hosted minutes are exhausted on this private repository. The
workflows read the repository variable `CI_RUNNER`: set it to
`self-hosted` to use the VM runner, delete it to fall back to
`ubuntu-latest` hosted. Every workflow under `.github/workflows/`
uses the same switch, including `ci-gates.yml`, `app-ci.yml` and
`qa.yml`.

## Host preparation (Ubuntu 24.04, WSL or VM)

Run these in the Linux shell, never in a file or chat. No token is
stored in the repository or in shell history.

1. Install WSL Ubuntu 24.04 from an elevated Windows terminal if the
   host is Windows:
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
   Reboot if asked, open the Ubuntu terminal and create the user.
2. Inside Ubuntu 24.04 enable systemd and base packages:
   ```bash
   sudo tee /etc/wsl.conf >/dev/null <<'EOF'
   [boot]
   systemd=true
   EOF
   ```
   Then from Windows `wsl --shutdown`, reopen Ubuntu and run:
   ```bash
   sudo apt-get update
   sudo apt-get install -y git python3 python3-venv python3-pip curl ca-certificates
   curl -fsSL https://deb.nodesource.com/setup_26.x | sudo -E bash -
   sudo apt-get install -y nodejs
   git --version && python3 --version && node --version
   ```
   `systemctl is-system-running` should report `running` or
   `degraded`, not `offline`.
3. Install the GitHub Actions runner in a dedicated directory outside
   the live checkout, for example `~/actions-runner-hp-goat`.
   Download the Linux x64 runner from the repository Settings,
   Actions, Runners page. Configure it as `hp-goat` with labels
   `self-hosted,linux,x64,hp`.
4. Enter the one-time registration token at the terminal prompt only.
   Never paste it into chat, a file, a commit or a PR:
   ```bash
   ./config.sh --url https://github.com/ArchibongHQ/goat-engine \
     --token <enter at terminal prompt> \
     --name hp-goat --labels self-hosted,linux,x64,hp \
     --work _work --unattended
   ```
   Confirm the runner shows `hp-goat` with labels
   `self-hosted`, `linux`, `x64`, `hp` in repository settings.
5. Install as a service so it survives restarts:
   ```bash
   sudo ./svc.sh install "$USER"
   sudo ./svc.sh start
   sudo ./svc.sh status
   ```
   Cap concurrent suite workers at two per shard: the workflow sets
   `GOAT_SUITE_JOBS: "2"` and each job timeout is 15 to 30 minutes.
6. Set the repository variable:
   ```bash
   gh variable set CI_RUNNER --body self-hosted
   ```
   Or set it in Settings, Secrets and variables, Actions, Variables.

## Proof steps after the runner is online

1. Draft affected proof: open a draft pull request that changes one
   mapped test. The `affected` job should run on `hp-goat` and list
   only the selected module. A docs-only draft should print
   `docs only, nothing affected` and exit 0.
2. Ready 4-shard proof: mark the pull request ready. Four `test (0)`
   to `test (3)` jobs should run on `hp-goat`, each with
   `GOAT_SUITE_SHARD=<i>/4` and two workers, and all four should
   report.
3. Cancel proof: push a second commit while a run is queued or
   running. The earlier run should show `cancelled` because every
   workflow sets `cancel-in-progress: true`.
4. Gates proof: `CI gates (U5)` should also run on `hp-goat` and pass
   all Q57, Q58, Q71, Q97, Q100 and Q104 steps.

## Local proof available without the runner

- `python3 -m unittest tests.test_affected_tests_20261229` proves the
  affected selector rules.
- `python3 -m unittest tests.test_ci_runner_contract_20261229` proves
  every workflow uses the runner switch, draft uses the base SHA,
  four shards cover every module exactly once, bad shard specs are
  refused, cancel is enabled and no deploy command exists.

## Blocker on the Windows workstation (29 Dec 2026)

The Windows host used for the local close-out has no WSL
distribution, is not running an elevated shell and reports hardware
virtualization disabled for the processor. The runner token is also
owner-only and must be typed by the owner in the terminal. Those
steps cannot be completed from this session; they remain owner steps
on the Linux VM or after WSL is installed with elevation.

## Safety
Private repository only: never attach a self-hosted runner where
fork pull requests can trigger workflows. Workflow permissions stay
contents read. No deploy step exists in the workflows. If the VM is
off, jobs queue; deleting `CI_RUNNER` returns to hosted runners once
minutes reset or are restored.
