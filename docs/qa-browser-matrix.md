# Browser, device and keyboard matrix (QA-020)

Status on 23 December 2026, Nigerian time: designed, not executed.
Every row says Not proven because no executed browser, device, or
keyboard evidence on the canonical surfaces was found in the audit
records. A row may change to Proven only with an evidence path in
backticks in the Evidence column, added in the same change as the
proof. The matrix check enforces that:

```bash
python3 .qa/qa_proof.py matrix-check --input docs/qa-browser-matrix.md \
  --require keyboard --require "small phone" --require Chrome \
  --require Safari --require Firefox --require "screen reader"
```

Dimensions every surface row must cover before it can be Proven:
Chrome on Android, Safari on iPhone, Firefox on desktop, and Chrome
on desktop; a small phone viewport (common Nigerian Android phones),
a large phone, a tablet, and a desktop width; keyboard only use
(tab order, visible focus, escape closes dialogs, no keyboard trap);
screen reader names for controls; slow network and offline reload;
and text zoom to 200 percent without lost content.

Two decisions block execution and are named, not assumed: which
browser automation tool is approved through the scan gate, or
whether launch proof stays manual; and the owner phone eye check on
the board report, which no automation replaces.

| Surface | Browsers and devices required | Keyboard and access required | Status | Evidence |
|---|---|---|---|---|
| Public home page | Chrome Android small phone, Safari iPhone, Firefox desktop, Chrome desktop | keyboard, screen reader, 200 percent zoom | Not proven | none yet |
| Subscriber board report | Chrome Android small phone, Safari iPhone, Firefox desktop, Chrome desktop | keyboard, screen reader, 200 percent zoom | Not proven | none yet |
| Free Trial reveal | Chrome Android small phone, Safari iPhone | keyboard, screen reader | Not proven | none yet |
| Payment and subscription | Chrome Android small phone, Safari iPhone, Chrome desktop | keyboard, screen reader | Not proven | none yet |
| Admin God Mode wall | Chrome desktop, Firefox desktop, tablet | keyboard, screen reader, 200 percent zoom | Not proven | none yet |
| In app support | Chrome Android small phone, Safari iPhone, Chrome desktop | keyboard, screen reader | Not proven | none yet |

Each executed row records the head, the device or emulator, the
browser version, and the date in Nigerian time beside the evidence
path. A screenshot alone is not keyboard proof; the keyboard pass is
recorded as the keys used and the focus order seen.
