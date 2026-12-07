---
name: before-after-proof
description: "Prove a UI change in a web app with video: the same scripted browser walk is recorded against the app before and after the change, each walk becomes one side-by-side mp4 with step captions and check results, and all walks land on a review page with approve/reject per row. Use for 'prove this fix', 'record before and after', 'make a proof video', 'show the change side by side', ticket proofs, or /before-after-proof."
---

# Before/after proof

Record one walk (a list of browser steps with checks) twice: against the app **without** the change (before)
and **with** it (after). The scripts turn each pair into a side-by-side video and build a review page.
The video is for the user; the verdict comes from the checks and the step screenshots.

```
walks\*.json ──► run.mjs ──► record.mjs (before) ─┐
   manifest.json          └─► record.mjs (after)  ─┴─► postprod.mjs ──► <walk>.mp4 ──► build-page.mjs ──► index.html
```

Read before starting:
- `references/walk-schema.md` — walk file format, actions, checks.
- `references/runner.md` — manifest, commands, outputs, video layout, review page, Playwright resolution.
- `references/hosts-and-chaining.md` — base export, hosts, ports, databases, chaining changes.
- `demo/` — a runnable example (two static versions of a form, two walks, a manifest).

## Related skills

- `playwright-agent` — interactive exploration of the running app (finding pages, states, selectors) without flooding
  context. Use it for the probing step; this skill only records scripted walks.
- `old-new-review` — static review page of individual differences (marked screenshots, options per difference).
  Use it when the result is a list of differences to decide on, not a proof that a change works.
- `ui-sweep` — systematic visual audit of every page. Use it for broad coverage; this skill proves specific changes.

## Roles

| Who | Does |
|---|---|
| Main loop | Plans packages and walks with the user, lists the run sequence for the user's go, starts and stops hosts, reviews results, presents the page. |
| Opus-class subagent | Writes the walk files and probes selectors **once** against the running app (headless Playwright scripts or `playwright-agent`), then hands over walks that pass a `--dry` run on both sides. |
| Cheap model (Haiku-class) subagent | Runs `run.mjs` and returns only pass/fail per walk, the failing checks and the output paths. No log dumps. |
| Evaluation | From `checks.json` and the `step-NN.png` pairs (read the PNGs), **never** from watching the video. The video is the presentation. |

Probing is the expensive part (minutes per screen on a slow or unfamiliar app). Probe once, keep the selectors in the
walk file, and reuse the walk for every later run.

## Workflow

1. **Scope.** One package per change (ticket, commit range), with a `goal` saying what it delivers. Per package, list
   the walks: each proves one behaviour the reviewer should see. Note which walks write data and which screens exist
   only after the change (`afterOnly`).
2. **Baseline first.** Build the before side from an export (`git archive` or `git worktree add`) of the base commit,
   never from the shared checkout. Record the base and tip commit ids in the manifest labels.
3. **Hosts and data.** Each side: own port, own database copy, outbound side effects (mail, jobs, webhooks) off,
   configured through environment variables (`scripts/start-hosts.ps1` for .NET hosts). Walks that write need
   databases restorable to the same state for every run. Never share a database with another session.
   App starts and database restores follow the user's go rules: list the sequence with predicted results first.
4. **Walks.** Write `walks/<id>.json` (schema in `references/walk-schema.md`). Every walk states its `goal` and its
   `changes` (the differences to look for, including removed entries and one-sided steps); a walk without `changes`
   is a regression check. Put the expected difference into checks with `before`/`after` overrides, so a missing
   change fails the run. Mark data-changing steps `writes: true`.
5. **Dry run.** `node scripts/run.mjs manifest.json --dry` on both sides: stops before the first write, no video.
   Fix selectors until both sides pass.
6. **Record.** Restore the databases if walks write, then `node scripts/run.mjs manifest.json`. Both sides record at
   once; each video renders in the background as soon as its pair is done; the page is rebuilt at the end.
7. **Evaluate.** Per walk, against its `goal` and `changes`: exit status and `checks.json` of both sides; open the
   step screenshot pairs that matter.
   A deviation on the before side usually means the walk or the data is wrong, not the change. After a fix, rerun
   only that side: `--side after --walk <id>`.
8. **Look at the video once** before presenting: `ffprobe` it and extract a frame from the start, middle and end
   (`ffmpeg -ss <t> -i <mp4> -frames:v 1 f.png`), and check both panels, labels, caption bar and end card.
