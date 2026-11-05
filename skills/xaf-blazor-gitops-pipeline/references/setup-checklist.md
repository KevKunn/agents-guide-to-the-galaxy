# Setup checklist, in order

What only the user (the person who owns Azure DevOps, Portainer, the Swarm, the registry and the SQL server) does. The agent prepares the exact names, the user creates each item, and the agent checks each item the user reports as done (column "Check"). The agent creates none of it without the user's go for that one write.

The long form of the ADO and Portainer steps (WIF connection, ABAC registry role, environment checks, pool queue, redeploy API) is `azure-portainer-reference.md`. Work through this list **with** the user, one step at a time; most of these fail silently or with a misleading message, and the order matters.

## Fixed names (fill before starting)

| What | Placeholder |
|---|---|
| ADO organisation / project / repo | `{{ADO_ORG}}` / `{{ADO_PROJECT}}` / the app's repo |
| Pipeline file | `.devops/pipelines/{{APP}}/azure-pipelines.yml` on `{{BRANCH}}` |
| Stack file | `.devops/stacks/{{STACK}}.stack.yml` |
| Portainer stack | `{{STACK}}` on endpoint `{{ENDPOINT_ID}}` |
| ADO environment | `{{ENVIRONMENT}}` |
| Variable group | `{{VARIABLE_GROUP}}` |
| Service connection (ACR) | `{{ACR_CONNECTION}}` |
| Secure file | `DevExpress_License.txt` |
| Registry / image | `{{ACR}}` / `{{IMAGE}}:<1.0.n>` |
| Traefik | network, entrypoint and cert resolver as the cluster's Traefik names them (templates: `traefik_proxy`, `websecure`, `le`), router `{{ROUTER}}` |
| Domain | `{{DOMAIN}}`; `APP_URL=https://{{DOMAIN}}/` |
| Swarm secrets | `{{SECRET_PREFIX}}_<name>_v1` |
| Stack service / key ring volume | `{{SERVICE}}` (unique on the cluster, `pitfalls.md` 18) / `{{STACK}}_keyring` (created by Swarm on the first deploy) |
| Self-hosted pool (Swarm manager, deploy only) | `{{AGENT_POOL}}` |

## A. Database and DNS

| # | Who | Step | Check |
|---|---|---|---|
| A1 | user | Create the database on the target SQL server. For a migrated app: restore it from a backup in its state **before** the new DevExpress version, so the first logon shows the schema update. Switch off anything that would send mail or run jobs from restored data, and empty the passwords of the test role users if logins are needed for the proof. Keep the raw backup: it is the rollback for every release with an updater step (`pitfalls.md` 3). | Read-only query through the app login. |
| A2 | user | A SQL login for the app, `db_owner` on exactly this database (the first-logon update creates schema), no server roles. Create it **without** `MUST_CHANGE` (`CHECK_POLICY` as the server requires), otherwise the first logon fails with error 18488 (`pitfalls.md` 8). The SQL server must be reachable from the Swarm node. | Login from the Swarm manager with `sqlcmd` (it connects without a password-change prompt). |
| A3 | user | DNS name `{{DOMAIN}}` pointing at the Swarm's Traefik entry. | `nslookup`; after the deploy a certificate from `le`. |

Connection string form: XPO picks its provider from the string itself, and only this form is accepted (`pitfalls.md` 6):

```
Data Source=<host>,<port>;Initial Catalog=<database>;User ID=<user>;Password=<password>;TrustServerCertificate=True;Encrypt=True
```

## B. Azure DevOps

