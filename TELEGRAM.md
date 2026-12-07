# Telegram Integration

## Create a Bot

1. Open Telegram and start an official conversation with `@BotFather`.
2. Run `/newbot` and follow the prompts.
3. Store the issued bot token only in `TELEGRAM_TOKEN_ENCRYPTION_KEY` protected environment configuration and the platform bot form.
4. Never commit or log the bot token.

## Configure Environment

Set these values in `.env`:

- `TELEGRAM_TOKEN_ENCRYPTION_KEY`: a Fernet key. Generate it with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
- `TELEGRAM_WEBHOOK_PUBLIC_BASE_URL`: externally reachable HTTPS base URL, for example `https://autopost.example.com`.
- `TELEGRAM_MEDIA_MAX_BYTES`: maximum downloaded media size.
- `TELEGRAM_WEBHOOK_SECRET_LENGTH`: generated secret length.

## Add the Bot to a Source

1. Add the bot to the target channel or group.
2. In a channel, grant the bot permission to view and receive channel posts.
3. In a group, grant the required read/message permissions and privacy-mode access.
4. Register the source in the dashboard using the exact numeric chat ID or supported username.

The platform cannot access chats that the bot has not been granted access to.

## Webhooks

After bot verification, register the webhook from the Bot Management page.

Telegram sends updates to:

`POST /api/v1/telegram/webhook/{webhook_id}`

Telegram validates the configured secret-token header. Invalid or unknown webhooks are rejected. Valid updates are acknowledged quickly and processed asynchronously by Celery.

## Media

Supported media types:

- Photos
- Videos
- Documents
- Audio
- Voice

Media is downloaded using the official Telegram Bot API `getFile` and file endpoints. Files are stored in private MinIO buckets and accessed through short-lived presigned URLs.

Telegram and bot-token limits vary. The configured `TELEGRAM_MEDIA_MAX_BYTES` limit is enforced.
