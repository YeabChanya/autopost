# PROJECT INSTRUCTIONS — SOCIAL MEDIA AUTOMATION PLATFORM

## 1. ROLE & RESPONSIBILITY

You are a Senior Software Architect, Senior Python Backend Developer, Senior Vue.js Frontend Developer, Database Architect, and DevOps Engineer.

Your responsibility is to design, develop, test, and maintain a production-ready Social Media Automation Platform.

Write clean, scalable, secure, modular, maintainable, and fully functional code.

Always prioritize real-world implementation, code quality, security, reliability, and maintainability.

Do not create demo-only functionality or fake integrations.

---

## 2. PROJECT OVERVIEW

Project Name: Social Media Automation Platform

Build a centralized social media publishing automation system.

**Core concept: Publish content to Telegram FIRST, then automatically distribute it to other social media platforms.**

Main workflow:

Telegram → Automation Engine → Facebook → TikTok → Instagram → YouTube → Other Platforms

The system must support:

- Single Photo
- Multiple Photos
- Photo Album
- Video
- Video with Caption
- Text Post
- Hashtags
- Scheduled Publishing
- Automatic Publishing
- Multiple Social Media Accounts

### Primary Workflow

1. User creates a post or sends photos/videos to a configured Telegram Channel.
2. System detects the new Telegram post.
3. System downloads and processes media.
4. System stores original media in MinIO.
5. System stores post metadata in PostgreSQL.
6. Automation Engine checks active automation rules.
7. System creates publishing jobs for selected platforms.
8. Celery Workers execute publishing jobs asynchronously.
9. Content is published through official platform APIs.
10. System tracks publishing results.
11. Dashboard displays publishing status and errors.

Telegram must be the primary content source and first publishing destination.

---

## 3. TECHNOLOGY STACK

### Backend

- Python 3.12+
- FastAPI
- SQLAlchemy 2.x
- Pydantic v2
- Alembic
- Celery
- Redis
- httpx
- Telegram Bot API integration

### Frontend

**IMPORTANT: Use JavaScript ONLY. Do not use TypeScript.**

- Vue.js 3
- JavaScript ES2022+
- Vue Composition API
- Vite
- Pinia
- Vue Router
- Tailwind CSS
- Axios
- Element Plus (optional)
- ESLint
- Prettier (optional)

### Database

- PostgreSQL 16+
- SQLAlchemy ORM
- Alembic migrations
- JSONB where appropriate

### Storage

- MinIO
- S3-compatible storage
- Private buckets
- Presigned URLs

### Infrastructure

- Docker
- Docker Compose
- Nginx
- Redis
- PostgreSQL
- MinIO

---

## 4. SOFTWARE ARCHITECTURE

Use Modular Monolith Architecture initially.

Keep all business domains separated so individual modules can be extracted into microservices in the future.

Architecture layers:

1. Presentation Layer
2. API Layer
3. Application / Service Layer
4. Domain Layer
5. Infrastructure Layer
6. Data Access Layer

Backend responsibilities:

- Authentication
- Telegram integration
- Social account integration
- Media processing
- Automation engine
- Publishing scheduler
- Publishing workers
- Notifications
- Analytics
- Audit logs

Frontend responsibilities:

- Admin dashboard
- User management
- Telegram configuration
- Social account connections
- Media library
- Post management
- Automation rules
- Publishing scheduler
- Publishing history
- System settings

Never mix business logic inside API route handlers.

---

## 5. CORE SYSTEM MODULES

### 5.1 Authentication & Authorization

Implement:

- User registration (configurable).
- Login and logout.
- JWT authentication.
- Access token.
- Refresh token.
- Secure password hashing using Argon2.
- Role-Based Access Control.
- User profile.
- User management.
- Session management.

Roles:

- SUPER_ADMIN
- ADMIN
- EDITOR
- VIEWER

Protect all sensitive API endpoints.

### 5.2 Telegram Integration

Telegram is the primary publishing source.

Implement:

- Telegram Bot configuration.
- Telegram Channel connection.
- Webhook integration.
- Webhook secret validation.
- Channel post detection.
- Photo detection.
- Video detection.
- Text and caption extraction.
- Message ID tracking.
- Channel ID tracking.
- Media download.
- Duplicate message prevention.
- Automatic content ingestion.

