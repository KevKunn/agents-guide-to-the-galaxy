# Runner, post-production, review page

All scripts are plain Node (18+) ES modules in `scripts\`; post-production needs `ffmpeg` and `ffprobe` on PATH.
Paths below are relative to the skill folder.

## Manifest (`run.mjs`)

```json
{
  "title": "Proofs for the order form changes",
  "outRoot": "out",
  "recordConcurrency": 1,
  "renderConcurrency": 2,
  "executablePath": "optional path to chrome-headless-shell",
  "before": { "label": "base a1b2c3d", "baseUrl": "http://localhost:8181" },
  "after":  { "label": "branch e4f5a6b", "baseUrl": "http://localhost:8182" },
  "packages": [
    { "id": "change-1", "title": "Change 1: phone field", "description": "one line",
      "goal": "Customers can leave a phone number with their order request.",
      "walks": ["walks/order-form.json"] },
    { "id": "change-2", "title": "Change 2: validation",
      "after": { "label": "branch 9c8d7e6" },
      "walks": [
        { "walk": "walks/order-form.json", "reuseBefore": "change-1",
          "goal": "No change intended: a valid phone number still goes through.", "changes": [] },
        { "walk": "walks/phone-validation.json", "afterOnly": true },
        { "walk": "walks/other.json", "reuseBefore": { "dir": "../older-run/out/change-0/other/after" } }
      ] }
  ]
}
```

- Paths are relative to the manifest file. `before`/`after` at the top are defaults; a package overrides them.
- A package is one change (one ticket, one commit range). Its `before` is the state without the change,
  its `after` the state with it.
- `reuseBefore: "<package id>"` takes that package's **after** recording of the same walk as this package's before
  side (chaining). If that package is in the same run, the runner waits for it. `{ "dir": ... }` takes any earlier
  recording folder.
- `afterOnly: true` records only the after side and renders a single-side video (new screens with no before).
- `goal` (optional): what the package delivers; shown in the package header of the review page.
- A walk entry in object form may carry `goal` and `changes`: they replace the walk file's texts for that package
  (page, `run-summary.json`, recording). `"changes": []` means no visible change intended, whatever the walk file lists.
  Entry `goal` must be a non-empty string, `changes` a list of non-empty strings.
- Every walk file is validated before anything is recorded (missing `goal`, malformed `changes`, steps); exit code 2.

```
node scripts/run.mjs <manifest.json> [--side before|after|both] [--package <id>] [--walk <id>]
                     [--dry] [--no-render] [--no-page] [--executable-path <exe>]
```

- Both sides of every walk start at once, in separate processes. Recordings against the same base URL queue
  (`recordConcurrency`, default 1) so one host never serves two walks at the same time unless you allow it.
- A walk's post-production starts in the background as soon as both of its sides are done (`renderConcurrency`, default 2).
- `--side after` re-records only the after side and reuses the existing before recording (the usual loop while fixing).
- `--dry` records into `<outRoot>-dry`, stops each walk before its first `writes: true` step and does not render.
- Output per walk: `<outRoot>/<package>/<walk>/{before,after}/`, `record-<side>.log`, `<walk>.mp4`,
  `<walk>.timeline.json`, `postprod.log`. The runner writes `<outRoot>/run-summary.json` (merged with earlier
  runs) and builds `<outRoot>/index.html`.
- Console: one line per walk, e.g. `change-1/order-form  before ok 7/7  after DEVIATION 2/3  video ...`.
  Exit code 0 only when every recording passed all checks and every render succeeded.
- A side that deviates still renders: the video shows how far it got and the end card names the failing check.

## Recorder (`record.mjs`)

```
node scripts/record.mjs --walk <walk.json> --side before|after --base <url> --out <dir>
                        [--label <text>] [--dry] [--executable-path <exe>] [--headed]
