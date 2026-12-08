"""部署命令：创建首个管理员。"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from alds.adapters.persistence.db import get_engine, get_session_factory
from alds.adapters.persistence.models import Account
from alds.application.accounts import create_account


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alds-admin", description="ALDS 管理命令")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-admin", help="创建管理员账号")
    create.add_argument("--username", required=True)

    reset = sub.add_parser("reset-password", help="重置账号口令（会撤销其全部会话）")
    reset.add_argument("--username", required=True)

    return parser


def _ensure_initialized() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(select(Account.id).limit(1))
        return True
    except OperationalError:
        print("数据库尚未初始化，请先运行：uv run alembic upgrade head", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if not _ensure_initialized():
        return 2

    password = getpass.getpass("口令（至少 8 位）：")
    confirm = getpass.getpass("再输一次：")
    if password != confirm:
        print("两次输入不一致", file=sys.stderr)
        return 1

    factory = get_session_factory()
    if args.command == "create-admin":
        with factory() as session:
            try:
                account = create_account(
                    session, username=args.username, password=password, role="admin"
                )
            except ValueError as exc:
                print(exc, file=sys.stderr)
                return 1
            session.commit()
            print(f"已创建管理员：{account.username}")
        return 0

    if args.command == "reset-password":
        from alds.application.accounts import change_password

        with factory() as session:
            account = session.scalar(select(Account).where(Account.username == args.username))
            if account is None:
                print("账号不存在", file=sys.stderr)
                return 1
            change_password(session, account.id, password)
            session.commit()
            print(f"已重置口令：{account.username}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
