from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "autopost",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_connection_retry_on_startup=True,
    task_time_limit=900,
    task_soft_time_limit=840,
    imports=(
        "app.workers.tasks.telegram",
        "app.workers.tasks.social",
        "app.workers.tasks.automation",
    ),
    beat_schedule={
        "dispatch-automation-outbox": {
            "task": "app.automation.dispatch_outbox",
            "schedule": 5.0,
        },
        "recover-expired-publishing-claims": {
            "task": "app.publishing.recover_expired_claims",
            "schedule": 30.0,
        },
        "cleanup-expired-social-oauth-states": {
            "task": "app.social.cleanup_oauth_states",
            "schedule": 3600.0,
        },
        "refresh-expiring-social-tokens": {
            "task": "app.social.refresh_expiring_tokens",
            "schedule": 900.0,
        },
        "validate-stale-social-connections": {
            "task": "app.social.validate_connections",
            "schedule": 86400.0,
        },
    },
)
celery_app.autodiscover_tasks(["app.workers.tasks"])


@celery_app.task(name="app.foundation.ping")
def ping() -> dict[str, str]:
    return {"status": "ok"}
