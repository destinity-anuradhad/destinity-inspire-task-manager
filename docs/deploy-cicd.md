# CI/CD — tag-triggered deploy to the Windows Server

The workflow `.github/workflows/deploy.yml` builds and deploys the app to the
internal Windows Server **only when a version tag is pushed**:

```bash
git push origin v3.0.0        # ✅ runs the deploy
git push origin master        # ❌ does nothing (normal pushes never deploy)
```

The trigger is `on: push: tags: ['v*.*.*']`, so any tag shaped like
`v<major>.<minor>.<patch>` (e.g. `v3.0.0`, `v3.1.0`) starts a deploy. Branch
pushes are ignored.

The job runs on a **self-hosted runner installed on the Windows Server itself**,
so nothing has to be exposed to the internet — the runner pulls the job and
deploys locally to IIS.

---

## One-time setup

### 1. Install the self-hosted runner on the server

GitHub → repo **Settings → Actions → Runners → New self-hosted runner →
Windows**. Follow the shown commands on the server, then install it as a
service so it survives reboots:

```powershell
# in the runner folder, in an elevated PowerShell
./config.cmd --url https://github.com/destinity-anuradhad/destinity-inspire-task-manager --token <TOKEN>
./svc.cmd install
./svc.cmd start
```

The runner automatically gets the labels `self-hosted` and `Windows`, which is
what `runs-on: [self-hosted, windows]` matches. Run the runner **service
account** as a user that has **Modify** permission on both the site folder
(`IIS_SITE_PATH`) and the backup folder (`BACKUP_DIR`) — and, if you keep the
app-pool recycle step, rights to manage IIS.

### 2. Server prerequisites

- **ASP.NET Core 10 Hosting Bundle** (so IIS can host the app via
  `AspNetCoreModuleV2`). This is the runtime side.
- The workflow installs the **.NET 10 SDK** and **Node.js** per run via
  `actions/setup-dotnet` / `actions/setup-node`; pre-installing them on the
  server makes each run faster but isn't required.
- An IIS **site + application pool** already pointing at `IIS_SITE_PATH`.

### 3. Point the workflow at your IIS site

Each setting below can be set **without editing the file** by adding a repo
**Variable** of the same name (Settings → Secrets and variables → Actions →
Variables). If a Variable isn't set, the default baked into the `env:` block of
`.github/workflows/deploy.yml` is used — edit those defaults if you prefer.

| Variable | What it is | Default |
|---|---|---|
| `IIS_SITE_PATH` | IIS physical path (the web-root folder) | `C:\inetpub\destinity-tasks` |
| `BACKUP_DIR` | Where timestamped backups are kept — **outside** the web root | `C:\Backups\DestinityTasks` |
| `BACKUP_KEEP` | How many recent backups to retain (older ones are pruned) | `5` |
| `APP_POOL` | IIS application pool name (set `''` to skip the recycle) | `DestinityTasks` |
| `HEALTH_URL` | Local URL hit after deploy to confirm it's up (`''` to skip) | `http://localhost/health/ready` |

> Keep `BACKUP_DIR` **outside** `IIS_SITE_PATH` so backed-up files are never
> served by IIS.
>
> If the site is bound with a host header (`teams.destinity.lk`) rather than a
> plain port-80 binding, `http://localhost/...` may not reach it — set
> `HEALTH_URL` to the real URL or to `''`.

---

## How a deploy works

1. Checkout the tagged commit.
2. `npm ci` → `dotnet test` (the deploy **stops here if tests fail**).
3. `dotnet publish -c Release -p:Version=<tag without the "v">` → `publish-out`.
   The Release build also minifies Tailwind CSS and regenerates the brand/PWA
   images (the `.csproj` targets).
4. **Back up** the current site with `robocopy /E` into
   `BACKUP_DIR\backup-<yyyyMMdd-HHmmss>` (skipped cleanly on a first-time deploy
   when the site is empty).
