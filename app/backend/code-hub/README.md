# Code Hub

Code Hub is a backend slice to help subscribers share and find today's betting codes with compulsory bookmaker labels and honest local action stubs.

Pure JavaScript ESM, in-memory, deterministic, no network, no dependencies.

## Rules

- Bookmaker is compulsory on every submission. Missing, empty, whitespace-only, or non-string bookmakers are rejected with `BOOKMAKER_REQUIRED`.
- Category must be one of `single`, `2-odds`, `3-odds`, `5-odds`, `10-odds`, `20-odds`, `50-odds`, `100-plus-odds`, `accumulator`.
- Code must be 4 to 32 characters, start alphanumeric, and contain only letters, digits, hyphens, or underscores. Codes are stored trimmed and uppercased. The same bookmaker, category, and code cannot be listed twice on one day.
- Listing is recency ranked: newest first, ties broken by later submission first. Optional `category` and `bookmaker` filters.
- Today only: an entry lives only on the Africa/Lagos calendar date it was submitted. Previous-day entries are removed on the next access, or explicitly with `pruneExpired()`.
- States: `visible`, `reported`, `hidden`, `removed`. Reporting moves a visible entry to `reported` (one active report per reporter). Moderation actions: `approve` and `restore` return an entry to `visible`, `hide` hides it reversibly, `remove` is terminal. Public listing shows visible and reported entries; `list({ moderator: true })` also shows hidden entries.
- Copy, convert, and book are deterministic local stubs: `network: false`, no fabricated converted or booking code (`convertedCode: null`, `bookingCode: null`), and booking never claims a bet was placed (`placed: false`). Converting to the same bookmaker returns `status: 'not-needed'`. Booking under a different bookmaker is rejected until conversion exists.

## Use

```js
import { createCodeHub } from './src/index.js';

const hub = createCodeHub(); // optional { now } clock for tests
const entry = hub.submit({
  bookmaker: 'SportyBet',
  category: '3-odds',
  code: 'ABC123',
  submitterId: 'user-1',
});
hub.list();
hub.copyCode(entry.id);
hub.convertCode(entry.id, { targetBookmaker: 'BetKing' });
hub.bookCode(entry.id);
hub.report(entry.id, { reporterId: 'user-2', reason: 'spam' });
hub.moderate(entry.id, { action: 'approve', moderatorId: 'mod-1' });
```

Errors are `CodeHubError` instances with a stable `code` field.

## Test

```bash
node --test
```
