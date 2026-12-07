# Hosts, databases and chaining

## The before side: an export of the base commit

The before side must be the code **without** the change, built from the commit the change starts from, not
"whatever is deployed" and not the shared checkout with the change stashed.

```
git -C <repo> archive <base-commit> -o <work>\base.zip      # or: git worktree add <work>\base <base-commit>
Expand-Archive <work>\base.zip <work>\base
dotnet build <work>\base\<App>.sln -c Release
```

The after side is the change's own worktree or branch at its tip commit. Record both commit ids; put them into
the manifest labels (`"label": "base a1b2c3d"`), so the title card and the review page say exactly what was
compared.

## One port and one database copy per side

- Each side gets its **own port** and its **own database copy**. Never point both sides at one database and never
  share a database with another session: a parallel writer changes the data under a running walk and produces
  deviations that have nothing to do with the change.
- Walks with `writes: true` steps need a database that can be **restored** to the same state before every
  recording (backup/restore or snapshot). Restore both copies from the same backup before a full run, so both
  sides start from identical data.
- A database restore and an app start are local writes: list the whole sequence (restores, builds, host starts,
  recordings, stops) with the predicted result once and get the user's go before running it. Ask again only on a
  deviation or an unlisted step.
- Turn off outbound side effects in both hosts through configuration (mail, background jobs, webhooks), so a walk
  cannot send anything real.
- Pick ports the user does not use; check them first (`Get-NetTCPConnection -LocalPort <port> -State Listen`).
  Tools that guard ports or environments may block non-default ports; if a hook blocks a start, say so and hand the
  user the exact command instead of working around it.

## `start-hosts.ps1`

Starts a built .NET app (an `.exe`, or a `.dll` through `dotnet`) on one port, configured **only** through
environment variables (no edited `appsettings` files in the tree), waits until it logs its ready line and records
its process ids.

```powershell
./scripts/start-hosts.ps1 -Name before -Source <work>\base\App\bin\Release\net8.0 -Exe App.dll -Port 8181 `
  -Env @{ ConnectionStrings__Default = '<before db connection string>'; ASPNETCORE_ENVIRONMENT = 'Development' }
./scripts/start-hosts.ps1 -Name after -Source <worktree>\App\bin\Release\net8.0 -Exe App.dll -Port 8182 `
  -EnvFile <work>\after-env.json
...
./scripts/start-hosts.ps1 -Name before -Stop
./scripts/start-hosts.ps1 -Name after -Stop
```

- Sets `ASPNETCORE_URLS=http://localhost:<Port>` unless `-Env`/`-EnvFile` sets it. `-EnvFile` is a flat JSON object
  of variable names and values; `-Env` wins over it.
- `-ReadyPattern` (default `Now listening on`) is searched in stdout and stderr; `-TimeoutSeconds` (default 120).
  If the host exits or never gets ready, the script stops it and prints the last log lines.
- State and logs go to `-StateDir` (default `%TEMP%\before-after-proof-hosts`): `<Name>-pids.json` (pid, executable,
  command line, port, the names of the variables set, never their values), `<Name>.out.log`, `<Name>.err.log`.
- `-Stop` stops only the recorded processes and only if each one's command line still matches the recorded one
  (a reused pid is left alone and reported). It refuses to start a host whose state file still exists.
- Several apps per side (API plus UI host): one call per app, with names like `before-api`, `before-ui`.

## Chaining consecutive changes

When several changes build on each other (change 2 starts from change 1's result), record each state once:

| Package | before | after |
|---|---|---|
| change-1 | base commit | change 1 tip |
| change-2 | `reuseBefore: "change-1"` (change 1's after recording) | change 2 tip |
| change-3 | `reuseBefore: "change-2"` | change 3 tip |

- Only valid when change N's after build is exactly change N+1's base. If change N+1 was rebased or the data
  differ, record its before side fresh.
- A reused clip keeps its label (it shows "Before: change 1 tip"), its checks and its screenshots.
- Each after side still needs its own host and database copy, restored to the same starting data as the clip it is
  compared with.

## Parallel work

- Before and after record in parallel on their own hosts. Different walks against the same host queue by default
  (`recordConcurrency: 1`); raise it only for walks that do not write and a host that copes.
- Two changes can record in parallel when they use separate hosts, ports and database copies.
- Post-production runs in the background while further walks record.
