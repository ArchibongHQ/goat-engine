# Self-hosted runner on the VM: standard CI road

Decision (29 Dec 2026): standard method permanently. Small pull
requests, draft first with affected tests, ready triggers the full
4-shard suite, merge queue, cancel superseded runs, path filters
for documentation. GitHub holds code only, never deployment.

## Why self-hosted
GitHub-hosted minutes are exhausted on this private repository.
Self-hosted runners do not use Actions minutes. The workflow reads
the repository variable CI_RUNNER: set it to self-hosted to use
the VM runner, delete it to fall back to ubuntu-latest hosted.

## Register the VM runner (owner step, one time)
1. GitHub repo Settings, Actions, Runners, New self-hosted runner,
   Linux x64. Copy the one-time token commands shown there. The
   token is entered on the VM only, never in chat or files.
2. On the VM, in a dedicated directory outside the live checkout,
   run the download and config commands with labels
   self-hosted,linux,x64,vm. Install as a service so it survives
   restarts, under a resource cap so CI cannot starve the board
   pipeline: at most 2 suite workers per shard job.
3. Set repository variable CI_RUNNER=self-hosted. Open a draft
   pull request and confirm the affected job runs on the VM, then
   mark ready and confirm 4 shard jobs run and report.

## Safety
Private repository only: never attach a self-hosted runner where
fork pull requests can trigger workflows. Workflow permissions stay
contents read. No deploy step exists in ci.yml. If the VM is off,
jobs queue; deleting CI_RUNNER returns to hosted runners once
minutes reset or are restored.
