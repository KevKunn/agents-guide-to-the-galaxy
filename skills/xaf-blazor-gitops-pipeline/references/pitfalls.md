# Pitfalls: symptom, cause, fix

What an XAF Blazor Server app (XPO) hits on this delivery path. Generic Azure DevOps, Portainer and Swarm failures are in `azure-portainer-reference.md` ("Symptom → cause").

## Schema update and start-up

### 1. Schema update at container start breaks XAF

| | |
|---|---|
| Symptom, step 1 | The update at start returns `UpdateCompleted`, then the host dies: `Cannot change the ValueManager.ValueManagerType property after it's initialized. Current type: SimpleValueManager`1, New type: AsyncValueManager`1`, exit 1, never healthy. |
| Symptom, step 2 | After forcing the ValueManager type in `Main`, the host starts healthy, but every logon fails with "Cannot reset an unchangeable node" in `XafApplication.LoadUserDifferences` → `AspNetCoreApplication.CollapseModel`, followed by `ArgumentOutOfRangeException` in `ModelNode.GetNode`; the login page is then broken for every visitor until the process restarts. |
| Cause | The EF Core pattern ("migrate before `host.Run()`") applied to XAF: resolving `IDBUpdater` before `host.Run()` builds a `BlazorApplication` outside XAF's warm-up. That initialises `ValueManager` before the warm-up can set `AsyncValueManager<>`, and it creates the process-wide shared Application Model outside the warm-up protocol, so the first logon's model collapse hits an unchangeable root. At host start-up XAF creates no application instance, does not touch the database and does not initialise the model. |
| What worked, but was dropped | Calling `IApplicationWarmUpService.EnsureWarmUp()` before the updater fixed both errors, but that service is marked `[EditorBrowsable(Never)]`. |
| Fix | No update at start. The update runs in the `DatabaseVersionMismatch` handler at the first logon (`e.Updater.Update(); e.Handled = true;` with `CheckCompatibilityType.ModuleInfo`, see 2); `--updateDatabase` stays for a forced run. Template `DatabaseVersionMismatch.snippet.cs`. |
| Consequence to accept | The healthcheck and the Swarm rollback do not see a failed schema update: the container is healthy before anyone logs on. A failing update shows as an error in the first user's session (and in the app's error logging), not as a red pipeline. |

### 2. `DatabaseSchema` never runs data-only updater steps

