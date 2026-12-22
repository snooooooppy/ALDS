"""Opt-in clinical identity store. Authentication never relies on a client-supplied owner."""

import hashlib
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore

from alds.ops.backup import backup_database
from alds.shared.errors import AppError

SESSION_COOKIE = "__Secure-alds-clinical"
_VERIFY = BoundedSemaphore(2)


@dataclass(frozen=True)
class Identity:
    user_id: int
    username: str
    maintain: bool
    admin: bool
    csrf: str


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=192 * 1024**2)


def _key(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class Accounts:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)

    def initialize(self, enabled: bool, backup_dir: Path) -> None:
        with closing(self.connect()) as db:
            version = db.execute(
                "SELECT value FROM schema_meta WHERE key='clinical_accounts'"
            ).fetchone()
            present = {
                r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            } & {"clinical_account", "clinical_session"}
            if version or present:
                if not enabled or version != ("1",) or len(present) != 2:
                    raise RuntimeError("临床账号库不兼容或未启用登录，拒绝退回共享模式")
                return
            if not enabled:
                return
            backup_database(self.path, backup_dir / "before-accounts")
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE clinical_account(
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
                    verifier BLOB NOT NULL, admin INTEGER NOT NULL, maintain INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1)""")
                db.execute("""CREATE TABLE clinical_session(
                    digest BLOB PRIMARY KEY, account INTEGER NOT NULL, csrf TEXT NOT NULL,
                    expires INTEGER NOT NULL,
                    FOREIGN KEY(account) REFERENCES clinical_account(id))""")
                db.execute("INSERT INTO schema_meta VALUES('clinical_accounts','1')")

    def manage(
        self,
        action: str,
        name: str,
        password: str = "",
        *,
        admin: bool = False,
        maintain: bool = False,
    ) -> None:
        if not name or len(name) > 64 or not name.isprintable() or name.strip() != name:
            raise ValueError("请输入有效的账号名")
        if action in {"create", "reset"}:
            if not 12 <= len(password) <= 256:
                raise ValueError("口令长度须为 12 至 256 个字符")
            salt = secrets.token_bytes(16)
            verifier = _derive(password, salt)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if action == "create":
                first = not db.execute("SELECT 1 FROM clinical_account LIMIT 1").fetchone()
                row = db.execute(
                    """INSERT INTO clinical_account(username,salt,verifier,admin,maintain)
                    VALUES(?,?,?,?,?)""",
                    (name, salt, verifier, admin or first, maintain or first),
                )
                if first:
                    db.execute(
                        "UPDATE preference SET key=? WHERE key='preferences'",
                        (f"preferences.{row.lastrowid}",),
                    )
                return
            account = db.execute(
                "SELECT id FROM clinical_account WHERE username=?", (name,)
            ).fetchone()
            if account is None:
                raise ValueError("账号不存在")
            if action == "reset":
                db.execute(
                    "UPDATE clinical_account SET salt=?,verifier=? WHERE id=?",
                    (salt, verifier, *account),
                )
            elif action in {"disable", "enable"}:
                db.execute(
                    "UPDATE clinical_account SET enabled=? WHERE id=?",
                    (action == "enable", *account),
                )
            elif action == "roles":
                db.execute(
                    "UPDATE clinical_account SET admin=?,maintain=? WHERE id=?",
                    (admin, maintain, *account),
                )
            elif action != "revoke":
                raise ValueError("未知操作")
            if not db.execute(
                "SELECT 1 FROM clinical_account WHERE enabled AND admin LIMIT 1"
            ).fetchone():
                raise ValueError("必须保留至少一位启用的管理员")
            db.execute("DELETE FROM clinical_session WHERE account=?", account)

    def login(self, name: str, password: str, lifetime: int) -> str:
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT id,salt,verifier FROM clinical_account WHERE username=? AND enabled",
                (name,),
            ).fetchone()
            if not _VERIFY.acquire(blocking=False):
                raise AppError("LOGIN_BUSY", "请稍后重试", 429)
            try:
                derived = _derive(password, row[1] if row else bytes(16))
            finally:
                _VERIFY.release()
            denied = AppError("LOGIN_FAILED", "账号或口令不正确", 401)
            if not row or not secrets.compare_digest(derived, row[2]):
                raise denied
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            db.execute("DELETE FROM clinical_session WHERE expires<=?", (now,))
            saved = db.execute(
                """INSERT INTO clinical_session(digest,account,csrf,expires)
                SELECT ?, id, ?, ? FROM clinical_account WHERE id=? AND enabled AND verifier=?""",
                (_key(token), secrets.token_urlsafe(32), now + lifetime, row[0], row[2]),
            )
            if not saved.rowcount:
                raise denied
            return token

    def resolve(self, token: str) -> Identity | None:
        if not token:
            return None
        with closing(self.connect()) as db:
            row = db.execute(
                """SELECT a.id,a.username,a.maintain,a.admin,s.csrf FROM clinical_session s
                JOIN clinical_account a ON a.id=s.account
                WHERE s.digest=? AND s.expires>? AND a.enabled""",
                (_key(token), int(time.time())),
            ).fetchone()
            return Identity(row[0], row[1], bool(row[2]), bool(row[3]), row[4]) if row else None

    def logout(self, token: str) -> None:
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM clinical_session WHERE digest=?", (_key(token),))
