# Open after the first green deploy

Items a first deploy can leave open on purpose. Record with the user which of them stay open, and why.

| Item | What | What to do |
|---|---|---|
| Rollback drill | Prove the automatic rollback: a release that cannot start (e.g. one typed stack variable left empty, `pitfalls.md` 9) is restarted 3 times and rolled back by `failure_action: rollback` within `monitor`; `portainer_redeploy.py` turns the pipeline red on `rollback_*`. | Once, on the user's go, while the host has memory headroom: break one stack variable in Portainer, watch the rollback, restore the variable; then once through the pipeline. A rehearsal on a local single-node swarm shows the states (`updating` → `rollback_started` → `rollback_completed`, task error "unhealthy container"). |
| Database rollback rehearsal | Undoing a release with an updater step means restoring the pre-deploy backup (`pitfalls.md` 3). | Rehearse the restore once on a copy, and agree who takes the backup before each deploy with an updater step. |
| Test mail and role logons | One test mail that must arrive only at the test recipient, and a logon with each role besides the admin. | Part of "deployed": do both in the first-deploy session if the app sends mail. |
| Build Validation branch policy | A branch policy on `{{BRANCH}}` that runs this pipeline for pull requests; the template already runs the unit tests and skips Image and Deploy for `PullRequest` builds. | Add it as soon as work arrives by pull request: Repos → Branches → `{{BRANCH}}` → Branch policies → Build Validation, this pipeline; prove one PR build. |
| Selectable build agent | A self-hosted ARM build agent (e.g. a Mac with Docker via Colima) instead of Microsoft-hosted `ubuntu-24.04`. The .NET SDK segfaults under amd64 emulation. | Start on `ubuntu-24.04`. Add an ARM agent only with a pool parameter and a Dockerfile whose build stage uses `FROM --platform=$BUILDPLATFORM` while the image is built with `--platform linux/amd64`. |
| Key ring across nodes | The key ring volume is local to its node (`pitfalls.md` 16). | On a multi-node Swarm: a placement constraint, or a database-backed key store. Optional: protect the keys with a certificate. |

Smaller:

- `/app/FileData` and `/app/logs` are container-local: files stored through the default `FileDataPath` are lost on each redeploy. Mount a volume if the app stores files on disk (attachments in the database need none).
- Hand-written SQL in a module updater can break on a fresh database (a column that became a computed or alias property still exists in a grown database, since XPO never drops columns); a restored database does not show it. Test the updater once against an empty database.
