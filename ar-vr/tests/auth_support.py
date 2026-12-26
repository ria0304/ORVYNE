from app import auth, database


def ensure_account(user_id: str) -> None:
    """Create/reset a lightweight account for tests that mint gateway tokens."""
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=user_id).first()
        if acct is None:
            db.add(database.Account(
                id=user_id,
                email=f"{user_id}@example.invalid",
                full_name=user_id,
                username=f"test_{user_id}@example.invalid",
                password_hash=auth._DUMMY_HASH,
            ))
        else:
            acct.is_active = True
            acct.token_version = 0
            if not getattr(acct, 'username', None):
                acct.username = f"test_{user_id}@example.invalid"
        db.commit()
    finally:
        db.close()
