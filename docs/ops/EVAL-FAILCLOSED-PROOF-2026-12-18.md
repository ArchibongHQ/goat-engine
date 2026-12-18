# Eval harness fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written.

Mapping: Q45 eval harness in `app/beta-ops/src/eval.mjs`. This slice
touches that file only, plus its new test file, this proof doc and
the writing scan list. The scorecard file, the blocked evaluators
branch and every claimed lane stay untouched.

## Gap found

The harness read bad evidence as good news. A case with no intent
and no utterance passed when the router also returned nothing,
because empty matched empty. A money flag written as the text
"false" counted as a money case. Repeated case ids inflated the
score. A set with no money cases at all reported the 95 percent
money bar as met, on no evidence.

Numeric grounding had the same shape. A missing reply read as a
clean reply with no numbers. Tool results passed as one string, or
as a list holding a missing value or an object, were coerced to
text and could ground a number. Values compared as raw text, so
2.5 did not match 2.50, while -5 matched 5 and .5 matched 5 once
the sign and the point were dropped by the number pattern. The
placeholder router also routed any object whose text form said
"pay", as if a person had typed it.

## Fix

In `app/beta-ops/src/eval.mjs`:

- Every case must be an object with non-empty text id, intent and
  utterance, a true or false money flag, and an id used once.
  Errors name the case number and the field, never the case body.
- The router must be a function. A router answer that is not
  non-empty text fails that case. It never passes it.
- The money bar needs money evidence. No money cases means the bar
  is not met and money accuracy stays null.
- Numeric grounding takes a real reply and a list of text tool
  results. Any other shape returns not ok. It does not throw, so
  the chat caller still gets a plain refusal.
- Numbers compare by value with the sign kept. 2.5 matches 2.50
  and 1,000 matches 1000.00. -5 does not match 5, and .5 does not
  match 5. The comparison is built as text, so long numbers keep
  every digit.
- The placeholder router routes real text only. Anything else is
  unknown.

Honest inputs keep their old answers. The seed Pidgin set still
scores 19 of 20 with the placeholder router, and a perfect router
still scores 100 percent with the money bar met.

## Proof

Six tests were written first in
`app/beta-ops/test/eval-failclosed.test.mjs` and seen red on the
old code, 1 of 6 passing. After the fix they pass 6 of 6, the
existing eval tests pass 3 of 3, the beta-ops suites pass 91 of
91, and the chat caller tests pass 22 of 22, all with
`node --test --test-concurrency=2` in a sparse checkout.

The security scan still exits 1 with four findings in files this
slice does not touch, and none in the eval harness. That red is a
pre-existing baseline, named here so nobody reads it as new.

## Still gated

This is a local harness. It does not prove a live router, a live
model, or a reviewed 300 case set. Those stay launch steps. This
slice only stops the harness from calling bad evidence a pass. It
claims no live proof.
