from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from app.models.animals import animals
from app.models.ranch_modules import health_intervals, health_status
from app.schemas.auth import SessionClaims
from app.schemas.ranch_modules import HealthStatusData, IntervalData, IntervalType
from app.services.ranch_access import RanchPermission, database, require_ranch_access
from app.services.ranch_modules import iso, require_animal, utc_now

router = APIRouter(prefix="/ranchos/{ranch_id}", tags=["salud"])
HISTORY_LIMIT = 30


@router.get("/salud", dependencies=[Depends(require_ranch_access(RanchPermission.READ))])
def health_overview(ranch_id: UUID, engine=Depends(database)):
    """Estado de salud de cada animal que ya tiene alguno marcado: { animal_id: {estado, nota, fecha, historial} }.
    Los animales sin registro no aparecen: el portal los toma como saludables."""
    query = (
        select(health_status.c.animal_id, health_status.c.estado, health_status.c.nota, health_status.c.fecha)
        .select_from(health_status.join(animals, animals.c.id == health_status.c.animal_id))
        .where(animals.c.rancho_id == str(ranch_id))
        .order_by(health_status.c.fecha.desc(), health_status.c.id)
    )
    result: dict[str, dict] = {}
    with engine.connect() as connection:
        for row in connection.execute(query).mappings():
            entry = result.setdefault(row["animal_id"], {"historial": []})
            if len(entry["historial"]) < HISTORY_LIMIT:
                entry["historial"].append({"estado": row["estado"], "nota": row["nota"], "fecha": iso(row["fecha"])})
    for entry in result.values():
        entry.update(entry["historial"][0])
    return result


@router.post("/animales/{animal_id}/salud", status_code=201)
def mark_health(
    ranch_id: UUID, animal_id: UUID, data: HealthStatusData, engine=Depends(database),
    claims: SessionClaims = Depends(require_ranch_access(RanchPermission.CAPTURE)),
):
    now = utc_now()
    with engine.begin() as connection:
        require_animal(connection, ranch_id, animal_id, active=True)
        connection.execute(health_status.insert().values(
            id=str(uuid4()), animal_id=str(animal_id), estado=data.estado, nota=data.nota,
            fecha=now, registrado_por=claims.sub,
        ))
    return {"estado": data.estado, "nota": data.nota, "fecha": iso(now)}


@router.get("/intervalos-sanitarios", dependencies=[Depends(require_ranch_access(RanchPermission.READ))])
def list_intervals(ranch_id: UUID, engine=Depends(database)):
    """{ tipo: días } que el rancho cambió. Lo que falte usa el valor de referencia del portal."""
    with engine.connect() as connection:
        rows = connection.execute(select(health_intervals.c.tipo, health_intervals.c.dias).where(
            health_intervals.c.rancho_id == str(ranch_id))).all()
    return {row.tipo: row.dias for row in rows}


@router.put("/intervalos-sanitarios/{tipo}", dependencies=[Depends(require_ranch_access(RanchPermission.EDIT))])
def set_interval(ranch_id: UUID, tipo: IntervalType, data: IntervalData, engine=Depends(database)):
    with engine.begin() as connection:
        connection.execute(health_intervals.delete().where(
            health_intervals.c.rancho_id == str(ranch_id), health_intervals.c.tipo == tipo))
        connection.execute(health_intervals.insert().values(rancho_id=str(ranch_id), tipo=tipo, dias=data.dias))
    return {"tipo": tipo, "dias": data.dias}


@router.delete("/intervalos-sanitarios/{tipo}", status_code=204,
               dependencies=[Depends(require_ranch_access(RanchPermission.EDIT))])
def reset_interval(ranch_id: UUID, tipo: IntervalType, engine=Depends(database)):
    """Vuelve al valor de referencia."""
    with engine.begin() as connection:
        connection.execute(health_intervals.delete().where(
            health_intervals.c.rancho_id == str(ranch_id), health_intervals.c.tipo == tipo))
    return Response(status_code=204)
