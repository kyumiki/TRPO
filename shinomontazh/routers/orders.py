"""Endpoint-ы 13–24: заказы и позиции заказа."""
from typing import Optional, Union
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from .. import pricing
from .. import schemas as s
from ..db import connection
from ..errors import ApiError, invalid
from ..openapi import errors
from ..security import current_account

router = APIRouter(prefix="/api/v1")
ORDERS = ["Заказы"]
ITEMS = ["Позиции заказа"]

TRANSITIONS = {
    "NEW": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"IN_PROGRESS", "CANCELLED"},
    "IN_PROGRESS": {"COMPLETED", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}
EDIT_ERRORS = ("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", "ORDER_NOT_EDITABLE")


# ---------- чтение ----------

def item_out(r: dict) -> dict:
    return {"id": r["id"], "serviceId": r["service_id"], "serviceName": r["service_name"],
            "quantity": r["quantity"], "unitPrice": r["unit_price"],
            "discountPercent": pricing.discount_percent(r["quantity"]),
            "lineTotal": pricing.line_total(r["unit_price"], r["quantity"])}


def load_orders(conn, where: str = "TRUE", params: tuple = ()) -> list[dict]:
    """Заказы с позициями и стоимостью. where задаётся только из кода, значения — через params."""
    orders = conn.execute(
        "SELECT o.*, st.title AS status_title FROM orders o "
        "JOIN order_statuses st ON st.code = o.status_code "
        f"WHERE {where} ORDER BY o.created_at, o.id", params).fetchall()
    items: dict[UUID, list] = {o["id"]: [] for o in orders}
    if orders:
        for r in conn.execute(
                "SELECT i.*, sv.name AS service_name FROM order_items i "
                "JOIN services sv ON sv.id = i.service_id "
                "WHERE i.order_id = ANY(%s) ORDER BY i.created_at, i.id", (list(items),)):
            items[r["order_id"]].append(item_out(r))

    result = []
    for o in orders:
        lines = items[o["id"]]
        total = None if o["status_code"] == "CANCELLED" else sum((i["lineTotal"] for i in lines), Decimal("0"))
        result.append({
            "id": o["id"], "accountId": o["account_id"], "status": o["status_code"],
            "statusTitle": o["status_title"], "vehiclePlate": o["vehicle_plate"],
            "wheelRadius": o["wheel_radius"], "scheduledAt": o["scheduled_at"], "comment": o["comment"],
            "completedAt": o["completed_at"], "items": lines, "totalPrice": total,
            "createdAt": o["created_at"], "updatedAt": o["updated_at"]})
    return result


def load_order(conn, order_id: UUID) -> Optional[dict]:
    found = load_orders(conn, "o.id = %s", (order_id,))
    return found[0] if found else None


def check_owner(account: dict, owner_id: UUID) -> None:
    """403: Пользователь работает только со своими заказами."""
    if account["role"] == "USER" and owner_id != account["id"]:
        raise ApiError("FORBIDDEN", "Заказ принадлежит другому пользователю")


def lock_order(conn, order_id: UUID, account: dict) -> dict:
    """Блокирует строку заказа до конца транзакции: 404, затем 403 для чужого."""
    order = conn.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,)).fetchone()
    if not order:
        raise ApiError("NOT_FOUND", "Заказ не найден")
    check_owner(account, order["account_id"])
    return order


def check_editable(account: dict, order: dict) -> None:
    allowed = ({"NEW"} if account["role"] == "USER" else {"NEW", "CONFIRMED", "IN_PROGRESS"})
    if order["status_code"] not in allowed:
        raise ApiError("ORDER_NOT_EDITABLE")


def active_service(conn, service_id: UUID) -> dict:
    service = conn.execute("SELECT * FROM services WHERE id = %s FOR SHARE", (service_id,)).fetchone()
    if not service:
        raise ApiError("NOT_FOUND", "Услуга не найдена")
    if not service["is_active"]:
        raise ApiError("SERVICE_INACTIVE")
    return service


