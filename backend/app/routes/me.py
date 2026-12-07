from fastapi import APIRouter

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import user_tx
from app.schemas.models import Me, MeUpdate

router = APIRouter(prefix="/api/me", tags=["account"])


@router.get("", response_model=Me)
def get_me(user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        r = c.execute("select id::text, full_name, phone, language::text, is_admin from users where id = %s", (user.id,)).fetchone()
    return r


@router.patch("", response_model=Me)
def update_me(body: MeUpdate, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        r = c.execute(
            """update users set full_name = coalesce(%s, full_name), language = coalesce(%s::app_language, language)
               where id = %s returning id::text, full_name, phone, language::text, is_admin""",
            (body.full_name, body.language, user.id),
        ).fetchone()
    return r


@router.delete("", status_code=204)
def delete_me(user: CurrentUser = CurrentUserDep):
    """SRS NFR-12: delete account data. Cascades remove farms, plants, scans, logs.
    (Stored image files are removed by a storage lifecycle job — see README.)"""
    with user_tx(user.id) as c:
        c.execute("delete from users where id = %s", (user.id,))
