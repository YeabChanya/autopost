from app.services.publishing.base import BaseSocialPublisher
from app.services.publishing.facebook import FacebookPublisher
from app.services.publishing.instagram import InstagramPublisher
from app.services.publishing.tiktok import TikTokPublisher
from app.services.publishing.types import PublisherContext, PublishingError
from app.services.publishing.youtube import YouTubePublisher

PUBLISHERS: dict[str, type[BaseSocialPublisher]] = {
    "FACEBOOK": FacebookPublisher,
    "INSTAGRAM": InstagramPublisher,
    "TIKTOK": TikTokPublisher,
    "YOUTUBE": YouTubePublisher,
}


def publisher_for(context: PublisherContext) -> BaseSocialPublisher:
    publisher_class = PUBLISHERS.get(context.job.platform)
    if publisher_class is None:
        raise PublishingError("platform_unsupported", unsupported=True)
    return publisher_class(context)
