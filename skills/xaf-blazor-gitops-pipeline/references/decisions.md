# Design rules and their reasons

Each rule is what the templates implement. Change one only with the reason in view; most of them are the fix for a failure in `pitfalls.md`.

## Delivery model

| Rule | Reason |
|---|---|
| GitOps through a Portainer **Repository stack**: git owns the stack file, Portainer owns the per-environment values (stack variables), the pipeline sets `TAG` and `APP_ENVIRONMENT` and redeploys through the Portainer API (`portainer_redeploy.py`), then waits for Swarm to converge. GitOps auto-update off. | Portainer can only display a stack it did not create; created as a Repository stack it keeps start, stop, rollback, logs and variable editing in the UI, and the file stays reviewable in git. Auto-update would fight the pipeline's redeploys. |
| One stack file for every environment; differences only as `${VAR}`. No rendered per-environment files, no artifacts. | One file to review; a forgotten variable shows as an empty value, not as a stale copy. |
| One ADO environment `{{ENVIRONMENT}}` with **Exclusive Lock and Approval**; `lockBehavior: runLatest` on the Deploy stage. Further environments get the same two checks. | The lock stops two runs from redeploying the same stack at once (each would overwrite the other's `TAG`); `runLatest` cancels an older run waiting at its approval. The approval lets someone hold a deploy, e.g. while the shared host is short on memory. `batch: true` is not used: a run parked at an approval counts as running and silently blocks every later push. |
| Version tags `<major>.<minor>.<counter()>` in the variable `imageVersion`; never `latest`; one image for every environment. | `latest` drifts and says nothing about what runs. `Build.BuildId` is organisation-wide and can exceed 65534 per version component. A variable named `version` becomes the MSBuild property `Version` in every build of the run. Anything resolved at build time would force one image per environment. |
| Checks and Image on Microsoft-hosted `ubuntu-24.04`; everything builds and tests inside Docker (pinned SDK image). Only the Deploy stage runs on the self-hosted pool on the Swarm manager. | The agent needs no SDK; `ubuntu-latest` moves to a new Ubuntu without notice. The manager reaches Portainer over loopback. |
| `docker buildx build --load` → licence-history check → (Trivy, SBOM) → registry login → push. | Nothing reaches the registry before the checks pass. |
| No registry build cache. | It needs a `docker-container` buildx builder and a registry login before the build, for a build of a few minutes. |
| The variable group (`PortainerUrl`, `PortainerEndpointId`, `PortainerApiKey`) is declared only in the Deploy stage; the key reaches the script only through `env:`. | Narrowest scope for the one secret the pipeline holds. |

## Image

| Rule | Reason |
|---|---|
| DevExpress licence only at build time: BuildKit secret `dxlicense` from an ADO Secure File, mounted for the publish only; length check and `docker history` check in the pipeline; `DX1000`/`DX1002` in the publish log fail the build. No licence at run time. | `ARG`/`ENV` leave the key in the image metadata and the build cache; a runtime variable puts it into Portainer in clear text. |
| Every `NuGet.config` (any case, any folder) is excluded from the build context; only the app's own config, which lists nuget.org only, is re-included. The Dockerfile proves per project that nuget.org is the only source and that the restore contacted no other host. | NuGet walks up the tree; a config in a subfolder (e.g. a vendored or subtree framework) can list a private feed with its key in the URL. |
| Locked restore (`packages.lock.json`, `--locked-mode`) in the build and the pipeline. | The image contains exactly the reviewed package graph. |
| Publish `-r linux-x64 --self-contained false -p:UseAppHost=false`, `RuntimeIdentifiers=linux-x64` and `SatelliteResourceLanguages` in the host csproj; publish output split into a third-party layer (mtime 0) and an own-files layer, two `COPY --link`. | Drops other platforms' native assets and unused resource languages (an image went from about 1.26 GB to 0.84 GB); the third-party layer is identical across builds, so a new version pushes and pulls a few MB instead of hundreds. |
| `CompressionEnabled=false` in the host csproj; compression by a Traefik `compress` middleware on the router. | Build-time static asset compression added about 100 s to every publish and hundreds of `.gz`/`.br` files to `/app`; Traefik compresses the responses instead. |
| `TZ` and `ASPNETCORE_HTTP_PORTS` in the image, not in the stack. | One image, one time zone; the healthcheck port cannot drift from the listening port. |
| Runs as the non-root `app` user (`$APP_UID`); writable folders (`/app/logs`, `/app/FileData`, `/app/keyring`) created owned by it. | An empty named volume inherits the image folder's owner when it is mounted on it. |
| Container healthcheck on an existing page (`/LoginPage`) through bash `/dev/tcp`; no health endpoint added. | The .NET runtime images have no curl or wget. The check is a liveness check only (`pitfalls.md` 30). |

## Stack

| Rule | Reason |
|---|---|
| Secrets as external Swarm secrets with versioned names (`<prefix>_<name>_v1`), referenced through `SECRET_*` stack variables, read by the app from `/run/secrets` as its last configuration source. | Portainer stores stack variables in clear text. Secrets are immutable, so rotation is a new name plus a variable switch. Nothing reads `/run/secrets` unless the app adds a provider. |
| `failure_action: rollback`, `monitor`, `rollback_config`, `restart_policy` `on-failure` with `max_attempts: 3`. | A release that cannot start is restarted three times and then rolled back; `portainer_redeploy.py` turns the run red on the rollback. |
| `replicas: 1`, `order: stop-first` (update and rollback). | The first logon after a release changes the schema; old and new versions must never run against it at once. |
| Traefik labels under `deploy.labels`, as a list, driven by `${ROUTER}` and `${DOMAIN}`; `traefik.swarm.network`; network `traefik_proxy` external. | Compose interpolates only values, not mapping keys; Traefik's Swarm provider reads service labels and the `traefik.swarm.network` label; router names are global to Traefik. |
| Every service in the stack gets `deploy.resources.limits.memory` and `reservations.memory`, also a database or sidecar added to it. Start an XAF Blazor app at limit 2G / reservation 1G; after a week, set the limit to about 1.3–1.5 × the measured peak (`container.memory.usage.total`, max over 7 days) and the reservation near the normal working set. No CPU limit. A runtime that does not read the cgroup limit gets its own cap below it (Go: `GOMEMLIMIT`, Java: heap size, ClickHouse derives 0.9 × the limit); .NET needs none, its GC caps the heap at 75 % of the container limit. | Without a limit one service can take the whole shared host: a container without one reports the host's RAM as its limit, and one XAF app peaked at 2.4 GB that way. With a limit, a leak ends in an OOM kill and a Swarm restart of that service only. The reservation stops Swarm from placing the service on a node that cannot hold it. Measured on the shared cluster: XAF Blazor apps with a 2G limit peaked at 0.75–1.9 GB. Lowering a limit below the peak only moves the failure to an OOM kill, so lower the runtime's own cap with it. |
| Unique service name `{{SERVICE}}`, never a generic one. | Swarm adds the short service name as a DNS alias on the shared network (`pitfalls.md` 18). |
| `app.environment=${APP_ENVIRONMENT}` as a container label on the service root; `redeploy.tracked=true` under `deploy.labels` on the pipeline-built service only. | Restart alerting routes by the container label; the rollout check watches only tracked services (a database never gets the new tag). |
| Data Protection key ring on a named volume (`DataProtection__KeyRingPath: /app/keyring`, `PersistKeysToFileSystem` + `SetApplicationName`). | Without it every redeploy logs every user out and old cookies raise `AntiforgeryValidationException`. A database-backed key store is the alternative when the service must move between nodes or run several replicas. |

## Application

| Rule | Reason |
|---|---|
| Schema update at the **first logon**, through XAF's `DatabaseVersionMismatch` event: `e.Updater.Update(); e.Handled = true;`. Nothing touches the database at container start; `--updateDatabase` stays for a forced run. | XAF raises the event when it first connects for a request and finds the database behind the application; the handler runs the schema update and every module updater. An update at start broke XAF (`pitfalls.md` 1). Consequence: the healthcheck and the Swarm rollback do not see a failed update. |
| `CheckCompatibilityType.ModuleInfo`, with `<AssemblyVersion>` in the module project raised for every release with a schema change, an updater step or a DevExpress update. | `ModuleInfo` compares the module versions stored in the `ModuleInfo` table with the assembly versions; `DatabaseSchema` compares only the schema with the persistent model, so on a database whose schema is already current an updater step that only changes data never runs (`pitfalls.md` 2). A forgotten version rise runs nothing, and no CI check catches it. |
| Undoing a release that ran an updater step = restoring the database backup taken before the deploy. A backup before every such deploy. | An older image on an updated database starts healthy but refuses every logon (`pitfalls.md` 3); a Swarm rollback only rolls back the image. |
| No seed users: the template updater's `User`/`Admin` seed with empty passwords is removed in every environment, with a guard test. | No empty-password login on any deployed stack. |
| No `UseHsts()` / `UseHttpsRedirection()`. | TLS ends at Traefik; the container serves plain HTTP. |
| Fail fast at start on missing required configuration. | An empty stack variable then stops the container (and the rollout) instead of failing at the first request. |

## Pipeline defaults

| Rule | Reason |
|---|---|
| `securityScans` defaults to false; a scheduled run on `{{BRANCH}}` (1st of the month, 03:00 UTC, `always: true`) runs every scan, pushes nothing and does not deploy. | Scans cost about 2.5 minutes per run; the monthly run still catches CVEs published after the last image. |
| `tests` defaults to false on pushes; a pull-request build (Build Validation branch policy) runs the unit tests and builds no image. | About 2–3 minutes per run; the tests run where a change is reviewed. |
| Unit tests in the pinned SDK container, `TestCategory!=Integration`, results published; `NoLicx.targets` in both test and publish. | Same toolchain as the image; integration tests need a database the agent does not have. |
| Scanner images pinned (gitleaks, Semgrep, Trivy); gitleaks, vulnerable packages (High/Critical) and Trivy (fixable HIGH/CRITICAL) fail the run; Semgrep reports a count as a warning; the SBOM (CycloneDX) is a pipeline artifact. | `:latest` scanners change results without a commit. Semgrep's C# rules are too noisy to gate on. |

Rough durations on `ubuntu-24.04`: unit tests about 2–3 min, security scans about 2.5 min, image build about 5 min, deploy a few minutes after the approval (mostly the Swarm rollout and `monitor`). The first run waits longer for resource authorisations.

## Rejected alternatives

- **Schema update at container start** (the EF Core "migrate before `host.Run()`" pattern): it initialises XAF outside its warm-up and breaks every logon (`pitfalls.md` 1). Making it work needed an undocumented DevExpress API.
- **Seeding users with empty passwords only in `Development`**: still an open login wherever the environment name is wrong; the seed is removed entirely.
- **`CheckCompatibilityType.DatabaseSchema`**: misses updater steps that only change data (`pitfalls.md` 2).
- **Running the unit tests in a Dockerfile test stage**: a suite that reads the repository (solution file, `git ls-files`) fails in the minimal build context.
- **Key ring volume at the framework default path** (`/home/app/.aspnet/DataProtection-Keys`) with no code change: works, but implicitly; the explicit configuration key also documents the volume.
- **`docker stack deploy` from the agent**: Portainer could then only display the stack.
- **Build-time static asset compression**: slow publish, larger image (see above).
