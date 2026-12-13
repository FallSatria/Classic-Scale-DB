"""Autentikasi bcrypt, penerbitan & verifikasi JWT, serta guard RBAC per endpoint."""

from datetime import datetime, timedelta, timezone
from typing import Callable

import bcrypt
from fastapi import Depends, HTTPException, Request, status
import jwt

from backend.config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET_KEY


COOKIE_NAME = "access_token"


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Bandingkan password plaintext dengan hash bcrypt tersimpan."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(user_data: dict) -> str:
    """Buat JWT token bertanda tangan HS256 untuk sesi user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_data["user_id"]),
        "username": user_data["username"],
        "role": user_data["role"],
        "employeeNumber": user_data.get("employeeNumber"),
        "iat": now,
        "exp": now + timedelta(minutes=JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def extract_token(request: Request) -> str | None:
    """Ambil JWT dari header Authorization Bearer atau HttpOnly cookie."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def get_current_user(request: Request) -> dict:
    """Validasi JWT dan kembalikan profil user yang sedang login."""
    token = extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentikasi diperlukan. Silakan login terlebih dahulu.",
        )

    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesi login telah kedaluwarsa. Silakan login kembali.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token autentikasi tidak valid.",
        ) from exc

    return {
        "user_id": int(payload["sub"]),
        "username": payload["username"],
        "role": payload["role"],
        "employeeNumber": payload.get("employeeNumber"),
    }


def require_roles(*allowed_roles: str) -> Callable:
    """Dependency untuk membatasi akses endpoint hanya bagi role tertentu."""
    def _checker(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Akses ditolak: role '{current_user['role']}' tidak diizinkan "
                    f"(dibutuhkan: {', '.join(allowed_roles)})."
                ),
            )
        return current_user

    return _checker
