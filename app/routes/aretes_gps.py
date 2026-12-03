from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.models.ranch_modules import gps_tags
from app.schemas.ranch_modules import GpsTagData
from app.services.ranch_access import RanchPermission, database, require_ranch_access
from app.services.ranch_modules import iso, require_animal, utc_now

router = APIRouter(prefix="/ranchos/{ranch_id}", tags=["aretes gps"])
Read = Depends(require_ranch_access(RanchPermission.READ))
Edit = Depends(require_ranch_access(RanchPermission.EDIT))


def present(row):
    return {"id": row["id"], "animal_id": row["animal_id"], "etiqueta": row["etiqueta"],
            "codigo": row["codigo"], "fecha": iso(row["fecha"])}


@router.get("/aretes-gps", dependencies=[Read])
def list_tags(ranch_id: UUID, engine=Depends(database)):
    with engine.connect() as connection:
        rows = connection.execute(select(gps_tags).where(gps_tags.c.rancho_id == str(ranch_id)).order_by(
            gps_tags.c.fecha, gps_tags.c.id)).mappings()
        return [present(row) for row in rows]


@router.put("/animales/{animal_id}/arete-gps", dependencies=[Edit])
def pair_tag(ranch_id: UUID, animal_id: UUID, data: GpsTagData, engine=Depends(database)):
    """Empareja un arete GPS con el animal. Si el animal ya tenía otro, o el código estaba en otro animal,
    se reemplaza: un arete por animal y un animal por arete."""
    tag_id = str(uuid4())
    try:
        with engine.begin() as connection:
            require_animal(connection, ranch_id, animal_id, active=True)
            connection.execute(gps_tags.delete().where(
                gps_tags.c.rancho_id == str(ranch_id),
                or_(gps_tags.c.animal_id == str(animal_id), gps_tags.c.codigo == data.codigo),
            ))
            connection.execute(gps_tags.insert().values(
                id=tag_id, rancho_id=str(ranch_id), animal_id=str(animal_id), fecha=utc_now(), **data.model_dump()))
            return present(connection.execute(select(gps_tags).where(gps_tags.c.id == tag_id)).mappings().one())
    except IntegrityError:
        raise HTTPException(409, "No se pudo emparejar el arete") from None


@router.delete("/aretes-gps/{tag_id}", status_code=204, dependencies=[Edit])
def unpair_tag(ranch_id: UUID, tag_id: UUID, engine=Depends(database)):
    with engine.begin() as connection:
        if not connection.execute(gps_tags.delete().where(
                gps_tags.c.id == str(tag_id), gps_tags.c.rancho_id == str(ranch_id))).rowcount:
            raise HTTPException(404, "Arete no encontrado")
    return Response(status_code=204)
