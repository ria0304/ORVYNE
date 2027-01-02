"""Admin dead-letter operations: inspect and requeue stranded jobs."""

from __future__ import annotations

import uuid

from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_dead_letter_listing_and_retry_are_admin_only(monkeypatch):
    client = TestClient(app)
    headers = _headers("dl-admin")
    job_id = f"dead-{uuid.uuid4().hex[:8]}"
    assert client.get("/api/admin/jobs/dead-letters", headers=headers).status_code == 403

    db = database.get_db_session()
    try:
        db.execute(database.JOBS_TABLE.insert().values(
            job_id=job_id, status="dead_letter", retry_count=3, max_retries=3,
            job_type="world_day_tick", payload={}, idempotency_key=f"dl:{job_id}",
            error_info={"error": "boom"},
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(config, "ADMIN_USER_IDS", "dl-admin", raising=False)
    listed = client.get("/api/admin/jobs/dead-letters", headers=headers)
    assert listed.status_code == 200, listed.text
    assert job_id in {row["job_id"] for row in listed.json()["dead_letters"]}

    retried = client.post(f"/api/admin/jobs/dead-letters/{job_id}/retry", headers=headers)
    assert retried.status_code == 200, retried.text
    db = database.get_db_session()
    try:
        row = db.execute(
            database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_id == job_id)
        ).mappings().one()
        assert row["status"] == "pending"
        assert int(row["retry_count"] or 0) == 0
        assert row["error_info"] is None
    finally:
        db.close()

    missing = client.post("/api/admin/jobs/dead-letters/not-a-job/retry", headers=headers)
    assert missing.status_code == 404
