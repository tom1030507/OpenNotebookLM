"""Set a new password for an account from the server's command line.

For an account nobody can sign in to: its password was lost, or it is the demo
account that start-up closed because its password had been published. The account
keeps its data. Whatever access existed before ends, API keys included, since the
operator cannot know who holds it.

    python -m scripts.reset_password --username demo
"""
import argparse
import getpass
import sys
from typing import Callable, Optional, Sequence

from pydantic import ValidationError

from app.db.database import SessionLocal, init_db
from app.db.models import User
from app.schemas import PasswordChange
from app.services.auth import AuthService


def main(
    argv: Optional[Sequence[str]] = None,
    password_reader: Callable[[str], str] = getpass.getpass,
    session_factory: Callable = SessionLocal,
    initialize_database: Callable[[], None] = init_db,
) -> int:
    """Run the password-reset command.

    Args:
        argv: Optional CLI argument list.
        password_reader: Hidden password prompt callable.
        session_factory: Database session factory.
        initialize_database: Database initializer.

    Returns:
        Zero once the password is stored, two on invalid input.
    """
    parser = argparse.ArgumentParser(
        description="Set a new password for an account and reopen it if closed.",
    )
    parser.add_argument("--username", required=True)
    args = parser.parse_args(argv)

    initialize_database()
    with session_factory() as db:
        user = db.query(User).filter(User.username == args.username).first()
        if user is None:
            print("No account is named %s." % args.username, file=sys.stderr)
            return 2

        password = password_reader("New password: ")
        if password != password_reader("Confirm new password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 2
        try:
            # The rules of the workspace's own form; there is no current
            # password to check here.
            PasswordChange(current_password=password, new_password=password)
        except ValidationError:
            # Pydantic's detailed error includes the rejected input value.
            print("Invalid password: use 8 to 72 characters.", file=sys.stderr)
            return 2

        user.is_active = True
        AuthService(secret_key="unused-by-password-reset").change_password(
            db, user, password, revoke_api_keys=True,
        )
        print(
            "Password set for %s. Earlier sessions and API keys no longer work."
            % user.username
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
