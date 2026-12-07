import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _fernet() -> Fernet:
    settings = get_settings()
    configured_key = settings.telegram_token_encryption_key.strip()
    if configured_key:
        try:
            return Fernet(configured_key.encode())
        except (ValueError, TypeError):
            pass
    derived = hashlib.sha256(
        f"{settings.secret_key}:telegram-bot-token".encode()
    ).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise ValueError("Stored Telegram credential cannot be decrypted") from exc


def encrypt_social_secret(value: str) -> str:
    settings = get_settings()
    configured_key = settings.social_token_encryption_key.strip() or settings.telegram_token_encryption_key.strip()
    if configured_key:
        try:
            return Fernet(configured_key.encode()).encrypt(value.encode()).decode()
        except (ValueError, TypeError):
            pass
    derived = hashlib.sha256(f"{settings.secret_key}:social-account-token".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(derived)).encrypt(value.encode()).decode()


def decrypt_social_secret(value: str) -> str:
    settings = get_settings()
    configured_key = settings.social_token_encryption_key.strip() or settings.telegram_token_encryption_key.strip()
    if configured_key:
        try:
            fernet = Fernet(configured_key.encode())
            return fernet.decrypt(value.encode()).decode()
        except (InvalidToken, UnicodeDecodeError, ValueError, TypeError):
            pass
    derived = hashlib.sha256(f"{settings.secret_key}:social-account-token".encode()).digest()
    try:
        return Fernet(base64.urlsafe_b64encode(derived)).decrypt(value.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise ValueError("Stored social account credential cannot be decrypted") from exc
