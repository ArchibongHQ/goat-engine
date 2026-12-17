# Telegram converter bot (CP-05), 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## Why this gap next

CP-07 and CP-20 landed in PR #625. CP-13, A11 and the deploy slice
are in flight with other owners, and PR #616 stays blocked and
untouched. CP-05 was the next P0 gap with no owner: the bot existed
for board delivery, but `/convert` was a stub that said conversion
was not live yet, and the linked Telegram dispatch had no convert
command at all. A message that was not a known command fell through
to analysis chat.

## What now works on localhost

- A linked user sends `/convert Bet9ja` and then one leg per line
  as `fixture | market | selection`. Targets are Bet9ja, 1xBet,
  BetKing, MSport, Betano and Premier Bet. The reply comes back in
  the same chat. Group commands with a bot suffix work, and the
  webhook result carries the chat id so the sender replies in the
  group, not only in a private chat.
- The run uses the same local conversion shape as the web guest
  tool and fan-out: same mapping table, same stub adapters, only
  1x2 carries today. No live bookmaker call is made and no code is
  minted. Each skipped leg keeps its reason in plain words.
- Quota is the shared web counter. A real attempt charges before
  it runs, so failed and partial attempts count. Bad input, an
  unknown bookmaker, Betway by link, SportyBet as its own target
  and a bare pasted code are refused first and burn nothing.
- Unlinked users get the link step. Paused and self-excluded
  owners get the same refusal as chat. Free Trial has no
  conversion capability and is told to subscribe on the web.
- The bot skeleton command shows the same format and link step.
  It converts only when a caller injects a converter with gating
  already done, so there is no second, ungated path.

## Exact remaining gates

- A pasted booking code still cannot be resolved to legs offline.
  That needs the live, counsel-cleared bookmaker adapters, the
  same gate as CP-01. Until then the user sends legs, and the
  reply says no code was minted.
- Live proof needs the deployed bot with its token set through
  Secure Vault, a public webhook, and a real group chat check.
  Nothing here talks to Telegram.
- Proven wording stays 8 bookies plus Betway by link.

## Proof commands

node --test app/conversion/test/telegram-convert.test.js
node --test app/public-app/test/telegram-convert-cp05.test.mjs
node --test app/bot/test/*.js app/conversion/test/*.js app/public-app/test/chat-telegram.test.mjs
