// Production backend closeout command.
// Purpose: observe backend proof with the expected commit read only
// from an independent operator record. The command accepts no direct
// expected commit, identity root seam, or environment expectation.
// Exit 0 means api_health bound honestly; backend readiness can
// still be false by name, for example without board pipeline proof,
// and spend stays false in the printed verdict.
import { pathToFileURL } from 'node:url';
import {
  backendPreparedHeads,
} from '../public-app/prepared-heads-backend-caller.mjs';

// Parse command arguments. Input: arguments after the script name.
// Output: the explicit operator record path, or a named refusal for
// any other shape, including a direct expected commit or root seam.
export function parseBackendPreparedHeadsArgs(args = []) {
  if (args.length === 2 && args[0] === '--expected-build-record'
    && typeof args[1] === 'string' && args[1].trim() !== '') {
    return Object.freeze({
      ok: true, recordPath: args[1], reason: null,
    });
  }
  return Object.freeze({
    ok: false,
    recordPath: null,
    reason: 'usage: backend-prepared-heads --expected-build-record <absolute-path>',
  });
}

if (process.argv[1]
  && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const parsed = parseBackendPreparedHeadsArgs(process.argv.slice(2));
  if (!parsed.ok) {
    console.error(parsed.reason);
    process.exit(2);
  }
  const result = await backendPreparedHeads({
    expectedBuildRecordPath: parsed.recordPath,
  });
  console.log(JSON.stringify({
    backend: result.backend,
    evidence: result.evidence,
    checks: result.checks,
    build_id: result.build_id,
    build_source: result.build_source,
    checkout_head: result.checkout_head,
    expected_build_id: result.expected_build_id,
    expected_build_source: result.expected_build_source,
    expected_build_record_reason:
      result.expected_build_record_reason,
    build_binding: result.build_binding,
    ready: result.ready,
    spend_allowed: result.spend_allowed,
  }));
  process.exit(result.evidence.api_health ? 0 : 2);
}