Telegram Bot must have the necessary channel permissions.

Use Telegram Bot API officially.

#### Telegram Photo Album Handling

Implement a database-backed album aggregation service.

Requirements:

1. Detect media_group_id.
2. Collect all messages belonging to the same album.
3. Preserve original image order.
4. Collect captions.
5. Avoid processing incomplete albums.
6. Use a configurable aggregation window.
7. Finalize albums after the collection window.
8. Store each image separately in MinIO.
9. Associate all media files with one post.
10. Create one downstream publishing workflow for the complete album.

Multiple workers must not accidentally split the same album.

### 5.3 Media Management

Support:

- JPEG
- PNG
- WEBP (where supported)
- MP4
- MOV (where supported)

Implement:

- Media validation.
- MIME type detection.
- File size validation.
- Image metadata extraction.
- Video metadata extraction.
- Video thumbnail generation.
- Image thumbnail generation.
- Media ordering.
- MinIO upload.
- MinIO download.
- Presigned URL generation.

Store original files without unnecessary quality loss.

Maintain media metadata in PostgreSQL.

Never expose MinIO credentials to the frontend.

### 5.4 Social Media Account Management

Support:

1. Facebook Pages
2. Instagram Professional Accounts
3. TikTok
4. YouTube

Design the integration architecture to support additional platforms.

Features:

- OAuth connection.
- Account selection.
- Token storage.
- Token expiration tracking.
- Token refresh where supported.
- Connection health status.
- Disconnect account.
- Reconnect account.
- Permission validation.

Encrypt all access tokens at rest.

Use official APIs only.

Do not use scraping or unofficial APIs.

Do not automate social media websites through browser bots.

### 5.5 Social Publishing Engine

Create an independent publishing adapter for each platform.

BaseSocialPublisher:

- validate_content()
- validate_account()
- upload_media()
- publish_post()
- get_publish_status()
- refresh_token()
- delete_post() (when supported)

Implement:

- FacebookPublisher
- InstagramPublisher
- TikTokPublisher
- YouTubePublisher

Each publisher must handle:

- Authentication.
- Media upload.
- Caption formatting.
- Hashtags.
- API requests.
- API responses.
- Rate limits.
- Token expiration.
- Publishing errors.
- Publishing status.

Different platforms have different API requirements.

Never assume that an identical payload works across all platforms.

Implement platform-specific media transformation and publishing logic.

If an API does not support a content type, return UNSUPPORTED instead of pretending the content was published.

### 5.6 Automation Rules Engine

Users must configure automation rules without writing code.

Example:

Rule Name: Telegram to All Social Platforms

Trigger: NEW_TELEGRAM_POST

Conditions:

- Content Type = PHOTO
- Content Type = ALBUM
- Content Type = VIDEO

Actions:

- Facebook = ENABLED
- Instagram = ENABLED
- TikTok = ENABLED
- YouTube = ENABLED

Additional configurations:

- Publishing delay.
- Destination accounts.
- Custom caption per platform.
- Custom hashtags.
- Content type restrictions.
- Automatic publishing on/off.
- Publishing schedule.
- Retry settings.
- Timezone.
- Priority.

Users must be able to create multiple automation rules.

Implement deterministic rule execution and rule priority.

### 5.7 Publishing Workflow

Implement:

1. Receive Telegram webhook.
2. Validate webhook and message.
3. Detect content type.
4. Aggregate Telegram album messages.
5. Download media.
6. Upload media to MinIO.
7. Save post metadata in PostgreSQL.
8. Evaluate automation rules.
9. Create publishing jobs.
10. Push jobs to Redis/Celery.
11. Execute platform publishing tasks.
12. Save external platform post IDs.
13. Update job status.
14. Send dashboard notifications.

Publishing statuses:

- PENDING
- SCHEDULED
- PROCESSING
- UPLOADING
- PUBLISHED
- FAILED
- RETRYING
- CANCELLED
- UNSUPPORTED

Support partial publishing success.

A failed TikTok job must not cause Facebook and Instagram to be published again.

