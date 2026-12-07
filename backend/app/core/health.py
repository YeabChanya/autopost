import asyncio
import socket

import redis.asyncio as redis
from minio import Minio
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import engine


async def check_database() -> tuple[bool, str]:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True, "connected"
    except Exception as exc:
        return False, str(exc)


async def check_redis() -> tuple[bool, str]:
    settings = get_settings()
    client = redis.from_url(settings.redis_url)
    try:
        await client.ping()
        return True, "connected"
    except Exception as exc:
        return False, str(exc)
    finally:
        await client.aclose()


def check_minio() -> tuple[bool, str]:
    settings = get_settings()
    try:
        client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        client.list_buckets()
        return True, "connected"
    except Exception as exc:
        return False, str(exc)


def ensure_minio_buckets() -> None:
    settings = get_settings()
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    for bucket in (
        settings.minio_bucket_original,
        settings.minio_bucket_thumbnails,
        settings.minio_bucket_processed,
    ):
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)


async def readiness() -> dict:
    database, redis_status, minio_status = await asyncio.gather(
        check_database(),
        check_redis(),
        asyncio.to_thread(check_minio),
    )
    minio_ok, minio_detail = minio_status
    return {
        "status": "ready" if all((database[0], redis_status[0], minio_ok)) else "degraded",
        "dependencies": {
            "database": {"status": "ok" if database[0] else "error", "detail": database[1]},
            "redis": {"status": "ok" if redis_status[0] else "error", "detail": redis_status[1]},
            "minio": {"status": "ok" if minio_ok else "error", "detail": minio_detail},
        },
    }
