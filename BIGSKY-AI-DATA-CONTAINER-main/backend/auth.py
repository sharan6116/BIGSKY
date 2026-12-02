"""Authentication utilities: Argon2 password hashing and JWT token lifecycle."""

from datetime import datetime, timedelta, timezone
import os
import secrets
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from database import get_db
from models import UserPublic

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))
_EPHEMERAL_SECRET = secrets.token_urlsafe(48)

password_hasher = PasswordHasher()
bearer_scheme = HTTPBearer(auto_error=False)


def get_jwt_secret() -> str:
    """Return configured JWT secret key, falling back to an ephemeral key if unset."""
    return os.getenv("JWT_SECRET") or _EPHEMERAL_SECRET


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: str, username: str) -> tuple[str, int]:
    """Generate a signed JWT access token with unique jti for revocation tracking."""
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(minutes=JWT_EXPIRE_MINUTES)
    exp = now + expires_delta
    jti = str(uuid.uuid4())
    payload = {
        "sub": user_id,
        "username": username,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)
    return token, int(expires_delta.total_seconds())


def decode_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc


def extract_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    token_query: str | None = Query(default=None, alias="token"),
) -> str:
    """Extract bearer token from Authorization header or optional query parameter."""
    if credentials and credentials.scheme.lower() == "bearer" and credentials.credentials:
        return credentials.credentials
    if token_query:
        return token_query
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Please log in.",
    )


def get_current_auth(token: str = Depends(extract_token)) -> tuple[UserPublic, dict]:
    """Validate token, check server-side revocation, and load the active user."""
    payload = decode_token(token)
    user_id = payload.get("sub")
    jti = payload.get("jti")
    if not user_id or not jti:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        )

    with get_db() as conn:
        revoked = conn.execute(
            "SELECT 1 FROM revoked_tokens WHERE jti = ?",
            (jti,),
        ).fetchone()
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been logged out. Please log in again.",
            )

        row = conn.execute(
            "SELECT id, username, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not found.",
            )

    user = UserPublic(
        id=row["id"],
        username=row["username"],
        email=row["email"],
        created_at=row["created_at"],
    )
    return user, payload


def get_current_user(auth_data: tuple[UserPublic, dict] = Depends(get_current_auth)) -> UserPublic:
    """FastAPI dependency returning the authenticated user profile."""
    return auth_data[0]


def revoke_token(jti: str, user_id: str, exp_timestamp: int) -> None:
    """Record a token identifier as revoked in SQLite and purge expired entries."""
    now_ts = int(datetime.now(timezone.utc).timestamp())
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now_ts,))
        conn.execute(
            """
            INSERT OR IGNORE INTO revoked_tokens (jti, user_id, expires_at, revoked_at)
            VALUES (?, ?, ?, ?)
            """,
            (jti, user_id, exp_timestamp, now_iso),
        )
