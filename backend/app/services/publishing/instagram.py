import asyncio
from typing import Any

import httpx

from app.services.publishing.base import BaseSocialPublisher, request_json
from app.services.publishing.media import public_media_url
from app.services.publishing.types import PublishingError, PublishingOutcome


class InstagramPublisher(BaseSocialPublisher):
    platform = "INSTAGRAM"
    supported_content_types = frozenset({"PHOTO", "ALBUM", "VIDEO"})
    required_scopes = frozenset(
        {"instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement"}
    )

    @property
    def graph_url(self) -> str:
        version = self.context.settings.facebook_graph_api_version
        return f"https://graph.facebook.com/{version}"

    async def upload_media(self, client: httpx.AsyncClient) -> dict[str, Any]:
        self.validate_content()
        if self.context.account.account_type != "PROFESSIONAL":
            raise PublishingError("instagram_professional_account_required", unsupported=True)
        caption = str(self.context.job.content_payload.get("caption") or "")
        if len(caption) > 2200:
            raise PublishingError("instagram_caption_too_long", unsupported=True)
        content_type = self.context.job.content_payload["content_type"]
        if content_type == "PHOTO":
            self.validate_media_count(1, 1)
            asset = self.context.media[0]
            if asset.media_type != "PHOTO" or asset.mime_type != "image/jpeg":
                raise PublishingError("instagram_image_format_unsupported", unsupported=True)
            return {
                "stage": "container",
                "container_id": await self._create_container(
                    client,
                    image_url=public_media_url(self.context.settings, asset.object_key),
                    caption=caption,
                ),
            }

        if content_type == "VIDEO":
            self.validate_media_count(1, 1)
            asset = self.context.media[0]
            if asset.media_type != "VIDEO" or asset.mime_type != "video/mp4":
                raise PublishingError("instagram_reel_format_unsupported", unsupported=True)
            return {
                "stage": "container",
                "container_id": await self._create_container(
                    client,
                    video_url=public_media_url(self.context.settings, asset.object_key),
                    media_type="REELS",
                    caption=caption,
                    share_to_feed="true",
                ),
            }

        self.validate_media_count(2, 10)
        child_ids: list[str] = []
        for asset in self.context.media:
            if asset.media_type == "PHOTO" and asset.mime_type == "image/jpeg":
                child_id = await self._create_container(
                    client,
                    image_url=public_media_url(self.context.settings, asset.object_key),
                    is_carousel_item="true",
                )
            elif asset.media_type == "VIDEO" and asset.mime_type == "video/mp4":
                child_id = await self._create_container(
                    client,
                    video_url=public_media_url(self.context.settings, asset.object_key),
                    media_type="VIDEO",
                    is_carousel_item="true",
                )
            else:
                raise PublishingError("instagram_carousel_media_unsupported", unsupported=True)
            child_ids.append(child_id)
        return {
            "stage": "carousel_children",
            "child_ids": child_ids,
            "caption": caption,
        }

    async def publish_post(self, client: httpx.AsyncClient) -> PublishingOutcome:
        self.validate_account()
        upload = await self.upload_media(client)
        if upload["stage"] == "carousel_children":
            if not await self._all_containers_finished(client, upload["child_ids"]):
                return PublishingOutcome(
                    status="PROCESSING",
                    provider_processing_data=upload,
                    log_message="Instagram carousel items are processing",
                )
            parent_id = await self._create_container(
                client,
                media_type="CAROUSEL",
                children=",".join(upload["child_ids"]),
                caption=upload["caption"],
            )
        else:
            parent_id = upload["container_id"]
        if not await self._container_finished(client, parent_id):
            return PublishingOutcome(
                status="PROCESSING",
                provider_processing_id=parent_id,
                provider_processing_data={"stage": "container"},
                log_message="Instagram media container is processing",
            )
        return await self._publish_container(client, parent_id)

    async def get_publish_status(
        self,
        client: httpx.AsyncClient,
        processing_id: str,
        processing_data: dict[str, Any],
    ) -> PublishingOutcome:
        stage = processing_data.get("stage")
        if stage == "carousel_children":
            child_ids = processing_data.get("child_ids")
            if not isinstance(child_ids, list) or not child_ids:
                raise PublishingError("provider_processing_state_invalid")
            if not await self._all_containers_finished(client, child_ids):
                return PublishingOutcome(
                    status="PROCESSING",
                    provider_processing_data=processing_data,
                    log_message="Instagram carousel items are processing",
                )
            parent_id = await self._create_container(
                client,
                media_type="CAROUSEL",
                children=",".join(child_ids),
                caption=str(processing_data.get("caption") or ""),
            )
            if not await self._container_finished(client, parent_id):
                return PublishingOutcome(
                    status="PROCESSING",
                    provider_processing_id=parent_id,
                    provider_processing_data={"stage": "container"},
                    log_message="Instagram carousel container is processing",
                )
            return await self._publish_container(client, parent_id)

        if stage != "container" or not processing_id:
            raise PublishingError("provider_processing_state_invalid")
        if not await self._container_finished(client, processing_id):
            return PublishingOutcome(
                status="PROCESSING",
                provider_processing_id=processing_id,
                provider_processing_data=processing_data,
                log_message="Instagram media container is processing",
            )
        return await self._publish_container(client, processing_id)

    async def _create_container(
        self,
        client: httpx.AsyncClient,
        **fields: str,
    ) -> str:
        _, payload = await request_json(
            client,
            "POST",
            f"{self.graph_url}/{self.context.account.external_account_id}/media",
            params={"access_token": self.context.access_token},
            data=fields,
        )
        container_id = payload.get("id")
        if not isinstance(container_id, str) or not container_id:
            raise PublishingError("provider_response_invalid")
        return container_id

    async def _container_finished(self, client: httpx.AsyncClient, container_id: str) -> bool:
        _, payload = await request_json(
            client,
            "GET",
            f"{self.graph_url}/{container_id}",
            params={
                "fields": "status_code",
                "access_token": self.context.access_token,
            },
        )
        status = payload.get("status_code")
        if status == "FINISHED":
            return True
        if status in {"ERROR", "EXPIRED"}:
            raise PublishingError("instagram_container_processing_failed")
        if status in {"IN_PROGRESS", "PUBLISHED"}:
            return status == "PUBLISHED"
        raise PublishingError("provider_response_invalid")

    async def _all_containers_finished(
        self,
        client: httpx.AsyncClient,
        container_ids: list[str],
    ) -> bool:
        states = await asyncio.gather(
            *(self._container_finished(client, container_id) for container_id in container_ids)
        )
        return all(states)

    async def _publish_container(
        self,
        client: httpx.AsyncClient,
        container_id: str,
    ) -> PublishingOutcome:
        _, payload = await request_json(
            client,
            "POST",
            f"{self.graph_url}/{self.context.account.external_account_id}/media_publish",
            params={
                "creation_id": container_id,
                "access_token": self.context.access_token,
            },
            ambiguous_on_timeout=True,
        )
        media_id = payload.get("id")
        if not isinstance(media_id, str) or not media_id:
            raise PublishingError("provider_response_invalid", ambiguous=True)
        return PublishingOutcome(
            status="PUBLISHED",
            external_post_id=media_id,
            external_post_url=f"https://www.instagram.com/p/{media_id}/",
            provider_processing_id=container_id,
            log_message=(
                "Instagram confirmed the media post"
                if not payload.get("config_issue")
                else "Instagram published the post with a provider-reported configuration issue"
            ),
        )
