import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.telegram import router as telegram_router
from app.api.v1.social_accounts import router as social_accounts_router
from app.api.v1.automation import router as automation_router
from app.api.v1.publishing import router as publishing_router
from app.core.database import SessionFactory
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.health import ensure_minio_buckets
from app.services.auth.service import AuthService

configure_logging()
settings = get_settings()
settings.validate_production_secrets()


@asynccontextmanager
async def lifespan(application: FastAPI):
    try:
        await asyncio.to_thread(ensure_minio_buckets)
    except Exception:
        application.state.minio_ready = False
    else:
        application.state.minio_ready = True
    async with SessionFactory() as session:
        await AuthService(session).bootstrap_super_admin()
    yield

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_url="/api/v1/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(telegram_router, prefix="/api/v1")
app.include_router(social_accounts_router, prefix="/api/v1")
app.include_router(automation_router, prefix="/api/v1")
app.include_router(publishing_router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"name": settings.app_name, "status": "running"}
