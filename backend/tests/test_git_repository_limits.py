"""Cloning a remote repository is bounded per account, like any other import."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import get_db
from app.db.models import Base, GitRepository, User
from app.routers import projects
from app.routers.rate_limit import get_concurrency_limiter, get_rate_limiter
from app.services.git_repositories import GitRepositoryUnavailableError
from app.services.rate_limit import ConcurrencyLimiter, SlidingWindowRateLimiter
from conftest import authenticated_client


@pytest.fixture
def git_env(monkeypatch):
    """Provide a signed-in client, one attached repository and fresh limiters.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        An object holding the client, its account id, the import and sync routes,
        the concurrency limiter and the list of remote operations that ran.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    app = FastAPI()
    app.include_router(projects.router, prefix="/api")
    concurrency = ConcurrencyLimiter(max_concurrent=2)
    requests = SlidingWindowRateLimiter()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_concurrency_limiter] = lambda: concurrency
    app.dependency_overrides[get_rate_limiter] = lambda: requests
    client = authenticated_client(app, session, "git-limits")

    class Env:
        pass

    env = Env()
    env.client = client
    env.concurrency = concurrency
    env.user_id = session.query(User).one().id
    env.operations = []
    project_id = client.post("/api/projects", json={"name": "Code"}).json()["id"]
    session.add(GitRepository(
        id="attached",
        project_id=project_id,
        url="https://github.com/example/attached.git",
        include_glob="**/*.md",
        exclude_glob="",
        manifest_json={},
    ))
    session.commit()
    env.routes = {
        "import": (
            "/api/projects/%s/git-repositories" % project_id,
            {
                "url": "https://github.com/example/new.git",
                "include_glob": "**/*.md",
                "exclude_glob": "",
            },
        ),
        "sync": ("/api/projects/%s/git-repositories/attached/sync" % project_id, {}),
    }

    class UnreachableRemote:
        """Stand in for a clone that starts and then fails."""

        def __init__(self, _settings):
            pass

        def import_repository(self, *_args):
            env.operations.append("import")
            raise GitRepositoryUnavailableError("Repository is unavailable")

        def sync_repository(self, *_args):
            env.operations.append("sync")
            raise GitRepositoryUnavailableError("Repository is unavailable")

    monkeypatch.setattr(projects, "GitRepositoryService", UnreachableRemote)
    yield env
    session.close()
    engine.dispose()


@pytest.mark.parametrize("operation", ["import", "sync"])
def test_a_third_repository_operation_at_once_is_refused(git_env, operation):
    """A clone can run for minutes and hold a worker thread the whole time."""
    route, body = git_env.routes[operation]
    slots = [git_env.concurrency.acquire("ingest:%s" % git_env.user_id) for _ in range(2)]

    refused = git_env.client.post(route, json=body)

    assert refused.status_code == 429
    assert git_env.operations == []
    slots[0].release()
    assert git_env.client.post(route, json=body).status_code == 502
    assert git_env.operations == [operation]


@pytest.mark.parametrize("operation", ["import", "sync"])
def test_the_eleventh_repository_operation_in_a_minute_is_refused(git_env, operation):
    """Failures give their slot back, and still count towards the minute."""
    route, body = git_env.routes[operation]

    responses = [git_env.client.post(route, json=body) for _ in range(11)]

    assert [response.status_code for response in responses] == [502] * 10 + [429]
    assert int(responses[-1].headers["Retry-After"]) > 0
    assert len(git_env.operations) == 10
