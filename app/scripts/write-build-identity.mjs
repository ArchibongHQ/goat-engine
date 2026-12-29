// Production packaging command for app/build-identity.json.
// Purpose: write the artefact manifest from an independent operator
// record after verifying a clean checkout at that exact commit.
// The command accepts only the record path. It accepts no direct
// commit, identity root, output path, or environment expectation,
// so packaging cannot assert the identity it is meant to prove.
import { pathToFileURL } from 'node:url';
import {
  writeBuildIdentityManifest,
} from '../build-identity-packaging.mjs';

// Parse command arguments. Input: arguments after the script name.
// Output: the explicit operator record path, or a named refusal for
// any other shape, including a direct expected commit or root seam.
export function parseWriteBuildIdentityArgs(args = []) {
  if (args.length === 2 && args[0] === '--expected-build-record'
    && typeof args[1] === 'string' && args[1].trim() !== '') {
    return Object.freeze({
      ok: true, recordPath: args[1], reason: null,
    });
  }
  return Object.freeze({
    ok: false,
    recordPath: null,
    reason: 'usage: write-build-identity --expected-build-record <absolute-path>',
  });
}

if (process.argv[1]
  && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const parsed = parseWriteBuildIdentityArgs(process.argv.slice(2));
  if (!parsed.ok) {
    console.error(parsed.reason);
    process.exit(2);
  }
  const result = writeBuildIdentityManifest({
    recordPath: parsed.recordPath,
  });
  console.log(JSON.stringify(result));
  process.exit(result.ok ? 0 : 2);
}
