import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.auth import google_oidc, passwords
from app.auth.errors import AuthError
from app.auth.session_service import (
    IssuedTokens,
    revoke_all_sessions,
    revoke_session,
    rotate_session,
    start_session,
    upsert_user_for_identity,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.ratelimit import rate_limit
from app.models import AuthSession
from app.models.base import utcnow
from app.schemas.auth import (
    ChangePasswordRequest,
    DevLoginRequest,
    GoogleSignInRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _pair(tokens: IssuedTokens) -> TokenPair:
    return TokenPair(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
        user=UserOut.model_validate(tokens.user),
    )


def _unauthorized(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))


@router.post("/google", response_model=TokenPair,
             dependencies=[Depends(rate_limit("google", 20, 60))])
async def sign_in_with_google(
    body: GoogleSignInRequest, db: AsyncSession = Depends(get_db)
) -> TokenPair:
    """Exchange a Google ID token from the mobile app for a Personal AI Agent session."""
    try:
        identity = await google_oidc.verify_google_id_token(
            body.id_token, get_settings().google_web_client_id
        )
    except AuthError as exc:
        raise _unauthorized(exc) from exc
    user = await upsert_user_for_identity(
        db,
        provider="google",
        subject=identity.subject,
        email=identity.email,
        email_verified=identity.email_verified,
        display_name=identity.name,
        avatar_url=identity.picture,
    )
    return _pair(await start_session(db, user, body.device_label))


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(rate_limit("register", 5, 600))])
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    """Create an email + password account and sign in."""
    try:
        user = await passwords.register(db, body.email, body.password, body.display_name)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _pair(await start_session(db, user, body.device_label))


@router.post("/login", response_model=TokenPair,
             dependencies=[Depends(rate_limit("login", 10, 60))])
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    try:
        user = await passwords.authenticate(db, body.email, body.password)
    except AuthError as exc:
        raise _unauthorized(exc) from exc
    return _pair(await start_session(db, user, body.device_label))


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(rate_limit("password", 5, 600))])
async def change_password(
    body: ChangePasswordRequest,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Change the password and sign out every other device."""
    try:
        await passwords.change_password(db, current.user, body.current_password,
                                        body.new_password)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == current.user.id,
               AuthSession.family_id != current.session.family_id,
               AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.commit()


@router.post("/dev-login", response_model=TokenPair, include_in_schema=False)
async def dev_login(body: DevLoginRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    """Local-only sign-in without Google, so the app runs in Expo Go. 404 everywhere else."""
    if not get_settings().dev_login_allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    user = await upsert_user_for_identity(
        db,
        provider="dev",
        subject=str(uuid.uuid5(uuid.NAMESPACE_URL, f"personal-ai-agent-dev:{body.email.lower()}")),
        email=body.email,
        email_verified=False,
        display_name=body.display_name,
        avatar_url=None,
    )
    return _pair(await start_session(db, user, body.device_label))


@router.post("/refresh", response_model=TokenPair,
             dependencies=[Depends(rate_limit("refresh", 30, 60))])
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    try:
        return _pair(await rotate_session(db, body.refresh_token))
    except AuthError as exc:
        raise _unauthorized(exc) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    current: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    await revoke_session(db, current.session)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    current: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    await revoke_all_sessions(db, current.user.id)
