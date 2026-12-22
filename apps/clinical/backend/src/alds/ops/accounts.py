"""Server-console account provisioning. Never pass credentials in argv or env."""

import argparse
import sqlite3
from getpass import getpass

from alds.adapters.persistence.accounts import Accounts
from alds.config.settings import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="临床账号维护，首位用户自动获得管理员和维护权限")
    parser.add_argument(
        "action", choices=["create", "reset", "enable", "disable", "roles", "revoke"]
    )
    parser.add_argument("username")
    parser.add_argument("--admin", action="store_true")
    parser.add_argument("--maintain", action="store_true")
    args = parser.parse_args()
    password = ""
    if args.action in {"create", "reset"}:
        password = getpass("新口令（12 至 256 字符）: ")
        if password != getpass("再次输入: "):
            parser.error("两次输入不一致")
    try:
        Accounts(Settings.from_env().paths.database_path).manage(
            args.action, args.username, password, admin=args.admin, maintain=args.maintain
        )
    except (sqlite3.Error, ValueError) as exc:
        parser.error(str(exc))
    print("临床账号操作已完成")


if __name__ == "__main__":
    main()
