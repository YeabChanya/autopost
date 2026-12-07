import hmac
import json
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.auth import User
from app.models.telegram import TelegramBot, TelegramMedia, TelegramMessage, TelegramSource, TelegramUpdate
from app.schemas.telegram import (
    TelegramBotCreate,
    TelegramBotUpdate,
    TelegramBotResponse,
    TelegramMessageResponse,
    TelegramSourceCreate,
    TelegramSourceResponse,
    TelegramSourceStatus,
    TelegramSourceUpdate,
    TelegramWebhookUpdate,
)
from app.services.telegram.service import TelegramService
from app.core.config import get_settings
from minio import Minio

router = APIRouter(prefix="/telegram", tags=["telegram"])


@router.get("/overview")
async def overview(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    return await TelegramService(session).get_overview(current_user.id)


@router.post("/bots", response_model=TelegramBotResponse)
async def configure_bot(
    payload: TelegramBotCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    bot = await TelegramService(session).configure_bot(current_user.id, payload.name, payload.token)
    return TelegramBotResponse.model_validate(bot)


@router.get("/bots", response_model=list[TelegramBotResponse])
async def list_bots(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TelegramBotResponse]:
    result = await session.execute(
        select(TelegramBot).where(TelegramBot.user_id == current_user.id).order_by(TelegramBot.created_at.desc())
    )
    return [TelegramBotResponse.model_validate(bot) for bot in result.scalars().all()]


@router.get("/bots/{bot_id}", response_model=TelegramBotResponse)
async def get_bot(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    bot = await TelegramService(session).get_owned_bot(bot_id, current_user.id)
    return TelegramBotResponse.model_validate(bot)


@router.patch("/bots/{bot_id}", response_model=TelegramBotResponse)
async def update_bot(
    bot_id: UUID,
    payload: TelegramBotUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    bot = await service.update_bot(
        bot,
        name=payload.name,
        token=payload.token,
    )
    return TelegramBotResponse.model_validate(bot)


@router.post("/bots/{bot_id}/verify", response_model=TelegramBotResponse)
async def verify_bot(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    bot = await service.verify_bot(bot)
    return TelegramBotResponse.model_validate(bot)


@router.post("/bots/{bot_id}/webhook", response_model=TelegramBotResponse)
async def register_webhook(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    bot = await service.register_webhook(bot)
    return TelegramBotResponse.model_validate(bot)


@router.get("/bots/{bot_id}/webhook")
async def webhook_status(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    return await service.webhook_status(bot)


@router.delete("/bots/{bot_id}/webhook", response_model=TelegramBotResponse)
async def delete_webhook(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramBotResponse:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    bot = await service.remove_webhook(bot)
    return TelegramBotResponse.model_validate(bot)


@router.delete("/bots/{bot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_bot(
    bot_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    service = TelegramService(session)
    bot = await service.get_owned_bot(bot_id, current_user.id)
    try:
        await service.remove_webhook(bot)
    except HTTPException:
        pass
    await session.delete(bot)
    await session.commit()


@router.post("/sources", response_model=TelegramSourceResponse)
async def register_source(
    payload: TelegramSourceCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramSourceResponse:
    source = await TelegramService(session).register_source(
        current_user.id,
        payload.bot_id,
        payload.telegram_chat_id,
        payload.title,
        payload.username,
        payload.source_type,
        payload.description,
    )
    return TelegramSourceResponse.model_validate(source)


@router.get("/sources", response_model=list[TelegramSourceResponse])
async def list_sources(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TelegramSourceResponse]:
    result = await session.execute(
        select(TelegramSource).where(TelegramSource.user_id == current_user.id).order_by(TelegramSource.created_at.desc())
    )
    return [TelegramSourceResponse.model_validate(source) for source in result.scalars().all()]


@router.get("/sources/{source_id}", response_model=TelegramSourceResponse)
async def get_source(
    source_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramSourceResponse:
    source = await TelegramService(session).get_owned_source(source_id, current_user.id)
    return TelegramSourceResponse.model_validate(source)


@router.patch("/sources/{source_id}", response_model=TelegramSourceResponse)
async def update_source(
    source_id: UUID,
    payload: TelegramSourceUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramSourceResponse:
    source = await TelegramService(session).get_owned_source(source_id, current_user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(source, field, value)
    await session.commit()
    await session.refresh(source)
    return TelegramSourceResponse.model_validate(source)


@router.patch("/sources/{source_id}/status", response_model=TelegramSourceResponse)
async def update_source_status(
    source_id: UUID,
    payload: TelegramSourceStatus,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramSourceResponse:
    source = await TelegramService(session).get_owned_source(source_id, current_user.id)
    source.is_active = payload.is_active
    source.connection_status = "CONNECTED" if payload.is_active else "PAUSED"
    await session.commit()
    await session.refresh(source)
    return TelegramSourceResponse.model_validate(source)


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(
    source_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    source = await TelegramService(session).get_owned_source(source_id, current_user.id)
    await session.delete(source)
    await session.commit()


@router.get("/messages", response_model=list[TelegramMessageResponse])
async def list_messages(
    source_id: UUID | None = None,
    message_type: str | None = None,
    processing_status: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TelegramMessageResponse]:
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    statement = (
        select(TelegramMessage)
        .join(TelegramSource)
        .options(selectinload(TelegramMessage.media))
        .where(TelegramSource.user_id == current_user.id)
    )
    if source_id:
        statement = statement.where(TelegramMessage.source_id == source_id)
    if message_type:
        statement = statement.where(TelegramMessage.message_type == message_type)
    if processing_status:
        statement = statement.where(TelegramMessage.processing_status == processing_status)
    if search:
        pattern = f"%{search}%"
        statement = statement.where(TelegramMessage.text.ilike(pattern) | TelegramMessage.caption.ilike(pattern))
    result = await session.execute(
        statement.order_by(TelegramMessage.telegram_message_date.desc()).limit(limit).offset(offset)
    )
    return [TelegramMessageResponse.model_validate(message) for message in result.scalars().all()]


@router.get("/messages/{message_id}", response_model=TelegramMessageResponse)
async def get_message(
    message_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TelegramMessageResponse:
    result = await session.execute(
        select(TelegramMessage)
        .join(TelegramSource)
        .options(selectinload(TelegramMessage.media))
        .where(TelegramMessage.id == message_id, TelegramSource.user_id == current_user.id)
    )
    message = result.scalar_one_or_none()
    if message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram message not found")
    return TelegramMessageResponse.model_validate(message)


@router.get("/messages/{message_id}/media")
async def get_message_media(
    message_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    result = await session.execute(
        select(TelegramMessage)
        .join(TelegramSource)
        .options(selectinload(TelegramMessage.media))
        .where(TelegramMessage.id == message_id, TelegramSource.user_id == current_user.id)
    )
    message = result.scalar_one_or_none()
    if message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram message not found")
    settings = get_settings()
    public_endpoint = urlparse(settings.minio_public_endpoint)
    public_host = public_endpoint.hostname or "localhost"
    public_port = public_endpoint.port
    endpoint = public_host if public_port is None else f"{public_host}:{public_port}"
    client = Minio(
        endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=public_endpoint.scheme == "https",
    )
    urls = []
    for media in message.media:
        if media.processing_status != "STORED" or not media.object_key:
            continue
        urls.append({
            "media_id": str(media.id),
            "media_type": media.media_type,
            "url": client.presigned_get_object(
                settings.minio_bucket_original,
                media.object_key,
                expires=300,
            ),
            "expires_seconds": 300,
        })
    return {"media": urls}


@router.post("/webhook/{webhook_id}", include_in_schema=False)
async def telegram_webhook(
    webhook_id: UUID,
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    bot = await session.scalar(select(TelegramBot).where(TelegramBot.webhook_id == webhook_id))
    if bot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhook not found")
    if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token,
        bot.webhook_secret,
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid webhook secret")
    try:
        body = await request.body()
        payload = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON update") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Telegram update")
    try:
        TelegramWebhookUpdate.model_validate(payload)
    except Exception as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed Telegram update") from exc
    update_id = payload["update_id"]
    if not isinstance(update_id, int):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing update_id")
    update_type = next(
        (
            key
            for key in (
                "message",
                "edited_message",
                "channel_post",
                "edited_channel_post",
            )
            if key in payload
        ),
        "unsupported",
    )
    existing = await session.scalar(
        select(TelegramUpdate).where(
            TelegramUpdate.bot_id == bot.id,
            TelegramUpdate.telegram_update_id == update_id,
        )
    )
    if existing:
        return {"status": "accepted"}
    update = TelegramUpdate(
        bot_id=bot.id,
        telegram_update_id=update_id,
        update_type=update_type,
        processing_status="PENDING",
    )
    session.add(update)
    await session.flush()
    await session.commit()
    from app.workers.tasks.telegram import process_telegram_update
    try:
        process_telegram_update.delay(str(update.id), payload)
    except Exception as exc:
        update.processing_status = "QUEUE_FAILED"
        update.processing_error = "Celery queue dispatch failed"
        await session.commit()
        return {"status": "accepted"}
    return {"status": "accepted"}
