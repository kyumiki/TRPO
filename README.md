# Шиномонтаж (ЛР №4) + конвертер в римские цифры (ЛР №3)

Серверное ПО на FastAPI и PostgreSQL для записи клиентов и учёта заказ-нарядов.

## Что нужно

- Python 3.9+
- PostgreSQL 13+

## Запуск (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# пароль пользователя postgres замените на свой
$env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/shinomontazh"

python db/init_db.py          # создаст БД, схему, таблицы и тестовые данные
uvicorn TRPOserver:app
```

В Linux/macOS вместо `$env:...` — `export DATABASE_URL=...`, вместо `.venv\Scripts\activate` — `source .venv/bin/activate`.

- Swagger UI: http://localhost:8000/docs
- OpenAPI: http://localhost:8000/openapi.yaml (копия в [openapi.yaml](openapi.yaml))
- Проверка: http://localhost:8000/health

### Развёртывание БД через psql

```
psql -U postgres -d postgres     -f db/00_create_database.sql
psql -U postgres -d shinomontazh -f db/01_schema.sql
psql -U postgres -d shinomontazh -f db/02_data.sql
```

## Учётные записи

| Роль | Email | Пароль |
|---|---|---|
| Администратор | admin@tire.example | Admin12345! |
| Оператор | operator@tire.example | Operator12345! |
| Оператор (заблокирован) | operator2@tire.example | Operator12345! |
| Пользователь | ivanov@tire.example | User12345! |
| Пользователь | petrov@tire.example | User12345! |
| Пользователь (email не подтверждён) | sidorova@tire.example | User12345! |

## Как проверить в Swagger

1. `POST /api/v1/auth/login` с email и паролем из таблицы.
2. Скопировать `data.id`, нажать **Authorize** и вставить значение в `X-User-Id`.
3. Вызывать защищённые методы. Перед повторным входом нажать Authorize → Logout,
   иначе вход вернёт `403 ALREADY_AUTHENTICATED`.

## Middleware

| Middleware | Что делает |
|---|---|
| `RateLimitMiddleware` | `429 TOO_MANY_REQUESTS` + `Retry-After`: не более 100 запросов за 60 с с одного IP |
| `AccessMiddleware` | `403 FORBIDDEN` по таблице ролей (и `401`, если вход не выполнен) |

Оба находятся в `shinomontazh/middleware.py`.

## Переменные окружения

| Имя | По умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/shinomontazh` | подключение к БД |
| `RATE_LIMIT` | `100` | запросов за окно |
| `RATE_LIMIT_WINDOW` | `60` | длина окна, секунд |
| `APP_TIMEZONE` | `Europe/Minsk` | часовой пояс дат в ответах |
| `TRUST_PROXY` | `0` | `1` — брать IP клиента из `X-Forwarded-For` (только за прокси хостинга) |

## Тесты

```
python -m pytest test.py test_shinomontazh.py
```

**Внимание:** `test_shinomontazh.py` пересоздаёт схему в БД из `DATABASE_URL` — не запускайте на рабочей базе.

## Структура

```
TRPOserver.py          приложение, обработка ошибок, конвертер римских цифр
shinomontazh/          middleware, модели, endpoint-ы (routers/)
db/                    SQL-скрипты и init_db.py
openapi.yaml           документация API (перегенерация: python export_openapi.py)
```
