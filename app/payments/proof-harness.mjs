// B58 offline payment proof harness, 18 Dec 2026.
//
// Proves the money gate with fake signed webhooks only. No provider
// key is read, nothing is sent, no checkout is initialized and no
// money moves. The fetch seam counts calls and throws, so any
// network attempt fails the proof instead of hiding. Checkouts are
// seeded straight into the memory store, which is why initialize
// stays at zero: the webhook path is the thing under proof.
//
// Live proof is a separate count and stays 0 here. It needs the
// owner to confirm a test mode run with real test keys through the
// Secure Vault. This harness never claims that step.
import { createHmac } from 'node:crypto';
import { createPayments } from './payments.mjs';
import { createMemoryStore } from './store.mjs';
import { flutterwaveSecondRail } from '../blocked-slice/index.mjs';

// Fake values only. They sign local fakes and are never sent out.
const FAKE_PAYSTACK_SECRET = 'fake-offline-paystack-webhook-secret';
const FAKE_FLUTTERWAVE_HASH = 'fake-offline-flutterwave-verif-hash';

const checkout = (reference, userId, provider, nowMs) => [reference, {
  reference, userId, tier: 'jjc', days: 1, provider,
  amountMinor: 20000, currency: 'NGN', status: 'pending', createdAtMs: nowMs,
}];

