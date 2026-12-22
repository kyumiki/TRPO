"""Пароли (bcrypt) и учебная авторизация по заголовку X-User-Id."""
from typing import Optional
from uuid import UUID

import bcrypt
from fastapi import Request, Security
from fastapi.security import APIKeyHeader

from .db import connection
from .errors import ApiError

user_id_header = APIKeyHeader(
    name="X-User-Id",
    scheme_name="XUserId",
    description="UUID вошедшей учётной записи (поле data.id из ответа POST /api/v1/auth/login)",
    auto_error=False,
)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


def check_password(password: str, password_hash: str) -> bool:
    raw = password.encode()
    # bcrypt учитывает только 72 байта; более длинные пароли зарегистрировать нельзя.
    return len(raw) <= 72 and bcrypt.checkpw(raw, password_hash.encode())


def load_logged_in_account(header_value: Optional[str]) -> Optional[dict]:
    """Учётная запись из X-User-Id, если она существует, вошла и не заблокирована."""
    if not header_value:
        return None
    try:
        account_id = UUID(header_value)
    except ValueError:
        return None
    with connection() as conn:
        return conn.execute(
            "SELECT id, email, full_name, phone, role, email_confirmed FROM accounts "
            "WHERE id = %s AND is_logged_in AND NOT is_blocked",
            (account_id,),
        ).fetchone()


def current_account(request: Request, _: Optional[str] = Security(user_id_header)) -> dict:
    """Учётная запись, уже проверенная AccessMiddleware (параметр Security нужен для OpenAPI)."""
    account = getattr(request.state, "account", None)
    if account is None:
        raise ApiError("UNAUTHORIZED")
    return account