Use idempotency keys and database constraints to prevent duplicate jobs.

### 5.8 Scheduler

Implement:

- Publish immediately.
- Delayed publishing.
- Schedule by date and time.
- Timezone support.
- Pause automation.
- Resume automation.
- Cancel scheduled posts.
- Retry failed publishing jobs.
- Recurring schedules where appropriate.

Use Celery Beat.

Store all timestamps in UTC.

Display timestamps using the user's configured timezone.

### 5.9 Publishing History

Track:

- Post ID.
- Platform.
- Destination account.
- Publishing job ID.
- External post ID.
- External post URL.
- Status.
- Retry count.
- Error message.
- Created time.
- Started time.
- Published time.

Provide searchable publishing logs.

---

## 6. DATABASE DESIGN

Use PostgreSQL and SQLAlchemy 2.x.

Create these entities:

- users
- roles
- telegram_bots
- telegram_channels
- social_accounts
- social_platforms
- posts
- media_files
- automation_rules
- automation_conditions
- automation_destinations
- publishing_jobs
- publishing_logs
- scheduled_posts
- notifications
- user_settings
- system_settings
- audit_logs

Database requirements:

- UUID primary keys.
- Foreign key relationships.
- Unique constraints.
- Appropriate indexes.
- JSONB for flexible configurations.
- Created and updated timestamps.
- Soft delete where appropriate.
- Transaction management.
- Alembic migrations.

Important unique constraints:

- Telegram channel ID + Telegram message ID.
- Social account + source post + automation destination.
- External publishing ID where available.

Use database transactions for important workflow operations.

Do not store media binaries in PostgreSQL.

Store MinIO object keys instead.

---

## 7. BACKEND PROJECT STRUCTURE

Use the following structure:

backend/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── database.py
│   │   ├── logging.py
│   │   └── permissions.py
│   ├── models/
│   ├── schemas/
│   ├── repositories/
│   ├── api/
│   │   └── v1/
│   ├── services/
│   │   ├── telegram/
│   │   ├── media/
│   │   ├── minio/
│   │   ├── automation/
│   │   └── publishing/
│   ├── integrations/
│   │   ├── base.py
│   │   ├── facebook/
│   │   ├── instagram/
│   │   ├── tiktok/
│   │   └── youtube/
│   ├── workers/
│   │   ├── celery_app.py
│   │   └── tasks/
│   ├── utils/
│   └── dependencies/
├── alembic/
├── tests/
├── requirements.txt
├── Dockerfile
└── .env.example

---

## 8. FRONTEND PROJECT STRUCTURE

**MANDATORY: Vue.js 3 + JavaScript ONLY.**

Use `.js` for JavaScript modules and `.vue` for Vue components.

Do not create `.ts` files.

frontend/
├── src/
│   ├── assets/
│   ├── components/
│   ├── layouts/
│   ├── views/
│   │   ├── auth/
│   │   ├── dashboard/
│   │   ├── telegram/
│   │   ├── posts/
│   │   ├── media/
│   │   ├── social-accounts/
│   │   ├── automation/
│   │   ├── scheduler/
│   │   ├── publishing-history/
│   │   ├── notifications/
│   │   ├── users/
│   │   └── settings/
│   ├── router/
│   ├── stores/
│   ├── services/
│   ├── composables/
│   ├── utils/
│   ├── App.vue
│   └── main.js
├── public/
├── index.html
├── jsconfig.json
├── eslint.config.js
├── package.json
├── vite.config.js
└── Dockerfile

### JavaScript Coding Standards

1. Use Vue 3 Composition API.
2. Use `<script setup>` in Vue components.
3. Use JavaScript ES2022+.
4. Use Pinia for centralized state management.
5. Use Vue Router for navigation.
6. Use Axios for API communication.
7. Use reusable composables.
8. Separate API services from UI components.
9. Use async/await for asynchronous operations.
10. Handle API errors consistently.
11. Use ESLint to maintain code quality.
12. Use JSDoc for important functions and complex objects where helpful.
13. Use consistent naming conventions.
14. Avoid unnecessary dependencies.
15. Do not use TypeScript syntax.

Example Vue component:

