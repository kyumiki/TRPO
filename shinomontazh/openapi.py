"""Описание ответов для документации: коды ошибок и примеры тела ошибки."""
from .errors import ERRORS
from .schemas import ErrorResponse


def errors(*codes: str, protected: bool = False) -> dict:
    all_codes = list(codes)
    if protected:
        all_codes.append("UNAUTHORIZED")
    all_codes += ["TOO_MANY_REQUESTS", "INTERNAL_ERROR"]

    grouped: dict[int, list[str]] = {}
    for code in dict.fromkeys(all_codes):
        grouped.setdefault(ERRORS[code][0], []).append(code)

    responses = {}
    for status, items in sorted(grouped.items()):
        examples = {}
        for code in items:
            error = {"code": code, "message": ERRORS[code][1]}
            if code == "VALIDATION_ERROR":
                error["details"] = [{"field": "email", "message": "Некорректный формат email"}]
            examples[code] = {"summary": ERRORS[code][1], "value": {"error": error}}
        responses[status] = {
            "model": ErrorResponse,
            "description": ", ".join(items),
            "content": {"application/json": {"examples": examples}},
        }
        if status == 429:
            responses[status]["headers"] = {
                "Retry-After": {"description": "Через сколько секунд повторить", "schema": {"type": "integer"}}
            }
    return responses
