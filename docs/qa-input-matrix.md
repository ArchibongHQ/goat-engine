# Input limit matrix (QA-019)

Status on 23 December 2026, Nigerian time: designed, not executed.
Every row says Not proven because no executed input limit evidence
was found in the audit records. A row may change to Proven only in
the same change that adds the named test, with the test path in
backticks in the Evidence column. The matrix check enforces that:

```bash
python3 .qa/qa_proof.py matrix-check --input docs/qa-input-matrix.md \
  --require empty --require oversized --require malformed \
  --require unicode --require boundary --require currency \
  --require "time zone"
```

Case classes every field row must cover before it can be Proven:
empty or missing, oversized (over the stated limit by one and by a
large factor), malformed (wrong type, wrong format, control
characters), unicode (accents, right to left text, emoji, combining
marks), and boundary (exactly at the limit, one under, one over).
Money fields add currency cases: wrong currency, fractional kobo,
negative, and zero. Date and time fields add time zone cases:
Nigerian time, UTC, a daylight saving zone, and a date at midnight
boundary. Provider fields add replayed and out of order payloads.

The Limit column says what a person must confirm from the product
code or a product decision. This matrix does not invent limits; a
limit read from code is recorded with the file that states it when
the row is executed.

| Field | Limit to confirm | Cases required | Status | Evidence |
|---|---|---|---|---|
| Email address | Maximum length and format rule | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Password | Minimum and maximum length | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Display name | Maximum length, allowed characters | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Phone number | Country format rule | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Amount and currency | Minimum, maximum, currency list | empty, oversized, malformed, boundary, currency | Not proven | none yet |
| Date, time and time zone | Accepted zones and range | empty, malformed, boundary, time zone | Not proven | none yet |
| Board or booking code | Length and character set | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Search and filter text | Maximum length | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Support message text | Maximum length | empty, oversized, malformed, unicode, boundary | Not proven | none yet |
| Provider webhook payload | Maximum size, signature rule | empty, oversized, malformed, replayed, out of order | Not proven | none yet |
| File upload | Maximum size, allowed types | empty, oversized, malformed, boundary | Not proven | none yet |
| Odds and other numbers | Range and precision | empty, oversized, malformed, boundary, negative, zero | Not proven | none yet |

Execution order when this runs: money and account fields first, then
board code, then provider payloads, then the rest. Each executed row
records the head, the environment, and the test identifier beside
the evidence path, in Nigerian time.