5. Drop `app_offline.htm` into the site → the ASP.NET Core Module shuts the app
   down and releases file locks → `robocopy /MIR` the new files → remove
   `app_offline.htm`. The mirror **preserves** `appsettings.Production.json` and
   the `logs` / `App_Data` / `uploads` folders (edit those lists in the workflow
   for your server).
6. Health check the local URL.
7. **Prune backups** — keep the newest `BACKUP_KEEP` folders in `BACKUP_DIR` and
   delete the rest. Runs only after a successful health check.

### Configuration / secrets on the server

`robocopy /MIR` overwrites `appsettings.json` with the one from the repo. Keep
**server-specific** settings (prod connection string, etc.) in
`appsettings.Production.json` on the server — it's excluded from the mirror — and
set `ASPNETCORE_ENVIRONMENT=Production` so it layers on top. The database schema
is **never** touched by this deploy pipeline — schema changes are a separate,
approval-gated workflow (see **Database migrations** below).

### `web.config` (fixed)

- `ASPNETCORE_ENVIRONMENT` is now **`Production`** (was `Development`, which had
  been exposing detailed error pages on the live site).
- `processPath`/`arguments` corrected to `dotnet` + `.\TaskTracker.Web.dll`. The
  SDK already rewrites this on publish, so the source now simply matches the
  published output.

---

## Database migrations (manual, approval-gated)

Schema changes are **never** applied by the deploy. They run through a separate
workflow, `.github/workflows/db-migrate.yml`, that you trigger by hand and that
**pauses for approval** before it writes to production.

### One-time setup

1. **Environment with reviewers** — repo **Settings → Environments → New
   environment → `production-db`**, then add yourself (and/or others) under
   **Required reviewers**. The `apply` job won't run until a reviewer approves.
2. **Connection secret (recommended)** — repo **Settings → Secrets and variables
   → Actions → New secret → `PROD_DB_CONNECTION`** = the production task-DB
   connection string. If you skip this, the connection string from `appsettings`
   (Production) in the checked-out repo is used instead.

> Only the main task DB has migrations. The HIM database is read-only and
> cross-DB (no FKs, no migrations) — it is never touched.

### Running a migration

1. **Actions** tab → **Migrate database** → **Run workflow** → type `MIGRATE` → Run.
2. The **`plan`** job runs immediately (no approval, no DB writes) and attaches a
   **`migration-sql`** artifact — the exact idempotent SQL that *would* run.
   Download and review it.
3. The **`apply`** job shows **“Waiting”** for review. A required reviewer
   approves it → it runs `dotnet ef database update` against production.

### Order of operations for a release that changes the schema

```
1. Run "Migrate database"  → review migration.sql → approve → schema updated
2. git push origin vX.Y.Z  → app deploys against the already-updated schema
```

For a UI-only release (like v3.0.0) you skip step 1 entirely.

---

## Re-tagging (important for v3.0.0)

A tag only triggers this workflow if `deploy.yml` exists **in the commit the tag
points to**. The existing `v3.0.0` tag points at a commit made *before* this
workflow, so pushing it as-is would deploy nothing. After committing the
workflow, move the tag onto the new commit:

```bash
git add .github docs/deploy-cicd.md
git commit -m "ci: tag-triggered deploy to Windows Server via self-hosted runner"
git tag -f -a v3.0.0 -m "v3.0.0"     # move the tag onto the commit that has the workflow
git push origin master
git push origin v3.0.0 --force       # force needed only because the tag moved
```

From the next release onward it's just: commit, tag, push the tag.

## Rollback

Every deploy first copies the live site to `BACKUP_DIR\backup-<timestamp>`, so
the fastest rollback is to restore the most recent backup folder over
`IIS_SITE_PATH`: drop an `app_offline.htm` into the site, `robocopy /MIR` the
backup back, then remove `app_offline.htm`. Alternatively, re-run the previous
version tag's workflow, or restore a prior `publish-vX.Y.Z` folder onto
`IIS_SITE_PATH` manually.
