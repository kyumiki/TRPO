"""Сервер: «Шиномонтаж» (ЛР №4) и конвертер в римские цифры (ЛР №3).

Запуск: uvicorn TRPOserver:app
"""
import logging
import os
from contextlib import asynccontextmanager

import yaml
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match, Mount

from shinomontazh.db import connection, pool
from shinomontazh.errors import ApiError, error_response
from shinomontazh.middleware import AccessMiddleware, RateLimitMiddleware
from shinomontazh.openapi import errors
from shinomontazh.routers import auth, catalog, orders, users

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(
    title="Шиномонтаж API",
    version="1.0.0",
    description=(
        "Серверное ПО для записи клиентов и учёта заказ-нарядов.\n\n"
        "Успешный ответ: `{\"data\": ...}`, ошибка: `{\"error\": {\"code\", \"message\", \"details\"}}`.\n\n"
        "Защищённые методы требуют заголовок `X-User-Id` (значение `data.id` из ответа входа).\n\n"
        "Ограничение частоты: по умолчанию 100 запросов за 60 секунд с одного IP."
    ),
    lifespan=lifespan,
    openapi_url="/openapi.json",
)

# Последний добавленный middleware выполняется первым: сначала 429, потом 403.
app.add_middleware(AccessMiddleware)
app.add_middleware(RateLimitMiddleware)

for module in (auth, catalog, orders, users):
    app.include_router(module.router)


# ---------- обработка ошибок ----------

@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return error_response(exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    details = []
    for err in exc.errors():
        loc = [str(part) for part in err["loc"]]
        if err["type"] == "json_invalid":
            field, message = "body", "Тело запроса не является корректным JSON"
        else:
            field = ".".join(loc[1:]) or loc[0]
            message = err["msg"].removeprefix("Value error, ")
        details.append({"field": field, "message": message})
    return error_response("VALIDATION_ERROR", details=details)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 405:
        return error_response("METHOD_NOT_ALLOWED", headers=exc.headers)
    if exc.status_code == 404:
        return error_response("NOT_FOUND")
    return error_response("VALIDATION_ERROR" if exc.status_code < 500 else "INTERNAL_ERROR")


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error("Необработанная ошибка: %r", exc)
    return error_response("INTERNAL_ERROR")


# ---------- служебные endpoint-ы ----------

@app.get("/health", tags=["Служебные"], summary="Проверка сервера и БД", responses=errors())
def health():
    with connection() as conn:
        conn.execute("SELECT 1")
    return {"data": {"status": "ok"}}


@app.get("/openapi.yaml", include_in_schema=False)
def openapi_yaml():
    return Response(yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False),
                    media_type="application/yaml; charset=utf-8")


# ---------- конвертер в римские цифры (ЛР №3) ----------

ROMAN_MAP = [
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
    (100, "C"),  (90, "XC"),  (50, "L"),  (40, "XL"),
    (10, "X"),   (9, "IX"),   (5, "V"),   (4, "IV"),
    (1, "I"),
]


def to_roman(n: int) -> str:
    result = []
    for value, symbol in ROMAN_MAP:
        while n >= value:
            result.append(symbol)
            n -= value
    return "".join(result)


class ConvertRequest(BaseModel):
    number: int = Field(..., ge=1, le=3999, description="Целое число от 1 до 3999")

    @field_validator("number", mode="before")
    @classmethod
    def reject_non_int(cls, v):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("Ожидается целое число")
        return v


class ConvertResponse(BaseModel):
    number: int = Field(description="Исходное число")
    roman: str = Field(description="Запись римскими цифрами")


@app.post("/api/v1/convert", response_model=ConvertResponse, tags=["Римские цифры (ЛР №3)"],
          summary="Перевод числа в римскую запись", responses=errors("VALIDATION_ERROR"))
def convert(payload: ConvertRequest):
    return ConvertResponse(number=payload.number, roman=to_roman(payload.number))


# ---------- OpenAPI: вместо стандартного 422 сервер отвечает 400 ----------

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    for path in schema["paths"].values():
        for operation in path.values():
            operation["responses"].pop("422", None)
    for name in ("HTTPValidationError", "ValidationError"):
        schema["components"]["schemas"].pop(name, None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


# ---------- статические файлы (страница конвертера) ----------

class StaticMount(Mount):
    """Статика не перехватывает пути API, иначе вместо 405 возвращался бы 404."""

    def matches(self, scope):
        path = scope.get("path", "")
        if path.startswith("/api/") or path in ("/health", "/openapi.yaml"):
            return Match.NONE, {}
        return super().matches(scope)


STATIC_DIR = os.path.join(BASE_DIR, "static")
if not os.path.isdir(STATIC_DIR):
    app.add_api_route("/", lambda: RedirectResponse("/docs"), include_in_schema=False)
else:
    app.router.routes.append(StaticMount("/", app=StaticFiles(directory=STATIC_DIR, html=True), name="static"))
