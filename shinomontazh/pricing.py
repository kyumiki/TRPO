"""Расчёт стоимости (п. 2.6 ТЗ)."""
from decimal import ROUND_HALF_UP, Decimal

DISCOUNT_FROM_QUANTITY = 4
DISCOUNT_PERCENT = 10


def unit_price(base_price: Decimal, price_per_inch: Decimal, wheel_radius: int) -> Decimal:
    return base_price + price_per_inch * wheel_radius


def discount_percent(quantity: int) -> int:
    return DISCOUNT_PERCENT if quantity >= DISCOUNT_FROM_QUANTITY else 0


def line_total(price: Decimal, quantity: int) -> Decimal:
    total = price * quantity * (100 - discount_percent(quantity)) / Decimal(100)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
