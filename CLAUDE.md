# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

**Destinity Inspire Task Manager** — an ASP.NET Core 10 MVC web app for the Scienter PMS hotel software team. Deployed internally at `https://teams.destinity.lk`.

## Solution layout

```
src/
  TaskTracker.Data/       EF Core models + AppDbContext + migrations
  TaskTracker.Services/   Business logic (interfaces + implementations)
  TaskTracker.Tests/      xUnit unit tests (EF InMemory)
  TaskTracker.Web/        ASP.NET Core MVC controllers + Razor views + static assets
test/                     Playwright e2e tests (TypeScript)
docs/                     Architecture notes, API docs, role matrix, runbooks
```

No `.sln` file — build by targeting a project directly.

## Commands

```bash
# Build
dotnet build src/TaskTracker.Web

# Run (dev — uses appsettings.json connection strings)
dotnet run --project src/TaskTracker.Web

# Unit tests (all)
dotnet test src/TaskTracker.Tests

# Single unit test class
dotnet test src/TaskTracker.Tests --filter "FullyQualifiedName~TaskServiceTests"

# EF migrations (run from repo root)
dotnet ef migrations add <Name> --project src/TaskTracker.Data --startup-project src/TaskTracker.Web
dotnet ef database update          --project src/TaskTracker.Data --startup-project src/TaskTracker.Web

# Tailwind CSS (run inside src/TaskTracker.Web after npm install)
npm run css:watch    # dev
npm run css:build    # production minify (also auto-runs on dotnet publish Release)
```

### E2e tests (test/)

```bash
cd test && npm install
npx playwright install chromium
npm test                     # all suites
npm run test:items           # only 01-items.spec.ts
```

Requires a `.env` with `APP_URL` (defaults to `http://localhost:5043`) and credentials. Auth state is stored per-role in `playwright/.auth/`.

## Architecture

### Layers

- **Data** — `AppDbContext` (EF Core + SQL Server), all entity models in `TaskTracker.Data/Models/`, migrations in `TaskTracker.Data/Migrations/`.
- **Services** — one interface + implementation per domain (e.g. `ITaskService`/`TaskService`). `TaskService` is a partial class split across `TaskService.cs`, `TaskService.Writes.cs`, `TaskService.Queries.cs`, `TaskService.Automation.cs`, `TaskService.Chat.cs`, `TaskService.Notifications.cs`, `TaskService.Webhooks.cs`.
- **Web** — MVC controllers inherit `AppControllerBase`, which provides `BuildUserCtx()`, `ActiveTeamId()`, and enforces team-scope redirect for non-admin users without an active team.

### Authentication & authorization

Two auth schemes live in one cookie middleware stack:
- **Cookie** — interactive users; 8-hour sliding session.
- **ApiKey** — `X-Api-Key` / `Authorization: Bearer`; handled by `ApiKeyAuthenticationHandler`.

Authorization is a layered combination of:
1. **Named policies** (`Policies.SystemAdmin`, `Policies.TeamAdmin`, `Policies.TeamLead`) applied declaratively to controllers — defined in `Auth/AuthorizationPolicies.cs`, backed by `TeamAuthorization.cs`.
2. **Per-resource checks** inside services (`CanModifyAsync`, `CanDeleteAsync`) for task-level ownership.
3. **Team scope** — every query is filtered to `ActiveTeamId`; System Admins bypass this.

The `UserCtx` record struct carries `IsTeamAdmin`, `IsTeamLead`, and `IsMember` derived from `AppUser.Role` + `TeamMember.TeamRole`. Always build it with `AppControllerBase.BuildUserCtx()` and pass it into service calls.

### Team-scoped data

All task/sprint/query reads are automatically scoped to `UserCtx.TeamId`. Do not add cross-team queries except under `IsAdmin` guards.

### HIM database (read-only cross-DB)

`Modules` and `Clients` are loaded from the separate HIM SQL Server DB (`HimConnection`), never stored in the task DB. `Tasks.ModuleId` and `Tasks.ClientId` are plain `int?` columns with **no FK constraints** — do not add EF navigation properties or FK migrations for these two columns.

### Estimates in hours

`TaskItem.Weight` is always hours (never story points). `TaskItem.EstimateUnit` defaults to `"Hours"` and is stored for display purposes only. Forecast/capacity math always treats weights as hours.

