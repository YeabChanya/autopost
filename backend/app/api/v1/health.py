from fastapi import APIRouter

from app.core.health import readiness

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
async def ready() -> dict:
    return await readiness()


@router.get("/health")
async def aggregate_health() -> dict:
    return await readiness()
