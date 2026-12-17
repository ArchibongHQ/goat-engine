# Deploy prep: Coolify, domain, phone proof

No spend in this prep. Live payments off, test mode only.

## Localhost supervisor

App died on VM restart with no supervisor. Start once per VM boot:

    nohup scripts/localhost-supervisor.sh > /tmp/goat-localhost.log 2>&1 &

It restarts the app 3 seconds after any crash, keeps local DB path,
Gemini and Paystack test helpers wired by path, no secret values.

Proof: `curl http://127.0.0.1:8788/health` returns ok true.
Phone-ready: `node deploy/phone-ready-check.mjs` checks health,
viewport meta, charset, page under 500 KB. Real phone proof still
needs the public URL below, VM localhost cannot open on Peter phone.

## Public deploy, Coolify

1. Oracle free Frankfurt first, Peter present for card check and OTP,
   try up to 3 days. Hetzner fallback only after that, cap 25 euro
   per month before VAT. No paid upgrade without Peter.
2. Install Coolify, SSH key only, firewall 80 and 443.
3. New resource from `deploy/docker-compose.coolify.yml`, domain
   getdefter.app, port 8788, free certificate.
4. Secrets in Coolify environment only, never in repo or image.
   App binds 0.0.0.0 in container through HOST env, localhost
   default stays 127.0.0.1.
5. Health check `/health`, rollback is previous image.
6. Proof on Peter phone: domain opens with padlock, register,
   board, Gemini chat, Paystack test checkout and verify.

## Domain getdefter.app, purchase ready

Pending Peter payment only. Checked 16 Dec 2026: Porkbun $8.75
year one, $14.93 renewal, free WHOIS privacy, max approved $10.
Steps when Peter approves payment: Porkbun sign in, pause on OTP
for Peter code, buy 1 year, verify registration, registrar lock,
auto renew on, WHOIS privacy on, DNS A record to server, then
Coolify certificate. Do not buy defter.app or defter.ai, both taken.

## Gates that stay shut

Live money, live Paystack, public beta users: entity, bank, tax,
counsel text, Paystack compliance. Deploy proof uses test mode.
