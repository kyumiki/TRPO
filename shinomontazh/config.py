"""Настройки берутся из переменных окружения."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/shinomontazh")
TIMEZONE = os.getenv("APP_TIMEZONE", "Europe/Minsk")

# Не более RATE_LIMIT запросов за RATE_LIMIT_WINDOW секунд с одного IP.
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "100"))
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))

# Включать только за обратным прокси (хостинг): IP клиента берётся из X-Forwarded-For.
TRUST_PROXY = os.getenv("TRUST_PROXY", "0") == "1"
