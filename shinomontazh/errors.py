"""Унифицированный список ошибок (п. 3.9 ТЗ)."""
from typing import Optional
from fastapi.responses import JSONResponse

ERRORS: dict[str, tuple[int, str]] = {
    "VALIDATION_ERROR": (400, "Переданные данные не прошли проверку"),
    "INVALID_CREDENTIALS": (401, "Неверный email или пароль"),
    "UNAUTHORIZED": (401, "Требуется вход в учётную запись"),
    "ALREADY_AUTHENTICATED": (403, "Вход уже выполнен"),
    "EMAIL_NOT_CONFIRMED": (403, "Email не подтверждён"),
    "ACCOUNT_BLOCKED": (403, "Учётная запись заблокирована"),
    "FORBIDDEN": (403, "Недостаточно прав для выполнения операции"),
    "ACCOUNT_NOT_FOUND": (404, "Учётная запись не найдена"),
    "NOT_FOUND": (404, "Ресурс не найден"),
    "METHOD_NOT_ALLOWED": (405, "Метод не поддерживается для маршрута"),
    "EMAIL_ALREADY_EXISTS": (409, "Email уже зарегистрирован"),
    "EMAIL_ALREADY_CONFIRMED": (409, "Email уже подтверждён"),
    "SERVICE_ALREADY_EXISTS": (409, "Услуга с таким названием уже есть"),
    "SERVICE_IN_USE": (409, "Услуга используется в заказах и не может быть удалена"),
    "SERVICE_INACTIVE": (409, "Услуга снята с продажи"),
    "DUPLICATE_ITEM": (409, "Такая услуга уже есть в заказе"),
    "ORDER_NOT_EDITABLE": (409, "Заказ в текущем статусе нельзя изменять"),
    "ORDER_EMPTY": (409, "Нельзя удалить последнюю позицию заказа"),
    "INVALID_STATUS_TRANSITION": (409, "Недопустимый переход между статусами заказа"),
    "TOO_MANY_REQUESTS": (429, "Превышен лимит запросов"),
    "INTERNAL_ERROR": (500, "Внутренняя ошибка сервера"),
}


class ApiError(Exception):
    def __init__(self, code: str, message: Optional[str] = None, details: Optional[list] = None):
        super().__init__(code)
        self.code = code
        self.status, default_message = ERRORS[code]
        self.message = message or default_message
        self.details = details


def invalid(field: str, message: str) -> ApiError:
    return ApiError("VALIDATION_ERROR", details=[{"field": field, "message": message}])


def error_response(code: str, message: Optional[str] = None, details: Optional[list] = None,
                   headers: Optional[dict] = None) -> JSONResponse:
    status, default_message = ERRORS[code]
    error = {"code": code, "message": message or default_message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status, headers=headers)