| # | Who | Step | Check |
|---|---|---|---|
| B1 | user | Service connection `{{ACR_CONNECTION}}`: Docker Registry → Azure Container Registry → **Workload Identity Federation**. Role of its principal on an ABAC registry: `Container Registry Repository Writer` (`AcrPush` is not evaluated there), then wait about 5 minutes. | `az acr show --query roleAssignmentMode`; read the role assignment. |
| B2 | user | Agent pool `{{AGENT_POOL}}` (the self-hosted agent on the Swarm manager): a queue in the project, pipeline permitted, agent online. Checks and Image run on Microsoft-hosted `ubuntu-24.04`; this pool only deploys. | The project's queues list it (`azure-portainer-reference.md` 1). |
| B3 | user | Environment `{{ENVIRONMENT}}`, created explicitly, with the checks **Exclusive Lock** and **Approval**. With the lock, `lockBehavior: runLatest` cancels an older run that still waits at the approval. | Read the environment's check configurations: two checks. |
| B4 | user | Variable group `{{VARIABLE_GROUP}}`: `PortainerUrl` (from the agent on the manager, over loopback), `PortainerEndpointId` = `{{ENDPOINT_ID}}`, `PortainerApiKey` = access token of a Portainer CI user, **secret**. | Read the group (names, not values). |
| B5 | user | Secure file `DevExpress_License.txt` (Library → Secure files), the key of the DevExpress version in use (about 630 characters). | File present. |
| B6 | user, on go | Register the pipeline: New pipeline → Azure Repos Git → repo → Existing YAML → branch `{{BRANCH}}`, the pipeline file. Only after the push of the pipeline file, so the push itself starts no run. Set the pipeline's **default branch** to `{{BRANCH}}` (also when it was first registered from a feature branch). | Read the definition. |
| B7 | user | Pipeline permissions per resource: environment, variable group, secure file, service connection, pool. Otherwise the first run waits on "needs permission" until someone grants each prompt. | Read the pipeline permissions. |
| B8 | user, optional | Build Validation branch policy on `{{BRANCH}}` running this pipeline (YAML `pr:` has no effect on Azure Repos). A PR build runs the unit tests; Image and Deploy are skipped. See `deferred.md`. | `az repos policy list --branch {{BRANCH}}`; one PR build with a test result and Image skipped. |

## C. Portainer and Swarm

