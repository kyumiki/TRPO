"""Модели запросов и ответов. Из них FastAPI строит openapi.yaml."""
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, ClassVar, Generic, Literal, Optional, TypeVar
from uuid import UUID

from pydantic import (AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field,
                      StrictBool, StrictInt, WithJsonSchema, model_validator)

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
PHONE_RE = re.compile(r"\+?[0-9]{7,15}")
Role = Literal["USER", "OPERATOR", "ADMIN"]
StatusCode = Literal["NEW", "CONFIRMED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]


# ---------- проверки отдельных полей ----------

def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 320 or not EMAIL_RE.fullmatch(value):
        raise ValueError("Некорректный формат email")
    return value


def _password(value: str) -> str:
    if len(value) < 8 or len(value.encode()) > 72:
        raise ValueError("Пароль: от 8 символов и не более 72 байт")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Пароль должен содержать хотя бы одну букву и одну цифру")
    return value


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Поле не может быть пустым")
    return value


def _phone(value: str) -> str:
    if not PHONE_RE.fullmatch(value):
        raise ValueError("Телефон: 7–15 цифр, допустим ведущий «+»")
    return value


def _plate(value: str) -> str:
    value = value.strip().upper()
    if not 2 <= len(value) <= 20 or not all(c.isalnum() or c in " -" for c in value):
        raise ValueError("Госномер: 2–20 символов (буквы, цифры, пробел, дефис)")
    return value


def _money(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Ожидается число")
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount >= Decimal("100000000"):
        raise ValueError("Сумма должна быть от 0 до 99999999.99")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Не более двух знаков после запятой")
    return amount


def _future(value: datetime) -> datetime:
    if value <= datetime.now(timezone.utc):
        raise ValueError("Дата и время должны быть в будущем")
    return value


def _iso_string(value):
    if not isinstance(value, str) or "-" not in value:
        raise ValueError("Ожидается дата и время в формате ISO 8601")
    return value


Email = Annotated[str, AfterValidator(_email), Field(description="Email, до 320 символов", examples=["ivanov@tire.example"])]
Password = Annotated[str, AfterValidator(_password),
                     Field(description="От 8 символов (не более 72 байт), минимум одна буква и цифра", examples=["User12345!"])]
FullName = Annotated[str, AfterValidator(_not_blank), Field(max_length=200, description="ФИО, 1–200 символов")]
Phone = Annotated[str, AfterValidator(_phone), Field(description="7–15 цифр, допустим ведущий «+»", examples=["+375291234567"])]
Plate = Annotated[str, AfterValidator(_plate), Field(description="Госномер, 2–20 символов", examples=["1234 AB-7"])]
Money = Annotated[Decimal, BeforeValidator(_money),
                  WithJsonSchema({"type": "number", "minimum": 0}, mode="validation")]
ServiceName = Annotated[str, AfterValidator(_not_blank), Field(max_length=200, description="Название, уникально без учёта регистра")]
Description = Annotated[str, Field(max_length=1000, description="Описание, до 1000 символов")]
Comment = Annotated[str, Field(max_length=1000, description="Комментарий, до 1000 символов")]
Radius = Annotated[StrictInt, Field(ge=12, le=24, description="Радиус диска, дюймы")]
Quantity = Annotated[StrictInt, Field(ge=1, le=20, description="Количество колёс")]
ScheduledAt = Annotated[AwareDatetime, BeforeValidator(_iso_string), AfterValidator(_future),
                        Field(description="ISO 8601 с часовым поясом, в будущем", examples=["2030-07-01T09:30:00+03:00"])]


# ---------- запросы ----------

class Body(BaseModel):
    """Базовый класс тела запроса: лишние поля запрещены."""
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def reject_null_bytes(cls, data):
        if isinstance(data, dict) and any(isinstance(v, str) and "\x00" in v for v in data.values()):
            raise ValueError("Строки не должны содержать нулевой символ")
        return data


class PatchBody(Body):
    """Частичное изменение: пустое тело запрещено, null допустим только для очищаемых полей."""
    nullable: ClassVar[tuple] = ()

    @model_validator(mode="after")
    def check_patch(self):
        if not self.model_fields_set:
            raise ValueError("Тело запроса не содержит изменяемых полей")
        for name in self.model_fields_set:
            if getattr(self, name) is None and name not in self.nullable:
                raise ValueError(f"Поле {name} не может быть null")
        return self


class LoginIn(Body):
    email: Email
    password: str = Field(min_length=1, max_length=128, description="Пароль, 1–128 символов")


class RegisterIn(Body):
    email: Email
    password: Password
    fullName: FullName
    phone: Optional[Phone] = None


class ConfirmEmailIn(Body):
    email: Email


class PasswordResetIn(Body):
    email: Email
    newPassword: Password


class ServiceCreate(Body):
    name: ServiceName
    description: Optional[Description] = None
    basePrice: Money = Field(description="Базовая цена за одно колесо, руб.")
    pricePerInch: Money = Field(default_factory=lambda: Decimal("0"),
                                description="Доплата за дюйм радиуса, руб., по умолчанию 0")
    isActive: StrictBool = Field(True, description="false — услуга снята с продажи")


class ServicePatch(PatchBody):
    nullable: ClassVar[tuple] = ("description",)
    name: Optional[ServiceName] = None
    description: Optional[Description] = None
    basePrice: Optional[Money] = None
    pricePerInch: Optional[Money] = None
    isActive: Optional[StrictBool] = None


class OrderItemIn(Body):
    serviceId: UUID = Field(description="Активная услуга")
    quantity: Quantity = 1


class OrderCreate(Body):
    accountId: Optional[UUID] = Field(None, description="Клиент; обязателен для Оператора и Администратора")
    vehiclePlate: Plate
    wheelRadius: Radius
    scheduledAt: ScheduledAt
    comment: Optional[Comment] = None
    items: list[OrderItemIn] = Field(min_length=1, max_length=20, description="1–20 услуг без повторов")

    @model_validator(mode="after")
    def unique_services(self):
        if len({i.serviceId for i in self.items}) != len(self.items):
            raise ValueError("Услуги в items не должны повторяться")
        return self


class OrderPatch(PatchBody):
    nullable: ClassVar[tuple] = ("comment",)
    vehiclePlate: Optional[Plate] = None
    wheelRadius: Optional[Radius] = None
    scheduledAt: Optional[ScheduledAt] = None
    comment: Optional[Comment] = None


class StatusIn(Body):
    status: StatusCode = Field(description="Код нового статуса")


class ItemPatch(Body):
    quantity: Quantity


class OperatorCreate(Body):
    role: Literal["OPERATOR"] = Field(description="Только OPERATOR")
    email: Email
    password: Password
    fullName: FullName
    phone: Optional[Phone] = None


class UserPatch(PatchBody):
    nullable: ClassVar[tuple] = ("phone",)
    fullName: Optional[FullName] = None
    phone: Optional[Phone] = None
    password: Optional[Password] = Field(None, description="Только Администратор и только для Оператора")


class BlockIn(Body):
    isBlocked: StrictBool = Field(description="true — заблокировать, false — разблокировать")


# ---------- ответы ----------

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    data: T


class EmptyObject(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginOut(BaseModel):
    id: UUID = Field(description="Идентификатор учётной записи")
    email: str = Field(description="Email")
    fullName: str = Field(description="ФИО")
    role: Role = Field(description="Роль")


class RegisterOut(BaseModel):
    accountId: UUID = Field(description="Идентификатор новой учётной записи")
    email: str = Field(description="Нормализованный email")


class EmailConfirmedOut(BaseModel):
    emailConfirmed: bool = Field(description="true после подтверждения")


class PasswordChangedOut(BaseModel):
    passwordChanged: bool = Field(description="true после смены пароля")


class LoggedOutOut(BaseModel):
    loggedOut: bool = Field(description="true после выхода")


class DeletedOut(BaseModel):
    deleted: bool = Field(description="true после удаления")


class AccountOut(BaseModel):
    id: UUID = Field(description="Идентификатор")
    email: str = Field(description="Email")
    fullName: str = Field(description="ФИО")
    phone: Optional[str] = Field(description="Телефон")
    role: Role = Field(description="Роль")
    emailConfirmed: bool = Field(description="Признак подтверждения email")


class UserOut(AccountOut):
    isBlocked: bool = Field(description="Признак блокировки")
    createdAt: datetime = Field(description="Дата создания")
    updatedAt: datetime = Field(description="Дата изменения")


class StatusOut(BaseModel):
    code: str = Field(description="Машинный код статуса")
    title: str = Field(description="Название для показа")
    sortOrder: int = Field(description="Порядок следования")


class ServiceOut(BaseModel):
    id: UUID = Field(description="Идентификатор")
    name: str = Field(description="Название")
    description: Optional[str] = Field(description="Описание")
    basePrice: float = Field(description="Базовая цена за одно колесо, руб.")
    pricePerInch: float = Field(description="Доплата за дюйм радиуса, руб.")
    isActive: bool = Field(description="false — услуга снята с продажи")
    createdAt: datetime = Field(description="Дата создания")
    updatedAt: datetime = Field(description="Дата изменения")


class OrderItemOut(BaseModel):
    id: UUID = Field(description="Идентификатор позиции")
    serviceId: UUID = Field(description="Услуга")
    serviceName: str = Field(description="Название услуги")
    quantity: int = Field(description="Количество колёс")
    unitPrice: float = Field(description="Цена за колесо на момент добавления")
    discountPercent: int = Field(description="Комплектная скидка: 10 при quantity ≥ 4, иначе 0")
    lineTotal: float = Field(description="Стоимость позиции с учётом скидки")


class OrderOut(BaseModel):
    id: UUID = Field(description="Идентификатор")
    accountId: UUID = Field(description="Владелец (клиент)")
    status: StatusCode = Field(description="Код статуса")
    statusTitle: str = Field(description="Название статуса")
    vehiclePlate: str = Field(description="Госномер")
    wheelRadius: int = Field(description="Радиус диска, дюймы")
    scheduledAt: datetime = Field(description="Дата и время записи")
    comment: Optional[str] = Field(description="Комментарий")
    completedAt: Optional[datetime] = Field(description="Заполнено только для COMPLETED")
    items: list[OrderItemOut] = Field(description="Позиции")
    totalPrice: Optional[float] = Field(description="Итоговая стоимость; null у CANCELLED")
    createdAt: datetime = Field(description="Дата создания")
    updatedAt: datetime = Field(description="Дата изменения")


class ErrorDetail(BaseModel):
    field: str = Field(description="Поле или параметр с ошибкой")
    message: str = Field(description="Что не так")


class ErrorBody(BaseModel):
    code: str = Field(description="Машинный код ошибки")
    message: str = Field(description="Описание для человека")
    details: Optional[list[ErrorDetail]] = Field(None, description="Только для VALIDATION_ERROR")


class ErrorResponse(BaseModel):
    error: ErrorBody
