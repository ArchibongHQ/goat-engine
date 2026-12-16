// One-command local setup check (Q105): node version, zero dependencies,
// mocked providers by default, tests are the proof. No network, no secrets.
import { adapterStatus, missingConfig } from '../src/ops-security.mjs';

const major = Number(process.versions.node.split('.')[0]);
console.log(`node ${process.versions.node} ${major >= 20 ? 'ok' : 'TOO OLD, need 20+'}`);
console.log('providers (names only):', JSON.stringify(adapterStatus(process.env)));
console.log(`unconfigured env names (local placeholder mode): ${missingConfig(process.env).join(', ') || 'none'}`);
console.log('next: npm test && npm run scan && npm run drill');
process.exit(major >= 20 ? 0 : 1);
