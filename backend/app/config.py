from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """All configuration comes from environment variables (or backend/.env). See .env.example."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql://postgres@localhost:5432/plant_health"

    # Auth. Supabase projects sign user JWTs either with a shared HS256 secret (legacy "JWT secret")
    # or with asymmetric keys published at <SUPABASE_URL>/auth/v1/.well-known/jwks.json.
    jwt_secret: str | None = None              # HS256 secret (Supabase legacy secret, or dev secret)
    supabase_url: str | None = None            # enables JWKS verification + Supabase Storage
    supabase_service_key: str | None = None    # server-only; never expose to the frontend
    jwt_audience: str = "authenticated"

    # Storage
    storage_backend: Literal["local", "supabase"] = "local"
    storage_bucket: str = "scans"
    local_storage_dir: Path = BACKEND_DIR / "data" / "uploads"
    media_signing_secret: str = "change-me-media-secret"
    public_base_url: str = "http://localhost:8000"
    signed_url_ttl_s: int = 3600

    # Limits (SRS NFR-11, FR-9)
    predict_rate_per_hour: int = 30
    max_upload_bytes: int = 8 * 1024 * 1024
    min_image_edge: int = 224
    stored_image_edge: int = 1024

    # website dev servers + the mobile app's WebView origins (Android: https://localhost, iOS: capacitor://localhost)
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:4173", "https://localhost", "capacitor://localhost"]
    knowledge_base_dir: Path = REPO_DIR / "knowledge_base"
    models_dir: Path = REPO_DIR / "machine_learning" / "exported_models"   # trained model folders
    inference_threads: int = 2
    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"


@lru_cache
def get_settings() -> Settings:
    return Settings()