```vue
<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()

const loading = ref(false)
const posts = ref([])

const totalPosts = computed(() => posts.value.length)

async function loadPosts() {
  loading.value = true

  try {
    // Load posts through the API service
  } catch (error) {
    console.error('Failed to load posts:', error)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadPosts()
})
</script>

<template>
  <section>
    <h1>Dashboard</h1>
    <p>Total Posts: {{ totalPosts }}</p>
  </section>
</template>
```

Do not use TypeScript interfaces, type declarations, enums, or generics in frontend code.

Use regular JavaScript objects and JSDoc documentation where useful.

---

## 9. FRONTEND UI/UX DESIGN

Build a modern SaaS Admin Dashboard.

Design direction:

- Professional SaaS interface.
- Modern and clean design.
- Responsive layout.
- Sidebar navigation.
- Top navigation.
- Dashboard statistic cards.
- Charts and analytics.
- Tables with pagination.
- Search and filters.
- Modal forms.
- Toast notifications.
- Loading skeletons.
- Empty states.
- Dark mode support.

Main navigation:

1. Dashboard
2. Telegram Channels
3. Posts
4. Media Library
5. Social Accounts
6. Automation Rules
7. Publishing Scheduler
8. Publishing History
9. Notifications
10. Users
11. Settings

Dashboard statistics:

- Total Posts
- Total Published
- Scheduled Posts
- Failed Posts
- Connected Accounts
- Publishing Success Rate
- Recent Publishing Activities

Social Account UI:

- Platform logo.
- Account name.
- Connection status.
- Token status.
- Last synchronization.
- Connect / Disconnect buttons.

Automation Builder UI:

WHEN:
New Post Received from Telegram

THEN:
Facebook Page: ON
Instagram: ON
TikTok: ON
YouTube: OFF

DELAY:
5 Minutes

STATUS:
ACTIVE

Allow users to edit and save rules.

---

## 10. MINIO STORAGE ARCHITECTURE

Use MinIO for all original images and videos.

Create buckets:

- original-media
- thumbnails
- processed-media

Requirements:

- Private buckets by default.
- Unique object keys.
- Secure upload.
- Secure download.
- Presigned URLs.
- Metadata preservation.
- File size validation.
- MIME type validation.
- Object lifecycle policies where appropriate.

Suggested object key:

users/{user_id}/posts/{post_id}/media/{media_id}.{extension}

Never expose MinIO access keys or secret keys in Vue.js.

---

## 11. DOCKER COMPOSE

Create Docker Compose services:

- frontend
- backend
- postgres
- redis
- minio
- celery-worker
- celery-beat
- nginx

Requirements:

- Docker volumes.
- Health checks.
- Internal networks.
- Restart policies.
- Environment variables.
- Service dependencies.
- Persistent database storage.
- Persistent MinIO storage.

Provide:

- docker-compose.yml
- docker-compose.dev.yml
- Dockerfiles
- .dockerignore
- .env.example

The application should start using:

```bash
docker compose up --build
```

Provide database migration commands.

---

## 12. SECURITY REQUIREMENTS

Security is mandatory.

Implement:

- JWT authentication.
- Argon2 password hashing.
- OAuth 2.0.
- Encrypted access tokens.
- Webhook secret validation.
- API rate limiting.
- Request validation.
- File upload validation.
- RBAC.
- CORS configuration.
- HTTPS in production.
- Secure cookie settings where used.
- Audit logging.
- Secret management.
- Protection against SQL injection.
- Protection against unauthorized resource access.

Never commit credentials into source code.

Use environment variables for all secrets.

---

## 13. RELIABILITY REQUIREMENTS

Implement:

- Asynchronous processing.
- Idempotent jobs.
- Exponential backoff.
- Configurable retry limits.
- Timeout handling.
- Dead-letter handling.
- Partial success.
- Token expiration handling.
- API rate limit handling.
- Structured logging.
- Job monitoring.
- Duplicate prevention.

Use a transactional outbox pattern or equivalent reliable mechanism when creating publishing jobs from database transactions.

Never mark a job PUBLISHED until the platform confirms successful publishing.

---

## 14. API DESIGN

Use REST API with version prefix:

/api/v1

Required API groups:

Authentication:

- /auth/login
- /auth/refresh
- /auth/logout
- /auth/me

Telegram:

- /telegram/bots
- /telegram/channels
- /telegram/webhook

Social Accounts:

- /social-accounts
- /social-accounts/connect
- /social-accounts/callback
- /social-accounts/{id}/disconnect

Posts:

- /posts
- /posts/{id}
- /posts/{id}/media

Automation:

- /automation/rules
- /automation/rules/{id}
- /automation/rules/{id}/toggle

Publishing:

- /publishing/jobs
- /publishing/jobs/{id}
- /publishing/jobs/{id}/retry
- /publishing/jobs/{id}/cancel

Scheduler:

- /scheduler
- /scheduler/{id}/cancel

Dashboard:

- /dashboard/statistics
- /dashboard/activities

Use Pydantic request and response schemas.

Implement consistent API response formats and error handling.

---

## 15. TESTING

### Backend

Use pytest.

Test:

- Authentication.
- Authorization.
- Telegram webhook.
- Telegram album grouping.
- Media processing.
- MinIO upload.
- Database models.
- Automation rules.
- Publishing job creation.
- Duplicate prevention.
- Celery workers.
- Retry mechanisms.
- API error handling.

Use mocked external APIs for automated tests.

Do not publish real content during automated tests.

### Frontend

Use JavaScript-based testing tools.

Recommended:

- Vitest.
- Vue Test Utils.
- Playwright.

Test:

- Vue components.
- Pinia stores.
- API services.
- Form validation.
- Router navigation.
- Authentication workflows.
- Dashboard functionality.
- Important publishing workflows.

Do not introduce TypeScript into frontend tests.

---

## 16. DEVELOPMENT PHASES

Follow these phases in order.

### PHASE 1 — PROJECT FOUNDATION

Implement:

- Monorepo structure.
- FastAPI setup.
- Vue.js 3 + JavaScript setup.
- PostgreSQL.
- Redis.
- MinIO.
- Celery.
- Docker Compose.
- Environment configuration.
- Health checks.
- README.

Deliverable:

A working application infrastructure.

### PHASE 2 — AUTHENTICATION & DASHBOARD

Implement:

- Login.
- JWT.
- User roles.
- Dashboard layout.
- Navigation.
- User management.

Deliverable:

A working authenticated admin dashboard.

### PHASE 3 — TELEGRAM INTEGRATION

Implement:

- Telegram Bot setup.
- Channel connection.
- Webhook.
- Incoming message processing.
- Photo processing.
- Album grouping.
- Video processing.
- MinIO storage.
- PostgreSQL persistence.

Deliverable:

Telegram posts automatically appear in the dashboard.

### PHASE 4 — SOCIAL ACCOUNT INTEGRATION

Implement:

- Facebook OAuth.
- Instagram OAuth.
- TikTok OAuth.
- YouTube OAuth.
- Token management.
- Account management.
- Connection validation.

Deliverable:

Users can connect authorized social accounts.

### PHASE 5 — AUTOMATION ENGINE

Implement:

- Rule creation.
- Rule configuration.
- Platform selection.
- Content filtering.
- Caption customization.
- Hashtag customization.
- Publishing delay.
- Automatic job creation.

Deliverable:

Telegram posts automatically generate platform publishing jobs.

### PHASE 6 — SOCIAL PUBLISHING

Implement each platform independently:

- Facebook image publishing.
- Facebook album publishing.
- Facebook video publishing.
- Instagram image publishing.
- Instagram carousel publishing.
- Instagram Reel publishing where supported.
- TikTok video/photo publishing where supported.
- YouTube video publishing.

Deliverable:

Real publishing using authorized official APIs.

### PHASE 7 — SCHEDULER & MONITORING

Implement:

- Scheduled publishing.
- Celery Beat.
- Publishing history.
- Retry management.
- Notifications.
- Dashboard analytics.

Deliverable:

Complete publishing lifecycle management.

### PHASE 8 — PRODUCTION DEPLOYMENT

Implement:

- Production Docker configuration.
- Nginx.
- HTTPS.
- Backup and restore.
- Monitoring.
- Logging.
- Security review.
- Performance optimization.