export function runPaymentProofHarness({ nowMs = Date.now() } = {}) {
  let networkCalls = 0;
  let initializeCalls = 0;
  const fetchImpl = async () => {
    networkCalls += 1;
    throw new Error('offline proof harness: network is forbidden');
  };
  // No secret key, so the rail is not configured and cannot
  // initialize. The webhook hash check still runs for real.
  const rail = flutterwaveSecondRail({
    env: { FLUTTERWAVE_WEBHOOK_HASH: FAKE_FLUTTERWAVE_HASH },
    fetchImpl,
  });
  const secondRail = {
    ...rail,
    initialize: async (...args) => { initializeCalls += 1; return rail.initialize(...args); },
  };
  const store = createMemoryStore();
  store.save({
    version: 1,
    checkouts: [
      checkout('proof_paystack_1', 'proof-paystack-user', 'paystack', nowMs),
      checkout('proof_flutter_1', 'proof-flutter-user', 'second-ngn', nowMs),
    ],
    entitlements: [], seenEvents: [], mismatches: [], auditLog: [],
    usage: [], confirmCards: [], creditedBoards: [], disputes: [],
  });
  const pay = createPayments({
    now: () => nowMs, env: {}, fetchImpl, store, secondRail,
    webhookSecret: FAKE_PAYSTACK_SECRET,
  });

  const checks = [];
  const check = (name, pass, detail) => checks.push({ name, pass: Boolean(pass), detail });
  const tier = (userId) => pay.snapshot(userId).tier;
  const expiry = (userId) => pay.snapshot(userId).expiresAtMs ?? null;

  const paystackBody = (id, amount) => JSON.stringify({
    event: 'charge.success',
    data: { id, reference: 'proof_paystack_1', amount, currency: 'NGN', status: 'success' },
  });
  const signPaystack = (raw) => createHmac('sha512', FAKE_PAYSTACK_SECRET).update(raw).digest('hex');

  let raw = paystackBody('evt_pay_bad', 20000);
  let r = pay.handleWebhook(raw, 'bad-signature', { provider: 'paystack' });
  check('paystack bad signature grants nothing',
    r.reason === 'bad_signature' && tier('proof-paystack-user') === 'free-trial', r.reason);

  raw = paystackBody('evt_pay_under', 10000);
  r = pay.handleWebhook(raw, signPaystack(raw), { provider: 'paystack' });
  check('paystack signed underpaid grants nothing',
    r.entitlementGranted === false && tier('proof-paystack-user') === 'free-trial', r.reason);

  raw = paystackBody('evt_pay_exact', 20000);
  r = pay.handleWebhook(raw, signPaystack(raw), { provider: 'paystack' });
  const paystackExpiry = expiry('proof-paystack-user');
  check('paystack signed exact grants once',
    r.entitlementGranted === true && tier('proof-paystack-user') === 'jjc' && paystackExpiry === nowMs + 86400e3, r.reason || 'granted');

  r = pay.handleWebhook(raw, signPaystack(raw), { provider: 'paystack' });
  check('paystack replay deduped',
    r.deduped === true && expiry('proof-paystack-user') === paystackExpiry, 'same event id');

  const flutterBody = (id, amountNaira) => JSON.stringify({
    event: 'charge.completed',
    data: { id, tx_ref: 'proof_flutter_1', amount: amountNaira, currency: 'NGN', status: 'successful' },
  });

  raw = flutterBody(9001, 200);
  r = pay.handleWebhook(raw, 'wrong-hash', { provider: 'second-ngn' });
  check('flutterwave wrong hash grants nothing',
    r.reason === 'bad_signature' && tier('proof-flutter-user') === 'free-trial', r.reason);

  raw = flutterBody(9002, 100);
  r = pay.handleWebhook(raw, FAKE_FLUTTERWAVE_HASH, { provider: 'second-ngn' });
  check('flutterwave signed underpaid grants nothing',
    r.reason === 'underpaid' && r.topUpMinor === 10000
      && tier('proof-flutter-user') === 'free-trial', r.reason);

  r = pay.handleWebhook(raw, FAKE_FLUTTERWAVE_HASH, { provider: 'second-ngn' });
  check('flutterwave underpaid replay deduped',
    r.deduped === true && tier('proof-flutter-user') === 'free-trial', 'same event id');

  raw = flutterBody(9003, 100);
  r = pay.handleWebhook(raw, FAKE_FLUTTERWAVE_HASH, { provider: 'second-ngn' });
  const flutterExpiry = expiry('proof-flutter-user');
  check('flutterwave top up grants once',
    r.entitlementGranted === true && tier('proof-flutter-user') === 'jjc' && flutterExpiry === nowMs + 86400e3, r.reason || 'granted');

  r = pay.handleWebhook(raw, FAKE_FLUTTERWAVE_HASH, { provider: 'second-ngn' });
  check('flutterwave replay deduped',
    r.deduped === true && expiry('proof-flutter-user') === flutterExpiry, 'same event id');

  // A Paystack signed body naming the Flutterwave checkout must not
  // grant on the Paystack route, and the reverse hash must not
  // satisfy Paystack either.
  const cross = JSON.stringify({
    event: 'charge.success',
    data: { id: 'evt_cross', reference: 'proof_flutter_1', amount: 20000, currency: 'NGN', status: 'success' },
  });
  r = pay.handleWebhook(cross, signPaystack(cross), { provider: 'paystack' });
  check('cross rail webhook grants nothing',
    r.entitlementGranted === false && expiry('proof-flutter-user') === flutterExpiry, r.reason);

  check('no network and no initialize', networkCalls === 0 && initializeCalls === 0,
    `network ${networkCalls}, initialize ${initializeCalls}`);

  return {
    ok: checks.every((c) => c.pass),
    offline: true,
    networkCalls,
    initializeCalls,
    liveProofCount: 0,
    blocker: 'Live proof needs owner test mode confirmation with real test keys via Secure Vault. Count stays 0 until then.',
    checks,
  };
}

// Run it directly for a quick offline proof printout.
if (import.meta.url === `file://${process.argv[1]}`) {
  const report = runPaymentProofHarness();
  for (const c of report.checks) console.log(`${c.pass ? 'PASS' : 'FAIL'} ${c.name} (${c.detail})`);
  console.log(`offline ${report.offline}, network ${report.networkCalls}, initialize ${report.initializeCalls}, live proof count ${report.liveProofCount}`);
  console.log(report.blocker);
  process.exit(report.ok ? 0 : 1);
}
