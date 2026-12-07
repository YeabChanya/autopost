from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.core.permissions import require_roles
from app.models.auth import RoleName, User
from app.models.automation import AutomationExecution, AutomationRule
from app.models.social import SocialAccount
from app.models.telegram import TelegramSource
from app.schemas.automation import (
    AutomationDryRunRequest,
    AutomationDryRunResponse,
    AutomationExecutionPage,
    AutomationExecutionResponse,
    AutomationOptionsResponse,
    AutomationRuleCreate,
    AutomationRulePage,
    AutomationRuleResponse,
    AutomationRuleToggle,
    AutomationRuleUpdate,
)
from app.services.automation.service import (
    PLATFORM_CONTENT_TYPES,
    REQUIRED_PUBLISH_PERMISSIONS,
    AutomationService,
    AutomationValidationError,
)

router = APIRouter(prefix="/automation", tags=["automation"])
EDITOR_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN, RoleName.EDITOR)


def _raise_api_error(exc: AutomationValidationError) -> None:
    if exc.category in {"rule_not_found", "telegram_post_not_found"}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    if exc.category == "destination_account_not_found":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


def _destination_response(rule: AutomationRule, destination) -> dict:
    account: SocialAccount = destination.social_account
    scopes = {scope.casefold() for scope in (account.scopes or [])}
    content_types = set(rule.conditions.get("content_types", []))
    platform = account.platform.value
    supported = content_types.intersection(PLATFORM_CONTENT_TYPES.get(platform, set()))
    required = {
        scope
        for content_type in supported
        for scope in REQUIRED_PUBLISH_PERMISSIONS.get(platform, {}).get(content_type, [])
    }
    missing = sorted(scope for scope in required if scope.casefold() not in scopes)
    return {
        "id": destination.id,
        "social_account_id": account.id,
        "platform": account.platform,
        "account_name": account.account_name,
        "username": account.username,
        "connection_status": account.connection_status,
        "is_active": account.is_active,
        "is_enabled": destination.is_enabled,
        "has_publish_permission": bool(supported) and not missing,
        "missing_permissions": missing,
        "caption_mode": destination.caption_mode,
        "caption_template": destination.caption_template,
        "caption_prefix": destination.caption_prefix,
        "caption_suffix": destination.caption_suffix,
        "hashtags": destination.hashtags,
        "hashtag_mode": destination.hashtag_mode,
    }


