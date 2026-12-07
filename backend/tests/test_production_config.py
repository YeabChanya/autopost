import pytest

from app.core.config import Settings


def test_production_secrets_reject_placeholders() -> None:
    settings = Settings(
        app_env="production",
        secret_key="replace-with-a-long-random-secret",
        jwt_secret_key="replace-with-a-long-random-jwt-secret",
        telegram_token_encryption_key="",
        social_token_encryption_key="",
    )
    with pytest.raises(RuntimeError):
        settings.validate_production_secrets()


def test_production_secrets_accept_valid_configuration() -> None:
    settings = Settings(
        app_env="production",
        secret_key="s" * 64,
        jwt_secret_key="j" * 64,
        telegram_token_encryption_key="14I8Tz2GOXSl1nYnb4WJ8TqlY2yt5yjUPc5kbq3F4ng=",
        social_token_encryption_key="v2ZumF-FCJhqzRalzqaLIP0dsjm5uLOa5NmHOUMt_Dk=",
        oauth_public_base_url="https://social.example",
        minio_root_user="unique-minio-admin",
        minio_root_password="M" * 64,
    )
    settings.validate_production_secrets()
