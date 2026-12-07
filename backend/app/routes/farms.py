from uuid import UUID

from fastapi import APIRouter

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import user_tx
from app.errors import not_found
from app.schemas.models import Farm, FarmIn, FarmUpdate

router = APIRouter(prefix="/api/farms", tags=["farms"])
COLS = "id::text, name, latitude::float, longitude::float, district, state, area_acres::float, created_at"


def adopt_unassigned_plants(c, user_id: str, farm_id: str) -> None:
    """V1 farmers have one farm. Plants added before any farm existed are attached to it, so weather risk
    (which is per farm) covers them."""
    c.execute("update plants set farm_id = %s where owner_id = %s and farm_id is null", (farm_id, user_id))


@router.post("", response_model=Farm, status_code=201)
def create_farm(body: FarmIn, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        f = c.execute(
            f"""insert into farms (owner_id, name, latitude, longitude, district, area_acres)
                values (%s,%s,%s,%s,%s,%s) returning {COLS}""",
            (user.id, body.name, body.latitude, body.longitude, body.district, body.area_acres),
        ).fetchone()
        adopt_unassigned_plants(c, user.id, f["id"])
        return f


@router.patch("/{farm_id}", response_model=Farm)
def update_farm(farm_id: UUID, body: FarmUpdate, user: CurrentUser = CurrentUserDep):
    fields = body.model_dump(exclude_unset=True)
    with user_tx(user.id) as c:
        get_owned_farm(c, farm_id)
        if fields:
            sets = ", ".join(f"{k} = %s" for k in fields)
            c.execute(f"update farms set {sets} where id = %s", (*fields.values(), str(farm_id)))
        adopt_unassigned_plants(c, user.id, str(farm_id))
        return get_owned_farm(c, farm_id)


@router.get("", response_model=list[Farm])
def list_farms(user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        return c.execute(f"select {COLS} from farms order by created_at").fetchall()


def get_owned_farm(c, farm_id: UUID) -> dict:
    """RLS makes other users' farms invisible, so 'not mine' and 'doesn't exist' look the same."""
    f = c.execute(f"select {COLS} from farms where id = %s", (str(farm_id),)).fetchone()
    if not f:
        raise not_found("Farm")
    return f
