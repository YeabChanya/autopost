# Social account OAuth setup

OAuth connections support account discovery and validation. Phase 6 additionally
requests each provider's publishing permissions. Access and refresh tokens are
encrypted in PostgreSQL with `SOCIAL_TOKEN_ENCRYPTION_KEY`; they are not returned
by APIs or exposed to Vue.

## Shared configuration

Set `SOCIAL_TOKEN_ENCRYPTION_KEY` to a generated Fernet key. For example, generate
one in a trusted Python environment with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
Store it in the server's environment/secret manager, not in frontend variables or
source control. Keep the key stable for the lifetime of stored tokens; changing it
without migrating ciphertext makes existing connections unreadable.

Set `OAUTH_PUBLIC_BASE_URL` to the public origin serving the app, without a path,
query, or fragment. Production must use HTTPS. For local Meta and Google development,
`http://localhost` is supported. TikTok requires an HTTPS callback for registered
web apps, so real TikTok OAuth requires a publicly reachable HTTPS development URL.
`OAUTH_STATE_TTL_SECONDS` defaults to 600 seconds and is bounded to 60–1800 seconds
in production.

The exact callback URIs are:

```text
{OAUTH_PUBLIC_BASE_URL}/api/v1/social-accounts/facebook/callback
{OAUTH_PUBLIC_BASE_URL}/api/v1/social-accounts/instagram/callback
{OAUTH_PUBLIC_BASE_URL}/api/v1/social-accounts/tiktok/callback
{OAUTH_PUBLIC_BASE_URL}/api/v1/social-accounts/youtube/callback
```

Register the relevant fixed URI with each provider. The backend builds callback
URIs from configuration; clients cannot choose a redirect destination. The callback
consumes a hashed, single-use state, exchanges the code on the server, and redirects
to the configured app origin with an opaque transaction ID. An authenticated user
must choose which discovered accounts to add.

## Meta: Facebook Pages and Instagram Professional

Create/configure a Meta app with Facebook Login and the Graph API. Set
`FACEBOOK_APP_ID` and `FACEBOOK_APP_SECRET`; Instagram may share this app. If a
separate Meta app is used, set `INSTAGRAM_APP_ID` and `INSTAGRAM_APP_SECRET`.
Configure Graph API version in `FACEBOOK_GRAPH_API_VERSION` and register both fixed
Meta callback URIs.

Requested permissions:

- Facebook Pages: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`
- Instagram: `instagram_basic`, `pages_show_list`, `pages_read_engagement`,
  `instagram_content_publish`

The Instagram integration uses Instagram API with Facebook Login. Only eligible
Professional (Business or Creator) accounts linked to Pages accessible to the
authorized person are discoverable. Consumer/personal Instagram accounts are not
supported. Meta may require app review and Advanced Access before users outside app
roles can grant permissions. Meta app review and Advanced Access may be required
for publishing scopes outside app roles.

## TikTok

Configure Login Kit for Web and set `TIKTOK_CLIENT_KEY` and `TIKTOK_CLIENT_SECRET`.
Register the fixed TikTok callback URI; TikTok web callbacks must be HTTPS and must
not include query parameters. The app requests `user.info.basic` and `video.publish`.
Direct Post availability depends on TikTok app review; each actual post still waits
for the user to confirm the creator's current privacy options.

## Google / YouTube

Create a Google OAuth Web application, enable YouTube Data API v3, and set
`YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET`. Register the fixed YouTube callback.
The app requests `youtube.readonly` to discover the user's channel and
`youtube.upload` to upload videos, uses server-side offline access, and uses S256
PKCE. The YouTube API returns channels available through `channels.list` with
`mine=true`; channels not returned by the API cannot be selected. Google may require
OAuth consent-screen verification for public use. Videos are uploaded privately.

Existing accounts must use **Reauthorize** to grant newly requested publishing
scopes. Publishing requirements and external-media-hosting limits are documented
in [API.md](./API.md#publishing-phase-6).

## Token behavior and troubleshooting

- TikTok and Google access tokens are refreshed with their provider-specific
  refresh-token flows. A newly returned Google refresh token replaces the old token;
  if omitted, the current refresh token is preserved.
- Meta Page/Instagram tokens are refreshed by exchanging the stored long-lived user
  token and rediscovering the selected Page/account.
- Expired OAuth transactions are cleaned up hourly. Expiring tokens are refreshed
  every 15 minutes; stale connection checks run daily.
- `REAUTH_REQUIRED` means the provider rejected credentials, identity validation
  failed, or refresh is no longer possible. Use Reauthorize to start a new flow.
- `REVOCATION_FAILED` means the app disconnected and erased its local tokens, but
  could not confirm provider-side revocation. Remove the app from the provider's
  connected-app settings if required.
- Check provider developer-console callback matching, app mode/review status, granted
  permissions, and backend logs for sanitized error categories. Never paste tokens,
  authorization codes, or client secrets into logs or support requests.

## Verification

Backend tests mock provider HTTP responses and validate local OAuth behavior. They do
not prove live provider credentials, app review, permissions, callback reachability,
or real account eligibility. Live OAuth remains unverified until each provider's
credentials and publicly reachable callback are configured and exercised.

Official references:

- [Meta Login](https://developers.facebook.com/docs/facebook-login/)
- [Meta Graph API](https://developers.facebook.com/docs/graph-api/)
- [Instagram API with Facebook Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/)
- [TikTok Login Kit for Web](https://developers.tiktok.com/doc/login-kit-web/)
- [TikTok User Info API](https://developers.tiktok.com/doc/tiktok-api-v2-user-info/)
- [Google OAuth web-server flow](https://developers.google.com/identity/protocols/oauth2/web-server)
- [YouTube channels.list](https://developers.google.com/youtube/v3/docs/channels/list)
