"""Пул соединений с PostgreSQL."""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

pool = ConnectionPool(
    config.DATABASE_URL,
    min_size=1,
    max_size=10,
    timeout=5,
    open=False,
    check=ConnectionPool.check_connection,
    kwargs={
        "row_factory": dict_row,
        "options": f"-c search_path=shinomontazh,public -c TimeZone={config.TIMEZONE}",
    },
)


def connection():
    """Соединение из пула. Транзакция фиксируется при выходе из блока with, при ошибке откатывается."""
    if pool.closed:
        pool.open()
    return pool.connection()
