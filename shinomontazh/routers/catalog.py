"""Endpoint-ы 7–12: справочник статусов и прайс-лист услуг."""
from typing import Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Security
from psycopg.errors import ForeignKeyViolation, RestrictViolation, UniqueViolation

from .. import schemas as s
from ..db import connection
from ..errors import ApiError
from ..openapi import errors
from ..security import current_account, user_id_header

router = APIRouter(prefix="/api/v1")
# X-User-Id необязателен: нужен только Администратору, чтобы видеть снятые услуги.
OPTIONAL_AUTH = {"security": [{}, {"XUserId": []}]}


def service_out(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "description": r["description"],
            "basePrice": r["base_price"], "pricePerInch": r["price_per_inch"],
            "isActive": r["is_active"], "createdAt": r["created_at"], "updatedAt": r["updated_at"]}


def is_admin(request: Request) -> bool:
    account = request.state.account
    return bool(account) and account["role"] == "ADMIN"


@router.get("/order-statuses", tags=["Справочник и услуги"], summary="7. Статусы заказа",
            response_model=s.Envelope[list[s.StatusOut]], responses=errors())
def order_statuses():
    """**Доступ:** все. Статусы в порядке следования; если их нет — пустой массив."""
    with connection() as conn:
        rows = conn.execute('SELECT code, title, sort_order AS "sortOrder" FROM order_statuses '
                            "ORDER BY sort_order").fetchall()
    return {"data": rows}


@router.get("/services", tags=["Справочник и услуги"], summary="8. Прайс-лист",
            response_model=s.Envelope[list[s.ServiceOut]], responses=errors("VALIDATION_ERROR"),
            openapi_extra=OPTIONAL_AUTH)
def list_services(request: Request,
                  includeInactive: bool = Query(False, description="Показать и снятые с продажи (только Администратор)"),
                  _: Optional[str] = Security(user_id_header)):
    """**Доступ:** все. **Заголовки:** `X-User-Id` необязателен."""
    show_all = includeInactive and is_admin(request)
    with connection() as conn:
        rows = conn.execute("SELECT * FROM services WHERE is_active OR %s ORDER BY id", (show_all,)).fetchall()
    return {"data": [service_out(r) for r in rows]}


@router.get("/services/{service_id}", tags=["Справочник и услуги"], summary="9. Одна услуга",
            response_model=s.Envelope[Union[s.ServiceOut, s.EmptyObject]], responses=errors("VALIDATION_ERROR"),
            openapi_extra=OPTIONAL_AUTH)
def get_service(service_id: UUID, request: Request, _: Optional[str] = Security(user_id_header)):
    """**Доступ:** все. Нет услуги (или она снята, а запрос не от Администратора) — `{"data": {}}`."""
    with connection() as conn:
        row = conn.execute("SELECT * FROM services WHERE id = %s", (service_id,)).fetchone()
    if not row or (not row["is_active"] and not is_admin(request)):
        return {"data": {}}
    return {"data": service_out(row)}


@router.post("/services", status_code=201, tags=["Справочник и услуги"], summary="10. Создание услуги",
             response_model=s.Envelope[s.ServiceOut],
             responses=errors("VALIDATION_ERROR", "FORBIDDEN", "SERVICE_ALREADY_EXISTS", protected=True))
def create_service(body: s.ServiceCreate, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `Content-Type: application/json`, `X-User-Id`."""
    try:
        with connection() as conn:
            row = conn.execute(
                "INSERT INTO services (name, description, base_price, price_per_inch, is_active) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING *",
                (body.name, body.description, body.basePrice, body.pricePerInch, body.isActive),
            ).fetchone()
    except UniqueViolation:
        raise ApiError("SERVICE_ALREADY_EXISTS")
    return {"data": service_out(row)}


@router.patch("/services/{service_id}", tags=["Справочник и услуги"],
              summary="11. Редактирование услуги и снятие с продажи",
              response_model=s.Envelope[s.ServiceOut],
              responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", "SERVICE_ALREADY_EXISTS",
                               protected=True))
def update_service(service_id: UUID, body: s.ServicePatch, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Передаются только изменяемые поля. Цены в существующих заказах не меняются."""
    columns = {"name": "name", "description": "description", "basePrice": "base_price",
               "pricePerInch": "price_per_inch", "isActive": "is_active"}
    changes = {columns[k]: v for k, v in body.model_dump(include=body.model_fields_set).items()}
    # Имена столбцов взяты из фиксированного словаря columns, значения передаются параметрами.
    assignments = ", ".join(f"{column} = %s" for column in changes)
    try:
        with connection() as conn:
            row = conn.execute(f"UPDATE services SET {assignments} WHERE id = %s RETURNING *",
                               (*changes.values(), service_id)).fetchone()
    except UniqueViolation:
        raise ApiError("SERVICE_ALREADY_EXISTS")
    if not row:
        raise ApiError("NOT_FOUND", "Услуга не найдена")
    return {"data": service_out(row)}


@router.delete("/services/{service_id}", tags=["Справочник и услуги"], summary="12. Удаление услуги",
               response_model=s.Envelope[s.DeletedOut],
               responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", "SERVICE_IN_USE", protected=True))
def delete_service(service_id: UUID, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `X-User-Id`.

    Услугу, которая есть в заказах, удалить нельзя — её снимают с продажи (`isActive = false`)."""
    try:
        with connection() as conn:
            row = conn.execute("DELETE FROM services WHERE id = %s RETURNING id", (service_id,)).fetchone()
    except (ForeignKeyViolation, RestrictViolation):  # код зависит от версии PostgreSQL
      raise ApiError("SERVICE_IN_USE")
    if not row:
        raise ApiError("NOT_FOUND", "Услуга не найдена")
    return {"data": {"deleted": True}}
