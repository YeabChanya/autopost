from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.core.permissions import require_roles
from app.models.auth import RoleName, User
from app.models.automation import PublishingJob
from app.schemas.publishing import (
    PublishingJobDetailResponse,
    PublishingJobPage,
    PublishingJobResponse,
    TikTokApprovalRequest,
    TikTokOptionsResponse,
)
from app.services.publishing.service import PublishingService, PublishingServiceError

router = APIRouter(prefix="/publishing/jobs", tags=["publishing"])
JOB_STATUSES = {
    "PENDING",
    "SCHEDULED",
    "AWAITING_APPROVAL",
    "PROCESSING",
    "UPLOADING",
    "PUBLISHED",
    "FAILED",
    "RETRYING",
    "CANCELLED",
    "UNSUPPORTED",
    "UNKNOWN",
}
PLATFORMS = {"FACEBOOK", "INSTAGRAM", "TIKTOK", "YOUTUBE"}
EDITOR_ROLES = (RoleName.SUPER_ADMIN, RoleName.ADMIN, RoleName.EDITOR)


def _raise_api_error(exc: PublishingServiceError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail=exc.category,
    ) from exc


def _job_response(job: PublishingJob, account_name: str) -> PublishingJobResponse:
    payload = job.content_payload or {}
    return PublishingJobResponse(
        id=job.id,
        source_post_key=job.source_post_key,
        platform=job.platform,
        social_account_id=job.social_account_id,
        account_name=account_name,
        content_type=str(payload.get("content_type") or ""),
        caption=str(payload.get("caption") or ""),
        status=job.status,
        scheduled_at=job.scheduled_at,
        retry_count=job.retry_count,
        attempt_count=job.attempt_count,
        error_code=job.error_code,
        error_message=job.error_message,
        external_post_id=job.external_post_id,
        external_post_url=job.external_post_url,
        started_at=job.started_at,
        published_at=job.published_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("", response_model=PublishingJobPage)
async def list_publishing_jobs(
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    platform: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PublishingJobPage:
    if status_filter and status_filter.upper() not in JOB_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid publishing status")
    if platform and platform.upper() not in PLATFORMS:
        raise HTTPException(status_code=422, detail="Invalid publishing platform")
    rows, total = await PublishingService(session).list_jobs(
        current_user.id,
        status_filter=status_filter.upper() if status_filter else None,
        platform=platform.upper() if platform else None,
        limit=limit,
        offset=offset,
    )
    return PublishingJobPage(
        items=[_job_response(job, account_name) for job, account_name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=PublishingJobDetailResponse)
async def get_publishing_job(
    job_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PublishingJobDetailResponse:
    try:
        row = await PublishingService(session).get_job(current_user.id, job_id)
        if row is None:
            raise PublishingServiceError("publishing_job_not_found", status_code=404)
        job, account_name = row
        response = _job_response(job, account_name)
        return PublishingJobDetailResponse(
            **response.model_dump(),
            logs=job.logs,
        )
    except PublishingServiceError as exc:
        _raise_api_error(exc)


@router.post("/{job_id}/retry", response_model=PublishingJobResponse)
async def retry_publishing_job(
    job_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> PublishingJobResponse:
    try:
        service = PublishingService(session)
        job = await service.retry_job(current_user.id, job_id)
        return _job_response(job, await service.account_name_for_job(job))
    except PublishingServiceError as exc:
        _raise_api_error(exc)


@router.post("/{job_id}/cancel", response_model=PublishingJobResponse)
async def cancel_publishing_job(
    job_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> PublishingJobResponse:
    try:
        service = PublishingService(session)
        job = await service.cancel_job(current_user.id, job_id)
        return _job_response(job, await service.account_name_for_job(job))
    except PublishingServiceError as exc:
        _raise_api_error(exc)


@router.get("/{job_id}/tiktok-options", response_model=TikTokOptionsResponse)
async def get_tiktok_publishing_options(
    job_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TikTokOptionsResponse:
    try:
        creator = await PublishingService(session).tiktok_options(current_user.id, job_id)
        return TikTokOptionsResponse(
            privacy_level_options=creator["privacy_level_options"],
            max_video_post_duration_sec=creator.get("max_video_post_duration_sec"),
            comment_disabled=creator.get("comment_disabled"),
            duet_disabled=creator.get("duet_disabled"),
            stitch_disabled=creator.get("stitch_disabled"),
        )
    except PublishingServiceError as exc:
        _raise_api_error(exc)


@router.post(
    "/{job_id}/tiktok-approval",
    response_model=PublishingJobResponse,
    status_code=status.HTTP_200_OK,
)
async def approve_tiktok_publishing(
    job_id: UUID,
    approval: TikTokApprovalRequest,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(*EDITOR_ROLES)),
) -> PublishingJobResponse:
    try:
        service = PublishingService(session)
        job = await service.approve_tiktok(current_user.id, job_id, approval)
        return _job_response(job, await service.account_name_for_job(job))
    except PublishingServiceError as exc:
        _raise_api_error(exc)

