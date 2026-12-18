# WhatsApp parity with Telegram, CP-29, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice moves no item to done. It is built and tested locally only.

## Why this gap next

CP-25 landed in PR #638. CP-21 and CP-22, CP-24 and CP-27 already
have owners in flight, so this refill took CP-29. The daily board
already reached WhatsApp outside the subscriber app, and tracking
alerts already named WhatsApp as a channel, but a subscriber had no
WhatsApp link and no bot commands. Telegram had the account tools.
WhatsApp did not.

## What now works on localhost

- A signed in user starts WhatsApp linking from the dashboard and
  sends `/link CODE` on WhatsApp within 10 minutes. The code is
  stored hashed and works once. Five wrong codes in 10 minutes lock
  that number out of linking for 10 minutes and touch nobody else.
  A number already linked to another account is refused. Status and
  dashboard views show only the last four digits. The full number
  stays in the link row, where a sender needs it, and in the user
  own data export. Account deletion removes the link, pending codes
  and link attempts for that number.
- Telegram and WhatsApp now run through one bot dispatch in
  `app/public-app/chat-telegram.mjs`. The account, plan, quota,
  history and chat jobs are the same rows the web uses. A conversion
  on WhatsApp charges the same counter as a conversion on Telegram
  or web, on any attempt, and bad input burns nothing.
- Commands on both channels: `/board`, `/convert`, `/track`,
  `/account`, `/history`, `/status`, `/unlink` and `/help`, plus
  plain chat. Paused and self-excluded owners keep only `/help` and
  `/unlink`. Free Trial board access stays summary only, with no
  slip codes, and Free Trial still has no chat or conversion.
- `/board` reads the same tier fenced board as the web, including
  the active trial board rule. Paid slips carry the SportyBet label
  and load link. Empty categories stay empty. No board means the
  reply says so and invents nothing.
- `/track` watches supplied legs as Home v Away, market and
  selection, one leg per line. The watch names both Telegram and
  WhatsApp. `/track list`, `/track poll` and `/track stop ID` read
  and stop the same watches the web tracking routes use. Poll
  replies name delivery per channel. With no sender wired, each
  alert reads not sent with the reason.
- `POST /api/whatsapp/webhook` checks the secret header, dedupes
  the message id and has its own kill switch,
  `GOAT_WHATSAPP_BOT_DISABLED=1`, which spares the web and
  Telegram. It accepts the nested WhatsApp message shape and a
  plain local shape for tests. The reply rides back marked
  `sent: false` with `no_sender_wired`. Nothing here talks to
  WhatsApp and nothing claims a message was delivered.

## Exact remaining gates

- Live proof needs the WhatsApp business account, a public webhook
  URL, the webhook secret and sender credentials through Secure
  Vault, template approval where WhatsApp requires it, and a real
  phone check for link, board, convert, track alert and unlink.
- A pasted booking code still cannot be read back into legs. That
  gate is the same live, counsel cleared bookmaker adapter gate as
  CP-01. Convert and track take supplied legs until then, and no
  code is minted.
- Tracking alerts still depend on sourced scores from CP-11. A
  score is never guessed, and settlement stays with the scored
  record.
- Proven wording stays 8 bookies plus Betway by link.

## Tests

`app/public-app/test/whatsapp-parity-cp29.test.mjs`: hashed single
use link code, masked status, conflict refusal, five wrong codes
locking one number only, board text equal on WhatsApp and
Telegram, shared conversion quota and history channel, tracking
watch on both channels with list, poll delivery honesty and stop,
account, chat, history and help, unlinked, paused, self-excluded
and Free Trial fences, webhook dedupe with no delivery claim, and
the server routes with secret, kill switch, dashboard status and
unlink.
