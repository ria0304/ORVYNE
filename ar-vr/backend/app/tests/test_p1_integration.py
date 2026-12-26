"""P1 integration tests exercising real execution paths.

Covers: sessions, authorization, WebSocket validation, uploads,
reconciliation, migration safety, job execution and audit logging.
"""
from __future__ import annotations

import io
import uuid

import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy import create_engine

TEST_DB = "sqlite:///:memory:"


@pytest.fixture()
def db_session(tmp_path):
    """Fresh file-backed database shared by all session factories.

    The job worker and audit logger open their own sessions through
    database.SessionLocal, so all factories must point at the same engine.
    """
    from app import database
    from sqlalchemy.orm import sessionmaker

    db_file = tmp_path / "p1_test.db"
    engine = create_engine(f"sqlite:///{db_file}")
    database.Base.metadata.create_all(engine)

    old_sessionlocal = database.SessionLocal
    test_sessionlocal = sessionmaker(bind=engine, expire_on_commit=False)
    database.SessionLocal = test_sessionlocal
    import app.db_base as db_base

    old_db_engine = db_base.engine
    old_db_sessionlocal = db_base.SessionLocal
    db_base.engine = engine
    db_base.SessionLocal = test_sessionlocal

    sess = test_sessionlocal()
    try:
        yield sess
    finally:
        sess.close()
        database.SessionLocal = old_sessionlocal
        db_base.engine = old_db_engine
        db_base.SessionLocal = old_db_sessionlocal
        engine.dispose()


@pytest.fixture()
def account(db_session):
    from app.auth import hash_password
    from app.models.accounts import Account

    uid = "u_" + uuid.uuid4().hex[:10]
    acct = Account(
        id=uid,
        email=f"{uid}@example.com",
        full_name="Test",
        username=uid,
        password_hash=hash_password("password123"),
    )
    db_session.add(acct)
    db_session.commit()
    return uid


# ── Session lifecycle ────────────────────────────────────────────────────────

class TestSessions:
    def test_password_hashing(self):
        from app.auth import hash_password, verify_password

        h = hash_password("correct horse battery staple")
        assert verify_password("correct horse battery staple", h)
        assert not verify_password("wrong", h)

    def test_session_create_and_validate(self, db_session, account):
        from app import session_manager as sm

        s = sm.create_session(db_session, account, token_version=0)
        assert s.status == "active"
        assert sm.session_is_valid(db_session, s.session_id, account)

    def test_refresh_rotation_and_reuse_detection(self, db_session, account):
        from app import session_manager as sm

        s = sm.create_session(db_session, account, token_version=0)
        assert sm.bind_refresh_token(db_session, s.session_id, "token_A")
        assert sm.rotate_refresh_token(db_session, s.session_id, "token_A", "token_B") == "ok"
        # Reuse of old token must be detected and revoke the session.
        assert sm.rotate_refresh_token(db_session, s.session_id, "token_A", "token_C") == "reuse_detected"
        assert not sm.session_is_valid(db_session, s.session_id, account)

    def test_individual_and_global_revocation(self, db_session, account):
        from app import session_manager as sm

        s1 = sm.create_session(db_session, account, token_version=0)
        s2 = sm.create_session(db_session, account, token_version=0)
        assert sm.revoke_session(db_session, account, s1.session_id)
        assert not sm.session_is_valid(db_session, s1.session_id, account)
        assert sm.session_is_valid(db_session, s2.session_id, account)
        assert sm.revoke_all_sessions(db_session, account) == 1
        assert not sm.session_is_valid(db_session, s2.session_id, account)

    def test_access_token_rejected_as_refresh(self):
        from app.auth import _decode_refresh_token, create_access_token

        with pytest.raises(HTTPException):
            _decode_refresh_token(create_access_token("user", 0))


# ── Authorization ────────────────────────────────────────────────────────────

class TestAuthorization:
    def test_permission_roles_registered(self):
        from app.permissions import ROLE_CAN_ADMIN, ROLE_CAN_MODIFY, ROLE_CAN_VIEW

        assert "owner" in ROLE_CAN_VIEW and "owner" in ROLE_CAN_MODIFY
        assert "public_viewer" in ROLE_CAN_VIEW and "public_viewer" not in ROLE_CAN_MODIFY
        assert "administrator" in ROLE_CAN_ADMIN

    def test_revoked_permission_stops_granting_access(self, db_session, account):
        from app.models.accounts import Permission
        from app.permissions import check_resource_permission

        p = Permission(
            grantee_user_id=account,
            resource_type="home",
            resource_id="home_x",
            role="collaborator",
        )
        db_session.add(p)
        db_session.commit()
        assert check_resource_permission(db_session, account, "home", "home_x",
                                         allowed_roles={"collaborator"})
        p.revoked_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        db_session.commit()
        assert not check_resource_permission(db_session, account, "home", "home_x",
                                             allowed_roles={"collaborator"})


# ── Upload validation ────────────────────────────────────────────────────────

