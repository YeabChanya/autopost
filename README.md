# Social Media Automation Platform

Telegram-first social media automation platform. Phases 1–6 provide the
infrastructure, authentication, Telegram collection, OAuth account connections,
rule-driven job creation, and official-API publishers for Facebook Pages,
Instagram Professional accounts, TikTok, and YouTube.

## Services

- FastAPI backend: `http://localhost/api/v1`
- Vue 3 frontend: `http://localhost`
- PostgreSQL: port `5432`
- pgAdmin: `http://localhost:5050` (local machine only)
- Redis: port `6379`
- MinIO API: `http://localhost:9000`
- MinIO console: `http://localhost:9001`
- Celery worker and beat

## Quick start

1. Copy the local environment template:
   - Windows PowerShell: `Copy-Item .env.example .env`
2. Replace development placeholders in `.env`.
3. Start the stack:
   `docker compose up --build`
4. Open `http://localhost`.

## pgAdmin

pgAdmin is available at `http://localhost:5050` after starting the Compose stack with `docker compose up -d`.
Its port is bound to `127.0.0.1`, is not exposed through Nginx, and can be changed with `PGADMIN_LOCAL_PORT`.

For a fresh local setup using the values in `.env.example`, sign in with:

| Purpose | Setting | Example value |
| --- | --- | --- |
| pgAdmin login email | `PGADMIN_DEFAULT_EMAIL` | `admin@example.com` |
| pgAdmin login password | `PGADMIN_DEFAULT_PASSWORD` | `change-this-password` |
| PostgreSQL database | `POSTGRES_DB` | `autopost` |
| PostgreSQL username | `POSTGRES_USER` | `autopost` |
| PostgreSQL password | `POSTGRES_PASSWORD` | `change-me` |

These are development examples, not production credentials. Check your local `.env` for the values actually in use,
and replace the example passwords before use. `PGADMIN_DEFAULT_EMAIL` is the pgAdmin web login email; it is not an
SMTP or notification email address. pgAdmin's settings and registered servers are retained in the `pgadmin_data`
volume.

To register the project database in pgAdmin, choose **Register → Server** and set:

- **Name:** AutoPost PostgreSQL
- **Host name/address:** `postgres`
- **Port:** `5432`
- **Maintenance database:** the `POSTGRES_DB` value from `.env`
- **Username:** the `POSTGRES_USER` value from `.env`
- **Password:** the `POSTGRES_PASSWORD` value from `.env`

The hostname must be `postgres` because pgAdmin connects to PostgreSQL over the Docker network. Avoid saving the
database password in pgAdmin if you do not want it retained in its configuration.

Start only pgAdmin and its PostgreSQL dependency with `docker compose up -d pgadmin`. Stop or restart it with:

```powershell
docker compose stop pgadmin
docker compose start pgadmin
docker compose restart pgadmin
```

Development frontend:

`docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`

Frontend development server: `http://localhost:5173`.

## Phase 2 login

The development bootstrap administrator is configurable through `.env`:

```text
BOOTSTRAP_SUPER_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_SUPER_ADMIN_PASSWORD=change-me-now
```

Open `http://localhost/login` and sign in with those credentials. Replace both values before deployment.

Authentication endpoints:

- `POST /api/v1/auth/login`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`

User management:

- `GET /api/v1/users`
- `PATCH /api/v1/users/{id}`

## Database migrations

Run migrations from the backend container:

`docker compose exec backend alembic upgrade head`

Create a migration:

`docker compose exec backend alembic revision --autogenerate -m "description"`

## Telegram integration

See [TELEGRAM.md](TELEGRAM.md) for BotFather setup, source registration, webhook configuration, media storage, and troubleshooting.

## Social account integration (Phase 4)

Configure the provider OAuth credentials in `.env` before connecting accounts:

- Meta/Facebook Pages: `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`
- Instagram Professional: Meta Facebook Login permissions; optionally separate
  `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`
- TikTok: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`
- YouTube: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`

Set `SOCIAL_TOKEN_ENCRYPTION_KEY` and `OAUTH_PUBLIC_BASE_URL`. Provider callback
URIs are fixed under `/api/v1/social-accounts/{provider}/callback`; register the
exact URLs listed in [SOCIAL_ACCOUNTS.md](SOCIAL_ACCOUNTS.md). Production callbacks
must use HTTPS. The UI presents discovered accounts for explicit user selection.
The account integration includes secure token storage, validation,
provider-supported refresh, reauthorization, and disconnection. Existing accounts
must reauthorize to grant the publishing scopes requested by Phase 6. Live OAuth
requires actual provider credentials and is not verified by mocked tests.

## Automation engine (Phase 5)

After signing in, open `http://localhost/automation` to create, edit, duplicate,
pause, and test rules. Rules can filter Telegram content type, source, and text;
select connected destination accounts; customize captions and hashtags; set
priority and intended publishing delay; and review execution records.

The automation engine creates idempotent jobs and transactional outbox events.
Phase 6 publishes immediate and delayed jobs through provider-specific adapters.
TikTok jobs wait for the user to select a privacy level and explicitly approve the
post.

See [Automation APIs](API.md#automation-phase-5) and
[Automation storage](DATABASE.md#automation-phase-5) for behavior and schema.

## Social publishing (Phase 6)

Open `http://localhost/publishing` to review publishing status and event history,
retry safe failed jobs, cancel jobs that have not started, and approve TikTok posts.
The backend uses official provider APIs only. YouTube uploads are created as
private; update visibility later in YouTube Studio. TikTok's current creator
privacy options are fetched before user approval.

Configure provider apps, account scopes, and public media hosting before live
publishing. Instagram and TikTok photo/reel publishing requires providers to fetch
media through a publicly reachable HTTPS `MINIO_PUBLIC_ENDPOINT`; local MinIO
addresses are intentionally rejected. Never expose the MinIO credentials. Existing
accounts may need to reconnect to obtain publishing scopes. Provider accounts,
credentials, app review, external media access, and real publication are not
validated by the mocked test suite.

See [Publishing APIs](API.md#publishing-phase-6) and
[Publishing storage](DATABASE.md#publishing-phase-6) for the execution model.

## Tests

Backend:

`cd backend`
`python -m venv .venv`
Activate the virtual environment, then `pip install -r requirements.txt`
`pytest`

Frontend:

`cd frontend`
`npm install`
`npm run test`
`npm run lint`
`npm run build`
