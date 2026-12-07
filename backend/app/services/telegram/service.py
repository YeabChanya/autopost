import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import decrypt_secret, encrypt_secret
from app.integrations.telegram.client import TelegramApiError, TelegramClient
from app.models.telegram import (
    TelegramBot,
    TelegramMedia,
    TelegramMessage,
    TelegramSource,
    TelegramSourceType,
)


class TelegramService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def configure_bot(self, user_id: UUID, name: str, token: str) -> TelegramBot:
        existing = await self.session.scalar(
            select(TelegramBot).where(TelegramBot.user_id == user_id, TelegramBot.name == name)
        )
        if existing:
            raise HTTPException(status.HTTP_409_CONFLICT, "A bot with this name already exists")
        secret = secrets.token_urlsafe(get_settings().telegram_webhook_secret_length)
        bot = TelegramBot(
            user_id=user_id,
            name=name.strip(),
            encrypted_token=encrypt_secret(token),
            webhook_secret=secret,
            connection_status="CONFIGURED",
        )
        self.session.add(bot)
        await self.session.commit()
        await self.session.refresh(bot)
        return bot

    async def update_bot(
        self,
        bot: TelegramBot,
        name: str | None = None,
        token: str | None = None,
    ) -> TelegramBot:
        if name:
            existing = await self.session.scalar(
                select(TelegramBot).where(
                    TelegramBot.user_id == bot.user_id,
                    TelegramBot.name == name,
                    TelegramBot.id != bot.id,
                )
            )
            if existing:
                raise HTTPException(status.HTTP_409_CONFLICT, "A bot with this name already exists")
            bot.name = name.strip()
        if token:
            bot.encrypted_token = encrypt_secret(token)
            bot.is_verified = False
            bot.connection_status = "CONFIGURED"
            bot.bot_username = None
            bot.bot_identity = None
            bot.connection_error = None
            bot.last_verified_at = None
        await self.session.commit()
        await self.session.refresh(bot)
        return bot

    async def get_owned_bot(self, bot_id: UUID, user_id: UUID) -> TelegramBot:
        bot = await self.session.scalar(
            select(TelegramBot).where(TelegramBot.id == bot_id, TelegramBot.user_id == user_id)
        )
        if bot is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram bot not found")
        return bot

    async def verify_bot(self, bot: TelegramBot) -> TelegramBot:
        try:
            token = decrypt_secret(bot.encrypted_token)
            identity = await TelegramClient(token).get_me()
        except (TelegramApiError, ValueError) as exc:
            bot.is_verified = False
            bot.connection_status = "ERROR"
            bot.connection_error = str(exc)
            await self.session.commit()
            await self.session.refresh(bot)
            return bot
        bot.bot_username = identity.get("username")
        bot.bot_identity = identity
        bot.is_verified = True
        bot.connection_status = "VERIFIED"
        bot.connection_error = None
        bot.last_verified_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(bot)
        return bot

    async def register_webhook(self, bot: TelegramBot) -> TelegramBot:
        settings = get_settings()
        if not settings.telegram_webhook_public_base_url:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "TELEGRAM_WEBHOOK_PUBLIC_BASE_URL must be configured",
            )
        base = settings.telegram_webhook_public_base_url.rstrip("/")
        webhook_url = f"{base}/api/v1/telegram/webhook/{bot.webhook_id}"
        try:
            token = decrypt_secret(bot.encrypted_token)
            await TelegramClient(token).set_webhook(webhook_url, bot.webhook_secret)
        except (TelegramApiError, ValueError) as exc:
            bot.connection_status = "ERROR"
            bot.connection_error = str(exc)
            await self.session.commit()
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Telegram webhook registration failed")
        bot.webhook_url = webhook_url
        bot.connection_status = "WEBHOOK_REGISTERED"
        bot.connection_error = None
        await self.session.commit()
        await self.session.refresh(bot)
        return bot

    async def webhook_status(self, bot: TelegramBot) -> dict:
        try:
            token = decrypt_secret(bot.encrypted_token)
            return await TelegramClient(token).get_webhook_info()
        except (TelegramApiError, ValueError) as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))

    async def remove_webhook(self, bot: TelegramBot) -> TelegramBot:
        try:
            token = decrypt_secret(bot.encrypted_token)
            await TelegramClient(token).delete_webhook()
        except (TelegramApiError, ValueError) as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
        bot.webhook_url = None
        bot.connection_status = "DISCONNECTED"
        await self.session.commit()
        await self.session.refresh(bot)
        return bot

    async def register_source(
        self,
        user_id: UUID,
        bot_id: UUID,
        telegram_chat_id: int,
        title: str | None,
        username: str | None,
        source_type: TelegramSourceType,
        description: str | None,
    ) -> TelegramSource:
        bot = await self.get_owned_bot(bot_id, user_id)
        existing = await self.session.scalar(
            select(TelegramSource).where(
                TelegramSource.bot_id == bot.id,
                TelegramSource.telegram_chat_id == telegram_chat_id,
            )
        )
        if existing:
            raise HTTPException(status.HTTP_409_CONFLICT, "This Telegram source is already registered")
        try:
            token = decrypt_secret(bot.encrypted_token)
            chat = await TelegramClient(token).get_chat(telegram_chat_id)
        except (TelegramApiError, ValueError) as exc:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                "The bot could not access this Telegram chat",
            ) from exc
        chat_id = int(chat.get("id", telegram_chat_id))
        chat_title = title or chat.get("title") or chat.get("username") or f"Chat {chat_id}"
        chat_username = username or chat.get("username")
        actual_chat_type = chat.get("type")
        detected_type = (
            TelegramSourceType.CHANNEL
            if actual_chat_type == "channel"
            else TelegramSourceType.GROUP
            if actual_chat_type in {"group", "supergroup"}
            else None
        )
        if detected_type is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "The bot cannot register this private or unsupported chat as a source",
            )
        if detected_type != source_type:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"Telegram reported a {detected_type.value.lower()} chat, which does not match the requested source type",
            )
        source = TelegramSource(
            user_id=user_id,
            bot_id=bot.id,
            telegram_chat_id=chat_id,
            title=chat_title,
            username=chat_username,
            source_type=detected_type,
            description=description,
            connection_status="CONNECTED",
        )
        bot.connection_status = "RECEIVING"
        bot.connection_error = None
        self.session.add(source)
        await self.session.commit()
        await self.session.refresh(source)
        return source

    async def get_owned_source(self, source_id: UUID, user_id: UUID) -> TelegramSource:
        source = await self.session.scalar(
            select(TelegramSource).where(
                TelegramSource.id == source_id,
                TelegramSource.user_id == user_id,
            )
        )
        if source is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram source not found")
        return source

    async def get_overview(self, user_id: UUID) -> dict:
        bots = await self.session.scalar(select(func.count()).select_from(TelegramBot).where(TelegramBot.user_id == user_id))
        verified = await self.session.scalar(
            select(func.count()).select_from(TelegramBot).where(
                TelegramBot.user_id == user_id,
                TelegramBot.is_verified.is_(True),
            )
        )
        sources = await self.session.scalar(select(func.count()).select_from(TelegramSource).where(TelegramSource.user_id == user_id))
        active_sources = await self.session.scalar(
            select(func.count()).select_from(TelegramSource).where(
                TelegramSource.user_id == user_id,
                TelegramSource.is_active.is_(True),
            )
        )
        message_count = await self.session.scalar(
            select(func.count())
            .select_from(TelegramMessage)
            .join(TelegramSource)
            .where(TelegramSource.user_id == user_id)
        )
        return {
            "total_bots": bots or 0,
            "verified_bots": verified or 0,
            "total_sources": sources or 0,
            "active_sources": active_sources or 0,
            "total_messages": message_count or 0,
        }
