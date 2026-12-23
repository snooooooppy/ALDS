"""Opt-in clinical identity store. Authentication never relies on a client-supplied owner."""

import hashlib
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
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


def _limited_derive(password: str, salt: bytes) -> bytes:
    if not _VERIFY.acquire(timeout=2):
        raise AppError("LOGIN_BUSY", "请稍后重试", 429)
    try:
        return _derive(password, salt)
    finally:
        _VERIFY.release()


def _validate_password(password: str) -> None:
    if not 12 <= len(password) <= 256 or not password.strip():
        raise ValueError("密码长度须为 12 至 256 个字符，不能全为空格")


def _valid_name(name: str) -> bool:
    return bool(name) and len(name) <= 64 and name.isprintable() and name.strip() == name


class Accounts:
    def __init__(self, path: Path, *, secure: bool = True):
        self.secure = secure
        self.cookie = SESSION_COOKIE if secure else "alds-clinical-http-test"
        self.path = path

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)

    def initialize(self, enabled: bool, backup_dir: Path) -> None:
        with closing(self.connect()) as db:
            meta = dict(db.execute("SELECT key,value FROM schema_meta"))
            version = meta.get("clinical_accounts")
            mode = meta.get("clinical_transport")
            tables = {"clinical_account", "clinical_session", "clinical_account_event"}
            present = {
                r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            } & tables
            if not enabled:
                if version is not None or present or mode is not None:
                    raise RuntimeError("已启用临床账号，拒绝退回共享模式")
                return
            expected = {None: set(), "1": tables - {"clinical_account_event"}, "2": tables}
            if present != expected.get(version) or (version != "2" and mode is not None):
                raise RuntimeError("临床账号库版本或表不完整")
            if version == "2" and mode not in {"https", "http-test"}:
                raise RuntimeError("账号传输配置缺失")
            if version == "1":
                mode = "https"
            if mode == "https" and not self.secure:
                raise RuntimeError("禁止将 HTTPS 账号降级为 HTTP")
            target = "https" if self.secure else "http-test"
            if version == "2" and mode == target:
                self._validate(db)
                return
            with db:
                db.execute("BEGIN IMMEDIATE")
                if dict(db.execute("SELECT key,value FROM schema_meta")) != meta:
                    raise RuntimeError("迁移期间版本变化，请检查是否有多个服务实例")
                backup_database(self.path, backup_dir / "before-accounts")
                if version is None:
                    self._create_v1(db)
                if version != "2":
                    db.execute(
                        "ALTER TABLE clinical_account ADD COLUMN reset_required "
                        "INTEGER NOT NULL DEFAULT 0"
                    )
                    db.execute("""CREATE TABLE clinical_account_event(
                        id INTEGER PRIMARY KEY, account INTEGER NOT NULL, action TEXT NOT NULL,
                        occurred INTEGER NOT NULL, admin INTEGER NOT NULL,
                        maintain INTEGER NOT NULL,
                        enabled INTEGER NOT NULL,
                        FOREIGN KEY(account) REFERENCES clinical_account(id))""")
                    db.execute("INSERT OR REPLACE INTO schema_meta VALUES('clinical_accounts','2')")
                if mode == "http-test" and self.secure:
                    db.execute("DELETE FROM clinical_session")
                    db.execute("UPDATE clinical_account SET reset_required=1")
                    db.execute("DELETE FROM schema_meta WHERE key='admin_activation'")
                db.execute(
                    "INSERT OR REPLACE INTO schema_meta VALUES('clinical_transport',?)", (target,)
                )
                self._validate(db)

    @staticmethod
    def _validate(db: sqlite3.Connection) -> None:
        db.execute(
            "SELECT id,username,salt,verifier,enabled,admin,maintain,reset_required "
            "FROM clinical_account LIMIT 0"
        )
        db.execute("SELECT digest,account,csrf,expires FROM clinical_session LIMIT 0")
        db.execute(
            "SELECT id,account,action,occurred,admin,maintain,enabled "
            "FROM clinical_account_event LIMIT 0"
        )
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("临床账号库关联异常")

    @staticmethod
    def _create_v1(db: sqlite3.Connection) -> None:
        db.execute("""CREATE TABLE clinical_account(
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
                    verifier BLOB NOT NULL, admin INTEGER NOT NULL, maintain INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1)""")
        db.execute("""CREATE TABLE clinical_session(
                    digest BLOB PRIMARY KEY, account INTEGER NOT NULL, csrf TEXT NOT NULL,
                    expires INTEGER NOT NULL,
                    FOREIGN KEY(account) REFERENCES clinical_account(id))""")

    @staticmethod
    def _audit(db: sqlite3.Connection, name: str, action: str) -> None:
        db.execute(
            """INSERT INTO clinical_account_event(
                account, action, occurred, admin, maintain, enabled)
            SELECT id, ?, ?, admin, maintain, enabled FROM clinical_account WHERE username=?""",
            (action, int(time.time()), name),
        )

    def bootstrap_admin(self) -> None:
        """Provision only an empty identity store. Never reset an existing administrator."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # Retire pending first-use setup without changing passwords or transport resets.
            db.execute(
                "UPDATE clinical_account SET reset_required=0 "
                "WHERE username='admin' AND reset_required=2"
            )
            db.execute("DELETE FROM schema_meta WHERE key='admin_activation'")
            if db.execute("SELECT 1 FROM clinical_account LIMIT 1").fetchone():
                return
            salt = secrets.token_bytes(16)
            row = db.execute(
                "INSERT INTO clinical_account(username,salt,verifier,admin,maintain) "
                "VALUES('admin',?,?,1,1)",
                (salt, _derive("admin123", salt)),
            )
            db.execute(
                "UPDATE preference SET key=? WHERE key='preferences'",
                (f"preferences.{row.lastrowid}",),
            )
            self._audit(db, "admin", "bootstrap")

    def register(self, name: str, password: str) -> None:
        if not _valid_name(name) or name.casefold() == "admin":
            raise AppError("INVALID_USERNAME", "用户名无效或已保留，请更换用户名", 422)
        try:
            _validate_password(password)
        except ValueError as exc:
            raise AppError("INVALID_PASSWORD", str(exc), 422) from exc
        salt = secrets.token_bytes(16)
        verifier = _limited_derive(password, salt)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM clinical_account WHERE username=? COLLATE NOCASE", (name,)
            ).fetchone():
                raise AppError("USERNAME_TAKEN", "该用户名已被使用", 409)
            db.execute(
                "INSERT INTO clinical_account(username,salt,verifier,admin,maintain) "
                "VALUES(?,?,?,0,0)",
                (name, salt, verifier),
            )
            self._audit(db, name, "register")

    def manage(
        self,
        action: str,
        name: str,
        password: str = "",
        *,
        admin: bool = False,
        maintain: bool = False,
    ) -> None:
        if not _valid_name(name):
            raise ValueError("请输入有效的账号名")
        if action in {"create", "reset"}:
            _validate_password(password)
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
                self._audit(db, name, action)
                return
            account = db.execute(
                "SELECT id FROM clinical_account WHERE username=?", (name,)
            ).fetchone()
            if account is None:
                raise ValueError("账号不存在")
            if action == "reset":
                db.execute(
                    "UPDATE clinical_account SET salt=?,verifier=?,reset_required=0 WHERE id=?",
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
            self._audit(db, name, action)

    def login(self, name: str, password: str, lifetime: int) -> str:
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT id,salt,verifier FROM clinical_account WHERE username=? "
                "AND enabled AND NOT reset_required",
                (name,),
            ).fetchone()
            derived = _limited_derive(password, row[1] if row else bytes(16))
            denied = AppError("LOGIN_FAILED", "账号或口令不正确", 401)
            if not row or not secrets.compare_digest(derived, row[2]):
                raise denied
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            db.execute("DELETE FROM clinical_session WHERE expires<=?", (now,))
            saved = db.execute(
                """INSERT INTO clinical_session(digest,account,csrf,expires)
                SELECT ?, id, ?, ? FROM clinical_account WHERE id=? AND enabled
                AND NOT reset_required AND verifier=?""",
                (_key(token), secrets.token_urlsafe(32), now + lifetime, row[0], row[2]),
            )
            if not saved.rowcount:
                raise denied
            return token

    @contextmanager
    def publication(self, token: str, user_id: int) -> Iterator[None]:
        # Serialize only final publication with console revocation, never the solver.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                """SELECT 1 FROM clinical_session s
                JOIN clinical_account a ON a.id=s.account
                WHERE s.digest=? AND s.expires>? AND a.id=? AND a.enabled""",
                (_key(token), int(time.time()), user_id),
            ).fetchone():
                raise AppError("LOGIN_REQUIRED", "会话已撤销，本次结果未保存", 401)
            yield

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
