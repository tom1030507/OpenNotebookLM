"""Operator password-reset command tests."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import APIKey, Base, User
from app.services.api_keys import create_personal_api_key
from app.services.auth import AuthService
from scripts.reset_password import main

SERVICE = AuthService(secret_key="reset-password-test")


@pytest.fixture
def sessions():
    """Create an isolated account database holding one account.

    Returns:
        SQLAlchemy session factory backed by one in-memory database.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with factory() as db:
        SERVICE.register_user(db, "demo", "demo@example.com", "demo1234")
    return factory


def run(sessions, *passwords, username="demo"):
    """Run the command with prepared answers to its password prompts.

    Args:
        sessions: Session factory for the isolated database.
        passwords: Answers in prompt order.
        username: Account named on the command line.

    Returns:
        The command's exit status.
    """
    answers = iter(passwords)
    return main(
        ["--username", username],
        password_reader=lambda _prompt: next(answers),
        session_factory=sessions,
        initialize_database=lambda: None,
    )


def test_reset_reopens_an_account_and_ends_whatever_access_existed(sessions):
    """A closed demo account comes back with its work, but not its visitors."""
    with sessions() as db:
        user = db.query(User).one()
        token = SERVICE.create_access_token(user.username, user.token_version)
        create_personal_api_key(db, user, "made by a visitor")
        user.is_active = False
        db.commit()

    assert run(sessions, "only-mine-now", "only-mine-now") == 0

    with sessions() as db:
        assert SERVICE.authenticate_user(db, "demo", "only-mine-now") is not None
        assert SERVICE.authenticate_user(db, "demo", "demo1234") is None
        assert SERVICE.get_user_from_token(db, token) is None
        assert db.query(APIKey).count() == 0


@pytest.mark.parametrize(
    ("passwords", "username"),
    [
        (("first-try-here", "other-try-here"), "demo"),
        (("short", "short"), "demo"),
        (("\u00e9" * 40, "\u00e9" * 40), "demo"),
        ((), "nobody"),
    ],
)
def test_a_refused_reset_changes_nothing(sessions, capsys, passwords, username):
    """A typo, a password sign-up would refuse, or an unknown account."""
    assert run(sessions, *passwords, username=username) == 2

    errors = capsys.readouterr().err
    assert errors
    assert not any(password in errors for password in passwords)
    with sessions() as db:
        assert SERVICE.authenticate_user(db, "demo", "demo1234") is not None
