"""Local operator commands. Never accept a password argument."""

import argparse
import getpass
import os
import warnings
from uuid import UUID

from pydantic import ValidationError

import access
import store


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-user").add_argument("username")
    assign = commands.add_parser("assign-owner")
    assign.add_argument("project", type=UUID)
    assign.add_argument("user", type=UUID)
    args = parser.parse_args()
    if os.getenv("MECHDEX_MODE", "protected") != "protected":
        parser.error("Use protected mode")
    url = os.environ["DATABASE_URL"]
    store.migrate(url)
    warnings.simplefilter("error", getpass.GetPassWarning)
    try:
        with store.connect(url, mode="protected") as db:
            if args.command == "create-user":
                value = getpass.getpass("Password (15 to 256 characters): ")
                if value != getpass.getpass("Confirm: "):
                    parser.error("Passwords differ")
                uid = access.provision(
                    db, access.Credentials(username=args.username, password=value)
                )
            else:
                access.assign_owner(db, args.project, args.user)
                uid = args.user
        print("Account UUID", uid)
    except (ValidationError, ValueError, store.psycopg.IntegrityError):
        parser.error(
            "Invalid or duplicate account, missing record or project already assigned"
        )


if __name__ == "__main__":
    main()