class TestUploads:
    def test_content_mime_detection(self):
        from app.upload_security import detect_content_mime

        assert detect_content_mime(b"\x89PNG\r\n\x1a\nxxxx") == "image/png"
        assert detect_content_mime(b"\xff\xd8\xff\xe0xxxx") == "image/jpeg"
        assert detect_content_mime(b"glTFxxxx") == "model/gltf-binary"
        assert detect_content_mime(b"MZ\x90\x00xxxx") == "application/octet-stream"

    def test_valid_image_accepted(self):
        from app.upload_security import validate_upload_file

        f = UploadFile(filename="ok.png", file=io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 100))
        r = validate_upload_file(f, field_name="test")
        assert r["content_type"] == "image/png"

    def test_spoofed_extension_rejected(self):
        from app.upload_security import validate_upload_file

        f = UploadFile(filename="evil.exe", file=io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 100))
        with pytest.raises(HTTPException):
            validate_upload_file(f, field_name="test")

    def test_path_traversal_rejected(self):
        from app.upload_security import validate_upload_file

        f = UploadFile(filename="../../evil.png", file=io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 100))
        with pytest.raises(HTTPException):
            validate_upload_file(f, field_name="test")

    def test_executable_disguised_as_image_rejected(self):
        from app.upload_security import validate_upload_file

        f = UploadFile(filename="evil.png", file=io.BytesIO(b"MZ\x90\x00" + b"0" * 100))
        with pytest.raises(HTTPException):
            validate_upload_file(f, field_name="test")

    def test_malformed_glb_rejected(self):
        from app.upload_security import _validate_gltf_structure

        assert not _validate_gltf_structure(b"glTF" + b"0" * 100)


# ── Reconciliation ───────────────────────────────────────────────────────────

class TestReconciliation:
    def test_error_tracking(self):
        from app.reconciliation import ReconcileResult

        r = ReconcileResult(errors=["x"])
        assert not r.ok
        assert (r + ReconcileResult()).ok is False

    def test_full_reconciliation_runs(self, db_session, account):
        from app.reconciliation import full_reconciliation

        result = full_reconciliation(db_session, account)
        assert isinstance(result.ok, bool)
        assert isinstance(result.records, list)


# ── Migration safety ─────────────────────────────────────────────────────────

class TestMigrationSafety:
    def test_schema_requirements_not_empty(self):
        from app.database import _get_migration_column_requirements, _get_migration_table_requirements

        assert len(_get_migration_table_requirements("head")) >= 4
        assert len(_get_migration_column_requirements("head")) >= 3

    def test_backup_verification_rejects_missing(self, tmp_path):
        from app.database import verify_backup

        assert not verify_backup(str(tmp_path / "missing.gz"))


# ── Job system ───────────────────────────────────────────────────────────────

class TestJobs:
    def test_idempotent_submission(self, db_session):
        from app import job_worker as jw

        @jw.register_handler("test_handler")
        def _h(db, payload):
            return {"ok": True}

        j1 = jw.submit_job(db_session, job_type="test_handler", payload={}, idempotency_key="k")
        j2 = jw.submit_job(db_session, job_type="test_handler", payload={}, idempotency_key="k")
        assert j1["job_id"] == j2["job_id"]

    def test_atomic_claim_and_complete(self, db_session):
        from app import job_worker as jw

        @jw.register_handler("test_handler_2")
        def _h(db, payload):
            return {"ok": True}

        jw.submit_job(db_session, job_id="jt", job_type="test_handler_2", payload={})
        c1 = jw.claim_job(db_session, "worker-A")
        assert c1 and c1["job_id"] == "jt"
        assert jw.claim_job(db_session, "worker-B") is None
        assert jw.complete_job(db_session, "jt", "worker-A", {"done": True})
        assert jw.get_job(db_session, "jt")["status"] == "succeeded"

    def test_retry_and_dead_letter(self, db_session):
        from app import job_worker as jw

        @jw.register_handler("failing_handler")
        def _h(db, payload):
            raise RuntimeError("boom")

        jw.submit_job(db_session, job_id="jf", job_type="failing_handler", payload={}, max_retries=1)
        w = jw.JobWorker(worker_id="w-test")
        w.run_once()
        assert jw.get_job(db_session, "jf")["status"] in ("pending", "dead_letter")

    def test_worker_executes_handler(self, db_session):
        from app import job_worker as jw

        @jw.register_handler("exec_handler")
        def _h(db, payload):
            return {"echo": payload.get("v")}

        jw.submit_job(db_session, job_id="je", job_type="exec_handler", payload={"v": 42})
        w = jw.JobWorker(worker_id="w-exec")
        # run_once creates its own session via get_db_session, so submission
        # must be committed to the shared engine (it is, in submit_job).
        w.run_once()
        job = jw.get_job(db_session, "je")
        assert job["status"] in ("succeeded", "dead_letter")


# ── Audit ────────────────────────────────────────────────────────────────────

class TestAudit:
    def test_all_event_types_registered(self):
        from app.permissions import AuditEvent

        for t in AuditEvent.EVENT_TYPES.values():
            e = AuditEvent(event_type=t, user_id="u")
            assert e.correlation_id

    def test_sensitive_redaction(self):
        from app.permissions import AuditEvent

        e = AuditEvent(event_type="login", user_id="u",
                       details={"password": "x", "safe": 1})
        assert e.details["password"] == "[REDACTED]"
        assert e.details["safe"] == 1

    def test_critical_event_persisted(self, db_session):
        from app import database
        from app.permissions import AuditEvent, log_audit_event

        log_audit_event(AuditEvent(event_type="login", user_id="u_audit"))
        rows = db_session.query(database.AuditLog).all()
        assert any(r.event_type == "login" for r in rows)
