# Development Progress

## Phase 1 - Project Foundation

Status: PASS

- FastAPI application and versioned health APIs are running.
- PostgreSQL 16 and Redis 7 are healthy.
- MinIO private buckets are initialized.
- Celery worker and Beat run with a compatible Redis client.
- Nginx routes frontend and backend traffic.
- Docker Compose services and persistent volumes are configured.
- Backend and frontend tests pass.
- Frontend is JavaScript/Vue 3 and no project `.ts` or `.tsx` source files are present.

## Phase 2 - Authentication and Dashboard

Status: PASS WITH ISSUES

- Argon2 password hashing is implemented.
- Access and refresh JWTs are implemented.
- Refresh tokens rotate and reuse is detected.
- Refresh tokens are stored in HttpOnly cookies and are also accepted as a body fallback.
- RBAC protects dashboard and user APIs.
- User activation/deactivation and role reassignment are implemented.
- Last active Super Admin is protected from deactivation or reassignment.
- Dashboard and user routes require authentication.

Remaining items:
- Granular permission models and permission-level API tests are not complete.
- Login rate limiting and audit-log persistence are not complete.
- Refresh-token concurrent replacement is best-effort; reuse detection revokes the user's active sessions.

Verified audit status: PASS WITH ISSUES. See [AUDIT_REPORT.md](/D:/MMO-Tools/autopost/AUDIT_REPORT.md).

## Phase 3 - Telegram Integration

Status: PASS WITH LIVE-INTEGRATION LIMITATION

- Telegram bot configuration and encrypted credential storage are implemented.
- Official `getMe`, `getChat`, `setWebhook`, `getWebhookInfo`, `deleteWebhook`, `getFile`, and file download calls are implemented.
- Webhook secret validation uses constant-time comparison.
- Telegram update and message idempotency constraints are implemented.
- Text, caption, photo, video, document, audio, and voice collection is implemented.
- Media download and private MinIO storage is implemented.
- Celery update and media processing tasks are implemented.
- Telegram ownership-protected APIs and dashboard pages are implemented.
- Migration `20261205_0003` is applied.

Live limitation:
- Real source collection and webhook delivery remain unverified until a real BotFather token and externally reachable HTTPS webhook URL are configured.

Phase 3 audit status: PASS WITH LIVE-INTEGRATION LIMITATION. See [PHASE3_AUDIT_REPORT.md](/D:/MMO-Tools/autopost/PHASE3_AUDIT_REPORT.md).

## Phase 4 - Social Account Integration

Status: PASS WITH LIVE-OAUTH LIMITATION

- Fixed server-configured provider callbacks prevent caller-selected redirect URIs.
- OAuth state is hashed, user/provider-bound, time-limited, and atomically consumed once.
- Google authorization uses encrypted S256 PKCE verifier storage; TikTok follows the official Login Kit web state flow.
- Tokens are encrypted, candidates remain encrypted until explicit user selection, and normal API responses contain no token material.
- Facebook Pages, Instagram Professional accounts, TikTok profile identity, and YouTube channels use provider API discovery and permission checks.
- Provider-specific refresh, identity validation, revocation, reauthorization, and account ownership operations are implemented.
- Celery schedules expired OAuth-state cleanup, expiring-token refresh, and stale connection validation.
- The JavaScript dashboard supports connection, candidate selection, status details, validation, reauthorization, and disconnection.
- Additive migrations `20261206_0005` through `20261206_0007` extend the existing schema.

Provider verification:

- Facebook Pages: PASS WITH ISSUES (mocked API tests; live OAuth NOT VERIFIED).
- Instagram Professional: PASS WITH ISSUES (mocked eligibility/API tests; live OAuth NOT VERIFIED).
- TikTok: PASS WITH ISSUES (mocked Login Kit/API and rotating-refresh tests; live OAuth NOT VERIFIED).
- YouTube: PASS WITH ISSUES (mocked OAuth/PKCE/channel/refresh tests; live OAuth NOT VERIFIED).

Live OAuth limitation:
- Provider credentials, app review/permissions, registered callbacks, and a reachable HTTPS callback are required for real-provider validation. No real account connection is claimed.

Latest verification:
- Backend: 27 tests passed; Python compile check passed.
- Frontend: ESLint passed, 4 tests passed, and Vite production build passed.
- `alembic check` reports no schema drift.
- Docker backend, Celery worker, and Celery Beat rebuilt successfully; backend readiness reports PostgreSQL, Redis, and MinIO connected.
- An invalid OAuth state safely redirects with HTTP 303; live provider OAuth remains unverified.

