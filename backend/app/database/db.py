"""Connection handling.

Two kinds of connection:

* user_tx(user_id)  — switches to the `authenticated` role and sets the caller's JWT `sub`,
                      exactly as Supabase's own API does. Every query then passes through the
                      row-level-security policies in schema.sql, so a bug in a route cannot leak
                      another farmer's data (SRS NFR-11, defence in depth).
* service_tx()      — runs as the connecting (owner/service) role, bypassing RLS. Only for
                      system writes: weather cache, alerts, sensor ingestion, seeding.
"""
from collections.abc import Iterator
from contextlib import contextmanager
import json

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import get_settings

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url, min_size=1, max_size=10, open=True,
            kwargs={"row_factory": dict_row, "autocommit": False},
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def service_tx() -> Iterator[Connection]:
    with pool().connection() as conn:
        with conn.transaction():
            yield conn


@contextmanager
def user_tx(user_id: str) -> Iterator[Connection]:
    with pool().connection() as conn:
        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute(
                "select set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)",
                (json.dumps({"sub": user_id, "role": "authenticated"}), user_id),
            )
            yield conn
