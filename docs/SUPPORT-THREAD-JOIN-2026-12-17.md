# Admin support queue joined to user threads, 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-18, support that answers in thread, had two halves that never
met. A user report opened a stored thread with a reference in the
public app. The admin support queue held only placeholder items,
and its send stayed queued-not-sent. No staff reply could reach
the user.

## What now works on localhost

- The supervisor already exports GOAT_LOCAL_DB to both the public
  app (8788) and admin (8789). That shared local store file is
  now the join. When admin has it, GET /api/support lists real
  user threads under their reference, with the message history,
  next to any placeholder items. It reports joined: true.
- The flow keeps its gates. An operator prepares a draft, only
  the owner role (admin, stepped up) approves or rejects, and
  send delivers the reply into the same user thread. The thread
  reads answered, the reply is marked from support, and the
  audit log records support.reply_sent with the reference.
- The user replying again puts the thread back to pending in
  both surfaces. A closed thread refuses delivery. A second send
  with nothing approved is refused.
- Placeholder items are unchanged. Their send stays
  queued-not-sent and says so. No auto-send path exists.
- Admin without GOAT_LOCAL_DB says it is not joined, in the rule
  text and joined: false. A corrupt shared store returns 503
  support_store_corrupt. It never claims an empty queue.
- Neither process can clobber the other. Admin re-reads the file
  before each queue write. The public app reloads threads before
  support reads and merges threads on every save, so a session
  touch cannot wipe queue state or a staff reply. Account delete
  purges the user threads and the merge cannot resurrect them.

## Exact remaining gates

- Live proof still needs the deployed app and admin with real
  accounts and the database. The file seam is replaced by the
  database adapter at deploy. Nothing here needs a vendor key, a
  purchase or a phone check.
- Email support stays behind the Resend and domain gates. The
  in-app thread is the delivery that works now.
- Cancellation records share the thread collection but carry no
  reference or message, so they stay out of this queue until
  they get a thread shape of their own.

## Proof commands

node --test app/admin-ui/test/support-thread-join.test.mjs
node --test app/admin-ui/test/ app/public-app/test/subscriber-ledger-support.test.mjs