9. **Present.** Serve the output folder (`node scripts/proof-server.mjs <outRoot> --port <port>`, or the launch.json
   entry in `references/runner.md`) and open it in the built-in browser pane; `file://` does not play the videos
   reliably. In chat, give per walk its goal and what to look at, not only the check counts. The user approves or
   rejects per row and pastes "Copy decisions" back into the chat. Texts fixed after recording: edit the walk files
   or manifest, then rerun only `build-page.mjs`.
10. **Clean up.** Stop every host started for the run (`start-hosts.ps1 -Name <n> -Stop` checks command lines) and the
    proof server once the user is done with the page.

## Chaining consecutive changes

When change 2 builds on change 1, change 1's after recording **is** change 2's before recording:
`{ "walk": "walks/x.json", "reuseBefore": "change-1" }`. Each state is recorded once and the chain stays consistent.
Valid only when change 2's base is exactly change 1's tip with the same starting data; otherwise record fresh.
Each package states its own `goal` and `changes` for a reused walk in its manifest entry.
Details in `references/hosts-and-chaining.md`.

## Commands

```
node scripts/run.mjs <manifest.json> [--side before|after|both] [--package <id>] [--walk <id>] [--dry]
                     [--no-render] [--no-page] [--executable-path <exe>]
node scripts/record.mjs --walk <walk.json> --side before|after --base <url> --out <dir> [--dry]
node scripts/postprod.mjs --before <dir> --after <dir> --out <file.mp4>   |   --single <dir> --out <file.mp4>
node scripts/build-page.mjs <outRoot>
node scripts/proof-server.mjs <outRoot> --port <port>
pwsh scripts/start-hosts.ps1 -Name <n> -Source <dir> -Exe <exe|dll> -Port <port> -Env @{...}   |   -Name <n> -Stop
```

Requirements: Node 18+, `ffmpeg`/`ffprobe` on PATH, the Playwright library (local `node_modules` next to the
skill, else the global `@playwright/cli` bundle) and an installed Chromium. Check `node -v` and `ffmpeg -version`
first. If the browser launch fails (exit code 3), the error lists the installed browsers; pass one with
`--executable-path`. Do not install anything globally without the user's go.

## Demo

```
node scripts/proof-server.mjs demo/before --port 8181
node scripts/proof-server.mjs demo/after --port 8182
node scripts/run.mjs demo/manifest.json
node scripts/proof-server.mjs demo/out --port 8183
```

Covers a changed label (override check), a step that exists only after the change, a write step with a slow save
(fast-forward), chaining (`reuseBefore`) and an after-only walk.

## Pitfalls

- **Probing cost.** Selector discovery on an unfamiliar app takes most of the time. Do it once with a capable model,
  keep selectors in the walk, and let the cheap model only run.
- **Slow first loads.** Put login and the first heavy page load into `setup` (no video). Remaining waits over 2 s are
  sped up in the video, and the checks wait for the app; do not add fixed `wait` steps.
- **Viewport too small.** At 1080 px height grids show only a few rows. The default is 1920x1400; raise the height
  for long grids rather than scrolling.
- **Playwright library and browser out of step.** A global library may expect a browser build that is not installed.
  Use `--executable-path` with an installed build; the log shows which library and browser were used.
- **Shared databases.** Another session writing into the same database during a recording causes deviations that
  have nothing to do with the change. Own copies per side, restored before each recording run.
- **Locale.** Dates and numbers follow the browser locale; set `locale` and `timezoneId` in the walk and write checks
  in that format.
- **Port guards.** Hooks or tools that guard ports may block hosts on non-default ports. Report the block and the
  exact command to the user; do not work around it.
- **Missing builds.** If the before side has no build output and building it would run migrations against a
  database, stop and ask; do not let a build touch a database it should not.
- **Stopped servers.** The proof server and hosts are plain processes; if one dies (or the user stops it), restart
  it with the same command. Stop only processes you started, after checking their command line.
- **Hand-written cards.** Title and end cards come from the walk and `checks.json`. Put everything the reviewer must
  see into checks with clear `label`s instead of editing cards.
- **file:// pages.** Serve the page over HTTP; video seeking needs range requests.
- **Rows without a goal.** A reviewer who does not know the goal cannot judge the row, and reads removed entries as a
  bug ("why does the old one have more options?"). State the goal, name removals and one-sided steps in `changes`.
