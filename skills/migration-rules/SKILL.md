---
name: migration-rules
description: "Kevin's standing rules for the XAF migrations (WwReportDb, WwCafDb, WwBscDb, InsBroMgr): legacy parity, sibling decisions, the funnel, gates, difference reviews, UI sweeps, legacy code. Use in any migration hub, orchestrator or work session before proposing a fix, a decision or a review."
---

# Migration rules

- **Parity:** don't fix what the old app already did. Say it is legacy behaviour and recommend "accept"; fix only if Kevin asks.
- **Siblings:** when a finding also came up in an earlier migration, recommend exactly what was done there (same fix, or "accept"). New options only where no sibling had the finding. Kevin's verdicts: `WwReportDb\Migration\tmp\sweep\report\review-decisions.json`, `WwCafDb\Migration\tmp\cmp\known-sweep.md`; sibling `status.json` files can be stale.
- **Funnel first:** before putting a blocker, build break or test finding to Kevin as a decision, ask the migration funnel session how the blueprints solved it, in one bundled message per batch. The decision list cites the blueprint solution per row.
- **Gates:** a gate report ends with one or two sentences on what signing it sets off: what runs next, which stops remain, what it unblocks.
- **Differences:** show them with images, using the `old-new-review` skill: severity first, old left / new right, the difference boxed, options and a recommendation per row.
- **Review pages:** register with `python ~/.claude/skills/ui-sweep/scripts/review-hub.py register <workDir> --project <p> --session "<title>"` and open the printed URL in the browser pane (hub: `http://127.0.0.1:42042/`). Never start a server per session; archive the review in the hub when closed. Follow-up pages show only open items (`hideStatuses` = every closed status).
- **UI sweeps:** sweep everything, also defects already recorded as parity rows; no out-of-scope list. Map findings to existing parity rows in the summary.
- **Legacy code:** in old-style csproj projects a `.cs` on disk is compiled only if the csproj lists it. Before porting or citing a legacy file, `git grep -in "<BaseName>" <legacy branch> -- '*.csproj' '*.projitems' '*.shproj'`; no hit means dead code. For platform behaviour, decompile with `ilspycmd`.
- **Briefs go stale:** before implementing an item a brief names, `git log --oneline -- <file>` and read the newest diff. If it is already there, verify it instead of rewriting it.
