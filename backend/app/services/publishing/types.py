from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.models.automation import PublishingJob
from app.models.social import SocialAccount
from app.core.config import Settings
from sqlalchemy.ext.asyncio import AsyncSession


class PublishingError(Exception):
    def __init__(
        self,
        code: str,
        *,
        retryable: bool = False,
        ambiguous: bool = False,
        unsupported: bool = False,
    ) -> None:
        self.code = code
        self.retryable = retryable
        self.ambiguous = ambiguous
        self.unsupported = unsupported
        super().__init__(code)


@dataclass(frozen=True)
class MediaAsset:
    media_id: str
    object_key: str
    media_type: str
    mime_type: str
    size: int
    path: Path
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PublishingOutcome:
    status: str
    external_post_id: str | None = None
    external_post_url: str | None = None
    provider_processing_id: str | None = None
    provider_processing_data: dict[str, Any] = field(default_factory=dict)
    log_message: str = "Provider accepted publishing request"


class PublisherContext:
    def __init__(
        self,
        job: PublishingJob,
        account: SocialAccount,
        access_token: str,
        settings: Settings,
        media: list[MediaAsset],
        session: AsyncSession,
    ) -> None:
        self.job = job
        self.account = account
        self.access_token = access_token
        self.settings = settings
        self.media = media
        self.session = session