## Master audit - Phases 1 through 5

Status: PHASE 5 IMPLEMENTED; NOT READY FOR LIVE MULTI-PLATFORM PUBLISHING

- Migration and ORM drift in the social-account models was fixed; `alembic check` reports no new operations.
- Production secrets now receive startup validation in production mode.
- MinIO ports are loopback-only and the service runs with a non-root UID/GID.
- Phase 5 adds owner-scoped rules, deterministic matching, album-aware evaluation, dry runs, execution records, idempotent jobs, and a transactional outbox.
- Backend tests pass: 34; Python compile check passes.
- Frontend ESLint passes with no warnings; 10 Vitest tests pass; production build passes.
- Migration `20261206_0008` is applied and `alembic check` reports no drift.
- Compose backend, frontend, worker, and Beat are running; readiness confirms PostgreSQL, Redis, and MinIO; automation tasks are registered with Celery.
- Phase 6 platform publishing and Phase 7 delayed-job scheduling remain unimplemented; live Telegram/OAuth integrations remain unverified.
- Full report: [MASTER_PHASE1_5_AUDIT.md](/D:/MMO-Tools/autopost/MASTER_PHASE1_5_AUDIT.md).

## Phase 5 - Automation Engine

Status: IMPLEMENTED; PUBLISHING HANDOFF ONLY

- Rule CRUD and execution history are exposed through authenticated, owner-scoped APIs; the Vue dashboard supports rule editing and dry-run preview.
- Content type, source, and text conditions are evaluated deterministically; album messages are evaluated together after media storage and the configured aggregation window.
- Transactional outbox dispatch, execution locking, and database uniqueness constraints prevent duplicate evaluations and jobs.
- Destination account ownership, content capabilities, and publishing scopes are checked; unsupported/ineligible destinations are warnings, not fake successful jobs.
- Dry runs do not persist jobs. Immediate jobs are `PENDING`; delayed jobs are `SCHEDULED` with UTC intended times. Phase 5 does not publish to platforms or run delayed jobs.
- Migration `20261206_0008` is applied; `alembic check` reports no schema drift.
- Verification: backend 34 passed and compile check passed; frontend lint passed, 10 tests passed, and Vite production build passed. Compose readiness and Celery task registration verified.
- Live Telegram/provider publishing workflows were not tested. See [API.md](/D:/MMO-Tools/autopost/API.md) for rule and caption semantics.

## Phase 6 - Social Publishing Engine

Status: IMPLEMENTED WITH LIVE-PROVIDER LIMITATION

- Added independent Facebook Page, Instagram Professional, TikTok Direct Post,
  and YouTube resumable-upload publishers. Unsupported content is rejected rather
  than reported as published.
- Added owner-verified Telegram/MinIO media loading and signature/MIME matching.
  Instagram and TikTok provider-pull requests use expiring signed URLs from an
  externally reachable HTTPS MinIO endpoint.
- Added row-locked publishing claims, safe retry classification, asynchronous
  status polling, expired-claim recovery, external post references, and
  owner-scoped publishing logs. Ambiguous outcomes become `UNKNOWN` and are not
  automatically retried.
- Added TikTok creator-option lookup and explicit user approval with current
  privacy choices before queueing. Delayed jobs are delivered from durable outbox
  events.
- Added authenticated publishing list/detail/retry/cancel/TikTok approval APIs and
  a JavaScript-only publishing history page.
- Expanded OAuth requests to include publishing scopes; existing accounts must
  reauthorize. YouTube videos default to private.
- Applied migration `20261206_0009_publishing_execution`; `alembic check` reports
  no ORM drift.
- Nginx resolves Docker service names dynamically so recreated backend/frontend
  containers do not leave the reverse proxy using stale container IPs.
- Provider tests use mocks only. Live publishing remains unverified because
  provider app credentials/approval, reauthorized accounts, and public media
  access are not configured.
- Final Phase 6 validation: backend 48 passed, Python compile check passed, and
  `alembic check` found no drift. Frontend 12 tests passed, ESLint passed, and
  Vite production build passed.
- Rebuilt backend, Celery worker/Beat, and frontend containers. Celery registered
  the publishing dispatch and stale-claim recovery tasks. Nginx configuration
  passed `nginx -t`; the app and readiness/liveness endpoints returned HTTP 200,
  while the unauthenticated publishing API correctly returned HTTP 401.
- Provider tests use mocks; live provider publishing remains unverified. Pytest
  still reports two existing dependency deprecation warnings.
