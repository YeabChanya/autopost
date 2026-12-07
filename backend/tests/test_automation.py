from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.main import app
from app.models.social import SocialPlatformName
from app.schemas.automation import (
    AutomationConditions,
    AutomationDestinationInput,
    AutomationRuleCreate,
)
from app.services.automation.service import (
    AutomationService,
    AutomationValidationError,
    caption_for_destination,
    condition_matches,
    destination_eligibility,
    hashtags_for_destination,
    normalize_hashtags,
    platform_content_types,
    render_destination_content,
)


class FakeResult:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def scalars(self):
        return self

    def all(self) -> list:
        return self.rows


class FakeSession:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    async def execute(self, statement):
        return FakeResult(self.rows)


def test_conditions_match_selected_content_source_and_text() -> None:
    source_id = uuid4()
    conditions = AutomationConditions(
        content_types=["PHOTO", "ALBUM"],
        source_ids=[source_id],
        text_contains="launch",
    )

    matched, checks = condition_matches(
        conditions.model_dump(mode="json"),
        "ALBUM",
        source_id,
        "Product launch",
    )
    assert matched
    assert all(checks.values())

    matched, checks = condition_matches(
        conditions.model_dump(mode="json"),
        "VIDEO",
        source_id,
        "Product launch",
    )
    assert not matched
    assert not checks["content_type"]


def test_hashtags_normalize_deduplicate_and_remove() -> None:
    assert normalize_hashtags(["#Launch", "launch", " #New ", "###"]) == [
        "#Launch",
        "#New",
    ]

    destination = SimpleNamespace(
        hashtags=["#REMOVE"],
        hashtag_mode="REMOVE",
    )
    assert hashtags_for_destination(destination, "News #Keep #Remove #KEEP") == [
        "#Keep"
    ]

    append_destination = SimpleNamespace(
        caption_mode="ORIGINAL",
        caption_template=None,
        caption_prefix=None,
        caption_suffix=None,
        hashtags=["#Keep", "#New"],
        hashtag_mode="APPEND",
    )
    caption, hashtags = render_destination_content(
        append_destination,
        "News #Keep",
        "Channel",
        "2026-12-06T00:00:00+00:00",
    )
    assert caption == "News\n#Keep #New"
    assert hashtags == ["#Keep", "#New"]


def test_template_substitution_uses_only_named_placeholders() -> None:
    destination = SimpleNamespace(
        caption_mode="TEMPLATE",
        caption_template="{channel_name}: {original_caption} {hashtags}",
        caption_prefix=None,
        caption_suffix=None,
    )
    caption = caption_for_destination(
        destination,
        "Hello",
        "Source Channel",
        "2026-12-06T00:00:00+00:00",
        ["#News"],
    )
    assert caption == "Source Channel: Hello #News"

    with pytest.raises(ValidationError):
        AutomationRuleCreate(
            name="Invalid template",
            conditions={"content_types": ["TEXT"]},
            destinations=[
                AutomationDestinationInput(
                    social_account_id=uuid4(),
                    caption_mode="TEMPLATE",
                    caption_template="{__import__}",
                )
            ],
        )


def test_destination_requires_platform_publish_scope() -> None:
    account = SimpleNamespace(
        platform=SocialPlatformName.FACEBOOK,
        is_active=True,
        connection_status="CONNECTED",
        scopes=["pages_show_list", "pages_read_engagement"],
    )
    eligible, missing, reason = destination_eligibility(account, "PHOTO")
    assert not eligible
    assert missing == ["pages_manage_posts"]
    assert reason == "publish_permission_missing"

    account.scopes.append("pages_manage_posts")
    eligible, missing, reason = destination_eligibility(account, "PHOTO")
    assert eligible
    assert not missing
    assert reason is None


def test_unsupported_content_type_is_not_reported_as_eligible() -> None:
    account = SimpleNamespace(
        platform=SocialPlatformName.YOUTUBE,
        is_active=True,
        connection_status="CONNECTED",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    eligible, missing, reason = destination_eligibility(account, "PHOTO")
    assert not eligible
    assert not missing
    assert reason == "content_type_unsupported"


def test_tiktok_photo_albums_are_supported_destinations() -> None:
    assert {"PHOTO", "ALBUM", "VIDEO"}.issubset(
        set(platform_content_types()["TIKTOK"])
    )


def test_automation_api_requires_authentication() -> None:
    response = TestClient(app).get("/api/v1/automation/rules")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_destination_account_ownership_is_enforced() -> None:
    account_id = uuid4()
    payload = AutomationDestinationInput(social_account_id=account_id)
    service = AutomationService(FakeSession([]))  # type: ignore[arg-type]

    with pytest.raises(AutomationValidationError) as error:
        await service._validate_owned_accounts(uuid4(), [payload])
    assert error.value.category == "destination_account_not_found"
