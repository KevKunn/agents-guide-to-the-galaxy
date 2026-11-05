---
name: xaf-blazor-gitops-pipeline
description: "Containerize and deploy a DevExpress XAF Blazor (XPO) app: Dockerfile with licence secret, Swarm stack with Traefik and rollback, Azure DevOps pipeline with scans/SBOM, Portainer redeploy script. Use for any XAF Blazor Docker, Portainer/Swarm, GitOps or CI/CD request, or /xaf-blazor-gitops-pipeline."
---

# XAF Blazor → Azure DevOps → ACR → Portainer/Swarm (GitOps)

Git owns the stack file, Portainer owns the per-environment values, the pipeline builds a versioned image, asks Portainer to redeploy the Repository stack at that tag, and waits for Swarm to converge. Scope: this delivery path only (Portainer Repository stack on Docker Swarm behind Traefik); not Helm, Kubernetes or a registry-only hand-over.

```
push {{BRANCH}} ─▶ Checks ([unit tests] [+ gitleaks, Semgrep, vulnerable packages])   ubuntu-24.04
              └─▶ Image  (buildx + licence secret, DX1000/1002 + history checks
                          [+ Trivy, SBOM]) ─▶ push {{ACR}}/{{IMAGE}}:1.0.n          ubuntu-24.04
              └─▶ Deploy (approval, lock) ─▶ portainer_redeploy.py {{STACK}} 1.0.n  {{AGENT_POOL}} (Swarm manager)
                          └─▶ Portainer pulls the stack file from git, Swarm rolls out,
                              healthcheck, rollback on failure, script fails red on rollback
pull request   ─▶ Checks (unit tests); no image, no deploy
monthly (cron, {{BRANCH}}) ─▶ Checks + Image with all scans; no push, no deploy
first logon ─▶ DatabaseVersionMismatch (ModuleInfo) ─▶ e.Updater.Update()  (not at container start)
```

## Inputs (placeholders)

Collect these first; read what you can from the repo and ask the user only for the rest. Never ask for secret values.

| Placeholder | Meaning | Used in | Example |
|---|---|---|---|
| `{{APP}}` | lowercase app / stack base name; also the `counter()` prefix and the pipeline folder | templates | `myapp` |
| `{{APP_PROJECT}}` | the Blazor.Server project (and its namespace and DLL name) | templates | `MyApp.Blazor.Server` |
| `{{MODULE_PROJECT}}` | the platform-agnostic XAF module project (`.Blazor` is appended for the Blazor module) | templates | `MyApp.Module` |
| `{{MODULE_CLASS}}` | the module class in `{{MODULE_PROJECT}}` | templates | `MyAppModule` |
| `{{OWN_PREFIX}}` | file-name prefix of the app's own assemblies and `_content` folders (image layer split) | templates | `MyApp.` |
| `{{TEST_PROJECT}}` | unit test project under `Source/Test/` (and its namespace) | templates | `MyApp.Test` |
| `{{APPLICATION_CLASS}}` / `{{APPLICATION_NAME}}` | the `BlazorApplication` subclass / `ApplicationName` (also the Data Protection application name) | templates | `MyAppBlazorApplication` / `MyApp` |
| `{{FIRST_MODULE_VERSION}}` | first `<AssemblyVersion>` of the module under `ModuleInfo`; above every version stored for it in any database the app meets | templates | `2.0.0.0` |
| `{{UI_LANGUAGES}}` | `SatelliteResourceLanguages` | templates | `en` or `de;en` |
| `{{SDK_VERSION}}` / `{{ASPNET_VERSION}}` | pinned image tags | templates | `10.0.402` / `10.0.13-noble` |
| `{{TZ}}` | the app's time zone (IANA name) | templates | `Europe/Berlin` |
| `{{PORT}}` | container port | templates | `8080` |
| `{{ADO_ORG}}` / `{{ADO_PROJECT}}` | Azure DevOps organisation / project | setup | – |
| `{{ACR}}` | registry login server | templates, setup | `<registry>.azurecr.io` |
| `{{ACR_CONNECTION}}` | ADO Docker Registry service connection | templates, setup | `myapp-acr` |
| `{{IMAGE}}` | repository path in the registry | templates, setup | `myapp/myapp-blazor` |
| `{{STACK}}` | Portainer stack name (exact, `pitfalls.md` 11) | templates, setup | `myapp-dev` |
| `{{SERVICE}}` | Swarm service name in the stack, unique on the cluster (`pitfalls.md` 18) | templates | `myapp-blazor` |
| `{{ENDPOINT_ID}}` | Portainer endpoint id of the Swarm (value of `PortainerEndpointId`) | setup | – |
| `{{DOMAIN}}` | public host name (value of the `DOMAIN` stack variable) | setup | – |
| `{{ROUTER}}` | Traefik router name, unique on the cluster (value of the `ROUTER` stack variable) | setup | `myapp-dev` |
| `{{AGENT_POOL}}` | self-hosted pool on the Swarm manager (deploy only) | templates, setup | – |
| `{{VARIABLE_GROUP}}` | ADO variable group with `PortainerUrl`, `PortainerEndpointId`, `PortainerApiKey` (secret) | templates, setup | `myapp-portainer` |
| `{{ENVIRONMENT}}` | ADO environment, also `APP_ENVIRONMENT` and the default `ASPNETCORE_ENVIRONMENT` | templates, setup | `Dev` |
| `{{BRANCH}}` | the deploy branch | templates, setup | `main` |
| `{{SECRET_PREFIX}}` | prefix of the Swarm secret names | setup | `myapp_dev` |
| `{{SIGNOZ_SERVICE}}` | optional: service name the app reports to its telemetry backend | setup | – |

