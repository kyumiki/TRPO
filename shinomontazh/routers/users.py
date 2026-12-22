"""Endpoint-ы 25–29: Пользователи и Операторы (одна таблица accounts)."""
from typing import Literal, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg.errors import UniqueViolation

from .. import schemas as s
from ..db import connection
from ..errors import ApiError, invalid
from ..openapi import errors
from ..security import current_account, hash_password
from .auth import account_out

router = APIRouter(prefix="/api/v1", tags=["Пользователи и Операторы"])


def user_out(a: dict) -> dict:
    return {**account_out(a), "isBlocked": a["is_blocked"],
            "createdAt": a["created_at"], "updatedAt": a["updated_at"]}


@router.get("/users", summary="25. Список пользователей или операторов",
            response_model=s.Envelope[list[s.UserOut]],
            responses=errors("VALIDATION_ERROR", "FORBIDDEN", protected=True))
def list_users(role: Literal["USER", "OPERATOR"] = Query("USER", description="Кого вернуть"),
               account: dict = Depends(current_account)):
    """**Доступ:** Оператор (только USER), Администратор. **Заголовки:** `X-User-Id`."""
    if role == "OPERATOR" and account["role"] != "ADMIN":
        raise ApiError("FORBIDDEN", "Список Операторов доступен только Администратору")
    with connection() as conn:
        rows = conn.execute("SELECT * FROM accounts WHERE role = %s ORDER BY id", (role,)).fetchall()
    return {"data": [user_out(r) for r in rows]}


@router.get("/users/{user_id}", summary="26. Один пользователь или оператор",
            response_model=s.Envelope[Union[s.UserOut, s.EmptyObject]],
            responses=errors("VALIDATION_ERROR", "FORBIDDEN", protected=True))
def get_user(user_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** Оператор (только USER), Администратор. **Заголовки:** `X-User-Id`.

    Записи нет (или это Администратор) — `{"data": {}}`."""
    with connection() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = %s AND role <> 'ADMIN'", (user_id,)).fetchone()
    if not row:
        return {"data": {}}
    if row["role"] == "OPERATOR" and account["role"] != "ADMIN":
        raise ApiError("FORBIDDEN")
    return {"data": user_out(row)}


@router.post("/users", status_code=201, summary="27. Создание Оператора", response_model=s.Envelope[s.UserOut],
             responses=errors("VALIDATION_ERROR", "FORBIDDEN", "EMAIL_ALREADY_EXISTS", protected=True))
def create_operator(body: s.OperatorCreate, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Email Оператора сразу подтверждён."""
    password_hash = hash_password(body.password)
    try:
        with connection() as conn:
            row = conn.execute(
                "INSERT INTO accounts (email, password_hash, full_name, phone, role, email_confirmed) "
                "VALUES (%s, %s, %s, %s, 'OPERATOR', true) RETURNING *",
                (body.email, password_hash, body.fullName, body.phone)).fetchone()
    except UniqueViolation:
        raise ApiError("EMAIL_ALREADY_EXISTS")
    return {"data": user_out(row)}


@router.patch("/users/{user_id}", summary="28. Редактирование данных", response_model=s.Envelope[s.UserOut],
              responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", protected=True))
def update_user(user_id: UUID, body: s.UserPatch, account: dict = Depends(current_account)):
    """**Доступ:** Оператор (ФИО и телефон Пользователей), Администратор (также данные и пароль Операторов).
    **Заголовки:** `Content-Type: application/json`, `X-User-Id`."""
    with connection() as conn:
        target = conn.execute("SELECT role FROM accounts WHERE id = %s AND role <> 'ADMIN' FOR UPDATE",
                              (user_id,)).fetchone()
        if not target:
            raise ApiError("NOT_FOUND", "Учётная запись не найдена")
        if target["role"] == "OPERATOR" and account["role"] != "ADMIN":
            raise ApiError("FORBIDDEN")

        data = body.model_dump(include=body.model_fields_set)
        changes = {}
        if "password" in data:
            if account["role"] != "ADMIN" or target["role"] != "OPERATOR":
                raise invalid("password", "Пароль может сменить только Администратор и только Оператору")
            changes["password_hash"] = hash_password(data["password"])
            changes["is_logged_in"] = False
        if "fullName" in data:
            changes["full_name"] = data["fullName"]
        if "phone" in data:
            changes["phone"] = data["phone"]
        assignments = ", ".join(f"{column} = %s" for column in changes)
        row = conn.execute(f"UPDATE accounts SET {assignments} WHERE id = %s RETURNING *",
                           (*changes.values(), user_id)).fetchone()
    return {"data": user_out(row)}


@router.patch("/users/{user_id}/block", summary="29. Блокировка / разблокировка Оператора",
              response_model=s.Envelope[s.UserOut],
              responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", protected=True))
def block_operator(user_id: UUID, body: s.BlockIn, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Блокировка сразу завершает сессию Оператора."""
    with connection() as conn:
        row = conn.execute(
            "UPDATE accounts SET is_blocked = %s, is_logged_in = is_logged_in AND NOT %s "
            "WHERE id = %s AND role = 'OPERATOR' RETURNING *",
            (body.isBlocked, body.isBlocked, user_id)).fetchone()
    if not row:
        raise ApiError("NOT_FOUND", "Оператор не найден")
    return {"data": user_out(row)}
