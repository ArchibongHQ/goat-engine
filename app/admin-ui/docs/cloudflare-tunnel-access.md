# Admin access prep: Cloudflare Tunnel plus Access

Status: prep only. Nothing here is created, bought or deployed. The admin
stays on `http://127.0.0.1:8789` on this machine until Peter says go.
The domain is not bought yet, so there is no hostname to protect today.

## Why this shape

The admin must never sit on the public internet. Two locks, in this order:

1. Cloudflare Access decides who may even reach the admin. Deny by default.
   Only Peter's email is allowed, proved by a one-time PIN sent to that
   mailbox, or by an identity provider with MFA.
2. The admin's own login still applies after that. Access does not replace
   it. A person needs both: Peter's mailbox or MFA, then the admin password
   Peter set himself with `scripts/restart-local-admin.mjs`.

Cloudflare Tunnel is the road between them. The `cloudflared` program on
this machine dials out to Cloudflare. No inbound port opens, and the admin
keeps binding loopback only (`127.0.0.1:8789`). The tunnel origin is that
loopback address and nothing else.

Cost check at setup time: the Zero Trust free plan has covered small teams
(up to 50 users) and Tunnel is included. Confirm the current free limits on
Cloudflare's pricing page before creating anything. If a payment method or
an upgrade is asked for, stop and ask Peter. No spend is approved here.

## Order of work when Peter says go

Access first, hostname second. Publishing the hostname before the Access
application exists would leave a window where anyone could reach the login
page.

1. Peter signs in to Cloudflare himself. Any one-time code goes to Peter,
   never through chat. Create the Zero Trust organisation if asked.
2. Access, Applications, add a self-hosted application:
   - Name: `Defter admin`
   - Public hostname: `admin.<owned domain>`, whole hostname, no path
     limit. A path-only rule would leave `/api` outside the lock.
   - Session duration: 8 hours.
   - Login method: one-time PIN to start, or Google/GitHub identity with
     MFA if Peter prefers. Never allow "any email" as a rule.
   - Policy: Allow, Include, Emails, Peter's email only. No Bypass policy.
     No service token: nothing automated needs to reach the admin.
3. Install `cloudflared` on this machine and create a named tunnel, for
   example `defter-admin`. Peter runs the browser sign-in step himself
   (`cloudflared tunnel login`). The tunnel credentials file it writes is a
   secret: keep it outside the repo, mode 600, never in chat or logs.
4. Point the tunnel at the loopback admin only. Config shape, with the real
   tunnel id and hostname filled in at setup time, kept outside the repo:

   ```yaml
   tunnel: <tunnel-id>
   credentials-file: <path outside the repo, mode 600>
   ingress:
     - hostname: admin.<owned domain>
       service: http://127.0.0.1:8789
     - service: http_status:404
   ```

5. Route DNS for the hostname to the tunnel
   (`cloudflared tunnel route dns defter-admin admin.<owned domain>`).
6. Prove it before calling it done, in a private browser window:
   - Opening the hostname asks for Access sign-in first. The admin login
     page is not visible before that.
   - A different email gets no way in.
   - Peter's email plus one-time PIN reaches the admin login, and the admin
     password is still required.
   - Anonymous `GET /api/milestones` through the hostname is blocked by
     Access, and on loopback it still returns 401.
   - The admin still listens on `127.0.0.1` only. No new public port.

## Rules that do not bend

- Never bind the admin to `0.0.0.0`, and never add a port forward.
- Never a Bypass policy, never an allow rule for a whole email domain.
- Tunnel credentials and the admin password never enter the repo, chat,
  logs or screenshots.
- If the tunnel is ever suspected exposed, delete the tunnel and the Access
  application first, then investigate. The admin keeps working on loopback.
- This prep does not buy the domain, create the tunnel, or change DNS.
  Each of those waits for Peter's word.