def _rule_response(
    rule: AutomationRule,
    execution: AutomationExecution | None = None,
) -> AutomationRuleResponse:
    return AutomationRuleResponse(
        id=rule.id,
        name=rule.name,
        description=rule.description,
        trigger_type=rule.trigger_type,
        conditions=rule.conditions,
        priority=rule.priority,
        publishing_delay_seconds=rule.publishing_delay_seconds,
        automatic_publishing=rule.automatic_publishing,
        is_active=rule.is_active,
        destinations=[
            _destination_response(rule, destination)
            for destination in rule.destinations
        ],
        last_execution_at=execution.created_at if execution else None,
        last_execution_status=execution.status if execution else None,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _execution_response(execution: AutomationExecution) -> AutomationExecutionResponse:
    return AutomationExecutionResponse(
        id=execution.id,
        automation_rule_id=execution.automation_rule_id,
        rule_name=execution.automation_rule.name,
        source_message_id=execution.source_message_id,
        source_post_key=execution.source_post_key,
        status=execution.status,
        matched_conditions=execution.matched_conditions,
        result=execution.result,
        error_message=execution.error_message,
        started_at=execution.started_at,
        completed_at=execution.completed_at,
        created_at=execution.created_at,
    )


@router.get("/options", response_model=AutomationOptionsResponse)
async def get_options(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationOptionsResponse:
    source_result = await session.execute(
        select(TelegramSource)
        .where(TelegramSource.user_id == current_user.id)
        .order_by(TelegramSource.title.asc())
    )
    return AutomationOptionsResponse(
        content_types=["TEXT", "PHOTO", "ALBUM", "VIDEO", "DOCUMENT"],
        trigger_types=["NEW_TELEGRAM_POST"],
        caption_modes=["ORIGINAL", "CUSTOM", "PREFIX_SUFFIX", "TEMPLATE"],
        hashtag_modes=["APPEND", "REPLACE", "REMOVE"],
        platform_content_types={
            platform: sorted(content_types)
            for platform, content_types in PLATFORM_CONTENT_TYPES.items()
        },
        required_publish_permissions=REQUIRED_PUBLISH_PERMISSIONS,
        sources=[
            {
                "id": source.id,
                "title": source.title,
                "is_active": source.is_active,
                "connection_status": source.connection_status,
            }
            for source in source_result.scalars().all()
        ],
    )


@router.get("/rules", response_model=AutomationRulePage)
async def list_rules(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    is_active: bool | None = None,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationRulePage:
    service = AutomationService(session)
    rules, total, latest = await service.list_rules(
        current_user.id,
        limit,
        offset,
        is_active,
    )
    return AutomationRulePage(
        items=[_rule_response(rule, latest.get(rule.id)) for rule in rules],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/rules",
    response_model=AutomationRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_rule(
    payload: AutomationRuleCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).create_rule(current_user.id, payload)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.get("/rules/{rule_id}", response_model=AutomationRuleResponse)
async def get_rule(
    rule_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).get_rule(current_user.id, rule_id)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.put("/rules/{rule_id}", response_model=AutomationRuleResponse)
async def replace_rule(
    rule_id: UUID,
    payload: AutomationRuleCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).update_rule(
            current_user.id,
            rule_id,
            AutomationRuleUpdate.model_validate(payload.model_dump()),
        )
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.patch("/rules/{rule_id}", response_model=AutomationRuleResponse)
async def update_rule(
    rule_id: UUID,
    payload: AutomationRuleUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).update_rule(current_user.id, rule_id, payload)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> Response:
    try:
        await AutomationService(session).delete_rule(current_user.id, rule_id)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/rules/{rule_id}/toggle", response_model=AutomationRuleResponse)
async def toggle_rule(
    rule_id: UUID,
    payload: AutomationRuleToggle,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).set_active(
            current_user.id,
            rule_id,
            payload.is_active,
        )
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.post(
    "/rules/{rule_id}/duplicate",
    response_model=AutomationRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def duplicate_rule(
    rule_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> AutomationRuleResponse:
    try:
        rule = await AutomationService(session).duplicate_rule(current_user.id, rule_id)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return _rule_response(rule)


@router.post("/test", response_model=AutomationDryRunResponse)
async def dry_run_all_rules(
    payload: AutomationDryRunRequest,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationDryRunResponse:
    try:
        result = await AutomationService(session).dry_run(
            current_user.id,
            payload.source_message_id,
        )
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return AutomationDryRunResponse.model_validate(result)


@router.post("/rules/{rule_id}/test", response_model=AutomationDryRunResponse)
async def dry_run_rule(
    rule_id: UUID,
    payload: AutomationDryRunRequest,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationDryRunResponse:
    try:
        result = await AutomationService(session).dry_run(
            current_user.id,
            payload.source_message_id,
            rule_id,
        )
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    return AutomationDryRunResponse.model_validate(result)


@router.get("/rules/{rule_id}/executions", response_model=AutomationExecutionPage)
async def list_rule_executions(
    rule_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationExecutionPage:
    service = AutomationService(session)
    try:
        await service.get_rule(current_user.id, rule_id)
    except AutomationValidationError as exc:
        _raise_api_error(exc)
    items, total = await service.list_executions(
        current_user.id,
        limit,
        offset,
        rule_id=rule_id,
    )
    return AutomationExecutionPage(
        items=[_execution_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/executions", response_model=AutomationExecutionPage)
async def list_executions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    rule_id: UUID | None = None,
    status_filter: str | None = Query(default=None, max_length=32),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AutomationExecutionPage:
    service = AutomationService(session)
    if rule_id:
        try:
            await service.get_rule(current_user.id, rule_id)
        except AutomationValidationError as exc:
            _raise_api_error(exc)
    items, total = await service.list_executions(
        current_user.id,
        limit,
        offset,
        rule_id=rule_id,
        status_filter=status_filter,
    )
    return AutomationExecutionPage(
        items=[_execution_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
