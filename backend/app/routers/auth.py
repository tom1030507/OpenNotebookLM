"""Authentication router: register, sign in and identify the caller."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.security.utils import get_authorization_scheme_param
from sqlalchemy.orm import Session
import structlog

from app.db.database import SessionLocal, get_db
from app.config import Settings, get_settings
from app.db.models import User
from app.schemas import (
    DemoAccountResponse,
    PasswordChange,
    PersonalAPIKeyCreate,
    PersonalAPIKeyCreatedResponse,
    PersonalAPIKeyResponse,
    TokenResponse,
    UserRegister,
    UserResponse,
)
from app.services.api_keys import (
    create_personal_api_key,
    get_user_from_api_key,
    list_personal_api_keys,
    revoke_personal_api_key,
)
from app.services.auth import AuthService, DuplicateUserError, get_auth_service
from app.services.bootstrap import advertised_demo_account
from app.routers.rate_limit import (
    enforce_account_rate_limit,
    get_rate_limiter,
    limit_demo_account_lookup,
    limit_login,
    limit_registration,
)
from app.services.rate_limit import SlidingWindowRateLimiter

# The routes that hash or check a password are plain functions, which FastAPI
# runs in its thread pool. bcrypt is slow on purpose, and on the event loop each
# sign-in attempt, from anybody, would stop every other request for that long.

router = APIRouter()
logger = structlog.get_logger()

# auto_error=False so a missing header reaches get_current_user and produces the
# same 401 as a bad one.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

INVALID_CREDENTIALS = "Incorrect username or password"
BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def _credentials_error() -> HTTPException:
    """Return the shared response for missing, invalid, or revoked tokens."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers=BEARER_CHALLENGE,
    )


def require_public_registration(
    settings: Settings = Depends(get_settings),
) -> None:
    """Refuse public enrollment when the deployment has not enabled it.

    Args:
        settings: Application enrollment policy.

    Returns:
        None when public registration is enabled.

    Raises:
        HTTPException: With status 403 when enrollment is closed.
    """
    if not settings.allow_public_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled",
        )


def _account_for_token(
    db: Session,
    token: Optional[str],
    auth_service: AuthService,
) -> Optional[User]:
    """Resolve a bearer token, whether an access token or a personal API key.

    Args:
        db: Database session.
        token: Presented bearer token, if any.
        auth_service: Token validation service.

    Returns:
        The active account it belongs to, or None.
    """
    if not token:
        return None
    return (
        auth_service.get_user_from_token(db, token)
        or get_user_from_api_key(db, token)
    )


def is_signed_in(authorization: Optional[str]) -> bool:
    """Tell whether an Authorization header belongs to an active account.

    For the body guard, which decides before FastAPI resolves any dependency.

    Args:
        authorization: The header's value, or None when it is absent.

    Returns:
        True when a protected route would accept the credentials.
    """
    scheme, token = get_authorization_scheme_param(authorization)
    if scheme.lower() != "bearer":
        return False
    with SessionLocal() as db:
        return _account_for_token(db, token, get_auth_service()) is not None


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> User:
    """Resolve the bearer token to the signed-in account.

    Args:
        token: Presented bearer token, if any.
        db: Database session.
        auth_service: Token validation service.

    Returns:
        Active account identified by the token.
    """
    user = _account_for_token(db, token, auth_service)
    if not user:
        raise _credentials_error()
    return user


async def get_current_user_jwt(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> User:
    """Resolve a signed-in account for API-key management routes.

    Args:
        token: Presented bearer token, if any.
        db: Database session.
        auth_service: Token validation service.

    Returns:
        Active account identified by a JWT.

    Raises:
        HTTPException: With status 401 when the bearer token is not a valid JWT.
    """
    user = token and auth_service.get_user_from_token(db, token)
    if not user:
        raise _credentials_error()
    return user


@router.post(
    "/auth/register",
    response_model=UserResponse,
    dependencies=[Depends(require_public_registration), Depends(limit_registration)],
)
def register(
    user_data: UserRegister,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
):
    """Register a new account when public enrollment is enabled.

    Args:
        user_data: Validated username, email, and password.
        db: Database session.
        auth_service: Account/password service.
        settings: Configured administrator email allowlist.

    Returns:
        Created account without password material.

    Raises:
        HTTPException: 400 when the username or email is taken, or the email is
            reserved for an administrator.
    """
    try:
        if user_data.email.casefold() in settings.admin_emails_list:
            # Addresses are not verified here, and this one carries admin
            # access. Answer as if it were taken, so the list stays private.
            logger.warning(
                "Refused public registration of an ADMIN_EMAILS address; create "
                "that account with scripts.create_user instead",
            )
            raise DuplicateUserError("That username or email is already registered")
        return auth_service.register_user(
            db,
            username=user_data.username,
            email=user_data.email,
            password=user_data.password,
        )
    except DuplicateUserError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/auth/token",
    response_model=TokenResponse,
    dependencies=[Depends(limit_login)],
)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
):
    """Exchange username and password for an access token.

    Args:
        form_data: OAuth2 username/password form.
        db: Database session.
        auth_service: Account/password/token service.

    Returns:
        Signed bearer token response.
    """
    user = auth_service.authenticate_user(
        db,
        username=form_data.username,
        password=form_data.password,
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INVALID_CREDENTIALS,
            headers=BEARER_CHALLENGE,
        )

    return _token_response(auth_service, user)


