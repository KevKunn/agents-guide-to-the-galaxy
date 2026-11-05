# Azure DevOps, Portainer and Swarm reference

The long form behind `setup-checklist.md`: the setup steps with misleading failure modes, the Portainer redeploy API, stack authoring rules, what the app must bring along, and a symptom → cause table. XAF-specific failures are in `pitfalls.md`.

## 1. Azure DevOps setup

### Service connection: Workload Identity Federation

WIF has no secret, so nothing expires; a client secret on an ADO-managed principal runs out silently and surfaces months later as a broken push.

There is no "Convert" for Docker Registry connections (only for Azure Resource Manager ones). To move an existing registry connection to WIF:

1. Rename the old connection (append `-old`) to free the name.
2. Create a new one: Docker Registry → Azure Container Registry → Authentication Type **Workload Identity Federation** → the registry.
3. Give it the exact old name (pipelines reference connections by name), grant it to this pipeline.
4. After a successful push, delete the old connection; check `az ad app list --all` for a leftover principal.

The federation is bound to organisation and project; a renamed or copied project needs a new connection.

### Registry role on an ABAC registry

```bash
az acr show --name <registry> --query roleAssignmentMode -o tsv
```

`AbacRepositoryPermissions` means `AcrPush`/`AcrPull` are not evaluated for data operations. Only these count:

| Role | Grants |
|---|---|
| `Container Registry Repository Reader` | pull |
| `Container Registry Repository Writer` | push + pull |
| `Container Registry Repository Contributor` | + delete |
| `Container Registry Repository Catalog Lister` | list repositories |

ADO assigns a new connection only `AcrPush`, which does nothing in this mode: `docker login` succeeds, the layer upload fails with `denied: requested access to the resource is denied` (an authentication problem reads `unauthorized: Invalid clientid or client secret` instead). Assign `Container Registry Repository Writer` to the connection's principal, the Reader (plus Catalog Lister for Portainer's Browse) to the pull principal Portainer uses. Wait about five minutes: during propagation the error is identical to a missing role.

### Variable group

