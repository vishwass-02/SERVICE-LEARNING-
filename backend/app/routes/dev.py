"""Local development login — only mounted when APP_ENV=dev or test. Production uses Supabase phone OTP."""
import re

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.auth import issue_dev_token
from app.database.db import service_tx
from app.errors import ApiError

router = APIRouter(prefix="/api/dev", tags=["dev only"])


class DevLoginIn(BaseModel):
    phone: str = Field(min_length=10, max_length=14)
    name: str | None = Field(default=None, max_length=80)


@router.post("/login")
def dev_login(body: DevLoginIn):
    digits = re.sub(r"\D", "", body.phone)[-10:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ApiError(400, "PHONE_INVALID", "Enter a 10-digit Indian mobile number")
    phone = "+91" + digits
    with service_tx() as c:
        uid = c.execute("""insert into auth.users (phone) values (%s)
                           on conflict (phone) do update set phone = excluded.phone returning id::text""", (phone,)).fetchone()["id"]
        c.execute("""insert into users (id, phone, full_name) values (%s,%s,%s)
                     on conflict (id) do update set full_name = coalesce(excluded.full_name, users.full_name)""",
                  (uid, phone, body.name or None))
    return {"access_token": issue_dev_token(uid, phone), "token_type": "bearer", "user_id": uid}