| # | Who | Step | Check |
|---|---|---|---|
| C1 | user | Registry: Registries → Custom registry `{{ACR}}` (no `https://`), own pull principal with `Container Registry Repository Reader` (+ `Catalog Lister` for Browse). The stack must use this registry. | Browse lists the repositories. |
| C2 | user | Git credential: My account → Git credentials → Basic, user without `@` (an e-mail address can break the clone URL), password a PAT with **Code (Read)** on the repo. Git credentials belong to the Portainer user. | `git clone --depth 1 -b {{BRANCH}}` on the manager, the PAT read with `read -rs`. |
| C3 | user | Swarm secrets on the manager, one per value, **versioned names**: `read -rs V; printf '%s' "$V" \| docker secret create {{SECRET_PREFIX}}_connection_v1 -` (no trailing newline, nothing in the shell history). Likewise `_urlsigningkey_v1` (`openssl rand -base64 48`) and, for the template's optional block, `_slack_webhook_v1`, `_smtp_password_v1` (replace with the app's own secrets or delete). Secrets are immutable: **rotation = a new secret `_v2`, switch the `SECRET_*` variable to it, redeploy**; never edit in place. Alternatively Portainer → Secrets → Add with Encode on. Check the connection string form before creating it (`pitfalls.md` 6, 7). | `docker secret ls --filter name={{SECRET_PREFIX}}` (names only). |
| C4 | user | Network `traefik_proxy` exists (overlay, swarm scope) and the target host is a manager. | `docker network ls --filter name=traefik_proxy`, `docker node ls`. |
| C5 | user, after the first image | Repository stack `{{STACK}}`: build method Repository, repo URL without `user@`, authentication with C2, reference `refs/heads/{{BRANCH}}`, compose path `.devops/stacks/{{STACK}}.stack.yml`, **GitOps updates off**. Type the stack name exactly (a typo shows only at the first deploy as "stack not found"). Variables in advanced mode **before** the first deploy, `TAG` = the first pushed image tag (never `latest`). No secret value in a variable. | Read the stack variables: `SECRET_*` hold only names. |
| C6 | user, optional | Error channel (the template's optional block: a Slack incoming webhook); the URL goes only into the secret from C3, never into a chat or a variable. | A forced error shows in the channel. |
| C7 | user, optional | Telemetry (the template's optional block: SigNoz): the OTLP endpoint reachable from the Swarm network goes into `SIGNOZ_OTLP_ENDPOINT`; a host-memory alert, if any, on `system.memory.utilization` state=used at a percentage (`pitfalls.md` 31). | The telemetry backend shows the service `{{SIGNOZ_SERVICE}}` after the first start. |

Stack variables of the template (names only; take the final list from your stack file with `grep -o '\${[A-Za-z_]*' <stack file> | sort -u`; ignore `VAR` from the header comment). The variables from `SMTP_HOST` to `SIGNOZ_SERVICE_NAME_SUFFIX` and the last two secrets belong to the optional block: replace them with the app's own keys or delete them.

```
ACR
TAG
APP_ENVIRONMENT
ASPNETCORE_ENVIRONMENT
ROUTER
DOMAIN
APP_URL
SMTP_HOST
SMTP_PORT
SMTP_FROM
SMTP_USERNAME
SMTP_USE_SSL
SMTP_TEST_MAIL_RECIPIENT
SMTP_SKIP_MAIL_SENDING
SIGNOZ_ENABLED
SIGNOZ_OTLP_ENDPOINT
SIGNOZ_SERVICE_NAME_SUFFIX
SECRET_CONNECTION_STRING
SECRET_URL_SIGNING_KEY
SECRET_SLACK_WEBHOOK
SECRET_SMTP_PASSWORD
```

`TAG` and `APP_ENVIRONMENT` are set again by the pipeline on every redeploy. `DataProtection__KeyRingPath` is fixed in the stack file, not a variable. Optional block: `SMTP_USE_SSL` may be left out (`${SMTP_USE_SSL:-Auto}` substitutes `Auto` when unset or empty); `SIGNOZ_SERVICE_NAME_SUFFIX` may be empty; an empty `SMTP_PORT`, `SMTP_SKIP_MAIL_SENDING` or `SIGNOZ_ENABLED` stops the app at start (`pitfalls.md` 9).

## D. Runs (each on the user's go)

| # | Step | Expect |
|---|---|---|
| D1 | Push `{{BRANCH}}` with the pipeline, stack and Dockerfile, then B6. | No run starts before B6. |
| D2 | First run with `deploy=false` (optionally `securityScans=true` to measure the scans). | Image `1.0.n` in the registry; Deploy skipped. Use that tag as `TAG` in C5. |
| D3 | Database backup taken (the release carries an updater step), browser tabs on the app closed (`pitfalls.md` 4); then a run from `{{BRANCH}}` with defaults; approve the Deploy stage. | Log ends with `==> Rollout converged: 1 task(s) running at 1.0.n`. Check the branch first: the Deploy stage only runs on `refs/heads/{{BRANCH}}`. |
| D4 | First logon on `https://{{DOMAIN}}/`. | Valid certificate; the first logon runs the schema update and reaches the main page; `Content-Encoding` set on a `.js` response (Traefik compression). |
| D5 | A second deploy while logged on. | Still logged on afterwards (key ring volume), no `AntiforgeryValidationException`, no DDL. The deploy that introduces the key ring logs everyone out once (`pitfalls.md` 16). |
| D6 | Monitoring. | `docker exec <container> ls /run/secrets` lists names (never `cat`); the optional telemetry and error channel show the service and a forced error; host memory has headroom. After a week: the service's peak `container.memory.usage.total` against its `container.memory.usage.limit`; resize limit and reservation (`decisions.md`, Stack) in the stack file. |
| D7 | Monthly scan schedule: ADO → pipeline → Triggers shows no UI-defined schedule (it would override the YAML `schedules:`); the pipeline's "Scheduled runs" lists the next 1st of the month. After the first scheduled run: Checks and Image with all scans, no push, Deploy skipped. | Each scheduled run also takes a `counter()` value without an image. |

Note: each run takes a `counter()` value, also a cancelled one, so deployed versions can have gaps.
