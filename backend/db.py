"""Manajemen MySQL Connection Pool memakai akun least privilege app_backend."""

from contextlib import contextmanager
from typing import Iterator

from mysql.connector import pooling

from backend.config import (
    DB_APP_PASS,
    DB_APP_USER,
    DB_HOST,
    DB_NAME,
    DB_POOL_SIZE,
    DB_PORT,
)


_pool: pooling.MySQLConnectionPool | None = None


def get_pool() -> pooling.MySQLConnectionPool:
    """Inisialisasi connection pool secara lazy agar ramah terhadap container & startup."""
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name="classic_scale_pool",
            pool_size=DB_POOL_SIZE,
            pool_reset_session=True,
            host=DB_HOST,
            port=DB_PORT,
            database=DB_NAME,
            user=DB_APP_USER,
            password=DB_APP_PASS,
            autocommit=True,
        )
    return _pool


@contextmanager
def get_db_connection(autocommit: bool = True) -> Iterator[pooling.PooledMySQLConnection]:
    """Ambil koneksi dari pool dan kembalikan secara aman setelah selesai."""
    conn = get_pool().get_connection()
    try:
        conn.autocommit = autocommit
        yield conn
    finally:
        try:
            if not autocommit:
                conn.autocommit = True
        finally:
            conn.close()
