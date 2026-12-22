"""Интеграционные тесты сервера «Шиномонтаж». Нужна запущенная PostgreSQL.

ВНИМАНИЕ: перед тестами БД из DATABASE_URL пересоздаётся с тестовыми данными.
"""
import pytest
from fastapi.testclient import TestClient

from db import init_db
from shinomontazh import config
from TRPOserver import app

API = "/api/v1"


def uid(digit: str, number: int) -> str:
    return f"{digit * 8}-{digit * 4}-4{digit * 3}-8{digit * 3}-{digit * 9}{number}"


ADMIN, OPERATOR, BLOCKED = uid("1", 101), uid("2", 201), uid("2", 202)
IVANOV, PETROV, SIDOROVA = uid("3", 301), uid("3", 302), uid("3", 303)
SVC_MOUNT, SVC_BALANCE, SVC_PUNCTURE, SVC_OFF = uid("4", 402), uid("4", 403), uid("4", 405), uid("4", 408)
NEW, IN_WORK, DONE, PETROV_NEW, CANCELLED = (uid("5", n) for n in range(501, 506))


@pytest.fixture(scope="module")
def client():
    config.RATE_LIMIT = 100_000
    init_db.main()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def fresh_data(client):
    init_db.main()


def login(client, email, password="User12345!"):
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-User-Id": r.json()["data"]["id"]}


@pytest.fixture
def user(client):
    return login(client, "ivanov@tire.example")


@pytest.fixture
def operator(client):
    return login(client, "operator@tire.example", "Operator12345!")


@pytest.fixture
def admin(client):
    return login(client, "admin@tire.example", "Admin12345!")


def check(response, status, code=None):
    assert response.status_code == status, response.text
    if code:
        assert response.json()["error"]["code"] == code, response.text
        return response.json()["error"]
    return response.json()["data"]


def order_body(**changes):
    body = {"vehiclePlate": "1111 aa-7", "wheelRadius": 16, "scheduledAt": "2030-07-01T09:30:00+03:00",
            "items": [{"serviceId": SVC_BALANCE, "quantity": 4}]}
    return body | changes


# ---------- авторизация ----------

def test_register_confirm_login_logout(client):
    new = {"email": "New.User@tire.example", "password": "User12345!", "fullName": "Новиков Павел"}
    assert check(client.post(f"{API}/auth/register", json=new), 201)["email"] == "new.user@tire.example"
    check(client.post(f"{API}/auth/register", json=new), 409, "EMAIL_ALREADY_EXISTS")
    creds = {"email": "new.user@tire.example", "password": "User12345!"}
    check(client.post(f"{API}/auth/login", json=creds), 403, "EMAIL_NOT_CONFIRMED")
    email = {"email": creds["email"]}
    check(client.post(f"{API}/auth/confirm-email", json=email), 200)
    check(client.post(f"{API}/auth/confirm-email", json=email), 409, "EMAIL_ALREADY_CONFIRMED")
    headers = login(client, creds["email"])
    assert check(client.get(f"{API}/account", headers=headers), 200)["role"] == "USER"
    check(client.post(f"{API}/auth/login", json=creds, headers=headers), 403, "ALREADY_AUTHENTICATED")
    check(client.post(f"{API}/auth/logout", headers=headers), 200)
    check(client.post(f"{API}/auth/logout", headers=headers), 401, "UNAUTHORIZED")


def test_auth_errors(client):
    check(client.post(f"{API}/auth/login", json={"email": "ivanov@tire.example", "password": "no"}),
          401, "INVALID_CREDENTIALS")
    check(client.post(f"{API}/auth/login", json={"email": "operator2@tire.example", "password": "Operator12345!"}),
          403, "ACCOUNT_BLOCKED")
    for body in ({}, {"email": "bad", "password": "x"}):
        check(client.post(f"{API}/auth/login", json=body), 400, "VALIDATION_ERROR")
    weak = {"email": "a@b.cc", "password": "abcdefgh", "fullName": " ", "extra": 1}
    fields = {d["field"] for d in check(client.post(f"{API}/auth/register", json=weak), 400,
                                        "VALIDATION_ERROR")["details"]}
    assert fields == {"password", "fullName", "extra"}
    r = client.post(f"{API}/auth/login", content="{oops", headers={"Content-Type": "application/json"})
    check(r, 400, "VALIDATION_ERROR")


def test_password_reset(client, user):
    body = {"email": "ivanov@tire.example", "newPassword": "User98765!"}
    check(client.post(f"{API}/auth/password-reset", json=body), 200)
    check(client.get(f"{API}/account", headers=user), 401, "UNAUTHORIZED")
    login(client, "ivanov@tire.example", "User98765!")
    check(client.post(f"{API}/auth/password-reset", json=body | {"email": "sidorova@tire.example"}),
          403, "EMAIL_NOT_CONFIRMED")
    check(client.post(f"{API}/auth/password-reset", json=body | {"email": "no@tire.example"}),
          404, "ACCOUNT_NOT_FOUND")


