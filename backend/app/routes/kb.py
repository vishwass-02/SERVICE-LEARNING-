"""Knowledge base. Chemical entries are removed server-side unless approved (SRS FR-17, C-4)."""
from fastapi import APIRouter

from app.auth import CurrentUser, CurrentUserDep
from app.database.db import user_tx
from app.errors import not_found

router = APIRouter(prefix="/api", tags=["knowledge base"])


@router.get("/crops")
def list_crops(user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        return c.execute("select id, scientific_name, names, v1_supported from crops order by id").fetchall()


@router.get("/diseases")
def list_diseases(crop_id: str | None = None, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        q = "select id, crop_id, is_healthy, names, pathogen_name, verification_status::text from diseases"
        return c.execute(q + (" where crop_id = %s" if crop_id else "") + " order by crop_id, id",
                         (crop_id,) if crop_id else ()).fetchall()


@router.get("/diseases/{disease_id}")
def get_disease(disease_id: str, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        d = c.execute(
            """select id, crop_id, is_healthy, names, pathogen_name, pathogen_type::text, symptoms, favourable_conditions,
                      rule_hints, verification_status::text, reviewed_by, reviewed_at, source_ids from diseases where id = %s""",
            (disease_id,),
        ).fetchone()
    if not d:
        raise not_found("Disease")
    return d


@router.get("/treatments/{disease_id}")
def get_treatment(disease_id: str, user: CurrentUser = CurrentUserDep):
    with user_tx(user.id) as c:
        t = c.execute(
            """select disease_id, cultural, biological, chemical, preventive, seek_expert_if,
                      chemical_review::text, updated_at from treatments where disease_id = %s""",
            (disease_id,),
        ).fetchone()
    if not t:
        raise not_found("Treatment")
    visible = t["chemical_review"] == "approved"
    t["chemical"] = t["chemical"] if visible else []
    t["chemical_visible"] = visible
    return t
