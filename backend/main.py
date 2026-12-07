"""Plant Health API.  Run:  uvicorn main:app --reload   (from backend/)"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database.db import close_pool, pool
from app.errors import install_error_handlers
from app.routes import dev, environment, farms, iot, kb, me, media, models, plants, scans


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool()
    yield
    close_pool()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Plant Health API", version="0.3.0", lifespan=lifespan,
                  docs_url="/docs" if s.app_env != "prod" else None)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"], max_age=600)
    install_error_handlers(app)
    for r in (me, farms, plants, scans, kb, environment, iot, media, models):
        app.include_router(r.router)
    app.include_router(plants.reminders_router)
    if s.app_env in ("dev", "test"):
        app.include_router(dev.router)

    @app.get("/api/health", tags=["meta"])
    def health():
        with pool().connection() as c:
            c.execute("select 1")
        return {"status": "ok", "env": s.app_env}

    return app


app = create_app()