def _token_response(auth_service: AuthService, user: User) -> TokenResponse:
    """Sign the account in with a token of its current version.

    Args:
        auth_service: Token service.
        user: Account whose credentials were just verified.

    Returns:
        Signed bearer token response.
    """
    return TokenResponse(access_token=auth_service.create_access_token(
        user.username,
        user.token_version,
    ))


@router.get("/auth/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the account the presented token belongs to."""
    return current_user


@router.post("/auth/password", response_model=TokenResponse)
def change_password(
    change: PasswordChange,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
):
    """Replace the caller's password after checking the current one (#248).

    Every access token issued before the change stops working, this caller's
    included, so the response carries a new one. Personal API keys stay valid
    unless the request asks for them to be revoked, because scripts use them.

    Args:
        change: Current and new password, and whether to revoke the API keys.
        db: Database session the caller's account was loaded in.
        current_user: Signed-in account.
        auth_service: Password hashing service.
        limiter: Shared request limiter.
        settings: Demo-account and rate-limit settings.

    Returns:
        A new access token once the new password is stored.

    Raises:
        HTTPException: 403 for the shared demo account, 400 for a wrong
            current password, 429 past ten attempts a minute.
    """
    if settings.rate_limit_enabled:
        # A stolen session must not become an unlimited password oracle.
        enforce_account_rate_limit(limiter, "password-change", current_user.id, 10, 60)
    if settings.seed_demo_user and current_user.username == settings.demo_username:
        # The sign-in page publishes this password; one visitor changing it
        # would lock every other visitor out of the demo.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The demo account is shared, so its password cannot be changed.",
        )
    # 400, not 401: a 401 would read as an expired session and sign the caller out.
    if not auth_service.verify_password(change.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The current password is incorrect.",
        )
    auth_service.change_password(
        db, current_user, change.new_password, revoke_api_keys=change.revoke_api_keys,
    )
    logger.info(
        "Password changed",
        user_id=current_user.id,
        api_keys_revoked=change.revoke_api_keys,
    )
    return _token_response(auth_service, current_user)


@router.post(
    "/auth/api-keys",
    response_model=PersonalAPIKeyCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_api_key(
    request: PersonalAPIKeyCreate,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_jwt),
):
    """Create a named personal key and return the secret once.

    Args:
        request: Validated name for the new key.
        db: Database session.
        current_user: Account authenticated by a JWT.

    Returns:
        Key metadata and the newly generated bearer secret.
    """
    response.headers["Cache-Control"] = "no-store"
    record, secret = create_personal_api_key(db, current_user, request.name)
    return PersonalAPIKeyCreatedResponse(
        id=record.id,
        name=record.name,
        created_at=record.created_at,
        last_used_at=record.last_used_at,
        api_key=secret,
    )


@router.get(
    "/auth/api-keys",
    response_model=list[PersonalAPIKeyResponse],
)
async def get_api_keys(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_jwt),
):
    """List the caller's key metadata without returning any secret.

    Args:
        db: Database session.
        current_user: Account authenticated by a JWT.

    Returns:
        The caller's personal API keys in newest-first order.
    """
    return list_personal_api_keys(db, current_user)


@router.delete("/auth/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_jwt),
):
    """Revoke one of the caller's personal API keys.

    Args:
        key_id: Key row id to revoke.
        db: Database session.
        current_user: Account authenticated by a JWT.

    Returns:
        An empty 204 response when the key was deleted.

    Raises:
        HTTPException: With status 404 when the key is missing or belongs to
            another account.
    """
    if not revoke_personal_api_key(db, current_user, key_id):
        raise HTTPException(status_code=404, detail="API key not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/auth/demo-account",
    response_model=DemoAccountResponse,
    dependencies=[Depends(limit_demo_account_lookup)],
)
def get_demo_account(
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
):
    """Tell the sign-in page which demo credentials it may offer.

    Args:
        db: Database session.
        auth_service: Password hashing/account service.
        settings: Demo-account policy for this deployment.

    Returns:
        The advertisable credentials, or a disabled response when there are
        none. The stored password is verified, so this never advertises one
        that would fail to sign in.
    """
    account = advertised_demo_account(
        db,
        auth_service,
        enabled=settings.seed_demo_user,
        username=settings.demo_username,
        email=settings.demo_email,
        password=settings.demo_password,
    )
    if account is None:
        return DemoAccountResponse(enabled=False)
    return DemoAccountResponse(
        enabled=True,
        username=account.username,
        password=account.password,
    )
