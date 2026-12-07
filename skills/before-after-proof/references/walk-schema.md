# Walk schema

One JSON file per walk. The same file drives the before and the after recording; differences between the
versions go into `only` and per-side overrides, never into a second file.

```json
{
  "id": "order-form",
  "title": "Order request with phone number",
  "description": "One line: what the walk does.",
  "goal": "The order form asks for a phone number. Sending a request must work as before.",
  "changes": ["New field \"Phone\" (step \"Enter a phone number\", after only)", "Unchanged: send, confirmation"],
  "viewport": { "width": 1920, "height": 1400 },
  "holdMs": 1200,
  "timeoutMs": 30000,
  "expectTimeoutMs": 5000,
  "locale": "en-GB",
  "timezoneId": "Europe/Vienna",
  "setup": [ { "caption": "Log in", "action": "goto", "value": "/login" } ],
  "steps": [ { "caption": "Open the order form", "action": "goto", "value": "/", "expect": [{ "visible": "h1" }] } ]
}
```

## Walk fields

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Letters, digits, `.`, `_`, `-`. Names the output folder and the mp4. |
| `title` | yes | Title card and review page heading. |
| `description` | no | One line on the title card and the review row. |
| `goal` | yes | What the change is meant to achieve on this screen, in the reviewer's words, or that no change is intended. First thing in the review row. |
| `changes` | no | List of non-empty strings: the concrete differences to look for. Missing or empty: the row says "No visible change intended; this walk guards against regressions." |
| `viewport` | no | Recording size. Default 1920x1400 (tall enough for grids; 1080 cut grids off). |
| `holdMs` | no | Default pause after each step so the viewer can read it. Default 1200. |
| `timeoutMs` | no | Playwright action timeout. Default 30000. |
| `expectTimeoutMs` | no | How long each check polls before it counts as a deviation. Default 5000. |
| `locale`, `timezoneId` | no | Browser locale and time zone. Set them: date and number formats follow the locale. |
| `setup` | no | Steps run in a separate context **without video** (login, warm-up loads). Cookies and storage carry into the recorded context. |
| `steps` | yes | The recorded steps, in order. |

## Goal and changes

Changed walk:

```json
"goal": "Invoicing and the Company list are removed from the navigation. The old version has more entries because those entries are what was removed.",
"changes": [
  "The Invoices group is gone",
  "The Company entry under Management is gone",
  "The steps that open the invoice list exist only on the before side"
]
```

No-change walk (no `changes`):

```json
"goal": "No change intended. Regression check: product list and product detail look and work as before."
```

A manifest walk entry may replace both for one package (`references/runner.md`); the walk file's texts are the default.
Name removed things and steps that exist on one side only; otherwise the reviewer reads them as a bug.
The review page reads both fields from the current walk file, so texts corrected after recording show after
`build-page.mjs` without a new recording.

## Step fields

| Field | Meaning |
|---|---|
| `caption` | Shown in the caption bar and used to align the two sides. Required. |
| `id` | Optional alignment key. Without it the caption is the key; repeated captions get `#2`, `#3`. Give an `id` when the caption wording differs between walk revisions you want to keep comparable. |
| `action` | One of the actions below. Required. |
| `target` | Playwright selector (`#qty`, `text=Save`, `role=button[name="Save"]`, `[data-testid=x] >> nth=0`). Strict: it must match one element for actions. |
| `value` | Action argument (URL, text, key, option, state, milliseconds, file path). |
| `expect` | List of checks, run after the action. The first failing check stops the walk (deviation). |
| `holdMs` | Pause after this step. |
| `delayMs` | Per-character delay for `type`. Default 60. |
| `waitUntil` | For `goto`/`reload`: `load` (default), `domcontentloaded`, `networkidle`, `commit`. |
| `settle` | Extra `waitForLoadState` after the action: `load`, `domcontentloaded`, `networkidle`. |
| `dialog` | `accept` or `dismiss` (default) for JS dialogs raised during this step. |
| `writes` | `true` when this step changes data. `--dry` stops before the first such step. |
| `only` | `"before"` or `"after"`: the step runs on that side only. The other side shows a "Not in this version" card. |
| `before`, `after` | Override objects merged into the step for that side, e.g. `"after": { "target": "#email-address" }`. Captions are shared; do not override `caption`. |

## Actions

| Action | Target | Value |
|---|---|---|
| `goto` | - | URL, relative to the side's base URL |
| `reload` | - | - |
| `click`, `dblclick`, `hover`, `check`, `uncheck` | required | - |
| `fill` | required | text (replaces the content at once) |
| `type` | required | text, typed key by key (visible in the video) |
| `select` | required | option label or value (label wins if it matches an option text), or a Playwright option object |
| `press` | optional | key, e.g. `Tab`, `Enter`, `Control+A`; without target it goes to the page |
| `scroll` | optional | with target: scroll it into view; without: mouse wheel by `value` px (default 600) |
| `waitFor` | required | state: `visible` (default), `hidden`, `attached`, `detached` |
| `wait` | - | milliseconds (prefer `waitFor` or a check) |
| `upload` | required | file path or list, relative to the walk file |
| `none` | - | only run the checks |

## Checks

Each check has exactly one kind key; its value is the selector (or the URL check value).

| Kind | Example | Passes when |
|---|---|---|
| `visible` | `{ "visible": "#done" }` | the first match is visible |
| `hidden` | `{ "hidden": "#saving" }` | no match, or the first match is hidden |
| `text` | `{ "text": "h1", "equals": "Orders" }` | innerText of the first match (whitespace collapsed) compares |
| `value` | `{ "value": "#qty", "equals": "2" }` | inputValue of the first match compares |
| `count` | `{ "count": "table tr", "atLeast": 10 }` | number of matches compares |
| `url` | `{ "url": true, "contains": "/orders/" }` | page URL compares |

Operators: `equals`, `contains`, `matches` (regular expression), `atLeast`, `atMost`.
Optional per check: `label` (text shown on the end card and page), `timeoutMs`, and `before`/`after`
overrides, e.g. `{ "text": "label[for=email]", "equals": "Email", "after": { "equals": "E-mail address" } }`.
An override may name a different kind; it then replaces the check's kind and operator for that side:
`{ "visible": "#invoice", "after": { "hidden": "#invoice" } }`.

`text` reads innerText, which follows CSS `text-transform`: a heading styled uppercase compares as uppercase.
In grids that put hidden accessibility text into a cell, match with `>> text="X"` instead of `:text-is("X")`.

Checks poll every 200 ms until they pass or time out, so a check right after a click waits for the app.
Time spent waiting in a step (action plus checks) is what post-production may speed up.

## Writing good walks

- One walk proves one behaviour. Five short walks review better than one long one.
- Every walk states its `goal`, and `changes` unless nothing should change.
- Every step that matters to the reviewer gets a check; a step without checks only proves that the click did not throw.
- Put the expected difference into the checks (`after` overrides): the run then fails if the change is missing.
- Mark every data-changing step `writes: true` and run `--dry` first.
- Prefer stable selectors (`data-testid`, ids, roles with names) over CSS paths and nth-child.
- Use `setup` for login and for warming slow pages; warm-up time is then not in the video.