The pipeline's deployment job id is fixed (`deployment: Deploy`): job ids allow only letters, digits and `_`, so `{{ENVIRONMENT}}` stays free.

**Folder layout assumed by the templates.** Adapt these paths if the repo differs:

```
Source/NuGet.config                      the app's own config, nuget.org only
Source/Directory.Build.props
Source/Prod/Directory.Build.props
Source/Prod/<project>/<project>.csproj   + packages.lock.json per project
Source/Test/<test project>/
```

The paths appear in `Dockerfile.blazor` (restore-layer COPY lines, `COPY Source/`), `dockerignore.template` (re-includes, the one re-included `NuGet.config`), `azure-pipelines.yml` (test project, `--configfile`, the vulnerable-packages project loop, Semgrep's `--exclude Source/Test`) and `gitleaks.toml` (test-fixture path). Change them together: `grep -n 'Source/' templates/*` lists every occurrence.

## Steps

1. **Read the references.** `references/decisions.md` (the design rules and why), `references/pitfalls.md` (what an XAF Blazor app hits), `references/azure-portainer-reference.md` (ADO, Portainer and stack long form).

2. **Fill the templates** (`templates/`) into the app repo:

   | Template | Goes to |
   |---|---|
   | `Dockerfile.blazor`, `NoLicx.targets` | `.devops/docker/` |
   | `dockerignore.template` | `.dockerignore` (add every project folder the host references, and every non-project folder the build needs) |
   | `gitattributes.template` | `.gitattributes`, then `git add --renormalize .` and `git ls-files --eol` |
   | `gitleaks.toml` | `.gitleaks.toml`; fill the `<…>` placeholders, one entry per known finding, each with why and what is owed; delete the blocks that do not apply; a legacy tree's entry is deleted together with the tree |
   | `stack.yml` | `.devops/stacks/{{STACK}}.stack.yml`; keep the Traefik labels a list under `deploy.labels` driven by `${ROUTER}`/`${DOMAIN}`; network `traefik_proxy`, entrypoint `websecure` and resolver `le` as the cluster's Traefik names them (`certresolver` only with ACME; setup-checklist C4); replace the blocks marked OPTIONAL (SMTP, SigNoz, Slack) with the app's own keys or delete them; every service keeps a memory limit and reservation (`decisions.md`, Stack), resized from the measured peak |
   | `azure-pipelines.yml` | `.devops/pipelines/{{APP}}/azure-pipelines.yml` |
   | `portainer_redeploy.py` | `.devops/scripts/` **unchanged** |

   In the Dockerfile: one restore-layer COPY line per project the host references (csproj + lock file), in dependency order; keep `App.razor` and `_Imports.razor` there. One `-name`/`-path` pair per own assembly prefix in the layer split (a vendored framework counts as own). The healthcheck timings (`15s/5s/60s/3`) drive the stack's `monitor: 120s` and the script's `--timeout 600` (`pitfalls.md` 15); change one, recheck the chain.

3. **App changes** (product code, on the user's go):
   - **Secrets from files**: `templates/SecretFiles.cs` into `<APP_PROJECT>/Hosting/`, the call from `templates/Program.snippet.cs` as the last configuration call, `templates/SecretFilesTests.cs`. File name = configuration key with `__`; `/run/secrets` overrides appsettings, environment and command line; a missing directory is ignored (local starts).
   - **First-logon update**: `templates/DatabaseVersionMismatch.snippet.cs`. XAF raises `DatabaseVersionMismatch` when it first connects for a request and finds the database behind the application; the handler runs `e.Updater.Update()` (schema update plus every module updater) and sets `e.Handled`. `CheckCompatibilityType.ModuleInfo` decides "behind" by the module versions in the `ModuleInfo` table; `DatabaseSchema` would look only at the schema and skip data-only updater steps (`pitfalls.md` 2). Add `<AssemblyVersion>{{FIRST_MODULE_VERSION}}</AssemblyVersion>` to the module csproj (`templates/csproj.snippet.xml`), `templates/DatabaseVersionMismatchTests.cs`, and `InternalsVisibleTo` for the test project. **No update at container start** (`pitfalls.md` 1). Keep `--updateDatabase` in `Program.Main` for a forced run.
   - **Host csproj** (`templates/csproj.snippet.xml`): `CompressionEnabled=false`, `RuntimeIdentifiers=linux-x64`, `SatelliteResourceLanguages`; then re-lock (`dotnet restore --force-evaluate`) and commit the lock files (`pitfalls.md` 24, 25).
   - **Data Protection key ring**: `templates/Startup.DataProtection.snippet.cs` at the end of `Startup.ConfigureServices`, key `DataProtection:KeyRingPath` = `""` in `appsettings.json` (`pitfalls.md` 16).
   - **No seed users**: remove the template updater's `User`/`Admin` seed (empty passwords) entirely, with a guard test (`pitfalls.md` 5).
   - **No HSTS / HTTPS redirection**: remove `UseHsts()` and `UseHttpsRedirection()` from `Startup.Configure`; TLS ends at Traefik (`pitfalls.md` 17).
   - **Fail fast** on missing required configuration at start (connection string, `AppUrl`, signing key), so an empty stack variable stops the container instead of failing later.

4. **Local proof** (Docker on the developer machine; no remote write):
   - `docker buildx build --load --platform linux/amd64 --provenance=false -f .devops/docker/Dockerfile.blazor --secret id=dxlicense,src=<licence file> -t {{APP}}-blazor:local .` with a non-cached publish (`--no-cache-filter build`): exit 0, `DX100[02]` 0, MSB3245 counted and explained, 0 licence-substring hits in `docker history --no-trunc`, `docker image inspect` and an exported filesystem, no `nuget.config` under `/app`, `id` gives the non-root `app` user, no `.gz`/`.br` files from the host project (a referenced Razor class library compresses per project, `pitfalls.md` 24). A second fresh build gives the same diffID for the third-party layer and an own layer of a few MB (`pitfalls.md` 25).
   - `docker stack config -c <stack file>` with dummy values for every `${VAR}`: exit 0, `app.environment` once, no `$${`, no `Password=`; `python -m py_compile` the script; `yaml.safe_load` the pipeline.
   - The pipeline's exact test command in the SDK image on a normal clone, not a worktree: same result as on Windows (`pitfalls.md` 26).
   - Run the image against a **fresh copy** of the database (restored from a backup, never production; a new copy needs the user's go) with dummy secret files mounted read-only at `/run/secrets`, `ASPNETCORE_ENVIRONMENT` as a real environment variable and a named volume at `/app/keyring` with `DataProtection__KeyRingPath=/app/keyring`: healthy, `/LoginPage` 200, 0 secret hits in `docker logs` and `docker inspect`; schema dump before and after start (0 DDL: the start does not touch the database); close the browser first (`pitfalls.md` 4), then the first logon runs the update and reaches the main page; logon per role; schema dump after. Then `docker rm -f` and a new container from the same image with the same volume (not `docker restart`, `pitfalls.md` 29): still logged on, 0 DDL, no `AntiforgeryValidationException`.

5. **Setup with the user**: `references/setup-checklist.md`, step by step. The user creates each item; the agent checks it. Gate every write to ADO, Portainer, the Swarm, the registry or the database on the user's go for that write.

6. **First pipeline run with `deploy=false`** (on the user's go, after registering the pipeline): image in the registry; once with `securityScans=true` to see the scan results. Its tag becomes the stack's first `TAG`.

7. **First deploy and logon**: database backup first (`pitfalls.md` 3), browser tabs on the app closed; a run on `{{BRANCH}}` with the defaults, approved in the environment. Expect `==> Rollout converged: 1 task(s) running at 1.0.n`. Then `https://{{DOMAIN}}/` with a valid certificate, the first logon (schema update), per-role logons, a compressed `.js` response; if the app sends mail, a test mail that reaches only the test recipient. The deploy that introduces the key ring logs everyone out once; a second deploy must keep logons.

8. **Monitoring check**: `ls /run/secrets` in the container (names only); if the app uses them, the telemetry backend shows `{{SIGNOZ_SERVICE}}` and a forced error reaches the error channel; host memory judged by `system.memory.utilization` state=used (`pitfalls.md` 31). Record what stays open (`references/deferred.md`) with the user.

## Every later release

- A release with a schema change, an updater step or a DevExpress update raises the module's `<AssemblyVersion>`; without it nothing updates (`pitfalls.md` 2).
- Before deploying such a release: a database backup. Undoing it means restoring that backup; a Swarm rollback alone leaves an older image on an updated database (`pitfalls.md` 3).
- Close browser tabs on the app before the deploy if the update should be watched (`pitfalls.md` 4).

## Hard rules

- Never touch production: no production database, server, stack or secret, not even read access for "a quick check". The first database is a copy restored from a backup.
- No write to ADO, Portainer, the Swarm, the registry or any database without the user's go for **that** write. Registering the pipeline, each run, each approval, the branch policy and each secret are separate writes.
- On a shared Swarm never touch other projects' stacks, secrets, networks or Traefik routers. Router and service names must be unique on the cluster.
- Never print, log, copy or commit a secret: no licence content, API key, PAT, password, connection string or webhook URL in a chat, a log, a file or a stack variable. Secret values only into Swarm secrets (`printf '%s'`), ADO secret variables or the Secure File, by the user. Check with `ls`, never `cat`.
- Scanner images pinned (no `:latest`), no `continueOnError`, `set -euo pipefail` in every bash step, no secret in a pipeline log.
- Version tags only, never `latest`; one image for every environment.

## References

- `references/setup-checklist.md`: who does what, in order, with a check per step; stack variable names.
- `references/pitfalls.md`: symptom → cause → fix for what an XAF Blazor app hits on this path.
- `references/decisions.md`: the design rules with their reasons, rejected alternatives, rough stage durations.
- `references/azure-portainer-reference.md`: Azure DevOps setup and traps, the Portainer redeploy API, stack authoring, app preconditions, generic symptom → cause.
- `references/deferred.md`: what a first deploy can leave open (rollback drill, database rollback rehearsal, test mail, branch policy, ARM build agent, key ring across nodes).