```

Writes into `--out` (wiped first): `video.webm`, `steps.json` (per step: start, action end, checks end, waits,
screenshot, or why it was skipped), `checks.json` (every check with expected and actual, `ok`, the first
deviation as `error`), `step-NN.png` (end of each step; `step-NN-failed.png` on an error) and `run.log`.
Exit codes: 0 all checks passed, 1 deviation or error, 2 invalid walk or arguments, 3 browser launch failed.
Nothing is injected into the page.

## Post-production (`postprod.mjs`)

```
node scripts/postprod.mjs --before <dir> --after <dir> --out <file.mp4> [options]
node scripts/postprod.mjs --single <dir> --out <file.mp4> [options]
  --label-before/--label-after <t>  --title <t>  --panel-width <px, default 1440>
  --speed 8  --idle 2  --title-seconds 3  --end-seconds 5  --font/--font-bold/--font-mono <ttf>  --keep-temp
```

- Side by side: before left, after right, each under a coloured header with its label. One caption bar below
  both, with `step i / n`.
- Steps are aligned by key. Each step lasts as long as the slower side; the faster side freezes on its last frame.
  A step missing on one side shows a card: "Not in this version", "Skipped in the dry run" or
  "Not reached: the run stopped earlier".
- Waiting on the app longer than `--idle` seconds inside a step plays at `--speed` (0.5 s at real speed kept at
  each end) under a "FAST FORWARD 8x" marker. Typing and holds always play at real speed.
- Title card (title, description, both labels, walk id) and end card generated from `checks.json`.
- libx264 crf 20, yuv420p, faststart; raw webm files stay in the side folders. Fonts: Segoe UI / Arial / Consolas
  on Windows, DejaVu on Linux, or `--font`.
- `<file>.timeline.json` holds each step's start time in the final video; the review page seeks with it.

## Review page (`build-page.mjs`)

`node scripts/build-page.mjs <outRoot>` writes `<outRoot>/index.html` from `run-summary.json` and the recordings
(template: `scripts/review-page.template.html`). One section per package (title, package goal, labels), one row per
walk: first a "Goal" / "What to look at" block (the walk's `goal` and `changes`, or the no-change sentence), then the
description, video, check results per side, approve/reject and a comment per row, and collapsible step screenshot
pairs (click a picture to enlarge, "play from" to jump the video). Goals and changes come, in this order, from the
manifest entry, the current walk file (the manifest path is in `run-summary.json`) and the copy stored in the recording;
after editing those texts, rerun only `build-page.mjs`. Decisions live in the browser's localStorage; "Copy decisions"
puts plain text on the clipboard for the chat. Theme: system, light or dark.

## Serving (`proof-server.mjs`)

Browsers do not play video from `file://` reliably; serve the folder:

```
node scripts/proof-server.mjs <outRoot> --port 8183
```

Static, read-only, HTTP range requests (video seeking), no directory listing, bound to 127.0.0.1.
`.claude\launch.json` entry for the built-in browser pane (adjust paths and port):

```json
{
  "version": "0.0.1",
  "configurations": [
    {
      "name": "proof-page",
      "runtimeExecutable": "node",
      "runtimeArgs": ["<skill>/scripts/proof-server.mjs", "<outRoot>", "--port", "8183"],
      "port": 8183
    }
  ]
}
```

## Playwright resolution

The scripts load the Playwright **library** from, in order:

1. `node_modules\playwright` in the skill folder (`npm install playwright` there; never commit `node_modules`),
2. `scripts\node_modules\playwright`,
3. the global `@playwright/cli` bundle (`<node prefix>\node_modules\@playwright\cli\node_modules\playwright`).

Every recording logs the library version, its folder, the browser version and executable. If the library expects a
browser build that is not installed, the launch fails with exit code 3 and lists the installed browsers; pass one
with `--executable-path` (or the manifest's `executablePath`, or `PW_EXECUTABLE_PATH`). Do not install browsers
globally to work around it without the user's go.
