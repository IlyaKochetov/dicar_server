import hashlib
import secrets
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException
from sqlalchemy import select

from dicar_server.db.models import User, UserSession, Vehicle, VehicleCredential

passwords = PasswordHasher()
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))


def token() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def bearer(headers) -> str:
    value = headers.get("authorization", "")
    if not value.startswith("Bearer ") or len(value) > 4096:
        raise HTTPException(401, "invalid_credentials")
    return value[7:]


def verify_password(encoded: str, value: str) -> bool:
    try:
        return passwords.verify(encoded, value)
    except (VerificationError, InvalidHashError):
        return False


def access(settings, session: UserSession) -> str:
    return jwt.encode(
        {
            "sub": session.user_id,
            "sid": session.id,
            "iat": int(time.time()),
            "exp": int(time.time()) + 900,
            "iss": settings.public_url,
            "aud": "dicar-mobile",
        },
        settings.secret_key,
        algorithm="HS256",
    )


async def owner(db, settings, credential: str):
    try:
        claims = jwt.decode(
            credential,
            settings.secret_key,
            algorithms=["HS256"],
            issuer=settings.public_url,
            audience="dicar-mobile",
            options={"require": ["exp", "iat", "sub", "sid"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "invalid_credentials") from None
    session = await db.get(UserSession, claims["sid"])
    user = await db.get(User, claims["sub"])
    if (
        not session
        or session.user_id != claims["sub"]
        or session.revoked_at
        or session.expires_at <= time.time()
        or not user
        or user.status != "active"
    ):
        raise HTTPException(401, "session_revoked")
    return user, session


async def device(db, credential: str):
    record = await db.scalar(
        select(VehicleCredential).where(
            VehicleCredential.credential_hash == digest(credential),
            VehicleCredential.revoked_at.is_(None),
        )
    )
    vehicle = await db.get(Vehicle, record.vehicle_id) if record else None
    if not vehicle or vehicle.revoked_at:
        raise HTTPException(401, "invalid_credentials")
    return vehicle, record