# ---------- услуги ----------

def test_public_catalog(client, admin):
    assert [x["code"] for x in check(client.get(f"{API}/order-statuses"), 200)] == [
        "NEW", "CONFIRMED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
    assert len(check(client.get(f"{API}/services?includeInactive=true"), 200)) == 7
    assert len(check(client.get(f"{API}/services?includeInactive=true", headers=admin), 200)) == 8
    assert check(client.get(f"{API}/services/{SVC_OFF}"), 200) == {}
    assert check(client.get(f"{API}/services/{SVC_OFF}", headers=admin), 200)["isActive"] is False
    assert check(client.get(f"{API}/services/{SVC_MOUNT}"), 200)["basePrice"] == 150.0
    check(client.get(f"{API}/services/abc"), 400, "VALIDATION_ERROR")
    check(client.get(f"{API}/services?includeInactive=maybe"), 400, "VALIDATION_ERROR")


def test_service_management(client, admin, operator):
    body = {"name": "Замена вентиля", "basePrice": 80.00}
    check(client.post(f"{API}/services", json=body), 401, "UNAUTHORIZED")
    check(client.post(f"{API}/services", json=body, headers=operator), 403, "FORBIDDEN")
    created = check(client.post(f"{API}/services", json=body, headers=admin), 201)
    check(client.post(f"{API}/services", json=body | {"name": "ЗАМЕНА ВЕНТИЛЯ"}, headers=admin),
          409, "SERVICE_ALREADY_EXISTS")
    for bad in ({"basePrice": -1}, {"basePrice": 1.005}, {"basePrice": "80"}, {"basePrice": True}):
        check(client.post(f"{API}/services", json=body | bad, headers=admin), 400, "VALIDATION_ERROR")
    url = f"{API}/services/{created['id']}"
    changed = check(client.patch(url, json={"basePrice": 90.5, "isActive": False}, headers=admin), 200)
    assert (changed["basePrice"], changed["isActive"]) == (90.5, False)
    check(client.patch(url, json={}, headers=admin), 400, "VALIDATION_ERROR")
    check(client.patch(url, json={"name": None}, headers=admin), 400, "VALIDATION_ERROR")
    check(client.patch(url, json={"name": None, "nullable": ["name"]}, headers=admin), 400, "VALIDATION_ERROR")
    check(client.delete(url, headers=admin), 200)
    check(client.delete(url, headers=admin), 404, "NOT_FOUND")
    check(client.delete(f"{API}/services/{SVC_MOUNT}", headers=admin), 409, "SERVICE_IN_USE")


# ---------- заказы ----------

def test_seed_totals(client, admin):
    totals = {o["id"]: o["totalPrice"] for o in check(client.get(f"{API}/orders", headers=admin), 200)}
    assert totals == {NEW: 3564.0, IN_WORK: 936.0, DONE: 300.0, PETROV_NEW: 2500.0, CANCELLED: None}


def test_visibility(client, user, operator):
    assert len(check(client.get(f"{API}/orders?accountId={PETROV}", headers=user), 200)) == 3
    assert len(check(client.get(f"{API}/orders?accountId={PETROV}", headers=operator), 200)) == 2
    assert len(check(client.get(f"{API}/orders?status=NEW", headers=operator), 200)) == 2
    check(client.get(f"{API}/orders?status=X", headers=operator), 400, "VALIDATION_ERROR")
    check(client.get(f"{API}/orders/{PETROV_NEW}", headers=user), 403, "FORBIDDEN")
    check(client.get(f"{API}/orders/{PETROV_NEW}/items", headers=user), 403, "FORBIDDEN")
    assert check(client.get(f"{API}/orders/{uid('9', 999)}", headers=user), 200) == {}
    assert check(client.get(f"{API}/orders/{uid('9', 999)}/items", headers=user), 200) == []
    assert check(client.get(f"{API}/orders/{NEW}/items/{uid('6', 605)}", headers=user), 200) == {}
    assert check(client.get(f"{API}/orders/{NEW}/items/{uid('6', 601)}", headers=user), 200)["lineTotal"] == 1980.0


def test_create_order(client, user, operator):
    order = check(client.post(f"{API}/orders", json=order_body(), headers=user), 201)
    assert (order["status"], order["vehiclePlate"], order["totalPrice"]) == ("NEW", "1111 AA-7", 1584.0)
    check(client.post(f"{API}/orders", json=order_body(accountId=PETROV), headers=user), 403, "FORBIDDEN")
    check(client.post(f"{API}/orders", json=order_body(), headers=operator), 400, "VALIDATION_ERROR")
    check(client.post(f"{API}/orders", json=order_body(accountId=OPERATOR), headers=operator),
          404, "ACCOUNT_NOT_FOUND")
    check(client.post(f"{API}/orders", json=order_body(accountId=PETROV), headers=operator), 201)


@pytest.mark.parametrize("changes,status,code", [
    ({"wheelRadius": 25}, 400, "VALIDATION_ERROR"),
    ({"wheelRadius": "16"}, 400, "VALIDATION_ERROR"),
    ({"scheduledAt": "2020-01-01T10:00:00+03:00"}, 400, "VALIDATION_ERROR"),
    ({"scheduledAt": "2030-01-01T10:00:00"}, 400, "VALIDATION_ERROR"),
    ({"vehiclePlate": "<>"}, 400, "VALIDATION_ERROR"),
    ({"items": []}, 400, "VALIDATION_ERROR"),
    ({"items": [{"serviceId": SVC_BALANCE}, {"serviceId": SVC_BALANCE}]}, 400, "VALIDATION_ERROR"),
    ({"items": [{"serviceId": SVC_BALANCE, "quantity": 21}]}, 400, "VALIDATION_ERROR"),
    ({"items": [{"serviceId": uid("9", 999)}]}, 404, "NOT_FOUND"),
    ({"items": [{"serviceId": SVC_BALANCE}, {"serviceId": SVC_OFF}]}, 409, "SERVICE_INACTIVE"),
])
def test_create_order_errors(client, user, changes, status, code):
    check(client.post(f"{API}/orders", json=order_body(**changes), headers=user), status, code)
    assert len(check(client.get(f"{API}/orders", headers=user), 200)) == 3  # откат транзакции


def test_update_order_recalculates(client, user, admin):
    client.patch(f"{API}/services/{SVC_MOUNT}", json={"basePrice": 1000}, headers=admin)
    same = check(client.patch(f"{API}/orders/{NEW}", json={"wheelRadius": 16, "comment": None}, headers=user), 200)
    assert same["totalPrice"] == 3564.0 and same["comment"] is None  # цена в заказе зафиксирована
    changed = check(client.patch(f"{API}/orders/{NEW}", json={"wheelRadius": 17}, headers=user), 200)
    assert changed["items"][0]["unitPrice"] == 1425.0  # 1000 + 25 × 17
    check(client.patch(f"{API}/orders/{IN_WORK}", json={"comment": "x"}, headers=user), 409, "ORDER_NOT_EDITABLE")
    check(client.patch(f"{API}/orders/{PETROV_NEW}", json={"comment": "x"}, headers=user), 403, "FORBIDDEN")
    check(client.patch(f"{API}/orders/{DONE}", json={"comment": "x"}, headers=admin), 409, "ORDER_NOT_EDITABLE")
    check(client.patch(f"{API}/orders/{uid('9', 999)}", json={"comment": "x"}, headers=admin), 404, "NOT_FOUND")


def test_status_flow(client, user, operator):
    url = f"{API}/orders/{NEW}/status"
    check(client.patch(url, json={"status": "CONFIRMED"}, headers=user), 403, "FORBIDDEN")
    check(client.patch(url, json={"status": "COMPLETED"}, headers=operator), 409, "INVALID_STATUS_TRANSITION")
    for status in ("CONFIRMED", "IN_PROGRESS", "COMPLETED"):
        order = check(client.patch(url, json={"status": status}, headers=operator), 200)
    assert order["completedAt"] is not None
    check(client.patch(url, json={"status": "CANCELLED"}, headers=operator), 409, "INVALID_STATUS_TRANSITION")


def test_cancel_and_delete(client, user, operator, admin):
    check(client.post(f"{API}/orders/{NEW}/cancel", headers=operator), 403, "FORBIDDEN")
    check(client.post(f"{API}/orders/{PETROV_NEW}/cancel", headers=user), 403, "FORBIDDEN")
    check(client.post(f"{API}/orders/{IN_WORK}/cancel", headers=user), 409, "INVALID_STATUS_TRANSITION")
    assert check(client.post(f"{API}/orders/{NEW}/cancel", headers=user), 200)["totalPrice"] is None
    check(client.delete(f"{API}/orders/{NEW}", headers=operator), 403, "FORBIDDEN")
    check(client.delete(f"{API}/orders/{NEW}", headers=admin), 200)
    check(client.delete(f"{API}/orders/{NEW}", headers=admin), 404, "NOT_FOUND")


def test_items(client, user):
    items = f"{API}/orders/{NEW}/items"
    order = check(client.post(items, json={"serviceId": SVC_PUNCTURE}, headers=user), 201)
    assert order["totalPrice"] == 3864.0
    check(client.post(items, json={"serviceId": SVC_PUNCTURE}, headers=user), 409, "DUPLICATE_ITEM")
    check(client.post(items, json={"serviceId": SVC_OFF}, headers=user), 409, "SERVICE_INACTIVE")
    order = check(client.patch(f"{items}/{uid('6', 601)}", json={"quantity": 2}, headers=user), 200)
    assert order["items"][0]["discountPercent"] == 0 and order["totalPrice"] == 2984.0
    check(client.patch(f"{items}/{uid('6', 605)}", json={"quantity": 2}, headers=user), 404, "NOT_FOUND")
    for item in order["items"][:2]:
        check(client.delete(f"{items}/{item['id']}", headers=user), 200)
    last = order["items"][2]["id"]
    check(client.delete(f"{items}/{last}", headers=user), 409, "ORDER_EMPTY")


# ---------- пользователи и операторы ----------

def test_users_access(client, user, operator, admin):
    check(client.get(f"{API}/users", headers=user), 403, "FORBIDDEN")
    assert len(check(client.get(f"{API}/users", headers=operator), 200)) == 3
    check(client.get(f"{API}/users?role=OPERATOR", headers=operator), 403, "FORBIDDEN")
    check(client.get(f"{API}/users?role=ADMIN", headers=admin), 400, "VALIDATION_ERROR")
    assert len(check(client.get(f"{API}/users?role=OPERATOR", headers=admin), 200)) == 2
    check(client.get(f"{API}/users/{BLOCKED}", headers=operator), 403, "FORBIDDEN")
    assert check(client.get(f"{API}/users/{ADMIN}", headers=admin), 200) == {}
    assert "passwordHash" not in check(client.get(f"{API}/users/{SIDOROVA}", headers=operator), 200)


def test_users_management(client, operator, admin):
    new = {"role": "OPERATOR", "email": "operator3@tire.example", "password": "Operator12345!", "fullName": "Волков"}
    check(client.post(f"{API}/users", json=new, headers=operator), 403, "FORBIDDEN")
    check(client.post(f"{API}/users", json=new | {"role": "ADMIN"}, headers=admin), 400, "VALIDATION_ERROR")
    created = check(client.post(f"{API}/users", json=new, headers=admin), 201)
    check(client.post(f"{API}/users", json=new, headers=admin), 409, "EMAIL_ALREADY_EXISTS")
    third = login(client, new["email"], new["password"])

    url = f"{API}/users/{created['id']}"
    check(client.patch(url, json={"fullName": "X"}, headers=operator), 403, "FORBIDDEN")
    check(client.patch(f"{API}/users/{IVANOV}", json={"password": "User12345!"}, headers=admin),
          400, "VALIDATION_ERROR")
    check(client.patch(f"{API}/users/{IVANOV}", json={"role": "ADMIN"}, headers=operator), 400, "VALIDATION_ERROR")
    assert check(client.patch(f"{API}/users/{IVANOV}", json={"phone": None}, headers=operator), 200)["phone"] is None
    check(client.patch(f"{API}/users/{ADMIN}", json={"fullName": "X"}, headers=admin), 404, "NOT_FOUND")
    check(client.patch(url, json={"password": "Changed12345!"}, headers=admin), 200)
    check(client.get(f"{API}/account", headers=third), 401, "UNAUTHORIZED")

    third = login(client, new["email"], "Changed12345!")
    assert check(client.patch(f"{url}/block", json={"isBlocked": True}, headers=admin), 200)["isBlocked"] is True
    check(client.get(f"{API}/account", headers=third), 401, "UNAUTHORIZED")
    check(client.patch(f"{url}/block", json={"isBlocked": "no"}, headers=admin), 400, "VALIDATION_ERROR")
    check(client.patch(f"{API}/users/{IVANOV}/block", json={"isBlocked": True}, headers=admin), 404, "NOT_FOUND")


# ---------- общие правила ----------

def test_service_routes(client):
    assert check(client.get("/health"), 200) == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.yaml").text.startswith("openapi:")
    check(client.put(f"{API}/services"), 405, "METHOD_NOT_ALLOWED")
    check(client.get(f"{API}/nothing"), 404, "NOT_FOUND")


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT", 3)
    monkeypatch.setattr(config, "TRUST_PROXY", True)
    headers = {"X-Forwarded-For": "203.0.113.7"}
    for _ in range(3):
        check(client.get("/health", headers=headers), 200)
    r = client.get("/health", headers=headers)
    check(r, 429, "TOO_MANY_REQUESTS")
    assert 1 <= int(r.headers["Retry-After"]) <= 60