def insert_item(conn, order_id: UUID, service: dict, quantity: int, radius: int) -> None:
    conn.execute(
        "INSERT INTO order_items (order_id, service_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
        (order_id, service["id"], quantity,
         pricing.unit_price(service["base_price"], service["price_per_inch"], radius)))


def touch(conn, order_id: UUID) -> None:
    """Изменение позиций считается изменением заказа (updated_at ставит триггер)."""
    conn.execute("UPDATE orders SET updated_at = now() WHERE id = %s", (order_id,))


# ---------- заказы ----------

@router.get("/orders", tags=ORDERS, summary="13. Список заказов", response_model=s.Envelope[list[s.OrderOut]],
            responses=errors("VALIDATION_ERROR", protected=True))
def list_orders(status: Optional[s.StatusCode] = Query(None, description="Фильтр по коду статуса"),
                accountId: Optional[UUID] = Query(None, description="Фильтр по клиенту (Оператор и Администратор)"),
                account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (только свои), Оператор и Администратор (все). **Заголовки:** `X-User-Id`."""
    conditions, params = ["TRUE"], []
    if account["role"] == "USER":
        accountId = account["id"]
    if accountId:
        conditions.append("o.account_id = %s")
        params.append(accountId)
    if status:
        conditions.append("o.status_code = %s")
        params.append(status)
    with connection() as conn:
        return {"data": load_orders(conn, " AND ".join(conditions), tuple(params))}


@router.get("/orders/{order_id}", tags=ORDERS, summary="14. Один заказ",
            response_model=s.Envelope[Union[s.OrderOut, s.EmptyObject]],
            responses=errors("VALIDATION_ERROR", "FORBIDDEN", protected=True))
def get_order(order_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (только свой), Оператор, Администратор. **Заголовки:** `X-User-Id`.

    Заказа нет — `{"data": {}}`."""
    with connection() as conn:
        order = load_order(conn, order_id)
    if not order:
        return {"data": {}}
    check_owner(account, order["accountId"])
    return {"data": order}


@router.post("/orders", status_code=201, tags=ORDERS, summary="15. Создание заказа",
             response_model=s.Envelope[s.OrderOut],
             responses=errors("VALIDATION_ERROR", "FORBIDDEN", "ACCOUNT_NOT_FOUND", "NOT_FOUND",
                              "SERVICE_INACTIVE", protected=True))
def create_order(body: s.OrderCreate, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (для себя), Оператор и Администратор (для клиента, `accountId` обязателен).
    **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Заказ создаётся в статусе NEW, цены позиций фиксируются, стоимость считается автоматически."""
    with connection() as conn:
        if account["role"] == "USER":
            if body.accountId and body.accountId != account["id"]:
                raise ApiError("FORBIDDEN", "Нельзя создать заказ для другого пользователя")
            owner_id = account["id"]
        else:
            if not body.accountId:
                raise invalid("accountId", "Обязательное поле для Оператора и Администратора")
            if not conn.execute("SELECT 1 FROM accounts WHERE id = %s AND role = 'USER'",
                                (body.accountId,)).fetchone():
                raise ApiError("ACCOUNT_NOT_FOUND", "Клиент не найден")
            owner_id = body.accountId

        order_id = conn.execute(
            "INSERT INTO orders (account_id, status_code, vehicle_plate, wheel_radius, scheduled_at, comment) "
            "VALUES (%s, 'NEW', %s, %s, %s, %s) RETURNING id",
            (owner_id, body.vehiclePlate, body.wheelRadius, body.scheduledAt, body.comment),
        ).fetchone()["id"]
        for item in body.items:
            insert_item(conn, order_id, active_service(conn, item.serviceId), item.quantity, body.wheelRadius)
        return {"data": load_order(conn, order_id)}


@router.patch("/orders/{order_id}", tags=ORDERS, summary="16. Редактирование заказа",
              response_model=s.Envelope[s.OrderOut], responses=errors(*EDIT_ERRORS, protected=True))
def update_order(order_id: UUID, body: s.OrderPatch, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (свой заказ в статусе NEW), Оператор и Администратор (пока заказ не
    COMPLETED и не CANCELLED). **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    При смене `wheelRadius` цены позиций пересчитываются."""
    columns = {"vehiclePlate": "vehicle_plate", "wheelRadius": "wheel_radius",
               "scheduledAt": "scheduled_at", "comment": "comment"}
    changes = {columns[k]: v for k, v in body.model_dump(include=body.model_fields_set).items()}
    assignments = ", ".join(f"{column} = %s" for column in changes)
    with connection() as conn:
        order = lock_order(conn, order_id, account)
        check_editable(account, order)
        conn.execute(f"UPDATE orders SET {assignments} WHERE id = %s", (*changes.values(), order_id))
        if body.wheelRadius is not None and body.wheelRadius != order["wheel_radius"]:
            conn.execute(
                "UPDATE order_items i SET unit_price = sv.base_price + sv.price_per_inch * %s "
                "FROM services sv WHERE sv.id = i.service_id AND i.order_id = %s",
                (body.wheelRadius, order_id))
        return {"data": load_order(conn, order_id)}


def set_status(conn, order: dict, status: str) -> dict:
    if status not in TRANSITIONS[order["status_code"]]:
        raise ApiError("INVALID_STATUS_TRANSITION",
                       f"Переход {order['status_code']} → {status} недопустим")
    conn.execute(
        "UPDATE orders SET status_code = %s, completed_at = CASE WHEN %s THEN now() END WHERE id = %s",
        (status, status == "COMPLETED", order["id"]))
    return load_order(conn, order["id"])


@router.patch("/orders/{order_id}/status", tags=ORDERS, summary="17. Изменение статуса заказа",
              response_model=s.Envelope[s.OrderOut],
              responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", "INVALID_STATUS_TRANSITION",
                               protected=True))
def change_status(order_id: UUID, body: s.StatusIn, account: dict = Depends(current_account)):
    """**Доступ:** Оператор, Администратор. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    NEW → CONFIRMED → IN_PROGRESS → COMPLETED; отмена из любого незавершённого статуса."""
    with connection() as conn:
        return {"data": set_status(conn, lock_order(conn, order_id, account), body.status)}


@router.post("/orders/{order_id}/cancel", tags=ORDERS, summary="18. Отмена своего заказа",
             response_model=s.Envelope[s.OrderOut],
             responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", "INVALID_STATUS_TRANSITION",
                              protected=True))
