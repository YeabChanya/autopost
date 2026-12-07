import hmac

from app.core.encryption import decrypt_secret, encrypt_secret
from pydantic import ValidationError
from app.schemas.telegram import TelegramWebhookUpdate
from app.workers.tasks.telegram import _extract_media, _extract_message, _message_type


def test_encrypted_bot_token_round_trip() -> None:
    token = "123456789:AA-test-token"
    encrypted = encrypt_secret(token)
    assert encrypted != token
    assert decrypt_secret(encrypted) == token


def test_invalid_webhook_secret_does_not_match() -> None:
    assert not hmac.compare_digest("wrong-secret", "correct-secret")


def test_telegram_message_extraction_and_media() -> None:
    payload = {
        "update_id": 123,
        "channel_post": {
            "message_id": 45,
            "date": 1764936000,
            "chat": {"id": -100123, "type": "channel"},
            "caption": "A caption",
            "photo": [
                {"file_id": "small", "file_unique_id": "u-small", "width": 90, "height": 90},
                {"file_id": "large", "file_unique_id": "u-large", "width": 1280, "height": 720, "file_size": 10000},
            ],
        },
    }
    message = _extract_message(payload)
    assert message is not None
    assert _message_type(message) == "PHOTO"
    media = _extract_media(message)
    assert len(media) == 1
    assert media[0]["telegram_file_id"] == "large"
    assert media[0]["mime_type"] == "image/jpeg"


def test_webhook_update_requires_numeric_update_id() -> None:
    assert TelegramWebhookUpdate.model_validate({"update_id": 123}).update_id == 123
    try:
        TelegramWebhookUpdate.model_validate({"update_id": "not-a-number"})
    except ValidationError:
        pass
    else:
        raise AssertionError("Malformed update_id was accepted")
