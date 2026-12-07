from app.workers.celery_app import ping


def test_foundation_task() -> None:
    assert ping.run() == {"status": "ok"}
