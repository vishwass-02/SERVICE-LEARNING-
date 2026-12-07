"""Private image storage (SRS NFR-11): images are never public; clients get short-lived signed URLs.

LocalStorage   — files under backend/data/uploads, served by /media with an HMAC signature.
SupabaseStorage — private Supabase Storage bucket via its REST API, using the service key.
"""
import hashlib
import hmac
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.config import get_settings
from app.errors import ApiError


class Storage(Protocol):
    def put(self, path: str, data: bytes, content_type: str) -> None: ...
    def signed_url(self, path: str) -> str: ...


def _safe(path: str) -> str:
    if path.startswith("/") or ".." in path.split("/"):
        raise ValueError("unsafe path")
    return path


def media_signature(path: str, exp: int) -> str:
    key = get_settings().media_signing_secret.encode()
    return hmac.new(key, f"{path}|{exp}".encode(), hashlib.sha256).hexdigest()


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def file(self, path: str) -> Path:
        p = (self.root / _safe(path)).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise ValueError("unsafe path")
        return p

    def put(self, path: str, data: bytes, content_type: str) -> None:
        f = self.file(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)

    def signed_url(self, path: str) -> str:
        s = get_settings()
        exp = int(time.time()) + s.signed_url_ttl_s
        return f"{s.public_base_url.rstrip('/')}/media/{quote(path)}?exp={exp}&sig={media_signature(path, exp)}"


class SupabaseStorage:
    def __init__(self, url: str, key: str, bucket: str):
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self.headers = {"Authorization": f"Bearer {key}", "apikey": key}

    def put(self, path: str, data: bytes, content_type: str) -> None:
        r = httpx.post(f"{self.base}/object/{self.bucket}/{_safe(path)}", content=data, timeout=20,
                       headers={**self.headers, "Content-Type": content_type, "x-upsert": "true"})
        if r.status_code >= 300:
            raise ApiError(502, "STORAGE_ERROR", "Could not store image")

    def signed_url(self, path: str) -> str:
        r = httpx.post(f"{self.base}/object/sign/{self.bucket}/{_safe(path)}", timeout=10,
                       headers=self.headers, json={"expiresIn": get_settings().signed_url_ttl_s})
        if r.status_code >= 300:
            raise ApiError(502, "STORAGE_ERROR", "Could not sign image URL")
        return self.base + r.json()["signedURL"]


_storage: Storage | None = None


def storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_backend == "supabase":
            if not (s.supabase_url and s.supabase_service_key):
                raise RuntimeError("STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY")
            _storage = SupabaseStorage(s.supabase_url, s.supabase_service_key, s.storage_bucket)
        else:
            _storage = LocalStorage(s.local_storage_dir)
    return _storage
