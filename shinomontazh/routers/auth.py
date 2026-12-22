"""Endpoint-ы 1–6: вход, регистрация, подтверждение email, пароль, профиль, выход."""
from fastapi import APIRouter, Depends
from psycopg.errors import UniqueViolation

from .. import schemas as s
from ..db import connection
from ..errors import ApiError
from ..openapi import errors
from ..security import check_password, current_account, hash_password

router = APIRouter(prefix="/api/v1", tags=["Авторизация"])
GUEST_ERRORS = ("VALIDATION_ERROR", "ALREADY_AUTHENTICATED")


def account_out(a: dict) -> dict:
    return {"id": a["id"], "email": a["email"], "fullName": a["full_name"], "phone": a["phone"],
            "role": a["role"], "emailConfirmed": a["email_confirmed"]}


@router.post("/auth/login", summary="1. Авторизация", response_model=s.Envelope[s.LoginOut],
             responses=errors(*GUEST_ERRORS, "INVALID_CREDENTIALS", "EMAIL_NOT_CONFIRMED", "ACCOUNT_BLOCKED"))
def login(body: s.LoginIn):
    """**Доступ:** Гость. **Заголовки:** `Content-Type: application/json`.

    Проверяет email и пароль, включает флаг входа. Полученный `data.id` передаётся в заголовке `X-User-Id`."""
    with connection() as conn:
        a = conn.execute("SELECT * FROM accounts WHERE email = %s", (body.email,)).fetchone()
        if not a or not check_password(body.password, a["password_hash"]):
            raise ApiError("INVALID_CREDENTIALS")
        if not a["email_confirmed"]:
            raise ApiError("EMAIL_NOT_CONFIRMED")
        if a["is_blocked"]:
            raise ApiError("ACCOUNT_BLOCKED")
        conn.execute("UPDATE accounts SET is_logged_in = true WHERE id = %s", (a["id"],))
    return {"data": account_out(a)}


@router.post("/auth/register", status_code=201, summary="2. Регистрация",
             response_model=s.Envelope[s.RegisterOut],
             responses=errors(*GUEST_ERRORS, "EMAIL_ALREADY_EXISTS"))
def register(body: s.RegisterIn):
    """**Доступ:** Гость. **Заголовки:** `Content-Type: application/json`.

    Создаёт учётную запись с ролью USER. До подтверждения email войти нельзя."""
    password_hash = hash_password(body.password)
    try:
        with connection() as conn:
            row = conn.execute(
                "INSERT INTO accounts (email, password_hash, full_name, phone, role) "
                "VALUES (%s, %s, %s, %s, 'USER') RETURNING id, email",
                (body.email, password_hash, body.fullName, body.phone),
            ).fetchone()
    except UniqueViolation:
        raise ApiError("EMAIL_ALREADY_EXISTS")
    return {"data": {"accountId": row["id"], "email": row["email"]}}


@router.post("/auth/confirm-email", summary="3. Подтверждение email",
             response_model=s.Envelope[s.EmailConfirmedOut],
             responses=errors(*GUEST_ERRORS, "ACCOUNT_NOT_FOUND", "EMAIL_ALREADY_CONFIRMED"))
def confirm_email(body: s.ConfirmEmailIn):
    """**Доступ:** Гость. **Заголовки:** `Content-Type: application/json`.

    Учебное подтверждение: повторно присылается email, письма и кода нет."""
    with connection() as conn:
        a = conn.execute("SELECT id, email_confirmed FROM accounts WHERE email = %s FOR UPDATE",
                         (body.email,)).fetchone()
        if not a:
            raise ApiError("ACCOUNT_NOT_FOUND")
        if a["email_confirmed"]:
            raise ApiError("EMAIL_ALREADY_CONFIRMED")
        conn.execute("UPDATE accounts SET email_confirmed = true WHERE id = %s", (a["id"],))
    return {"data": {"emailConfirmed": True}}


@router.post("/auth/password-reset", summary="4. Восстановление пароля",
             response_model=s.Envelope[s.PasswordChangedOut],
             responses=errors(*GUEST_ERRORS, "EMAIL_NOT_CONFIRMED", "ACCOUNT_NOT_FOUND"))
def password_reset(body: s.PasswordResetIn):
    """**Доступ:** Гость. **Заголовки:** `Content-Type: application/json`.

    Меняет пароль учётной записи с подтверждённым email и снимает флаг входа."""
    with connection() as conn:
        a = conn.execute("SELECT id, email_confirmed FROM accounts WHERE email = %s FOR UPDATE",
                         (body.email,)).fetchone()
        if not a:
            raise ApiError("ACCOUNT_NOT_FOUND")
        if not a["email_confirmed"]:
            raise ApiError("EMAIL_NOT_CONFIRMED")
        conn.execute("UPDATE accounts SET password_hash = %s, is_logged_in = false WHERE id = %s",
                     (hash_password(body.newPassword), a["id"]))
    return {"data": {"passwordChanged": True}}


@router.get("/account", summary="5. Своя учётная запись", response_model=s.Envelope[s.AccountOut],
            responses=errors(protected=True))
def get_account(account: dict = Depends(current_account)):
    """**Доступ:** Пользователь, Оператор, Администратор. **Заголовки:** `X-User-Id`."""
    return {"data": account_out(account)}


@router.post("/auth/logout", summary="6. Выход", response_model=s.Envelope[s.LoggedOutOut],
             responses=errors(protected=True))
def logout(account: dict = Depends(current_account)):
    """**Доступ:** Пользователь, Оператор, Администратор. **Заголовки:** `X-User-Id`. Тело пустое."""
    with connection() as conn:
        conn.execute("UPDATE accounts SET is_logged_in = false WHERE id = %s", (account["id"],))
    return {"data": {"loggedOut": True}}
