# Deliver the daily G.O.A.T. board via iMessage — plan for approval

> Superseded note, 23 December 2026: iMessage is not a delivery channel in the canonical record. Board delivery stays on the channels named in `docs/canonical-decisions-2026-12-23.md`, and operator alerts are Slack only under C-11. This plan is history. Do not build from it.

**Date:** 1 Dec 2026 · **Status:** plan for Peter's approval — nothing implemented yet
**Goal:** the 06:00 WAT daily board (report + booked slip codes) also reaches Peter as an
iMessage, in addition to this chat.

## Hard facts (verified 1 Dec 2026)

- Muse has **no iMessage connection**. The only chat-connection provider Muse offers
  today is WhatsApp; Discord and SMS have no such connection. No iMessage connector
  or skill exists.
- **Sending a real iMessage from this Linux VM is impossible.** Apple has never
  shipped a personal-iMessage API. Every working route goes through a Mac signed
  into Peter's Apple ID.
- Peter's only paired device is his **iPhone XR (online)**. It advertises
  `message.draft` only. iPhones never advertise a send command, so a send needs a
  paired Mac.
- The daily pipeline currently delivers to this chat via scheduled jobs (04:15 main
  run, 22:00 early pass, 12:00 midday refresh). Adding iMessage means adding a
  delivery step to those jobs once a route exists.

## Option 1 — RECOMMENDED: paired Mac + Muse's native `imessage.send`

- How it works: the Muse Mac app exposes Messages through `imessage.*`. A paired Mac
  advertises `imessage.send`, so Muse on the Mac can send a real iMessage from
  Peter's Apple ID.
- What Peter must do:
  1. Pair a Mac with Muse (MacBook, iMac or Mac Mini — any Mac he owns).
  2. Enable the Messages permission in the Mac app's Settings.
  3. Set a one-time "always allow" for his own recipient address. This is
     available — Nigeria is not in the EU, where that setting is restricted.
  4. Keep the Mac on or wakeable at 06:00 WAT, when the board is delivered.
- What gets sent: text plus the slip codes, confirmed to work. The **HTML report as
  an attachment is UNVERIFIED for `imessage.send`**, so the safe form is codes +
  a short summary + a link to the hosted report. The full HTML attachment is only
  added if a live test proves it works.
- Cost: $0 if he already owns a Mac. No third party, no unofficial software, no
  Apple-ID risk.

## Option 2 — BlueBubbles on a Mac he owns

- How it works: BlueBubbles is a free, open-source macOS server that reads the Mac's
  Messages database (needs Full Disk Access) and exposes a REST API
  (`POST /api/v1/message/text` and `POST /api/v1/message/attachment`). Muse would
  call that API over a tunnel or Tailscale. Text AND files both work through it.
- What Peter must do: keep a Mac on 24/7 running the server, and hand Muse the
  server URL and password.
- Risks: unofficial. Documented Apple-ID ban risk, and macOS point releases break
  it (macOS Tahoe 26 changed the chat-GUID prefix). Latest release v1.9.9 (May 2025).
  A June 2026 feasibility review's verdict was NO-GO by default.
- Use only if Option 1 is impossible and he still wants native iMessage with file
  attachments.

## Option 3 — WhatsApp side chat (works today, no new hardware)

- How it works: connect WhatsApp in the Muse app. The WhatsApp guide confirms Muse
  can send images, video, audio, documents and self-contained HTML files, so the
  full report.html can go over as a document with the codes in the message.
- Catch: it is WhatsApp, not iMessage. Everything else about the delivery is the
  same (06:00 WAT, codes + report).
- Best fallback if there is no Mac.

## Option 4 — Email via Gmail (works today)

- How it works: report.html as an attachment, codes in the body, sent at 06:00 WAT.
- Needs Gmail connected to Muse. Same content as the other routes, different inbox.

## Option 5 — iPhone `message.draft` (works today, but not a delivery)

- How it works: Muse prepares the message as a draft on the iPhone. Peter opens
  Muse and taps Send every morning.
- Catch: it is a draft, not a delivery. If he does not tap Send, nothing arrives.

## Option 6 — SMS via Termii / Sendchamp (Nigeria, ~₦4–17 per SMS)

- How it works: a Nigerian SMS provider sends the codes as a text message.
- Catch: text only, green-bubble SMS, not iMessage. No report attachment.

## Not viable

- Apple Messages for Business: MSP-gated, and the customer must initiate. Not a
  route for scheduled delivery.
- Beeper: needs a Mac running anyway, and has no API for scheduled sending.
- Hosted "no-Mac" iMessage APIs: they send from the provider's numbers, not
  Peter's Apple ID. Unverified, not recommended.

## Decision needed from Peter

1. Does he have a Mac (MacBook / iMac / Mac Mini) that can be on or wakeable at
   06:00 WAT? If yes, Option 1.
2. If yes: which address should the iMessage go to — his phone number or his
   Apple ID email? And codes + summary + report link (safe), or the full HTML
   attachment (unverified until tested)?
3. If no Mac: WhatsApp (Option 3) or email (Option 4)?

## Implementation steps once approved

1. **Option 1:** Peter pairs the Mac and enables Messages permission. Muse verifies
   `imessage.send` is advertised on the paired Mac, then sends a live test iMessage
   (codes + summary + report link) to the chosen address and confirms receipt.
   If the HTML attachment is wanted, test it separately before relying on it.
2. **Option 3:** Peter connects WhatsApp in the Muse app. Muse sends a test message
   with the report.html document and confirms receipt.
3. **Option 4:** Peter connects Gmail. Muse sends a test email with the report
   attached and confirms receipt.
4. **Any option:** add the delivery step to the daily pipeline cron (04:15 run) so
   the 06:00 WAT delivery goes to both this chat and the new channel. Add it to the
   early-pass (22:00) and midday-refresh (12:00) crons only if Peter wants those
   there too.
5. First live delivery is watched: Muse confirms the message arrived and records
   any failure in the run log.
