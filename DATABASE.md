# Database

PostgreSQL 16 is managed by Docker Compose. SQLAlchemy 2.x and asyncpg are the backend data-access foundations.

Alembic migrations live in `backend/alembic/versions`.

Phase 2 migration `20261205_0001` creates roles, users, and refresh sessions.

Database data is retained in the `postgres_data` Docker volume.

Social connections are stored in `social_accounts`; OAuth transactions are stored as
hashed, expiring, single-use `social_oauth_states`. Encrypted provider tokens for
discovered-but-not-yet-selected accounts live temporarily in
`social_oauth_candidates` and are removed when selected or when their parent state
expires. Migration `20261206_0005` adds this flow without replacing existing account
records.

## Automation (Phase 5)

Migration `20261206_0008` adds:

- `automation_rules`: owner, trigger, validated JSONB conditions, priority, delay,
  active/soft-delete state, and automatic job-creation setting.
- `automation_destinations`: account-specific caption/hashtag settings and enabled
  state, unique per rule/account.
- `automation_executions`: per-rule/source-post match results, warnings, timestamps,
  and result JSONB; unique per rule/source-post key.
- `publishing_jobs`: platform-specific JSONB payload, account, source, status,
  intended UTC schedule, retry/error fields, and stable idempotency key.
- `automation_outbox`: durable Telegram post-ready and publishing-job-ready events
  written in the same PostgreSQL transaction as their source data/jobs.

Telegram albums remain stored as individual `telegram_messages`; an automation
source-post key groups messages by Telegram source and `media_group_id`. Jobs point
to the earliest message in the group and their payload records all ordered source
message and MinIO object references. No media bytes or provider tokens are copied
into automation tables.

Outbox consumers use row-level locking and are safe to redeliver. Database unique
constraints independently protect rule/source/account job creation. Rules are
soft-deleted so existing jobs and execution records are retained. Social account
references are restricted from hard deletion while automation history uses them.

## Publishing execution (Phase 6)

Migration `20261206_0009` extends `publishing_jobs` with the attempt count,
external post ID/URL, provider processing reference and private processing state,
claim expiry, and started/published timestamps. A check constraint limits jobs to
the supported lifecycle statuses, including `AWAITING_APPROVAL` and `UNKNOWN`.
Provider processing state is not returned by publishing APIs; TikTok resumable
upload URLs are encrypted before being persisted there.

The migration adds `publishing_logs` for owner-scoped status events and safe
provider-neutral messages. Existing idempotency and source/account uniqueness
constraints remain in force; external post IDs are unique per connected account.
Outbox events distinguish initial publishing work from asynchronous provider
status checks. Job state, logs, and retry/poll events are updated transactionally.