`{{VARIABLE_GROUP}}` with `PortainerUrl` (as seen from the deploy agent on the manager, usually loopback with Portainer's self-signed certificate), `PortainerEndpointId`, `PortainerApiKey` (secret). The token comes from Portainer → My account → Access tokens and is shown once; it carries its owner's permissions, so use a dedicated Portainer CI user. Authorise the pipeline under the group's Pipeline permissions.

Find the endpoint id on the manager (token read without echo, never printed):

```bash
read -rsp 'Portainer token: ' T; echo
curl -skS -H "X-API-Key: $T" https://localhost:9443/api/endpoints \
  | python3 -c 'import json,sys; [print(e["Id"], e["Name"]) for e in json.load(sys.stdin)]'
```

`404 page not found`: Portainer speaks HTTPS on 9443, not HTTP on 9000. `unauthorized`: wrong token. `[]`: the user sees no environment.

### Environment

A run started from the web UI creates a referenced environment; a run started by API or CLI fails with `Environment ... could not be found`. Create it explicitly (UI, or `az devops invoke --area distributedtask --resource environments --http-method POST`), then add the checks **Exclusive Lock** and **Approval**. Verify instead of assuming:

```bash
az devops invoke --org https://dev.azure.com/{{ADO_ORG}} --area pipelineschecks \
  --resource configurations --route-parameters project={{ADO_PROJECT}} \
  --query-parameters resourceType=environment resourceId=<envId> --api-version 7.1-preview
```

`count: 0` means nothing protects the environment. The first-run resource authorisation prompt is not an approval.

### Concurrency: the lock, not `batch`

Two runs redeploying one stack overwrite each other's `TAG`; the first run's rollout check then waits for a tag nobody rolls out. The Exclusive Lock plus `lockBehavior: runLatest` on the Deploy stage lets the newer run win and cancels the older one, including a pending approval (an approval for a superseded commit is one nobody wants to grant). `lockBehavior` does nothing without the lock check.

Do not use `batch: true` for this: a run waiting at an approval counts as running, so one unattended approval stops every later push from starting a run, without any error. `batch` also cannot cover a hand-started run.

### Agent pool queue

A self-hosted pool exists at organisation level; the project needs a queue for it, or `pool: name: {{AGENT_POOL}}` finds no agent after the image is already built. Check the project's queues, not the organisation's pools:

```bash
az devops invoke --org https://dev.azure.com/{{ADO_ORG}} --area distributedtask --resource queues \
  --route-parameters project={{ADO_PROJECT}} --api-version 7.1-preview
az pipelines agent list --org https://dev.azure.com/{{ADO_ORG}} --pool-id <id>
```

## 2. Pipeline traps

- **A variable named `version` reaches MSBuild.** Pipeline variables become environment variables, and MSBuild reads them as properties. Use `imageVersion`.
- **`$(Build.BuildId)` overflows a version component** (≤ 65534; the id counts organisation-wide): `error CS7034: The specified version string … does not conform`. Use `counter()`.
- **A boolean parameter renders as `True`/`False`** in a script. Compare in a template expression, or lowercase before comparing in bash.
- **Deployment jobs do not check out.** `- checkout: self` in the deploy steps.
- **A push of the pipeline file starts a run** once the pipeline exists. Register the pipeline after the push, or commit with `***NO_CI***` in the message.
- **`az pipelines run` says only "validation errors".** The preview endpoint gives the real message:

  ```bash
  echo '{"previewRun": true, "resources": {"repositories": {"self": {"refName": "refs/heads/{{BRANCH}}"}}}}' > preview.json
  az devops invoke --org https://dev.azure.com/{{ADO_ORG}} --area pipelines --resource preview \
    --route-parameters project={{ADO_PROJECT}} pipelineId=<id> \
    --http-method POST --api-version 7.1 --in-file preview.json
  ```

  The same call with `templateParameters` checks the compile-time branches (`securityScans`, `tests`, `deploy`) without a run.
- **Logs of a failed run:** `--area build --resource timeline` gives the log id per task, `--resource logs` the log.
- **On Windows run `az` from PowerShell or with `MSYS_NO_PATHCONV=1`.** Git Bash rewrites a leading `/subscriptions/…` into a Windows path; Azure answers `MissingSubscription`.

## 3. Portainer redeploy API

`portainer_redeploy.py` encodes these rules; copy it unchanged, and keep them if it is ever rewritten.

### The endpoint overwrites what the payload omits

`PUT /api/stacks/{id}/git/redeploy?endpointId={n}` replaces the stack's git configuration from the payload; a missing field is reset to its zero value:

| Field omitted | Effect | Symptom |
|---|---|---|
| `repositoryAuthentication` | credentials dropped | `authentication failed, please ensure that the git credentials are correct`, although a redeploy from the UI works |
| `repositoryReferenceName` | default branch checked out and stored | `open /data/compose/<id>/<sha>/<path>: no such file or directory` |
| `env` | every stack variable wiped | the app starts with empty settings |

The password may be omitted while `repositoryAuthentication` is true (Portainer keeps it). The reference comes from the branch the pipeline built, not from the stack (an earlier failed run may have clobbered it).

### Keep the environment, change only what the pipeline drives

`env` replaces the whole list: read the stack, drop the entries the pipeline drives (`TAG`, each `--set NAME=VALUE`), append the new values, send everything back. `--set` refuses an empty value, because an empty stack variable interpolates silently.

### A 2xx is not a rollout

Portainer answers when it accepts the request. The script polls Swarm until every watched service runs the new tag and every task of that tag is running, and fails at once on a rollback or pause that started with this redeploy (`pitfalls.md` 14). The default timeout is 600 s: the first pull of a large image onto a node can take minutes. On failure it prints the last task errors: exit `139` is SIGSEGV (often a missing native library), `137` an OOM kill, a task that starts and dies repeatedly usually refuses its configuration.

### Watch only what the pipeline builds

Only services labelled `redeploy.tracked=true` (under `deploy.labels`) are watched; a database or sidecar never gets the new tag and would make every run wait out the timeout. If no service carries the label, all are watched, so a forgotten label fails red rather than passing green.

### Finding the stack, TLS, direct calls

- The stack is looked up by exact name plus endpoint id (the id field is spelled `EndpointId`, `EndpointID` or `Endpoint.Id` across versions); ids change when a stack is recreated. A stack without `GitConfig` (web editor) is refused with a clear message.
- `--insecure` only for Portainer on loopback with its self-signed certificate; verification stays on by default.
- Never print the payload or the stack environment.
- Useful reads on the manager:

  ```bash
  # what the stack points at, password stripped; ConfigHash = the commit last deployed
  curl -skS -H "X-API-Key: $T" https://localhost:9443/api/stacks/<id> \
    | python3 -c 'import json,sys; g=json.load(sys.stdin).get("GitConfig",{}); g.get("Authentication",{}).pop("Password",None); print(json.dumps(g,indent=2))'
  # git credentials belong to a user: /api/users/<id>/gitcredentials (not /api/gitcredentials)
  ```

- A redeploy is rejected while someone operates the stack in the UI (Portainer locks it); retry.

## 4. Stack authoring

- **One file, `${VAR}` for every difference.** `:-default` only where the value is the same everywhere; an unset variable is an empty string without an error, so list every variable (`setup-checklist.md`).
- **Traefik labels under `deploy.labels`, as a list.** On the service root they are container labels, which Traefik's Swarm provider ignores (the host 404s). In mapping form `${ROUTER}` in a key never interpolates; `docker stack config` shows `$${ROUTER}`.
- **`loadbalancer.server.port` is mandatory**; never `ports:` (a published host port bypasses Traefik and TLS).
- **`tls.certresolver`** only where Traefik uses ACME with that resolver; with static certificates plain `tls=true`, since a resolver that does not exist breaks the route.
- **Router and middleware names are global to Traefik**: derive them from `${ROUTER}`.
- **`traefik_proxy` is external**; never declare it as a new network.
- **`app.environment=${APP_ENVIRONMENT}` under the service root `labels:`** on every service (the restart alerting reads container labels); the pipeline sets the value on every redeploy. A stack not yet deployed by the pipeline needs it set by hand once.
- **Secrets:** `target` is the configuration key (`ConnectionStrings__ConnectionString`); the external name comes from a `SECRET_*` variable, so rotation is a new secret plus a variable edit. Never a secret value in a stack variable (clear text in Portainer).
- **Volumes:** created once and reused; changed `driver_opts` take effect only after `docker volume rm <stack>_<name>`. Volume names are stack-scoped. A service with a local volume is tied to that node's data: pin it with `placement: constraints` on a multi-node Swarm. A bind mount gets `create_host_path: false` so a missing path fails instead of becoming an empty folder.
- **A credential needed at mount time** (CIFS/SMB volume) cannot come from a Docker secret; prefer NFS (no credential), or a host-level mount the stack bind-mounts read-only.
- **No `depends_on` in Swarm.** A further service that waits for another needs an unbounded `restart_policy`; keep `max_attempts` on the service whose repeated failure is a real fault.
- **`stop-first` with one replica** while the app changes the schema (first-logon update). An app that never migrates could use `start-first` and more replicas.
- **Verify locally:** `docker stack config -c <stack file>` with every `${VAR}` exported (dummy values): exit 0, one `app.environment` line per service, no `$${`, no `Password=`.

## 5. What the app must bring along

- **A provider for `/run/secrets`.** Nothing reads it automatically; without one the app silently uses its `appsettings.json` defaults (`SecretFiles.cs`). Verify in the running container with `ls /run/secrets` (names only).
- **Configuration read at run time**, never baked in at build time (a URL in a bundle, `#if` per environment, an `appsettings.<env>.json` inlined at publish). One image must serve every environment.
- **LF line endings** on everything a container or Linux agent executes (`.gitattributes`).
- **Plain HTTP in the container**, no HTTPS redirection. If the app needs the original scheme or client IP, configure forwarded headers and trust only the proxy network.
- **Fail fast** on missing required configuration, so the rollout check sees it.
- **Something creates the database.** Schedulers such as Hangfire or Quartz create their schema, not the database. List every database beside the secrets.

## 6. Symptom → cause

Marked ⚠ where the message points away from the cause.

| Symptom | Cause |
|---|---|
| `unauthorized: Invalid clientid or client secret` on push | The connection's secret expired or was reset; move it to WIF. |
| ⚠ `denied: requested access to the resource is denied` after a successful login | ABAC registry, `AcrPush` ignored: assign `Container Registry Repository Writer`, or wait five minutes for propagation. |
| `No such image` reported by Swarm | The pull failed: Portainer's registry credentials, or the registry is not selected for the stack. |
| Restore runs on every build | Source copied before the restore; keep the csproj/lock-file layer separate. |
| `Environment ... could not be found or has not been authorized` | The environment does not exist (API/CLI runs do not create it). |
| `not authorized to use variable group` / run waits for permission | Pipeline permissions per resource; a one-time authorisation, not an approval. |
| Deployment job cannot find its files | `- checkout: self` missing. |
| Deploy ran without approval | No approval check on the environment; verify with the API. |
| `No agent found in pool …` | The project has no queue for the organisation's pool. |
| ⚠ `error CS7034: … version string … does not conform` | A variable named `version`, or `Build.BuildId` above 65534. |
| A boolean parameter has no effect | `True`/`False` compared against `"true"`. |
| ⚠ `MissingSubscription` from `az` on Windows | Git Bash path conversion; PowerShell or `MSYS_NO_PATHCONV=1`. |
| ⚠ `authentication failed …` on redeploy, UI redeploy works | `repositoryAuthentication` missing from the payload. |
| ⚠ `open /data/compose/…: no such file or directory` | `repositoryReferenceName` missing; default branch checked out. |
| All stack variables empty after a redeploy | `env` sent without the existing entries. |
| `stack ... not found` | Stack not created, or its name differs (`pitfalls.md` 11). |
| `404 page not found` from the API | Wrong path or port (HTTPS 9443). |
| ⚠ `services still updating: <stack>_db`, then `rollout did not converge` | No `redeploy.tracked=true` on the built service, so the database is watched. |
| Rollout times out on the first deploy to a node | First pull of a large image; timeout 600 s. |
| Two runs of the same commit, one red | Two redeploys of one stack; Exclusive Lock plus `lockBehavior: runLatest`. |
| ⚠ Pushes land but no CI run starts | `batch: true` and a run parked at an approval. |
| ⚠ Container restarts, no alert or the wrong channel | `app.environment` missing or empty, or under `deploy.labels`; check `docker inspect <container> --format '{{ index .Config.Labels "app.environment" }}'`. |
| Hostname 404s although the service runs | Traefik labels on the service root or in mapping form. |
| One environment answers for another's host | Shared router name. |
| ⚠ A service reaches another stack's backend | Short service names are aliases on the shared network (`pitfalls.md` 18). |
| TLS errors after copying a stack | `tls.certresolver` names a resolver this Traefik lacks. |
| ⚠ Config value ignored, appsettings default used | No `/run/secrets` provider, secret target ≠ configuration key, or a trailing newline (`printf '%s'`). |
| ⚠ `no such file or directory` for a script that exists | CRLF line endings. |
| Redirect loop behind Traefik | The app enforces HTTPS (`pitfalls.md` 17). |
| Healthcheck unhealthy forever, container fine | Healthcheck uses curl/wget, which the image lacks. |
| Changed volume options have no effect | The volume already exists. |
| A bind-mounted import folder is empty, no error | Missing host path created as an empty folder; `create_host_path: false`. |
| A scheduler cannot reach its database | It creates its schema, not the database. |
