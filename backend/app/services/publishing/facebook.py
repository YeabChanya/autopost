import json
from pathlib import Path
from typing import Any

import httpx

from app.core.encryption import decrypt_social_secret
from app.services.publishing.base import BaseSocialPublisher, request_json
from app.services.publishing.streaming import file_chunks
from app.services.publishing.types import PublishingError, PublishingOutcome


class FacebookPublisher(BaseSocialPublisher):
    platform = "FACEBOOK"
    supported_content_types = frozenset({"TEXT", "PHOTO", "ALBUM", "VIDEO"})
    required_scopes = frozenset(
        {"pages_show_list", "pages_read_engagement", "pages_manage_posts"}
    )

    @property
    def graph_url(self) -> str:
        version = self.context.settings.facebook_graph_api_version
        return f"https://graph.facebook.com/{version}"

    async def upload_media(self, client: httpx.AsyncClient) -> dict[str, Any]:
        self.validate_content()
        content_type = self.context.job.content_payload["content_type"]
        if content_type == "TEXT":
            if self.context.media:
                raise PublishingError("text_job_contains_media")
            return {"kind": "text"}

        if content_type in {"PHOTO", "ALBUM"}:
            maximum = 1 if content_type == "PHOTO" else 10
            self.validate_media_count(1, maximum)
            photo_ids: list[str] = []
            for asset in self.context.media:
                if asset.media_type != "PHOTO" or asset.mime_type not in {
                    "image/jpeg",
                    "image/png",
                }:
                    raise PublishingError("facebook_image_format_unsupported", unsupported=True)
                if asset.size > 10 * 1024 * 1024:
                    raise PublishingError("facebook_image_size_exceeded", unsupported=True)
                with asset.path.open("rb") as image_file:
                    _, payload = await request_json(
                        client,
                        "POST",
                        f"{self.graph_url}/{self.context.account.external_account_id}/photos",
                        params={"access_token": self.context.access_token},
                        data={"published": "false"},
                        files={
                            "source": (
                                Path(asset.object_key).name,
                                image_file,
                                asset.mime_type,
                            )
                        },
                    )
                photo_id = payload.get("id")
                if not isinstance(photo_id, str) or not photo_id:
                    raise PublishingError("provider_response_invalid")
                photo_ids.append(photo_id)
            return {"kind": "photos", "photo_ids": photo_ids}

        self.validate_media_count(1, 1)
        asset = self.context.media[0]
        if asset.media_type != "VIDEO" or asset.mime_type != "video/mp4":
            raise PublishingError("facebook_video_format_unsupported", unsupported=True)
        if asset.size > self.context.settings.telegram_media_max_bytes:
            raise PublishingError("facebook_video_size_exceeded", unsupported=True)
        user_token_encrypted = self.context.account.encrypted_refresh_token
        if not user_token_encrypted:
            raise PublishingError("facebook_user_token_missing")
        user_token = decrypt_social_secret(user_token_encrypted)
        app_id = self.context.settings.facebook_app_id
        if not app_id:
            raise PublishingError("facebook_app_not_configured")
        _, init_payload = await request_json(
            client,
            "POST",
            f"{self.graph_url}/{app_id}/uploads",
            params={
                "file_name": Path(asset.object_key).name,
                "file_length": str(asset.size),
                "file_type": asset.mime_type,
                "access_token": user_token,
            },
        )
        upload_id = init_payload.get("id")
        if not isinstance(upload_id, str) or not upload_id.startswith("upload:"):
            raise PublishingError("provider_response_invalid")
        _, upload_payload = await request_json(
            client,
            "POST",
            f"{self.graph_url}/{upload_id}",
            headers={
                "Authorization": f"OAuth {user_token}",
                "file_offset": "0",
                "Content-Length": str(asset.size),
            },
            content=file_chunks(asset.path, length=asset.size),
        )
        handle = upload_payload.get("h")
        if not isinstance(handle, str) or not handle:
            raise PublishingError("provider_response_invalid")
        return {"kind": "video", "video_handle": handle}

    async def publish_post(self, client: httpx.AsyncClient) -> PublishingOutcome:
        self.validate_account()
        self.validate_content()
        caption = str(self.context.job.content_payload.get("caption") or "")
        upload = await self.upload_media(client)
        if upload["kind"] == "video":
            if len(caption) > 10_000:
                raise PublishingError("caption_too_long", unsupported=True)
            _, payload = await request_json(
                client,
                "POST",
                f"https://graph-video.facebook.com/"
                f"{self.context.settings.facebook_graph_api_version}/"
                f"{self.context.account.external_account_id}/videos",
                params={"access_token": self.context.access_token},
                data={
                    "description": caption,
                    "fbuploader_video_file_chunk": upload["video_handle"],
                },
                ambiguous_on_timeout=True,
            )
        elif upload["kind"] == "photos":
            form: dict[str, str] = {"message": caption}
            for index, photo_id in enumerate(upload["photo_ids"]):
                form[f"attached_media[{index}]"] = json.dumps(
                    {"media_fbid": photo_id},
                    separators=(",", ":"),
                )
            _, payload = await request_json(
                client,
                "POST",
                f"{self.graph_url}/{self.context.account.external_account_id}/feed",
                params={"access_token": self.context.access_token},
                data=form,
                ambiguous_on_timeout=True,
            )
        else:
            if not caption.strip():
                raise PublishingError("facebook_text_caption_required", unsupported=True)
            _, payload = await request_json(
                client,
                "POST",
                f"{self.graph_url}/{self.context.account.external_account_id}/feed",
                params={"access_token": self.context.access_token},
                data={"message": caption},
                ambiguous_on_timeout=True,
            )

        post_id = payload.get("id")
        if not isinstance(post_id, str) or not post_id:
            raise PublishingError("provider_response_invalid", ambiguous=True)
        return PublishingOutcome(
            status="PUBLISHED",
            external_post_id=post_id,
            external_post_url=f"https://www.facebook.com/{post_id}",
            log_message="Facebook confirmed the Page post",
        )

    async def get_publish_status(
        self,
        client: httpx.AsyncClient,
        processing_id: str,
        processing_data: dict[str, Any],
    ) -> PublishingOutcome:
        raise PublishingError("facebook_status_lookup_not_supported", unsupported=True)

    async def delete_post(self, client: httpx.AsyncClient, external_post_id: str) -> bool:
        self.validate_account()
        if not external_post_id:
            raise PublishingError("external_post_id_required")
        _, payload = await request_json(
            client,
            "DELETE",
            f"{self.graph_url}/{external_post_id}",
            params={"access_token": self.context.access_token},
            ambiguous_on_timeout=True,
        )
        if payload.get("success") is not True:
            raise PublishingError("facebook_delete_response_invalid", ambiguous=True)
        return True
