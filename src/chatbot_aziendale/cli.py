"""Comandi amministrativi.

    uv run python -m chatbot_aziendale.cli create-admin --username admin

La password viene chiesta in modo interattivo (mai come argomento: finirebbe nella history).
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import ValidationError

from chatbot_aziendale.config import get_settings
from chatbot_aziendale.core.errors import ConflictError
from chatbot_aziendale.db import Database
from chatbot_aziendale.models.user import Role
from chatbot_aziendale.schemas.auth import UserCreate
from chatbot_aziendale.services import auth as auth_service


async def _create_admin(username: str, password: str) -> int:
    try:
        data = UserCreate(username=username, password=password, role=Role.ADMIN)
    except ValidationError as exc:
        for err in exc.errors():
            print(f"Errore su {err['loc'][0]}: {err['msg']}", file=sys.stderr)
        return 1

    db = Database(get_settings())
    try:
        async with db.sessionmaker() as session:
            user = await auth_service.create_user(session, data, actor=None)
    except ConflictError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        await db.dispose()
    print(f"Amministratore '{user.username}' creato (id {user.id})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chatbot_aziendale.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Crea un utente amministratore")
    create.add_argument("--username", required=True)
    args = parser.parse_args(argv)

    if args.command == "create-admin":
        password = getpass.getpass("Password (min 10 caratteri): ")
        if password != getpass.getpass("Ripeti password: "):
            print("Le password non coincidono", file=sys.stderr)
            return 1
        return asyncio.run(_create_admin(args.username, password))
    return 2


if __name__ == "__main__":
    sys.exit(main())
