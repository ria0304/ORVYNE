"""Worker-visible durable-queue metrics."""

from __future__ import annotations

from app import job_worker, metrics


def test_run_once_records_the_pending_job_gauge(db_session):
    job_worker.submit_job(db_session, job_type="no_op", payload={})
    db_session.commit()

    worker = job_worker.JobWorker("metrics-worker")
    assert worker.run_once() is True

    assert metrics.METRICS.get_gauge("orvyne_job_queue_pending") == 1
