"""Tests run against a real PostgreSQL (RLS included). Point TEST_DATABASE_ADMIN_URL at a server
where the test can create/drop the `plant_health_test` database, e.g.
    TEST_DATABASE_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest
"""
import io
import os
import random

import psycopg
import pytest
from PIL import Image, ImageDraw

ADMIN = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql://postgres@/postgres?host=/tmp/pgt&port=5499")
TEST_DB = "plant_health_test"


def _db_url(admin: str, name: str) -> str:
    base, _, query = admin.partition("?")
    return base.rsplit("/", 1)[0] + "/" + name + ("?" + query if query else "")


os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": _db_url(ADMIN, TEST_DB),
    "JWT_SECRET": "test-secret-0123456789-abcdefghijklmnopqrstuvwxyz",
    "STORAGE_BACKEND": "local",
    "MEDIA_SIGNING_SECRET": "test-media",
    "PUBLIC_BASE_URL": "http://testserver",
})


@pytest.fixture(scope="session", autouse=True)
def database(tmp_path_factory):
    os.environ["LOCAL_STORAGE_DIR"] = str(tmp_path_factory.mktemp("uploads"))
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(f"drop database if exists {TEST_DB} with (force)")
        c.execute(f"create database {TEST_DB}")
    from app.config import get_settings
    get_settings.cache_clear()
    from app.database.migrate import apply
    apply(local=True)
    yield
    from app.database.db import close_pool
    close_pool()


@pytest.fixture(scope="session")
def client(database):
    from fastapi.testclient import TestClient
    import main
    with TestClient(main.app) as c:
        yield c


_phone = iter(range(9000000000, 9999999999))


@pytest.fixture
def login(client):
    def _login(name: str = "Farmer") -> dict:
        r = client.post("/api/dev/login", json={"phone": str(next(_phone)), "name": name})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login


def leaf_jpeg(seed: int = 1, size=(800, 600), fmt="JPEG") -> bytes:
    rnd = random.Random(seed)
    im = Image.new("RGB", size, (60, 140, 60))
    d = ImageDraw.Draw(im)
    for _ in range(30):
        x, y, r = rnd.randint(0, size[0]), rnd.randint(0, size[1]), rnd.randint(5, 30)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(110, 75, 35))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()
