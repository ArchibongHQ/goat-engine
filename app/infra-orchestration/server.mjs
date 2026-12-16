// Local beta server for infra, orchestration and chat.
// Run: node server.mjs  then http://127.0.0.1:8789/health
// Billing here is a labelled local placeholder: an x-goat-tier header
// stands in for a verified entitlement until Clerk plus payments wire
// in at deploy. Production mode fails closed without vendor keys.
import { createServer } from 'node:http';
import { createOrchestrator } from './core.mjs';

export function createApp({ env = process.env, providers } = {}) {
  const orch = createOrchestrator({
    env, providers,
    checkBilling: async ({ tier }) => ({ ok: tier !== 'free-trial', reason: 'unpaid' }),
  });
  const json = (res, status, body) => {
    res.writeHead(status, { 'content-type': 'application/json' });
    res.end(JSON.stringify(body));
  };
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    try {
      if (url.pathname === '/health') return json(res, 200, orch.health());
      if (url.pathname === '/ready') { const r = orch.ready(); return json(res, r.ready ? 200 : 503, r); }
      if (url.pathname === '/metrics') return json(res, 200, orch.metrics());
      if (url.pathname === '/api/schedule') return json(res, 200, { timezone: 'Africa/Lagos', schedules: orch.schedules });
      if (url.pathname === '/api/vendors') return json(res, 200, { mode: orch.config.mode, vendors: orch.config.vendors, deployTarget: orch.config.deployTarget });
      if (url.pathname === '/api/chat' && req.method === 'POST') {
        let raw = ''; for await (const c of req) raw += c;
        const body = raw ? JSON.parse(raw) : {};
        const job = orch.enqueueChat({ userId: body.userId || 'local-user', tier: body.tier || 'odogwu',
          countryCode: body.countryCode || 'NG', message: body.message || '', tool: body.tool || null,
          idempotencyKey: body.idempotencyKey || null });
        const drained = await orch.drain();
        const done = orch.queue.get(job.id);
        return json(res, 200, { job: done, drained: drained.processed });
      }
      return json(res, 404, { ok: false, reason: 'not_found' });
    } catch (err) {
      orch.logger.error('server.error', { message: String(err?.message || err) });
      return json(res, 500, { ok: false, reason: 'server_error' });
    }
  });
  return { server, orch };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const { server, orch } = createApp();
  const port = Number(process.env.PORT || 8789);
  server.listen(port, '127.0.0.1', () => {
    console.log(`infra-orchestration local beta on http://127.0.0.1:${port} mode=${orch.config.mode} ready=${orch.config.ready}`);
  });
}
