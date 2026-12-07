from typing import Any

import httpx
import json


class TelegramApiError(RuntimeError):
    def __init__(self, message: str, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


class TelegramClient:
    def __init__(self, token: str, timeout_seconds: float = 15.0) -> None:
        self.token = token
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout_seconds

    async def _call(self, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/{method}", json=payload or {})
                response.raise_for_status()
                try:
                    data = response.json()
                except json.JSONDecodeError as exc:
                    raise TelegramApiError("Telegram API returned invalid JSON") from exc
        except httpx.TimeoutException as exc:
            raise TelegramApiError("Telegram API timed out") from exc
        except httpx.HTTPError as exc:
            raise TelegramApiError("Telegram API network request failed") from exc
        if not isinstance(data, dict):
            raise TelegramApiError("Telegram API returned an invalid response")
        if not data.get("ok"):
            description = str(data.get("description") or "Telegram API rejected the request")
            permanent = response.status_code in (400, 401, 403)
            raise TelegramApiError(description, permanent=permanent)
        return data

    async def get_me(self) -> dict[str, Any]:
        data = await self._call("getMe")
        return data["result"]

    async def get_chat(self, chat_id: int | str) -> dict[str, Any]:
        data = await self._call("getChat", {"chat_id": chat_id})
        return data["result"]

    async def set_webhook(
        self,
        webhook_url: str,
        secret_token: str,
    ) -> dict[str, Any]:
        data = await self._call(
            "setWebhook",
            {
                "url": webhook_url,
                "secret_token": secret_token,
                "allowed_updates": [
                    "message",
                    "edited_message",
                    "channel_post",
                    "edited_channel_post",
                ],
            },
        )
        return data["result"]

    async def delete_webhook(self) -> dict[str, Any]:
        data = await self._call("deleteWebhook", {"drop_pending_updates": False})
        return data["result"]

    async def get_webhook_info(self) -> dict[str, Any]:
        data = await self._call("getWebhookInfo")
        return data["result"]

    async def get_file(self, file_id: str) -> dict[str, Any]:
        data = await self._call("getFile", {"file_id": file_id})
        return data["result"]

    async def download_file(self, file_path: str) -> tuple[bytes, int]:
        url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
                response = await client.get(url)
                response.raise_for_status()
                return response.content, len(response.content)
        except httpx.TimeoutException as exc:
            raise TelegramApiError("Telegram file download timed out") from exc
        except httpx.HTTPError as exc:
            raise TelegramApiError("Telegram file download failed") from exc
