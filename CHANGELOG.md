# Changelog

## 0.5.0 - Phase 6

- Added independent official-API publishers for Facebook Pages, Instagram
  Professional accounts, TikTok Direct Post, and YouTube resumable video uploads.
- Added media signature/type validation, resumable transfer handling, provider
  status polling, safe retry classification, and `UNKNOWN` handling for ambiguous
  outcomes.
- Added job execution claims, durable retry/status outbox events, external post
  references, and owner-scoped publishing logs.
- Added TikTok creator-option lookup and explicit user consent/privacy approval.
- Added the publishing history dashboard with filtering, event detail, retry, and
  cancellation controls.
- Added additive migration `20261206_0009_publishing_execution`.
- Live provider publishing remains unverified without configured provider apps,
  permissions, connected accounts, and public media hosting.

## 0.4.0 - Phase 5

- Added owner-scoped automation rule CRUD, priority, content filters, destination
  account selection, caption templates, hashtags, and publishing delay.
- Added completed-post triggering, Telegram album aggregation, rule execution
  records, and idempotent publishing jobs.
- Added a PostgreSQL-backed outbox for reliable automation and job-ready task
  delivery; no social publishing adapters or full delayed-job scheduler were added.
- Added the Vue automation dashboard, rule builder, dry-run preview, and execution
  history.
- Added migration `20261206_0008_automation_engine`.

## 0.3.0 - Phase 3

- Added Telegram bot configuration and encrypted credentials.
- Added Telegram source management.
- Added secret-validated Telegram webhooks.
- Added duplicate-safe Telegram update/message collection.
- Added Telegram media metadata and private MinIO storage.
- Added Celery Telegram update/media tasks.
- Added Telegram dashboard pages and navigation.

## 0.2.0 - Phase 2

- Added roles and users database models.
- Added Argon2 password hashing.
- Added access and refresh JWT sessions.
- Added login, registration, refresh, logout, and current-user APIs.
- Added role-based authorization and user management APIs.
- Added authenticated Vue layout, login route, dashboard, and users views.

## 0.1.0 - Phase 1

- Added FastAPI foundation and health endpoints.
- Added Vue 3 JavaScript dashboard shell.
- Added PostgreSQL, Redis, MinIO, Celery worker, and Celery beat services.
- Added Docker Compose and Nginx routing.
- Added backend and frontend test foundations.
