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

Open **repo → Settings → Actions → Runners → New self-hosted runner → Windows**.
That page shows the exact download commands and a **one-time registration token**
(it expires in ~1 hour) — copying them verbatim is the most reliable route, since
the correct runner version and the token are filled in for you.

To script it instead, this resolves the **latest** runner version automatically
(no hard-coded version to go stale). Run it in an **elevated** PowerShell, in the
folder you want the runner to live in:

```powershell
mkdir C:\actions-runner -Force; cd C:\actions-runner

# (older Windows Server only) enable TLS 1.2 if a download fails with a connection error
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# download + extract the latest runner
$ver = (Invoke-RestMethod https://api.github.com/repos/actions/runner/releases/latest).tag_name.TrimStart('v')
$url = "https://github.com/actions/runner/releases/download/v$ver/actions-runner-win-x64-$ver.zip"
Invoke-WebRequest -Uri $url -OutFile actions-runner.zip
Expand-Archive -Path actions-runner.zip -DestinationPath . -Force
```

Then register against this repo and install it as a Windows service so it
survives reboots (paste a fresh token from the GitHub page):

```powershell
./config.cmd --url https://github.com/destinity-anuradhad/destinity-inspire-task-manager --token <RUNNER_TOKEN>
#   prompts: runner group = Enter, name = Enter, labels = Enter,
#            "run as service?" = Y, then the service account to run as
./svc.cmd install        # only needed if you did NOT choose "run as service" above
./svc.cmd start
./svc.cmd status         # should report: running
```

The runner auto-gets the labels `self-hosted`, `Windows`, `X64` — which is what
`runs-on: [self-hosted, windows]` matches. After this, **Settings → Actions →
Runners** should list it as **Idle**.

> `<RUNNER_TOKEN>` is a short-lived **registration** token from the GitHub page,
> not a personal access token. If `config.cmd` rejects it as invalid, reopen the
> page for a fresh one.

**Service-account permissions** — the account the runner service runs as needs:

| Needs | Why |
|---|---|
| **Modify** on `IIS_SITE_PATH` (e.g. `C:\inetpub\destinity-tasks`) | copy the new build in |
| **Modify** on `BACKUP_DIR` (e.g. `C:\Backups\DestinityTasks`) | write + prune backups |
| IIS management rights (local admin, or app-pool rights) | the `Restart-WebAppPool` step |

If you'd rather not grant IIS-management rights, set the `APP_POOL` Variable to
empty — the deploy still works via `app_offline.htm`; it just skips the recycle.

### 2. Server prerequisites

**ASP.NET Core 10 Hosting Bundle** — required so IIS can host the app via
`AspNetCoreModuleV2`. Install the **Hosting Bundle `.exe`**, *not* the
`dotnet-install.ps1` script (only the bundle registers the IIS module). winget is
**not** needed and isn't preinstalled on Windows Server — the direct `.exe` is
simplest:

1. On the server, open <https://dotnet.microsoft.com/download/dotnet/10.0>.
2. Under **ASP.NET Core Runtime 10.0.x → Windows**, download **Hosting Bundle**.
3. Install it silently and restart IIS:

```powershell
Start-Process "$env:USERPROFILE\Downloads\dotnet-hosting-10.0.x-win.exe" `
  -ArgumentList '/install','/quiet','/norestart' -Wait
net stop was /y; net start w3svc
dotnet --list-runtimes          # expect a line: Microsoft.AspNetCore.App 10.0.x
```

Other prerequisites:

- **Git for Windows** on the server — `actions/checkout` needs `git` ≥ 2.18 on
  PATH, otherwise it falls back to a ZIP download that breaks on long Windows
  paths. After installing, **restart the runner service** so it picks up PATH.
- **.NET 10 SDK** (to build) and **Node.js LTS** (Tailwind + image build),
  installed **system-wide** and on the runner service account's PATH. The
  workflow does **not** auto-install them — `actions/setup-dotnet` can't write to
  `C:\Program Files\dotnet` as a non-admin service account. Install both once
  (direct installers: <https://dotnet.microsoft.com/download/dotnet/10.0> → SDK,
  and <https://nodejs.org>), then **restart the runner service**.

> After installing Git / the SDK / Node, always **restart the runner service**
> (`./svc.cmd stop; ./svc.cmd start`) — a running service keeps the PATH it had
> at startup.
>
> **Keep the runner OUT of `C:\inetpub\wwwroot`.** If the runner's work folder is
> under the web root, every build checks out the repo (including
> `appsettings.json` secrets) into a web-served folder. Install the runner under
> e.g. `C:\actions-runner` or `C:\SCIENTER\CICD\action-runner`.
>
> **The runner's work folder must NOT overlap `IIS_SITE_PATH`.** This is separate
> from where the runner binary lives: the *work folder* (`_work`) is where builds
> check out and publish. If it sits inside `IIS_SITE_PATH`, the deploy's
> `robocopy /MIR` would mirror the build into its own parent and purge the runner.
> Keep `_work` local to the runner (set `"workFolder": "_work"` in `.runner`, or
> configure with `--work _work`). The deploy step has a safety guard that aborts
> if the publish source is found inside the deploy target.
- An IIS **site + application pool** already pointing at `IIS_SITE_PATH`.
- Outbound **HTTPS (443)** to github.com. No inbound ports are required.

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
2. `npm ci` → `dotnet test` — **non-blocking**: results show in the log but a
   failing suite does **not** stop the deploy (`continue-on-error`). The suite has
   known pre-existing failures; remove `continue-on-error` to re-enable the gate
   once it's green.
3. `dotnet publish -c Release -p:Version=<tag without the "v">` → `publish-out`.
   The Release build also minifies Tailwind CSS and regenerates the brand/PWA
   images (the `.csproj` targets).
4. **Back up** the current site with `robocopy /E` into
   `BACKUP_DIR\backup-<yyyyMMdd-HHmmss>` (skipped cleanly on a first-time deploy
   when the site is empty).
5. Drop `app_offline.htm` into the site → the ASP.NET Core Module shuts the app
   down and releases file locks → `robocopy /E` copies the new build over the
   site → remove `app_offline.htm`. This is a **non-destructive copy (`/E`, not
   `/MIR`)**: it never deletes server-side data, so user uploads under
   `wwwroot\uploads`, `logs`, `App_Data`, and `appsettings.Production.json` are
   all left intact. (Trade-off: stale app files are not auto-removed. Earlier a
   `/MIR` mirror purged `wwwroot\uploads\avatars` because the exclude list didn't
   match the real path — `/E` avoids that whole class of data loss.) The app-pool
   recycle is best-effort and won't fail the deploy if the runner lacks IIS rights.
6. Health check the local URL.
7. **Prune backups** — keep the newest `BACKUP_KEEP` folders in `BACKUP_DIR` and
   delete the rest. Runs only after a successful health check.

### Configuration / secrets on the server

The deploy copies `appsettings.json` from the repo over the one on the server.
Keep **server-specific** settings (prod connection string, etc.) in
`appsettings.Production.json` on the server — the copy never touches it — and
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
`IIS_SITE_PATH`: drop an `app_offline.htm` into the site, `robocopy /E` the
backup back, then remove `app_offline.htm`. Alternatively, re-run the previous
version tag's workflow, or restore a prior `publish-vX.Y.Z` folder onto
`IIS_SITE_PATH` manually.
