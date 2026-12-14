# -*- coding: cp1251 -*-

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator

app = FastAPI(title="Roman Numerals API", version="1.0.0")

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
    number: int = Field(..., ge=1, le=3999, description="Integer in [1, 3999]")

    @validator("number", pre=True)
    def reject_non_int(cls, v):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("Expected integer")
        return v


class ConvertResponse(BaseModel):
    number: int
    roman: str


@app.post("/api/v1/convert", response_model=ConvertResponse)
def convert(payload: ConvertRequest):
    return ConvertResponse(number=payload.number, roman=to_roman(payload.number))


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    safe_details = []
    for err in exc.errors():
        e = dict(err)
        if "ctx" in e and isinstance(e["ctx"], dict):
            e["ctx"] = {k: str(v) for k, v in e["ctx"].items()}
        safe_details.append(e)
    return JSONResponse(
        status_code=400,
        content={"error": {
            "code": "VALIDATION_ERROR",
            "message": "Number out of range [1, 3999] or invalid format",
            "details": safe_details,
        }},
    )


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "INTERNAL_ERROR",
                           "message": "Internal server error"}},
    )


import os
from fastapi.staticfiles import StaticFiles

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.mount("/", StaticFiles(directory=os.path.join(BASE_DIR, "static"), html=True), name="static")