import asyncio

from app.core.database import SessionFactory
from app.services.social.service import SocialAccountService
from app.workers.celery_app import celery_app


@celery_app.task(name="app.social.cleanup_oauth_states")
def cleanup_expired_oauth_states() -> dict[str, int]:
    async def run() -> int:
        async with SessionFactory() as session:
            return await SocialAccountService(session).cleanup_expired_oauth()

    return {"deleted": asyncio.run(run())}


@celery_app.task(name="app.social.refresh_expiring_tokens")
def refresh_expiring_social_tokens() -> dict[str, int]:
    async def run() -> int:
        async with SessionFactory() as session:
            return await SocialAccountService(session).refresh_expiring_accounts()

    return {"refreshed": asyncio.run(run())}


@celery_app.task(name="app.social.validate_connections")
def validate_stale_social_connections() -> dict[str, int]:
    async def run() -> int:
        async with SessionFactory() as session:
            return await SocialAccountService(session).validate_stale_accounts()

    return {"checked": asyncio.run(run())}
