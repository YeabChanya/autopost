# API

All versioned endpoints use `/api/v1`.

## Health

- `GET /api/v1/health/live`
- `GET /api/v1/health/ready`

The readiness response reports PostgreSQL, Redis, and MinIO status.

## Authentication

- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`

## Users

- `GET /api/v1/users`
- `PATCH /api/v1/users/{id}`

## Telegram

- `GET /api/v1/telegram/overview`
- `POST /api/v1/telegram/bots`
- `GET /api/v1/telegram/bots`
- `POST /api/v1/telegram/bots/{id}/verify`
- `POST /api/v1/telegram/bots/{id}/webhook`
- `DELETE /api/v1/telegram/bots/{id}/webhook`
- `POST /api/v1/telegram/sources`
- `GET /api/v1/telegram/sources`
- `PATCH /api/v1/telegram/sources/{id}`
- `PATCH /api/v1/telegram/sources/{id}/status`
- `GET /api/v1/telegram/messages`
- `GET /api/v1/telegram/messages/{id}`
- `GET /api/v1/telegram/messages/{id}/media`

## Social accounts

All account-management endpoints require a bearer access token. Provider redirects are
handled by the API using fixed callback URLs derived from `OAUTH_PUBLIC_BASE_URL`.
The callback validates and consumes the stored state before it exchanges the provider
code. Provider codes and tokens are not returned to the frontend.

- `GET /api/v1/social-accounts`
- `GET /api/v1/social-accounts/{account_id}`
- `POST /api/v1/social-accounts/connect` with `{"platform":"FACEBOOK|INSTAGRAM|TIKTOK|YOUTUBE"}`
- `GET /api/v1/social-accounts/{provider}/callback` (provider redirect; no user bearer token)
- `GET /api/v1/social-accounts/pending/{transaction_id}`
- `POST /api/v1/social-accounts/pending/{transaction_id}/select` with `{"candidate_id":"..."}`
- `POST /api/v1/social-accounts/{account_id}/validate`
- `POST /api/v1/social-accounts/{account_id}/reauthorize`
- `DELETE /api/v1/social-accounts/{account_id}`

The callback stores encrypted, temporary account candidates. Only candidates selected
by the same authenticated user are saved as connected accounts. A failed, expired, or
replayed OAuth state is rejected. Account responses never contain access or refresh
tokens.

## Automation (Phase 5)

All automation endpoints require authentication. Rule creation, updates, deletion,
duplication, and toggling require `SUPER_ADMIN`, `ADMIN`, or `EDITOR`; viewers can
read rules and history. All rule and source/account lookups are scoped to the
authenticated user.

- `GET /api/v1/automation/options` — content types, platform capabilities, required publishing scopes, and owned Telegram sources.
- `GET /api/v1/automation/rules?limit=50&offset=0&is_active=true`
- `POST /api/v1/automation/rules`
- `GET /api/v1/automation/rules/{rule_id}`
- `PUT /api/v1/automation/rules/{rule_id}`
- `PATCH /api/v1/automation/rules/{rule_id}`
- `DELETE /api/v1/automation/rules/{rule_id}` — safely deactivates/soft-deletes; job and execution history remains.
- `POST /api/v1/automation/rules/{rule_id}/toggle` with `{"is_active":true}`
- `POST /api/v1/automation/rules/{rule_id}/duplicate` — creates an inactive copy.
- `POST /api/v1/automation/test` with `{"source_message_id":"..."}` — dry-runs all active rules.
- `POST /api/v1/automation/rules/{rule_id}/test` with `{"source_message_id":"..."}` — dry-runs one rule.
- `GET /api/v1/automation/executions?limit=50&offset=0&rule_id=...&status_filter=...`
- `GET /api/v1/automation/rules/{rule_id}/executions?limit=50&offset=0`

Example rule payload:

```json
{
  "name": "Telegram photos to Instagram",
  "trigger_type": "NEW_TELEGRAM_POST",
  "conditions": {
    "content_types": ["PHOTO", "ALBUM"],
    "source_ids": [],
    "text_contains": null
  },
  "priority": 10,
  "publishing_delay_seconds": 0,
  "automatic_publishing": true,
  "is_active": true,
  "destinations": [
    {
      "social_account_id": "00000000-0000-0000-0000-000000000000",
      "is_enabled": true,
      "caption_mode": "TEMPLATE",
      "caption_template": "{original_caption}\n{hashtags}",
      "hashtags": ["#news"],
      "hashtag_mode": "APPEND"
    }
  ]
}
```

Selected content types are alternatives; selected sources and text filters combine
with AND. Higher numeric priority runs first, ties use creation time and UUID order,
and every matching rule executes. Albums are evaluated as one source post after the
configured Telegram aggregation window and after all member media is stored.
Execution and job uniqueness constraints prevent duplicate jobs for the same
rule/post/account. There is no endpoint to reprocess historical posts; queued
Telegram events are evaluated against the active rules when the worker processes
them. Dry runs are read-only and never create jobs.

Publishing scopes are checked per account and content type. Current OAuth
connections may not have publishing scopes; such destinations are recorded as
warnings and do not receive jobs. Immediate jobs are `PENDING`; delayed jobs are
`SCHEDULED` with an intended UTC `scheduled_at`. Phase 5 does not execute publishing
or implement the delayed-job scheduler.

Caption output is the final caption text with normalized hashtags included once;
the accompanying `hashtags` array is metadata for the future publishing adapter.
In `REMOVE` mode, configured hashtags are removed from the original caption's
hashtag set. Caption template values are literal substitutions only; expressions
and unknown placeholders are rejected.

## Publishing (Phase 6)

All publishing endpoints require authentication and scope records to the signed-in
user. Responses omit provider tokens, signed media URLs, and private provider
processing data.

- `GET /api/v1/publishing/jobs?status=PUBLISHED&platform=FACEBOOK&limit=50&offset=0`
- `GET /api/v1/publishing/jobs/{job_id}` — includes safe publishing event history.
- `POST /api/v1/publishing/jobs/{job_id}/retry` — retries only a known `FAILED` job.
- `POST /api/v1/publishing/jobs/{job_id}/cancel` — cancels jobs not yet submitted.
- `GET /api/v1/publishing/jobs/{job_id}/tiktok-options` — queries current creator privacy options while approval is pending.
- `POST /api/v1/publishing/jobs/{job_id}/tiktok-approval` — user approval and queueing.

TikTok approval payload:

```json
{
  "privacy_level": "SELF_ONLY",
  "user_consented": true,
  "disable_comment": false,
  "disable_duet": false,
  "disable_stitch": false,
  "brand_content_toggle": false,
  "brand_organic_toggle": false,
  "is_aigc": false
}
```

The selected privacy value must be one of the options returned by TikTok at
approval time. TikTok jobs are not submitted until this action is accepted.
YouTube videos are uploaded with `privacyStatus=private`. Platform media/caption
limits are checked by the adapter; unsupported formats are reported as
`UNSUPPORTED`, not as published.

Supported payloads are intentionally platform-specific: Facebook Page text,
JPEG/PNG photos and albums (up to 10 photos), and MP4 video; Instagram JPEG photos,
2–10 item photo/video carousels, and MP4 Reels; TikTok JPEG/WEBP photo posts
(including albums up to 35 images) and MP4/MOV video; YouTube MP4/MOV video.
These adapters do not convert incompatible source media.

Publishing statuses include `PENDING`, `SCHEDULED`, `AWAITING_APPROVAL`,
`UPLOADING`, `PROCESSING`, `RETRYING`, `PUBLISHED`, `FAILED`, `UNSUPPORTED`,
`CANCELLED`, and `UNKNOWN`. Provider timeouts after a publish may have been
accepted are recorded as `UNKNOWN`; they are not retried automatically to avoid
duplicate publication. `UNKNOWN` jobs need manual provider-side verification.
Automatic retry is limited to provider failures classified as safe to retry.

Instagram and TikTok provider-pull media publishing requires a configured,
publicly reachable HTTPS `MINIO_PUBLIC_ENDPOINT` and short-lived signed object
URLs. A local/private MinIO address is rejected. Configure provider apps, required
OAuth scopes, and media hosting before attempting live publishing. Automated
tests mock provider APIs and do not publish real content.
