"""Create the schema and seed the knowledge base.

    python -m app.database.migrate --local     # plain PostgreSQL: also installs the auth stub + grants
    python -m app.database.migrate             # Supabase: schema + seed only

Safe to re-run seeding; the schema step is skipped if tables already exist.
"""
import argparse
from pathlib import Path

from app.database.db import close_pool, service_tx
from app.database.seed import seed

HERE = Path(__file__).resolve().parent


def apply(local: bool) -> None:
    with service_tx() as c:
        exists = c.execute("select to_regclass('public.scans') is not null as e").fetchone()["e"]
        if not exists:
            if local:
                c.execute((HERE / "local_auth_stub.sql").read_text())
            c.execute((HERE / "schema.sql").read_text())
            if local:
                c.execute((HERE / "grants_local.sql").read_text())
            print("schema created")
        else:
            print("schema already present — skipped")
        # Incremental migrations: idempotent SQL files, applied in name order on every run.
        for f in sorted((HERE / "migrations").glob("*.sql")):
            c.execute(f.read_text())
            print("applied", f.name)
    print("seeded", seed())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="plain PostgreSQL (not Supabase)")
    try:
        apply(ap.parse_args().local)
    finally:
        close_pool()