### Task ownership model

Owners are stored in the `TaskOwners` junction table (not the denormalized `TaskItem.Owner` string). Use `TaskOwnerLookup.OwnerNamesByTaskAsync()` to resolve display names. The legacy `Owner` string column still exists for historical/display compatibility but is not authoritative.

### Real-time

SignalR hub at `/hubs/tasks` (`TaskHub`). Task mutations that need to push updates call `_hub.Clients.All.SendAsync(...)` inside `TaskService`.

### Background services

Several `IHostedService` implementations run on the same process:
- `EmailBackgroundService` — drains the durable email outbox (`EmailOutboxMessages`).
- `WebhookBackgroundService` — delivers webhook events.
- `AutomationBackgroundService` — evaluates automation rules.
- `RecurringTaskBackgroundService` — spawns recurring task instances.
- `DueTaskReminderBackgroundService` — sends due-date email reminders.

### Integration API (v1)

`ApiV1Controller` at `/api/v1/`. Accepts both auth schemes. Enforces per-key scopes (`tasks:read`, `tasks:write`, `projects:read`) via `[RequireApiScope]`. Rate-limited per-key (SHA-256 hash of the presented key) at `ApiRateLimits` constants. Idempotency via `[ApiIdempotency]` for state-mutating endpoints. OpenAPI spec at `GET /api/v1/openapi.json`. See `docs/api-v1.md` for full documentation.

### Frontend assets & CSS

Tailwind CSS v3 — source in `wwwroot/css/app.src.css`, output to `wwwroot/css/app.css`. Run `npm run css:watch` during development. The Release build target automatically runs `npm run css:build` before publish. `brand.css` is the central hand-written override layer (colour/font/component overrides that extend Tailwind, heavy on `!important`) — it is **not** generated by Tailwind.

**Compiled vs. served-from-disk — the key gotcha when a change "doesn't show up":**
- **Razor views and `_Layout.cshtml` are compiled into the app at build time.** A change to any `.cshtml` requires `dotnet build` + an app restart before it takes effect — editing the file while the process runs does nothing.
- **Static assets (`brand.css`, `app.css`, `wwwroot/js/*`, `sw.js`) are served from disk**, so they update without a rebuild. They are cache-busted via `asp-append-version="true"` (enabled by `@addTagHelper *, Microsoft.AspNetCore.Mvc.TagHelpers` in `_ViewImports.cshtml`), which appends `?v=<hash>` to the URL.

### PWA / service worker

The app is an installable PWA. `wwwroot/sw.js` controls client-side caching and is the usual reason a stale UI persists after a deploy:
- **Never cache authenticated HTML, `/api/`, `/hubs/`, `/Account/`, or `/health/`** — those are passed straight through to the network.
- CSS/JS use **network-first**; images/fonts/`/lib/` use **cache-first**; navigations are network-first with an `offline.html` fallback.
- The SW calls `skipWaiting()` on install and `clients.claim()` on activate, and the page auto-reloads on `controllerchange`, so a new version takes over on the next load without a manual hard-refresh. Bump `CACHE_VERSION` in `sw.js` whenever the precache list changes.

## Database schema changes

**Never set `Startup:RunSchemaBootstrap = true`** — it is permanently disabled. Schema changes must be:
1. Authored as an EF migration (`dotnet ef migrations add`).
2. Reviewed and applied as a separate deployment step per `docs/non-destructive-existing-database-upgrade.md`.

## Unit tests

Tests in `TaskTracker.Tests` use EF InMemory (`Helpers/DbContextFactory.cs`) and stub service dependencies (`Helpers/Stubs.cs`). Do not use Moq or database mocks — stay with the in-memory approach already established.

## Key domain vocabulary

| Term | Meaning |
|---|---|
| `WorkState` | A named column in the Kanban board (e.g. "In Progress") with optional WIP limit |
| `Sprint` | A time-boxed iteration; `SprintId == null` means the task is in the backlog |
| `ItemType` | `Epic | Feature | Story | Task | Bug` — the work-item hierarchy |
| `Swimlane` | `"Expedite"` or `null` (default lane) on the Kanban board |
| `WorkflowDefinition` | A versioned state-machine; tasks are pinned to a revision when first transitioned |
| `ActiveTeamId` | The team a user is currently scoped to, stored as a cookie claim |
