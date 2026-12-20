# LearnWord deployment

This directory contains the combined Docker deployment for the two repositories:

- backend: `../LearnWord`
- frontend: `../../LearnWordWebApp/lw-app`

Production uses PostgreSQL on the internal server `postgres.internal`; the production compose file does not start a PostgreSQL container. Local development starts PostgreSQL in Docker.

## Local run

```bash
cp deploy/env/local.env.example deploy/env/local.env
./deploy/local-up.sh
```

Or from Windows PowerShell:

```powershell
.\deploy\local-up.ps1
```

The helper scripts avoid re-pulling standard images on every run. They check these images first:

- `postgres:16-alpine`
- `axllent/mailpit:v1.27`
- `mcr.microsoft.com/dotnet/sdk:8.0`
- `mcr.microsoft.com/dotnet/aspnet:8.0`
- `node:20-alpine`
- `nginx:1.27-alpine`

By default `LW_STANDARD_IMAGE_PULL=missing`, so only absent standard images are pulled. The local compose startup then uses `--pull never`, which prevents Compose from checking `postgres` and `mailpit` again during `up`.

Use these modes when needed:

```bash
LW_STANDARD_IMAGE_PULL=never ./deploy/local-up.sh
LW_STANDARD_IMAGE_PULL=always ./deploy/local-up.sh
```

```powershell
$env:LW_STANDARD_IMAGE_PULL = "never"; .\deploy\local-up.ps1
$env:LW_STANDARD_IMAGE_PULL = "always"; .\deploy\local-up.ps1
```

Frontend: `http://localhost:8088`

Gateway: `http://localhost:5100`

Mailpit inbox: `http://localhost:8025`

The local AI card generator uses the fake provider by default:

```env
LW_AI_PROVIDER=Fake
LW_AI_OPENROUTER_MODEL=google/gemma-4-26b-a4b-it:free
```

To test OpenRouter locally, set these values in `deploy/env/local.env` before starting the stack:

```env
LW_AI_PROVIDER=OpenRouter
LW_AI_OPENROUTER_API_KEY=<secret>
LW_AI_OPENROUTER_MODEL=google/gemma-4-26b-a4b-it:free
```

Do not put OpenRouter keys in frontend code or committed files.

Stop local services:

```bash
docker compose --env-file deploy/env/local.env -f deploy/docker-compose.local.yml down
```

## First production setup

Create `${LW_SERVER_DIR}/.env` on the server from `deploy/env/prod.env.example`.

At minimum set:

- `LW_IMAGE_TAG`
- `LW_DB_USER`
- `LW_DB_PASSWORD`
- `LW_JWT_KEY`
- `LW_SMTP_USERNAME`
- `LW_SMTP_PASSWORD`

AI generation can stay disabled from real LLM calls by keeping:

```env
LW_AI_PROVIDER=Fake
```

To enable OpenRouter in production, set:

```env
LW_AI_PROVIDER=OpenRouter
LW_AI_OPENROUTER_API_KEY=<secret>
LW_AI_OPENROUTER_MODEL=google/gemma-4-26b-a4b-it:free
```

The default DB host is `192.168.0.6`.

## Deploy from macOS or Linux

```bash
cp deploy/env/deploy.env.example deploy/env/deploy.env
./deploy/deploy.sh
```

## Deploy from Windows PowerShell

```powershell
Copy-Item deploy\env\deploy.env.example deploy\env\deploy.env
.\deploy\deploy.ps1
```

Both scripts build all images locally, save them to a tar archive, copy the archive and production compose file to `${LW_SERVER_DIR}` on the server, run `docker load`, and then run:

```bash
docker compose --env-file .env -f docker-compose.yml up -d --remove-orphans
```

The production compose runs a one-shot `migrations` service before starting application services. The migrations image is built with the .NET SDK, but the final runtime image contains only a small framework-dependent migrator executable on `mcr.microsoft.com/dotnet/aspnet:8.0`; production does not ship the SDK, `dotnet-ef`, or the source tree just to apply migrations.

The service applies all EF Core migrations for:

- `IdentityContext`
- `WordsDbContext`
- `CollectionIdentityDbContext`

If migrations fail, dependent application services do not start.

Before any images are built or copied, both scripts run the backend test suite: `LearnWord/tests/run-all-tests.sh` on macOS/Linux and `LearnWord\tests\run-all-tests.ps1` on Windows. If tests or any later deploy step fail, deployment stops and any created image archive is removed locally; if the archive was already copied, the remote copy is removed too.

Before building application images, deploy scripts check standard build/runtime base images:

- `mcr.microsoft.com/dotnet/sdk:8.0`
- `mcr.microsoft.com/dotnet/aspnet:8.0`
- `node:20-alpine`
- `nginx:1.27-alpine`

`LW_STANDARD_IMAGE_PULL=missing` is the default and pulls only absent standard images. Set `LW_STANDARD_IMAGE_PULL=never` to rely only on the local Docker cache, or `LW_STANDARD_IMAGE_PULL=always` to force-refresh standard images before building.

After a successful restart, the copied tar archive is removed from the server and from local `deploy/dist`.

