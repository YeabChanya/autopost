# Architecture

The platform uses an initial modular monolith with presentation, API, application, domain, infrastructure, and data access boundaries.

- FastAPI owns HTTP APIs under `/api/v1`.
- PostgreSQL is the source of truth for application metadata.
- Redis brokers Celery tasks and can provide runtime caching.
- Celery worker and beat handle Telegram processing, social-account maintenance,
  due publishing outbox events, and recovery of expired publishing claims.
- MinIO stores original and processed media privately.
- Vue 3 and JavaScript provide the admin dashboard.
- Nginx routes browser traffic and API requests.

Social OAuth flows are coordinated by the social-account service. Provider callbacks
use fixed API redirect URIs, hashed one-time state records, encrypted token storage,
and temporary account candidates. Account ownership and selection are enforced by
authenticated API operations. Celery beat cleans expired OAuth transactions, refreshes
expiring tokens where supported, and periodically validates active connections.

The automation service evaluates each user's rules deterministically after a
Telegram message and its media are complete. Album message groups wait through the
configured Telegram aggregation window. Rule evaluations, jobs, and outbox events
are persisted transactionally in PostgreSQL; unique keys and row locks make
redelivery safe. Higher numeric priority runs first, ties are stable, and every
matching active rule runs.

Destination validation checks ownership, connection state, platform content
capability, and the required publish scopes. Existing OAuth accounts must be
reauthorized if they do not have the additional Phase 6 publishing scopes.

Phase 6 provides independent Facebook, Instagram, TikTok, and YouTube publishers.
Workers claim jobs under row locks, load owner-verified source media from MinIO,
refresh eligible tokens, call the official provider API, and persist status,
external IDs, and safe event logs. Retries and status polling are represented as
transactional outbox events. Ambiguous external outcomes transition to `UNKNOWN`
and are never retried automatically. Expired worker claims are reconciled
conservatively: interrupted uploads become `UNKNOWN`, while known provider jobs
are polled again.

TikTok Direct Post requires a user approval step. The dashboard fetches current
creator privacy choices, collects explicit consent, and queues the post only after
approval. Instagram and TikTok provider-pull media flows require a public HTTPS
MinIO endpoint; private buckets are served using short-lived signed URLs. YouTube
uploads are explicitly set to private.
