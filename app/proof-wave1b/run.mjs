// Wave 1B proof runner. Prints one JSON record and exits non-zero
// if any harness check fails. Product findings and blocked items
// are printed in full. A green harness never means the product is
// deployed, live or proven with real users.
//
// Run from app/: node proof-wave1b/run.mjs
import { runGodModeProof } from './godmode-proof.mjs';
import { runAccessMatrix } from './access-matrix.mjs';
import { runPaperclipProof } from './paperclip-proof.mjs';
import { runRewardsTrustProof } from './rewards-trust-proof.mjs';

const godMode = runGodModeProof();
const access = runAccessMatrix();
const paperclip = await runPaperclipProof();
const rewardsTrust = runRewardsTrustProof();
const harnessOk = godMode.harnessOk && access.harnessOk
  && paperclip.harnessOk && rewardsTrust.harnessOk;
console.log(JSON.stringify({
  fake: true,
  note: 'Local fake proof only. Not deployed, not live, no real user, '
    + 'no real Paperclip, no booking, no purchase.',
  harnessOk,
  godMode: { checks: godMode.checks, moneyByRole: godMode.moneyByRole,
    productFindings: godMode.productFindings,
    deployedProof: godMode.deployedProof },
  access: { catalogueSize: access.catalogueSize,
    ownerAllowed: access.ownerAllowed,
    rowsPassed: access.rows.filter((r) => r.pass).length,
    rowsTotal: access.rows.length, observations: access.observations,
    deployedProof: access.deployedProof },
  paperclip: { checks: paperclip.checks,
    realProvisioning: paperclip.realProvisioning,
    realConnection: paperclip.realConnection },
  rewardsTrust: { checks: rewardsTrust.checks,
    blocked: rewardsTrust.blocked },
}, null, 2));
process.exit(harnessOk ? 0 : 1);
