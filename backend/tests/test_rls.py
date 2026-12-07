"""Database-level isolation: even raw SQL as the `authenticated` role cannot cross users.
This is what protects data if a route ever forgets a filter."""
import pytest
from psycopg.errors import InsufficientPrivilege

from app.database.db import service_tx, user_tx
from tests.conftest import leaf_jpeg  # noqa: F401  (ensures conftest env is loaded)


def _user(c, phone):
    uid = c.execute("insert into auth.users (phone) values (%s) returning id::text", (phone,)).fetchone()["id"]
    c.execute("insert into users (id, phone) values (%s,%s)", (uid, phone))
    return uid


def test_rls_blocks_cross_user_reads_and_writes(database):
    with service_tx() as c:
        a, b = _user(c, "+919111111111"), _user(c, "+919222222222")
        c.execute("insert into plants (owner_id, crop_id, label) values (%s,'tomato','A secret')", (a,))

    with user_tx(b) as c:
        assert c.execute("select count(*) as n from plants where label = 'A secret'").fetchone()["n"] == 0
        assert c.execute("update plants set label = 'hacked' where label = 'A secret' returning id").fetchone() is None
        assert c.execute("select count(*) as n from users").fetchone()["n"] == 1      # only own profile

    with pytest.raises(InsufficientPrivilege):
        with user_tx(b) as c:   # cannot create rows owned by someone else
            c.execute("insert into plants (owner_id, crop_id, label) values (%s,'tomato','forged')", (a,))

    with user_tx(a) as c:
        assert c.execute("select label from plants").fetchone()["label"] == "A secret"


def test_kb_is_read_only_for_users(database):
    with service_tx() as c:
        u = _user(c, "+919333333333")
    with user_tx(u) as c:
        assert c.execute("select count(*) as n from diseases").fetchone()["n"] == 21
        assert c.execute("update treatments set chemical_review = 'approved' returning disease_id").fetchone() is None