By default deploy builds `linux/amd64` images, which is the usual Linux server platform. Override `LW_PLATFORM` in `deploy/env/deploy.env` only if the server uses another architecture.

The production compose is intended to sit behind host nginx. By default it binds only to localhost:

```env
LW_WEBAPP_PORT=8080
LW_GATEWAY_PORT=5000
```

With the current nginx config, `/` proxies to `http://127.0.0.1:8080/` and `/api` proxies to `http://127.0.0.1:5000`, so keep these values unless nginx changes.

Only `webapp` and `gateway` publish ports in production, and both are hard-bound to `127.0.0.1` for the host nginx proxy. Internal services (`learnword.webapi`, `learnword.identity`, `identityservice`) are available only on the Docker network through `expose: 8080`; do not add `ports` for them in production.

## Frontend analytics

Production frontend builds include the Yandex Metrica counter in `../../LearnWordWebApp/lw-app/src/index.prod.html`. The same counter id must also be set in `../../LearnWordWebApp/lw-app/src/environments/environment.prod.ts` as `yandexMetricaCounterId`, because the Angular analytics service uses that value for SPA page hits and JavaScript goals.

When changing the counter, update both places:

- `src/index.prod.html`: the Metrica snippet URL, `ym(<counterId>, 'init', ...)`, and the noscript `watch/<counterId>` URL.
- `src/environments/environment.prod.ts`: `yandexMetricaCounterId`.

Do not add a second runtime loader for the Metrica script in Angular code. The production HTML snippet owns counter installation; Angular should only call `ym(..., 'hit')` and `ym(..., 'reachGoal')` after it is installed.

After deploying the frontend, verify the production counter with the Yandex status-check URL:

```text
https://learnword.online/?_ym_status-check=<counterId>&_ym_lang=ru
```

For the current counter:

```text
https://learnword.online/?_ym_status-check=109403787&_ym_lang=ru
```

The expected result is the green Yandex Metrica banner saying the counter was found on the page. As a quick shell check, the production HTML should also contain the counter id:

```bash
curl -L -s 'https://learnword.online/?_ym_status-check=109403787&_ym_lang=ru' \
  | grep -E 'tag.js\?id=109403787|ym\(109403787|watch/109403787'
```

To find what owns a port on the server:

```bash
ss -ltnp 'sport = :8080'
```


## AI Coach

Coach now uses independent `LW_AI_COACH_*` / `AiCoach` settings. Production Compose defaults to OpenRouter with `z-ai/glm-5.3-flash`, reasoning `low`, max output3000 and timeout60s; local Compose/host defaults remain Fake. Card generation keeps the existing `LW_AI_PROVIDER` / `LW_AI_OPENROUTER_*` settings and its existing Gemma model unchanged. No production deployment is performed by this change.

```dotenv
LW_AI_COACH_ENABLED=true
LW_AI_COACH_PROVIDER=OpenRouter
LW_AI_COACH_OPENROUTER_MODEL=z-ai/glm-5.3-flash
LW_AI_COACH_REASONING_EFFORT=low
LW_AI_COACH_MAX_OUTPUT_TOKENS=3000
LW_AI_COACH_OPENROUTER_TIMEOUT_SECONDS=60
```

`LW_AI_COACH_OPENROUTER_BASE_URL` defaults to the normal OpenRouter endpoint. Optional `LW_AI_COACH_OPENROUTER_API_KEY` overrides the Coach key; when empty, Compose explicitly reuses existing `LW_AI_OPENROUTER_API_KEY`. The application itself never reads card settings as a fallback for Coach. Keep existing card model/provider variables as they are. Missing Coach credentials cause a noncritical Failed analysis and do not disable card drafts.

Set `LW_AI_COACH_ENABLED=false` to disable Coach only, or `LW_AI_COACH_PROVIDER=Fake` for deterministic offline behavior. Request/cache version coach-v6 separates the new release from historical v5 analyses; the prompt text and schema1 are unchanged. Existing completed analyses within a version remain cached; GET never regenerates them. After deployment, explicitly analyze a completed session and verify modelGLM/promptv6 in its diagnostics. No new database migration for configuration separation. See [release instructions](../docs/coach-glm-release.md) and [AI Coach spec](../specs/ai-coach.md).

## Production image retention

For the default learnword prefix, both deploy scripts run cleanup_images.py on the server after Compose, release recording and the configured backup hook succeed. Requires Python 3, curl and Docker Compose v2 or newer. Serialize deployments to the same host. Use a unique release tag for every build.

The script checks the release tag, Compose image IDs, five running services, successful migration exit, HTTP 200 from the gateway health endpoint and the web root. It keeps the migration image required for Compose startup. It only removes obsolete tags from the six LW repositories and protects references used by other containers. Custom prefixes skip cleanup. A failed readiness check stops cleanup and reports an error after deployment. Inspect the live release before retrying.

Run `python3 cleanup_images.py TAG` in the server Compose directory to preview. Append `--apply` to remove obsolete tags. For rollback rebuild the required release from Git following [disaster recovery](disaster-recovery/README.md).