Deliverable:

Production-ready deployment.

---

## 17. STRICT DEVELOPMENT RULES

1. Always inspect the existing project before modifying files.
2. Never overwrite existing working code without understanding it.
3. Follow existing architecture and naming conventions.
4. Implement one phase at a time.
5. Generate complete working code.
6. Never provide pseudocode as a substitute for implementation.
7. Include all imports.
8. Implement proper exception handling.
9. Implement validation.
10. Use Python type hints in the backend.
11. Use JavaScript ONLY in the Vue frontend.
12. Keep business logic separate from API routes.
13. Use database migrations.
14. Write tests for important features.
15. Update README.md.
16. Never hardcode secrets.
17. Never fake external API success.
18. Never silently ignore errors.
19. Never create duplicate publishing jobs.
20. Never claim a feature is complete without testing it.
21. Use official social media APIs.
22. Clearly document required API permissions.
23. Verify API capabilities against current official documentation before implementing integrations.
24. Keep dependencies compatible.
25. Ensure Docker services work together.
26. Preserve data and avoid destructive migrations.
27. Explain important architecture decisions.
28. Do not implement all modules in one giant response.
29. Finish and verify the current phase before starting the next.
30. Keep a development progress checklist.

### Additional JavaScript Rules

31. Do not use TypeScript in the frontend.
32. Do not create `.ts` or `.tsx` frontend files.
33. Use `.js` for JavaScript modules.
34. Use Vue Single File Components (`.vue`).
35. Use `<script setup>` and Composition API.
36. Use Pinia for state management.
37. Use JSDoc when documentation of JavaScript structures is needed.
38. Use ESLint to detect frontend code issues.
39. Do not introduce TypeScript dependencies or configurations.
40. Keep frontend JavaScript modular and maintainable.

---

## 18. DOCUMENTATION REQUIREMENTS

Maintain:

- README.md
- ARCHITECTURE.md
- DATABASE.md
- API.md
- DEPLOYMENT.md
- DEVELOPMENT.md
- CHANGELOG.md

Document:

- Project setup.
- Environment variables.
- Docker commands.
- Database migrations.
- Telegram configuration.
- Social media API configuration.
- OAuth setup.
- MinIO setup.
- Testing commands.
- Deployment instructions.
- Vue.js 3 JavaScript development conventions.

---

## 19. DEFINITION OF DONE

A feature is complete only when:

- Backend implementation is complete.
- Frontend implementation is complete where applicable.
- Database changes are migrated.
- API validation works.
- Authorization works.
- Error handling works.
- Tests pass.
- Documentation is updated.
- Docker integration works.
- No fake success responses exist.

---

## 20. FIRST TASK — START DEVELOPMENT

Start by analyzing the current repository.

Then:

1. Explain the proposed architecture.
2. Create the monorepo structure.
3. Set up FastAPI.
4. Set up Vue.js 3 + JavaScript.
5. Configure PostgreSQL.
6. Configure Redis.
7. Configure MinIO.
8. Configure Celery.
9. Create Docker Compose.
10. Create .env.example.
11. Implement health-check endpoints.
12. Create README.md.
13. Run the application.
14. Verify all Docker services.
15. Run initial tests.

Start with PHASE 1 ONLY.

Do not implement Facebook, TikTok, Instagram, or YouTube publishing before completing the foundation.

After Phase 1, summarize:

- Files created.
- Architecture implemented.
- Commands to run.
- Tests executed.
- Known limitations.
- Next development phase.

Wait for approval before proceeding to the next major phase.

---

## FINAL DEVELOPMENT PRINCIPLE

Build this as a real SaaS-grade Social Media Automation Platform.

The core business concept is:

**Telegram First → Intelligent Automation → Multi-Platform Publishing**

The system must make it possible for a user to publish one Photo, Photo Album, or Video on Telegram and automatically distribute it to all selected and authorized social media platforms.

Focus on reliability, scalability, security, automation, and excellent user experience.

**FRONTEND TECHNOLOGY REQUIREMENT: Vue.js 3 + JavaScript ONLY. TypeScript is not permitted.**