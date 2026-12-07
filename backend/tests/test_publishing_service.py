from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services.publishing.service import PublishingService
from app.services.publishing.types import PublishingError, PublishingOutcome


class FakeResult:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def scalars(self):
        return self

    def all(self) -> list:
        return self.rows


class FakeSession:
    def __init__(self, scalar_results: list | None = None, rows: list | None = None):
        self.scalar_results = list(scalar_results or [])
        self.rows = list(rows or [])
        self.added = []
        self.executed = []
        self.commits = 0

    async def scalar(self, _statement):
        return self.scalar_results.pop(0)

    async def execute(self, statement):
        self.executed.append(statement)
        return FakeResult(self.rows)

    def add(self, item) -> None:
        self.added.append(item)

    async def commit(self) -> None:
        self.commits += 1


def _job(**overrides):
    values = {
        "id": uuid4(),
        "user_id": uuid4(),
        "idempotency_key": "idempotency-key",
        "status": "PENDING",
        "scheduled_at": datetime.now(timezone.utc) - timedelta(seconds=1),
        "attempt_count": 0,
        "retry_count": 0,
        "claim_expires_at": None,
        "started_at": None,
        "error_code": None,
        "error_message": None,
        "platform": "FACEBOOK",
        "provider_processing_data": {},
        "provider_processing_id": None,
        "external_post_id": None,
        "external_post_url": None,
        "published_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.asyncio
async def test_outbox_event_claims_job_before_starting_external_work() -> None:
    job = _job()
    event = SimpleNamespace(
        id=uuid4(),
        event_type="PUBLISHING_JOB_READY",
        publishing_job_id=job.id,
        processed_at=None,
        last_error="previous dispatch error",
    )
    session = FakeSession([event, job])
    service = PublishingService(session)  # type: ignore[arg-type]
    service._run_claimed_job = AsyncMock()

    result = await service.process_outbox_event(event.id)

    assert result == {"status": "processed"}
    assert event.processed_at is not None
    assert event.last_error is None
    assert job.status == "UPLOADING"
    assert job.attempt_count == 1
    assert job.claim_expires_at > datetime.now(timezone.utc)
    service._run_claimed_job.assert_awaited_once_with(job.id, is_poll=False)


@pytest.mark.asyncio
async def test_ambiguous_provider_outcome_becomes_unknown_without_retry() -> None:
    job = _job(status="UPLOADING")
    session = FakeSession()
    service = PublishingService(session)  # type: ignore[arg-type]

    await service._apply_error(
        job,
        PublishingError("provider_result_ambiguous", ambiguous=True),
        is_poll=False,
    )

    assert job.status == "UNKNOWN"
    assert job.error_code == "provider_result_ambiguous"
    assert session.executed == []
    assert any(log.status == "UNKNOWN" for log in session.added)


@pytest.mark.asyncio
async def test_expired_upload_claim_is_not_replayed() -> None:
    job = _job(
        status="UPLOADING",
        claim_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    service = PublishingService(FakeSession(rows=[job]))  # type: ignore[arg-type]

    result = await service.recover_expired_claims()

    assert result == {"recovered": 0, "unknown": 1}
    assert job.status == "UNKNOWN"
    assert job.claim_expires_at is None


@pytest.mark.asyncio
async def test_processing_status_polls_keep_a_bounded_attempt_counter() -> None:
    job = _job(
        status="PROCESSING",
        provider_processing_data={"stage": "provider", "_poll_attempts": 2},
        provider_processing_id="provider-123",
    )
    session = FakeSession()
    service = PublishingService(session)  # type: ignore[arg-type]

    await service._apply_outcome(
        job,
        PublishingOutcome(
            status="PROCESSING",
            provider_processing_id="provider-123",
            provider_processing_data={"stage": "provider"},
        ),
        is_poll=True,
    )

    assert job.status == "PROCESSING"
    assert job.provider_processing_data["_poll_attempts"] == 3
    assert len(session.executed) == 1
