# Deployment

Copy `.env.example` to `.env`, replace every development secret, and run:

`docker compose up --build`

Production deployments must terminate HTTPS at Nginx or an external load balancer, use generated secrets, restrict exposed ports, and retain PostgreSQL and MinIO volumes.

For the included production Nginx configuration, place the certificate chain and private key in:

- `nginx/certs/fullchain.pem`
- `nginx/certs/privkey.pem`

Start the stack with:

`docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d`

Set `APP_ENV=production` and provide unique `SECRET_KEY`, `JWT_SECRET_KEY`, `TELEGRAM_TOKEN_ENCRYPTION_KEY`,
`SOCIAL_TOKEN_ENCRYPTION_KEY`, `MINIO_ROOT_USER`, and `MINIO_ROOT_PASSWORD` values before startup.

Before enabling social publishing, configure each provider's production app
credentials and register the exact OAuth callback URLs from
[SOCIAL_ACCOUNTS.md](./SOCIAL_ACCOUNTS.md). Obtain the applicable publish
permissions and reauthorize existing accounts; previously connected accounts may
not include the Phase 6 scopes. TikTok requires an approved Direct Post client for
public posting; users still approve each post and select a current privacy option.

Instagram and TikTok photo/Reel provider-pull flows require `MINIO_PUBLIC_ENDPOINT`
to be an externally reachable HTTPS endpoint backed by the private original-media
bucket. Use a provider-verified domain where required, keep the bucket private,
and ensure signed GET URLs remain available during provider processing. Do not set
this to a Docker service name, localhost, or a private IP. YouTube videos default
to private visibility. Test provider access with dedicated accounts before
production rollout; automated tests do not validate real external publication.
