# Push subscription bounds, Q86

Date: 18 December 2026, WAT. Stage: built locally, not live, not proven.

## What changed

The push subscription store in `app/public-app/first-run.mjs` held
whatever a signed-in user sent, for as many endpoints as they cared
to add. The store lives in memory until deploy, and the endpoint it
stores is the address a future sender will call. Both facts need
bounds now, before sending is wired.

`createPushStore.subscribe` now refuses, and stores nothing, when:

- the endpoint is not a string, or runs past 2048 characters
  (`invalid_endpoint`);
- the endpoint is not https (`endpoint_must_be_https`, unchanged);
- the URL carries a username or password, or the host is localhost,
  a loopback, private, link local or unique local address
  (`endpoint_not_public`);
- a key is missing (`keys_required`, unchanged) or is not a short
  base64url string of 8 to 256 characters (`keys_invalid`);
- the user already holds 10 subscriptions and this endpoint is new
  (`too_many_subscriptions`).

Re-subscribing a stored endpoint still works at the cap, because a
browser refreshes its keys on the same endpoint. That refresh is not
a new slot. The cap is per user. Unsubscribe now needs a string
endpoint and still only removes the caller's own subscription.

## What did not change

Nothing is sent. Push sending stays gated on an HTTPS origin and
VAPID keys through Secure Vault at deploy, and the config endpoint
still says so. Only the endpoint and the two public keys are stored;
anything else the client sends is dropped, as before. No route,
payload shape or permission rule changed.

## Honest limits

A public hostname that resolves to a private address is not caught
here. That check belongs in the sender at call time, where DNS
answers exist. The bounds here stop stored junk and literal local
addresses, and cap memory per account. Live proof needs the deploy
gate above, so this stays BUILT.

## Proof

`app/public-app/test/push-bounds-q86.test.mjs` covers refused
endpoints, refused keys, the per user cap with replay at cap, and
unsubscribe ownership. It failed before the change and passes after.
`app/public-app/test/first-run.test.mjs` still passes, so the served
Q86 shape is unchanged.