| | |
|---|---|
| Symptom | A release with an updater step that only changes data (a row upgrade, a library's schema install such as a job scheduler's) deploys green, the first logon works, and the step never ran. |
| Cause | `CheckCompatibilityType.DatabaseSchema` compares the database schema with the persistent model only. If the schema is already current, XAF sees no mismatch, never raises `DatabaseVersionMismatch`, and no module updater runs. |
| Fix | `CheckCompatibilityType.ModuleInfo`: XAF compares the module versions stored in the `ModuleInfo` table with the assembly versions and raises the event when the application is newer. Set `<AssemblyVersion>` in the module project (`csproj.snippet.xml`) and raise it for every release with a schema change, an updater step or a DevExpress update; a forgotten rise runs nothing, and no CI check catches it. The first version must be above every version stored for that module in any database the app will meet (a restored database keeps the old app's stamp). Guard test `ModuleVersion_IsNotBelowFirstModuleInfoStamp` (`DatabaseVersionMismatchTests.cs`) catches a lost csproj line that falls back to a `Directory.Build.props` default. |
| Side effects | On an up-to-date database `--updateDatabase` exits 2 (nothing to do) and `--forceUpdate` reruns nothing. A version rise only in DevExpress or another module does not run the app module's updater. Version gates on `CurrentDBVersion` in a module updater now work as written. |

### 3. Older image on an already-updated database

| | |
|---|---|
| Symptom | After a rollback or a redeploy of an older tag, the container starts and reports healthy (`/LoginPage` 200), but every logon fails with a `CompatibilityException` (the application is older than the database). |
| Cause | The newer release's first logon raised the `ModuleInfo` stamps; the older application refuses a database stamped above its own versions. |
| Fix | Undoing a release that ran an updater step means restoring the database backup taken before the deploy, then redeploying the older tag. Take a backup before every deploy that carries an updater step. Swarm's automatic rollback only rolls back the image; it is harmless only while the new version has not yet run its update (a failed start rolls back before any logon). |

### 4. The first-logon update starts without a deliberate logon

| | |
|---|---|
| Symptom | The updater runs seconds after the new container is healthy, before anyone has logged on on purpose. |
| Cause | XAF checks the database on the first request that needs an object space. A browser tab left open with a valid cookie reconnects right after the deploy and triggers the update. In-process background jobs (e.g. Hangfire recurring jobs) can run before the update and see the old schema or data. |
| Fix | Close browser tabs on the app before a deploy whose update should be watched, and close the browser before a local "first logon" proof. Make background jobs tolerate the pre-update state, or pause them across the deploy. |

### 5. Seed users with empty passwords

| | |
|---|---|
| Symptom | After the first update the database holds a new user `User` (empty password, role `Default`); an existing `Admin` gets the `Administrators` role re-attached. On a public URL that is an open login. |
| Cause | The XAF template updater seeds `User` and `Admin` with empty passwords, ungated, on every update. `FindObject` skips soft-deleted rows, so a soft-deleted `User` in a restored database does not stop a new one. |
| Tried | A "no users yet" gate, then a "seed only in `Development`" gate; both were replaced. |
| Fix | Remove the seed step (`CreateDefaultRole`, `SeedDefaultUsers`, `SeedAdminUser`, `SeedDefaultUser`) from the updater in every environment, with a guard test that runs `UpdateDatabaseAfterUpdateSchema` on an in-memory XPO object space without users and asserts 0 users and 0 roles. Consequence: a new empty database gets no login user; create the first one some other way. |

### 6. XPO connection string form

| | |
|---|---|
| Symptom | `CannotFindAppropriateConnectionProviderException`. `--updateDatabase` exits 1; a web start stays healthy (the start does not open the database). |
| Cause | XPO picks the provider from the connection string itself; the keyword form `Server=…;Database=…;User Id=…` is not recognised. |
| Fix | `Data Source=<host>,<port>;Initial Catalog=<database>;User ID=<user>;Password=<password>;TrustServerCertificate=True;Encrypt=True`. |

### 7. Missing `;` after the port in the connection secret

| | |
|---|---|
| Symptom | First logons on the deployed stack fail with `CannotFindAppropriateConnectionProviderException` (password masked). No database write. |
| Cause | The secret's connection string lacks the `;` after `<host>,<port>`. |
| Fix | A new secret version with the corrected string, switch `SECRET_CONNECTION_STRING`, redeploy. A Swarm secret cannot be edited in place. |

### 8. SQL error 18488 at the first logon

| | |
|---|---|
| Symptom | A logon on the deployed stack fails with SQL Server error 18488 (the login must change its password). |
| Cause | The app's SQL login was created with `MUST_CHANGE`, so it cannot connect until its password is changed. |
| Fix | Create the login without `MUST_CHANGE` (`CHECK_POLICY` as the server requires), `db_owner` on the database. If the database was touched meanwhile, restore a fresh copy, recreate the login, then log on. |

### 9. Empty stack variables stop the app

| | |
|---|---|
| Symptom | Exit 1 at start, e.g. "Failed to convert configuration value '' at 'SigNoz:Enabled' to type 'System.Boolean'". |
| Cause | An unset Portainer stack variable becomes an empty string, and `""` does not bind to `int`, `bool` or an enum. An empty string is also not null: an empty SMTP user name still makes MailKit authenticate. |
| Fix | Set every typed variable (in the template's optional block: `SMTP_PORT`, `SMTP_SKIP_MAIL_SENDING`, `SIGNOZ_ENABLED`); give a `:-default` only where the value is the same everywhere (`${SMTP_USE_SSL:-Auto}`). |

### 10. Secret file with a trailing newline

| | |
|---|---|
| Symptom | A value read from `/run/secrets` keeps a `\r`, or (on Windows) a `\n`. |
| Cause | `KeyPerFileConfigurationProvider` removes exactly one trailing `Environment.NewLine`: on Linux `\n`, so a CRLF file keeps `\r`. |
| Fix | Create secrets with `printf '%s'`. The tests `TrailingPlatformNewLine_IsRemoved` and `TrailingLineFeed_IsRemovedOnlyWhereItIsThePlatformNewLine` pin the behaviour. |

## Deploy

### 11. "stack not found"

| | |
|---|---|
| Symptom | Deploy stage fails: `stack '<name>' not found on endpoint <id>`. |
| Cause | The Portainer stack was created with a different (e.g. mistyped) name. The script finds the stack by exact name and endpoint id. |
| Fix | Recreate the stack with the exact name (reference and `TAG` as before), then retry the Deploy stage. |

### 12. Deploy skipped on a feature branch

| | |
|---|---|
| Symptom | A run on a feature branch shows Deploy as skipped; a run meant to deploy does nothing. |
| Cause | The Deploy condition requires `Build.SourceBranch == refs/heads/{{BRANCH}}` and neither a pull-request nor a scheduled build. |
| Fix | Check the branch before starting a run that should deploy; feature-branch runs are for `deploy=false` image builds. A cancelled run still consumes its `counter()` value. |

### 13. The redeploy payload wipes stack settings

| | |
|---|---|
| Symptom | After a redeploy the stack has lost its variables, its git credentials, or switched to the default branch. |
| Cause | `PUT /api/stacks/{id}/git/redeploy` overwrites whatever the payload omits: no `env` clears every variable, no `repositoryAuthentication` clones anonymously, no `repositoryReferenceName` checks out and stores the default branch. |
| Fix | Use `portainer_redeploy.py` unchanged: it reads the stack, keeps every variable not driven by the pipeline, sends `repositoryAuthentication`, the reference, the compose path, user name and git credential id (`azure-portainer-reference.md`, "Portainer redeploy API"). |

### 14. Green pipeline, crash-looping or rolled-back service

| | |
|---|---|
| Symptom | Portainer answers 2xx while the service never runs the new tag, or Swarm has rolled back. |
| Cause | 2xx means "accepted". With `failure_action: rollback`, Swarm can roll back to the old tag; an old-tag task can also look "running". Swarm keeps the last `UpdateStatus` from an earlier update. |
| Fix | The script polls until every watched service runs the new tag and every task of that tag is running (with a healthcheck Swarm reports `running` only once healthy). It fails at once on `rollback_started`, `rollback_completed`, `rollback_paused` or `paused` whose `StartedAt` (or `CompletedAt`) is no earlier than 5 s before the redeploy call, printing the update message and the last task errors; an older status is ignored. If the agent clock runs more than 5 s ahead of the manager, a rollback is caught only at the timeout (still red). |

### 15. Timing chain: healthcheck, monitor, timeout

| | |
|---|---|
| Rule | `monitor` > `start_period + retries × interval` (60 + 3 × 15 = 105 s, +5 s probe timeout); the script's `--timeout` > image pull + 105 s + `monitor`. |
| Template values | `start_period` 60 s (an XAF Blazor host is typically healthy within seconds), `monitor: 120s`, `--timeout 600`. An update at start would push these to several minutes each; with the first-logon update they stay short. |

### 16. Data Protection key ring

| | |
|---|---|
| Symptom without it | After every redeploy users are logged out, and the first request with an old cookie logs `AntiforgeryValidationException` ("key … was not found in the key ring") at Error level, which reaches the error channel. Startup warnings `UsingEphemeralFileSystemLocationInContainer`, `NoXMLEncryptorConfiguredKeyMayBePersistedToStorageInUnencrypted`. |
| Cause | By default the keys live in `/home/app/.aspnet/DataProtection-Keys` in the container's writable layer, which a redeploy discards. |
| Fix | Configuration key `DataProtection:KeyRingPath` (empty = framework default); when set, `PersistKeysToFileSystem` + `SetApplicationName("{{APPLICATION_NAME}}")` (`Startup.DataProtection.snippet.cs`). The Dockerfile creates `/app/keyring` owned by the app user; the stack sets `DataProtection__KeyRingPath: /app/keyring`, mounts the service volume `keyring:/app/keyring` and declares the top-level `volumes: keyring:`. Swarm creates the volume on the first deploy (no manual step), and the empty volume takes the folder's ownership. |
| Consequences | The first deploy with the key ring logs everyone out once (new ring and application name); later redeploys keep logons. The volume is local to its node: moving the service to another node logs everyone out once more. On a multi-node Swarm pin the service with a placement constraint, or use a database-backed key store. The keys are not encrypted at rest; `ProtectKeysWithCertificate` with a certificate from a secret is the option. Prove it with container recreates (29). |

### 17. HSTS and HTTPS redirection behind Traefik

| | |
|---|---|
| Symptom | "Failed to determine the https port" in the log; a redirect loop if anyone sets `ASPNETCORE_HTTPS_PORTS`. |
| Cause | TLS ends at Traefik; the container serves plain HTTP on `{{PORT}}`. The XAF template's `UseHsts()` / `UseHttpsRedirection()` do not belong there. The same warning also appears when the proxy in front sends no `X-Forwarded-Proto` header. |
| Fix | Remove both from `Startup.Configure` (the `else` keeps `UseExceptionHandler("/Error")`). An agent's permission classifier may refuse this edit as a TLS weakening; then the user makes it or allows it. |

### 18. Generic service names collide on the shared network

| | |
|---|---|
| Symptom | A service restarts in a loop every few minutes, or calls by service name reach another stack's service. |
| Cause | Swarm adds each service's short name as a DNS alias on every network it joins. On the shared `traefik_proxy` network a generic name (`blazor`, `app`, `middletier`) exists once per stack that uses it, and name resolution picks any of them. The same happens when one stack file is deployed twice on a cluster. |
| Fix | Unique service names from `{{SERVICE}}` (`<app>-blazor`), routers and middlewares from `${ROUTER}`. A further service the app calls gets a unique name too, or an explicit alias on a stack-scoped overlay network that only this stack joins. |

## Image and build

### 19. DevExpress licence in the image

| | |
|---|---|
| Risk | `ARG`/`ENV` for the licence puts the key into the build-stage metadata and cache. |
| Fix | BuildKit secret `dxlicense` from an ADO Secure File, mounted at `/root/.config/DevExpress/DevExpress_License.txt` for the publish only; pipeline length check (≥ 100 characters), `docker history --no-trunc` check with a 24-character substring that is never printed; `DX1000`/`DX1002` in the publish log fail the build. |

### 20. MSB3245 warnings in the publish

| | |
|---|---|
| Symptom | `warning MSB3245` lines in the publish log. |
| Cause | Legacy `<Reference Include="System.*"/>` .NET Framework assembly references in a referenced project, which do not resolve on net8.0 and later. |
| Fix | Find the project and reference names (count distinct project+reference pairs); fix them if the project is the app's own, otherwise record them. The Dockerfile prints the count. |

### 21. `LC` task on .NET MSBuild (MSB4803)

| | |
|---|---|
| Symptom | `MSB4803`: the task `LC` is not supported on the .NET Core version of MSBuild. |
| Cause | `.licx` compilation in an XAF module. |
| Fix | `NoLicx.targets` (empty `CompileLicxFiles` target) via `-p:CustomAfterMicrosoftCommonTargets=…` in both the Dockerfile publish and the pipeline test step. |

### 22. NuGet walk-up and a private feed

| | |
|---|---|
| Risk | NuGet walks up the folder tree. Any `NuGet.config` in a subfolder (e.g. a vendored or subtree framework) can list a private feed such as DevExpress's with its key in the URL. `dotnet list package` without `--no-restore` restores again, without `--configfile` and not locked, through the walk-up config. |
| Fix | `.dockerignore` excludes every `NuGet.config` in any letter case and re-includes only the app's own config that lists nuget.org only, whatever its path; the Dockerfile proves per project that nuget.org is the only source and that the restore log contacted no other host; the vulnerable-packages step uses `--no-restore --configfile`; no `nuget.config` in the publish output. |

### 23. `blazor.server.js` missing

| | |
|---|---|
| Symptom | The published app lacks `blazor.server.js`. |
| Cause | No `.razor` item in the restore layer. |
| Fix | Copy `App.razor` and `_Imports.razor` into the restore layer; the Dockerfile fails if `blazor.server*.js` is missing from the publish. |

### 24. Slow publish and a bloated `/app` from static asset compression

| | |
|---|---|
| Symptom | The publish step takes about 100 s longer than the compile; `/app` holds hundreds of `.gz` and `.br` files. Pages can still be served without any `Content-Encoding`. |
| Cause | Build-time compression of static web assets, on by default for web projects on current .NET. |
| Fix | `<CompressionEnabled>false</CompressionEnabled>` in the host csproj (`csproj.snippet.xml`); the setting is per project, so set it in a `Directory.Build.props` to cover referenced Razor class libraries too. Compression by the Traefik `compress` middleware on the router (`stack.yml`). Check `Content-Encoding` on a `.js` response after the deploy. |

### 25. Large image, large layer per version

| | |
|---|---|
| Symptom | The image is well over 1 GB, and every new version pushes and pulls hundreds of MB. |
| Cause | A publish without a runtime identifier carries native assets for every platform and satellite assemblies for every language; a single `COPY` of the publish output makes one layer that changes with every version. |
| Fix | Publish `-r linux-x64 --self-contained false -p:UseAppHost=false` with `RuntimeIdentifiers=linux-x64` and `SatelliteResourceLanguages` in the host csproj, then re-lock (the lock file gains a `<tfm>/linux-x64` section, which `--locked-mode` needs). Split the publish output into a third-party layer (mtime 0) and an own layer with two `COPY --link` (`Dockerfile.blazor`). An image went from about 1.26 GB to 0.84 GB; the per-version layer from hundreds of MB to a few MB. Check: two fresh builds give the same diffID for the third-party layer (`docker image inspect --format '{{json .RootFS.Layers}}'`); a changing one means an own file is missing from the own-file patterns. |

### 26. Unit tests green on Windows, red on the Linux agent

| | |
|---|---|
| Symptom | Tests green on Windows, red in the pipeline's SDK container. |
| Cause | Typically paths with `\` passed to `Path.Combine`, or an expected `\r\n` where the code writes the platform newline. In a git worktree, the `.git` entry is a file pointing to a Windows path, so `git` inside a Linux container fails and tests that call it break. |
| Fix | Make the tests platform-neutral, and run the pipeline's exact test command in the SDK image on a normal clone (not a worktree) before the first run. |

### 27. CRLF on files the container or agent executes

| | |
|---|---|
| Risk | With `core.autocrlf=true`, the Dockerfile (its `COPY <<EOF` heredoc and the HEALTHCHECK line), `.dockerignore` and scripts become CRLF in a Windows working tree. A script starting `#!/bin/sh\r` fails with "no such file or directory". |
| Fix | Root `.gitattributes` (template `gitattributes.template`); keep `*.cmd` as CRLF; `git add --renormalize .` for files already committed; `git ls-files --eol` to check. |

## Local proof

### 28. Container cannot resolve the SQL container

| | |
|---|---|
| Symptom | `SqlException` "Name or service not known" for the SQL container on a user-defined Docker network. |
| Cause | Docker's embedded DNS resolved nothing on that network on one host (cause not determined); on others the container name resolves. |
| Fix | `--add-host <sql-container>:<its IP>` for the local proof. |

### 29. `docker restart` proves nothing about container state

| | |
|---|---|
| Symptom | A change that depends on state surviving the container (key ring, files, anything written at run time) looks proven after `docker restart`, then fails after the first redeploy. |
| Cause | `docker restart` keeps the container's writable layer; a redeploy creates a new container. A host started outside Docker on Windows keeps its default key ring in the user profile, so local restarts never show the logout either. |
| Fix | Prove it with `docker rm -f <container>` and a new `docker run` from the same image with the same volumes. |

### 30. The healthcheck proves less than it seems

| | |
|---|---|
| Fact | `/LoginPage` answers 200 without a database, and so do `/` and unknown paths (Blazor fallback page). The healthcheck is a liveness check: it catches start crashes, not a broken database, a failed first-logon update or an older image on an updated database (3). No curl/wget in the .NET images, so it uses bash `/dev/tcp`. |

## Host and monitoring

### 31. Build agent "Free memory is lower than 5%"

| | |
|---|---|
| Symptom | The self-hosted deploy agent warns about free memory. |
| Cause | The warning counts page cache as used; real usage can leave several GB available (an XAF Blazor app uses about 0.5 GB). |
| Fix | Judge host memory by real used memory: `system.memory.utilization` with state=used. Do not sum the `system.memory.usage` states (they overlap). Alert at a percentage (e.g. > 85 %, recovery 80 %, 5 min window), not at fixed GB. A host above the limit is a reason to stop the stack (not delete it) and defer the remaining checks. |

### 32. Pipeline steps that leak or swallow

| | |
|---|---|
| Rules | Pin every scanner image (no `:latest`); no `continueOnError`; `set -euo pipefail` in every bash step; `docker history` into a variable first so its failure fails the step; `|| true` only on `grep -c`; never print the licence, the API key or a connection string; the variable group only in the Deploy stage; `PORTAINER_API_KEY` only through `env:`. |
