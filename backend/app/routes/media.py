"""Serves locally stored images behind short-lived HMAC signatures (local storage backend only)."""
import hmac
import time

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.errors import ApiError
from app.services.storage import LocalStorage, media_signature, storage

router = APIRouter(tags=["media"])


@router.get("/media/{path:path}")
def media(path: str, exp: int, sig: str):
    st = storage()
    if not isinstance(st, LocalStorage):
        raise ApiError(404, "NOT_FOUND", "Not found")
    if exp < time.time() or not hmac.compare_digest(sig, media_signature(path, exp)):
        raise ApiError(403, "LINK_EXPIRED", "Image link expired or invalid")
    try:
        f = st.file(path)
    except ValueError as e:
        raise ApiError(400, "BAD_PATH", "Bad path") from e
    if not f.is_file():
        raise ApiError(404, "NOT_FOUND", "Not found")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
