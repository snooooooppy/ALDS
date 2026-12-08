"""账号与会话：Argon2id 口令、服务端会话、CSRF。"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import Account, AuthSession, utcnow

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("口令至少 8 位")
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_account(
    db: Session,
    *,
    username: str,
    password: str,
    role: str = "operator",
) -> Account:
    username = username.strip()
    if not username:
        raise ValueError("用户名不能为空")
    if role not in {"operator", "admin"}:
        raise ValueError("角色只能是 operator 或 admin")
    if db.scalar(select(Account.id).where(Account.username == username)) is not None:
        raise ValueError("用户名已存在")
    account = Account(
        username=username,
        password_hash=hash_password(password),
        role=role,
        status="active",
    )
    db.add(account)
    db.flush()
    return account


def authenticate(db: Session, username: str, password: str) -> Account | None:
    account = db.scalar(select(Account).where(Account.username == username.strip()))
    if account is None or account.status != "active":
        return None
    if not verify_password(account.password_hash, password):
        return None
    return account


def issue_session(db: Session, account_id: int, ttl_hours: int) -> tuple[str, str]:
    """返回 (明文 token, csrf token)。库里只存 token 的 sha256。"""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.add(
        AuthSession(
            token_hash=_token_hash(token),
            account_id=account_id,
            expires_at=utcnow() + timedelta(hours=ttl_hours),
            csrf_token=csrf,
        )
    )
    db.flush()
    return token, csrf


@dataclass(frozen=True)
class AuthContext:
    account: Account
    session: AuthSession


def resolve_session(db: Session, token: str | None) -> AuthContext | None:
    if not token:
        return None
    row = db.get(AuthSession, _token_hash(token))
    if row is None or row.revoked_at is not None:
        return None
    if row.expires_at <= utcnow():
        return None
    account = db.get(Account, row.account_id)
    if account is None or account.status != "active":
        return None
    return AuthContext(account=account, session=row)


def revoke_session(db: Session, token: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.token_hash == _token_hash(token), AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_account_sessions(db: Session, account_id: int, *, keep: str | None = None) -> None:
    stmt = update(AuthSession).where(
        AuthSession.account_id == account_id, AuthSession.revoked_at.is_(None)
    )
    if keep is not None:
        stmt = stmt.where(AuthSession.token_hash != _token_hash(keep))
    db.execute(stmt.values(revoked_at=utcnow()))


def enable_account(db: Session, account_id: int) -> None:
    account = db.get(Account, account_id)
    if account is None:
        raise ValueError("账号不存在")
    account.status = "active"
    account.disabled_at = None


def disable_account(db: Session, account_id: int) -> None:
    account = db.get(Account, account_id)
    if account is None:
        raise ValueError("账号不存在")
    account.status = "disabled"
    account.disabled_at = utcnow()
    revoke_account_sessions(db, account_id)


def change_password(
    db: Session,
    account_id: int,
    new_password: str,
    *,
    keep_token: str | None = None,
) -> None:
    account = db.get(Account, account_id)
    if account is None:
        raise ValueError("账号不存在")
    account.password_hash = hash_password(new_password)
    revoke_account_sessions(db, account_id, keep=keep_token)


__all__ = [
    "AuthContext",
    "authenticate",
    "change_password",
    "create_account",
    "disable_account",
    "enable_account",
    "hash_password",
    "issue_session",
    "resolve_session",
    "revoke_account_sessions",
    "revoke_session",
    "verify_password",
]
