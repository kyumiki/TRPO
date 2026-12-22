"""Быстрое развёртывание БД без psql: python db/init_db.py

Подключение берётся из переменной окружения DATABASE_URL.
Схема shinomontazh удаляется и создаётся заново вместе с тестовыми данными.
С ключом --if-empty (используется на хостинге) существующая схема не изменяется.
"""
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shinomontazh.config import DATABASE_URL  # noqa: E402

DB_DIR = Path(__file__).resolve().parent


def create_database_if_missing() -> None:
    try:
        psycopg.connect(DATABASE_URL).close()
        return
    except psycopg.OperationalError:
        pass
    name = conninfo_to_dict(DATABASE_URL)["dbname"]
    with psycopg.connect(make_conninfo(DATABASE_URL, dbname="postgres"), autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(sql.Identifier(name))
        )
        print(f"Создана база данных {name}")


def schema_exists() -> bool:
    with psycopg.connect(DATABASE_URL) as conn:
        return conn.execute("SELECT to_regclass('shinomontazh.accounts')").fetchone()[0] is not None


def main(if_empty: bool = False) -> None:
    create_database_if_missing()
    if if_empty and schema_exists():
        print("Схема уже есть, данные не изменяются")
        return
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        for script in ("01_schema.sql", "02_data.sql"):
            conn.execute((DB_DIR / script).read_text(encoding="utf-8"))
            print(f"Выполнен {script}")


if __name__ == "__main__":
    main(if_empty="--if-empty" in sys.argv)
