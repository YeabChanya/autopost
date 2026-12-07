# Development

The backend uses Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2, Celery, Redis, and MinIO.

The frontend uses Vue 3 Composition API and JavaScript ES2022 only. Do not add TypeScript.

Run Docker Compose for integrated development:

`docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`

Apply database changes with:

`docker compose exec backend alembic upgrade head`

Run backend and frontend verification:

`docker compose exec backend pytest`
`cd frontend; npm run test; npm run lint; npm run build`

Social account configuration and OAuth callback setup are documented in
[SOCIAL_ACCOUNTS.md](./SOCIAL_ACCOUNTS.md). Real provider authorization requires
provider credentials and registered callback URLs; automated tests use no real
provider accounts.

Automation rules and job lifecycle boundaries are documented in
[API.md](./API.md#automation-phase-5) and
[DATABASE.md](./DATABASE.md#automation-phase-5). The `/automation` dashboard uses
real Telegram messages, owned social accounts, and persisted execution results.
Phase 6 publishing adapters and the `/publishing` history dashboard are documented
in [API.md](./API.md#publishing-phase-6) and
[DATABASE.md](./DATABASE.md#publishing-execution-phase-6). Provider APIs are
mocked in tests; real publishing needs approved provider apps, reauthorized
accounts, and a public HTTPS media endpoint for provider-pull workflows.

Verify the current foundation and publishing implementation with:

```powershell
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend alembic check
docker compose exec -T backend pytest -q
Set-Location frontend
npm.cmd run lint
npm.cmd test -- --run
npm.cmd run build
```

The migration `20261206_0009` is additive and can be applied with
`docker compose exec -T backend alembic upgrade head`; use
`docker compose exec -T backend alembic check` to check ORM drift. Phase 6 does not
include a production-grade scheduled publishing UI/calendar or live provider
verification.
