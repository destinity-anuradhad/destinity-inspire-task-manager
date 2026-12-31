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
account** as a user that has **Modify** permission on the site folder
(`SITE_PATH`) — and, if you keep the app-pool recycle step, rights to manage IIS.

### 2. Server prerequisites

- **ASP.NET Core 10 Hosting Bundle** (so IIS can host the app via
  `AspNetCoreModuleV2`). This is the runtime side.
- The workflow installs the **.NET 10 SDK** and **Node.js** per run via
  `actions/setup-dotnet` / `actions/setup-node`; pre-installing them on the
  server makes each run faster but isn't required.
- An IIS **site + application pool** already pointing at `SITE_PATH`.

### 3. Point the workflow at your IIS site

Edit the `env:` block at the top of `.github/workflows/deploy.yml`:

| Variable | What it is | Example |
|---|---|---|
| `SITE_PATH` | IIS physical path (the web-root folder) | `C:\inetpub\destinity-tasks` |
| `APP_POOL` | IIS application pool name (set `''` to skip the recycle) | `DestinityTasks` |
| `HEALTH_URL` | Local URL hit after deploy to confirm it's up (`''` to skip) | `http://localhost/health/ready` |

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
4. Drop `app_offline.htm` into the site → the ASP.NET Core Module shuts the app
   down and releases file locks → `robocopy /MIR` the new files → remove
   `app_offline.htm`. The mirror **preserves** `appsettings.Production.json` and
   the `logs` / `App_Data` / `uploads` folders (edit those lists in the workflow
   for your server).
5. Health check the local URL.

### Configuration / secrets on the server

`robocopy /MIR` overwrites `appsettings.json` with the one from the repo. Keep
**server-specific** settings (prod connection string, etc.) in
`appsettings.Production.json` on the server — it's excluded from the mirror — and
set `ASPNETCORE_ENVIRONMENT=Production` so it layers on top. The database schema
is **never** touched by this pipeline; schema changes stay a separate manual
step (see `docs/non-destructive-existing-database-upgrade.md`).

### ⚠️ Two pre-existing `web.config` items worth fixing

- `ASPNETCORE_ENVIRONMENT` is set to **`Development`** — on a production server
  that exposes detailed error pages. Change it to `Production`.
- `processPath` is `.\TaskTracker.exe`, but the publish produces
  `TaskTracker.Web.exe`. Confirm the published `web.config` matches the real
  apphost name or IIS won't start the app.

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

Deploys are plain file copies. To roll back, push the previous version tag
(e.g. `git push origin v2.2.0` after moving it, or re-run that tag's workflow),
or restore the prior `publish-vX.Y.Z` folder onto `SITE_PATH` manually.