def cancel_order(order_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь. **Заголовки:** `X-User-Id`. Тело пустое. Только из NEW и CONFIRMED."""
    with connection() as conn:
        order = lock_order(conn, order_id, account)
        if order["status_code"] not in ("NEW", "CONFIRMED"):
            raise ApiError("INVALID_STATUS_TRANSITION", "Из этого статуса отмена недоступна")
        return {"data": set_status(conn, order, "CANCELLED")}


@router.delete("/orders/{order_id}", tags=ORDERS, summary="19. Удаление заказа",
               response_model=s.Envelope[s.DeletedOut],
               responses=errors("VALIDATION_ERROR", "FORBIDDEN", "NOT_FOUND", protected=True))
def delete_order(order_id: UUID, _: dict = Depends(current_account)):
    """**Доступ:** Администратор. **Заголовки:** `X-User-Id`. Позиции удаляются каскадно."""
    with connection() as conn:
        row = conn.execute("DELETE FROM orders WHERE id = %s RETURNING id", (order_id,)).fetchone()
    if not row:
        raise ApiError("NOT_FOUND", "Заказ не найден")
    return {"data": {"deleted": True}}


# ---------- позиции ----------

@router.get("/orders/{order_id}/items", tags=ITEMS, summary="20. Список позиций заказа",
            response_model=s.Envelope[list[s.OrderItemOut]],
            responses=errors("VALIDATION_ERROR", "FORBIDDEN", protected=True))
def list_items(order_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (свой заказ), Оператор, Администратор. **Заголовки:** `X-User-Id`."""
    with connection() as conn:
        order = load_order(conn, order_id)
    if not order:
        return {"data": []}
    check_owner(account, order["accountId"])
    return {"data": order["items"]}


@router.get("/orders/{order_id}/items/{item_id}", tags=ITEMS, summary="21. Одна позиция заказа",
            response_model=s.Envelope[Union[s.OrderItemOut, s.EmptyObject]],
            responses=errors("VALIDATION_ERROR", "FORBIDDEN", protected=True))
def get_item(order_id: UUID, item_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** Пользователь (свой заказ), Оператор, Администратор. **Заголовки:** `X-User-Id`.

    Позиции нет или она из другого заказа — `{"data": {}}`."""
    with connection() as conn:
        order = load_order(conn, order_id)
    if not order:
        return {"data": {}}
    check_owner(account, order["accountId"])
    return {"data": next((i for i in order["items"] if i["id"] == item_id), {})}


@router.post("/orders/{order_id}/items", status_code=201, tags=ITEMS, summary="22. Добавление позиции",
             response_model=s.Envelope[s.OrderOut],
             responses=errors(*EDIT_ERRORS, "SERVICE_INACTIVE", "DUPLICATE_ITEM", protected=True))
def add_item(order_id: UUID, body: s.OrderItemIn, account: dict = Depends(current_account)):
    """**Доступ:** как при редактировании заказа. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Цена за колесо и скидка 10 % (от 4 колёс) рассчитываются автоматически."""
    with connection() as conn:
        order = lock_order(conn, order_id, account)
        check_editable(account, order)
        service = active_service(conn, body.serviceId)
        if conn.execute("SELECT 1 FROM order_items WHERE order_id = %s AND service_id = %s",
                        (order_id, body.serviceId)).fetchone():
            raise ApiError("DUPLICATE_ITEM")
        insert_item(conn, order_id, service, body.quantity, order["wheel_radius"])
        touch(conn, order_id)
        return {"data": load_order(conn, order_id)}


@router.patch("/orders/{order_id}/items/{item_id}", tags=ITEMS, summary="23. Редактирование позиции",
              response_model=s.Envelope[s.OrderOut], responses=errors(*EDIT_ERRORS, protected=True))
def update_item(order_id: UUID, item_id: UUID, body: s.ItemPatch, account: dict = Depends(current_account)):
    """**Доступ:** как при редактировании заказа. **Заголовки:** `Content-Type: application/json`, `X-User-Id`.

    Меняется только количество колёс; скидка и стоимость пересчитываются."""
    with connection() as conn:
        order = lock_order(conn, order_id, account)
        check_editable(account, order)
        if not conn.execute("UPDATE order_items SET quantity = %s WHERE id = %s AND order_id = %s RETURNING id",
                            (body.quantity, item_id, order_id)).fetchone():
            raise ApiError("NOT_FOUND", "Позиция не найдена")
        touch(conn, order_id)
        return {"data": load_order(conn, order_id)}


@router.delete("/orders/{order_id}/items/{item_id}", tags=ITEMS, summary="24. Удаление позиции",
               response_model=s.Envelope[s.OrderOut],
               responses=errors(*EDIT_ERRORS, "ORDER_EMPTY", protected=True))
def delete_item(order_id: UUID, item_id: UUID, account: dict = Depends(current_account)):
    """**Доступ:** как при редактировании заказа. **Заголовки:** `X-User-Id`.

    Последнюю позицию удалить нельзя — заказ нужно отменить."""
    with connection() as conn:
        order = lock_order(conn, order_id, account)
        check_editable(account, order)
        ids = [r["id"] for r in conn.execute("SELECT id FROM order_items WHERE order_id = %s", (order_id,))]
        if item_id not in ids:
            raise ApiError("NOT_FOUND", "Позиция не найдена")
        if len(ids) == 1:
            raise ApiError("ORDER_EMPTY")
        conn.execute("DELETE FROM order_items WHERE id = %s", (item_id,))
        touch(conn, order_id)
        return {"data": load_order(conn, order_id)}
