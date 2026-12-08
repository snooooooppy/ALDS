import pytest

from alds.application.accounts import (
    authenticate,
    change_password,
    create_account,
    disable_account,
    issue_session,
    resolve_session,
    revoke_session,
)


def test_create_and_authenticate(db_session):
    account = create_account(db_session, username="alice", password="correct-horse")
    assert account.role == "operator"

    assert authenticate(db_session, "alice", "correct-horse").id == account.id
    assert authenticate(db_session, "alice", "wrong-password") is None
    assert authenticate(db_session, "nobody", "correct-horse") is None


def test_duplicate_username_rejected(db_session):
    create_account(db_session, username="alice", password="correct-horse")
    with pytest.raises(ValueError, match="已存在"):
        create_account(db_session, username="alice", password="another-pass")


def test_short_password_rejected(db_session):
    with pytest.raises(ValueError, match="8"):
        create_account(db_session, username="bob", password="short")


def test_session_lifecycle(db_session):
    account = create_account(db_session, username="alice", password="correct-horse")
    token, csrf = issue_session(db_session, account.id, ttl_hours=1)

    ctx = resolve_session(db_session, token)
    assert ctx is not None
    assert ctx.account.id == account.id
    assert ctx.session.csrf_token == csrf

    revoke_session(db_session, token)
    assert resolve_session(db_session, token) is None


def test_disable_account_revokes_sessions(db_session):
    account = create_account(db_session, username="alice", password="correct-horse")
    token, _ = issue_session(db_session, account.id, ttl_hours=1)

    disable_account(db_session, account.id)
    assert resolve_session(db_session, token) is None
    assert authenticate(db_session, "alice", "correct-horse") is None


def test_change_password_revokes_other_sessions(db_session):
    account = create_account(db_session, username="alice", password="correct-horse")
    old_token, _ = issue_session(db_session, account.id, ttl_hours=1)
    kept_token, _ = issue_session(db_session, account.id, ttl_hours=1)

    change_password(db_session, account.id, "new-password", keep_token=kept_token)

    assert resolve_session(db_session, old_token) is None
    assert resolve_session(db_session, kept_token) is not None
    assert authenticate(db_session, "alice", "new-password") is not None
    assert authenticate(db_session, "alice", "correct-horse") is None
