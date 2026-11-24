from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb
from .settings import settings

_pool = None


def uid():
    return str(uuid4())


def pool():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(settings().database_url, min_size=1, max_size=10,
                               kwargs={'row_factory': dict_row}, open=True)
        _pool.wait(timeout=30)
    return _pool


@contextmanager
def connection():
    with pool().connection() as conn:
        yield conn


def migrate():
    with connection() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(73629142)')
        conn.execute(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))


def one(sql, params=()):
    with connection() as conn:
        return conn.execute(sql, params).fetchone()


def many(sql, params=()):
    with connection() as conn:
        return conn.execute(sql, params).fetchall()


def execute(sql, params=()):
    with connection() as conn:
        return conn.execute(sql, params).rowcount


def close():
    global _pool
    if _pool:
        _pool.close()
        _pool = None
