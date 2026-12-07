from functools import lru_cache
import base64

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Social Media Automation Platform"
    app_env: str = "development"
    secret_key: str = "change-me-for-development"
    jwt_secret_key: str = "replace-with-a-long-random-jwt-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_days: int = 7
    user_registration_enabled: bool = True
    bootstrap_super_admin_email: str = "admin@example.com"
    bootstrap_super_admin_password: str | None = None
    cors_origins: str = "http://localhost,http://localhost:5173"

    postgres_db: str = "autopost"
    postgres_user: str = "autopost"
    postgres_password: str = "change-me"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/0"
    celery_result_backend: str = "redis://redis:6379/1"

    minio_endpoint: str = "minio:9000"
    minio_root_user: str = "minioadmin"
    minio_root_password: str = "change-me-too"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "change-me-too"
    minio_secure: bool = False
    minio_bucket_original: str = "original-media"
    minio_bucket_thumbnails: str = "thumbnails"
    minio_bucket_processed: str = "processed-media"
    minio_public_endpoint: str = "http://localhost:9000"
    telegram_token_encryption_key: str = ""
    telegram_webhook_public_base_url: str = ""
    telegram_media_max_bytes: int = 50_000_000
    telegram_webhook_secret_length: int = 64
    telegram_album_aggregation_seconds: int = 2
    social_token_encryption_key: str = ""
    oauth_public_base_url: str = ""
    oauth_state_ttl_seconds: int = Field(default=600, ge=60, le=1800)

    facebook_app_id: str = ""
    facebook_app_secret: str = ""
    facebook_graph_api_version: str = "v27.0"

    instagram_app_id: str = ""
    instagram_app_secret: str = ""

    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""

    youtube_client_id: str = ""
    youtube_client_secret: str = ""

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg_async://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def validate_production_secrets(self) -> None:
        if self.app_env.lower() != "production":
            return

        placeholders = {
            "change-me-for-development",
            "replace-with-a-long-random-secret",
            "replace-with-a-long-random-jwt-secret",
        }
        if not self.jwt_secret_key or self.jwt_secret_key in placeholders or len(self.jwt_secret_key) < 32:
            raise RuntimeError("JWT_SECRET_KEY must be a cryptographically random secret of at least 32 characters")
        if not self.secret_key or self.secret_key in placeholders or len(self.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be a cryptographically random secret of at least 32 characters")
        if not self.telegram_token_encryption_key:
            raise RuntimeError("TELEGRAM_TOKEN_ENCRYPTION_KEY is required in production")
        if not self.social_token_encryption_key:
            raise RuntimeError("SOCIAL_TOKEN_ENCRYPTION_KEY is required in production")
        if not self.oauth_public_base_url.startswith("https://"):
            raise RuntimeError("OAUTH_PUBLIC_BASE_URL must be an HTTPS origin in production")
        if self.minio_root_user_placeholder() or len(self.minio_root_password) < 32:
            raise RuntimeError("MINIO_ROOT_USER and MINIO_SECRET_KEY must be unique production credentials")
        for name, value in (
            ("TELEGRAM_TOKEN_ENCRYPTION_KEY", self.telegram_token_encryption_key),
            ("SOCIAL_TOKEN_ENCRYPTION_KEY", self.social_token_encryption_key),
        ):
            try:
                base64.urlsafe_b64decode(value)
                Fernet(value.encode())
            except Exception as exc:
                raise RuntimeError(f"{name} must be a valid Fernet key") from exc
        if self.oauth_state_ttl_seconds < 60 or self.oauth_state_ttl_seconds > 1800:
            raise RuntimeError("OAUTH_STATE_TTL_SECONDS must be between 60 and 1800")

    def minio_root_user_placeholder(self) -> bool:
        return self.minio_root_user in {"minioadmin", "generate-a-unique-minio-admin"} or len(self.minio_root_user) < 8


@lru_cache
def get_settings() -> Settings:
    return Settings()
