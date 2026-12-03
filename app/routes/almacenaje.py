from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select

from app.models.ranch_modules import FEEDS, pens, water_sensors
from app.schemas.ranch_modules import PenData, SensorData
from app.services.ranch_access import RanchPermission, database, require_ranch_access

router = APIRouter(prefix="/ranchos/{ranch_id}", tags=["almacenaje"])
Read = Depends(require_ranch_access(RanchPermission.READ))
Edit = Depends(require_ranch_access(RanchPermission.EDIT))


def present_pen(row):
    return {
        "id": row["id"], "nombre": row["nombre"], "animales": row["animales"], "dieta": row["dieta"],
        "alimentos": {feed: {"kg": row[f"{feed}_kg"], "capacidad": row[f"{feed}_capacidad"]} for feed in FEEDS},
    }


def pen_values(data: PenData):
    values = {"nombre": data.nombre, "animales": data.animales, "dieta": data.dieta}
    for feed in FEEDS:
        level = getattr(data.alimentos, feed)
        values[f"{feed}_kg"] = level.kg
        values[f"{feed}_capacidad"] = level.capacidad
    return values


def present_sensor(row):
    return {key: row[key] for key in ("id", "nombre", "corral", "litros", "capacidad")}


@router.get("/corrales", dependencies=[Read])
def list_pens(ranch_id: UUID, engine=Depends(database)):
    with engine.connect() as connection:
        rows = connection.execute(select(pens).where(pens.c.rancho_id == str(ranch_id)).order_by(
            pens.c.nombre, pens.c.id)).mappings()
        return [present_pen(row) for row in rows]


@router.post("/corrales", status_code=201, dependencies=[Edit])
def create_pen(ranch_id: UUID, data: PenData, engine=Depends(database)):
    pen_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(pens.insert().values(id=pen_id, rancho_id=str(ranch_id), **pen_values(data)))
        return present_pen(connection.execute(select(pens).where(pens.c.id == pen_id)).mappings().one())


@router.put("/corrales/{pen_id}", dependencies=[Edit])
def replace_pen(ranch_id: UUID, pen_id: UUID, data: PenData, engine=Depends(database)):
    with engine.begin() as connection:
        changed = connection.execute(pens.update().where(
            pens.c.id == str(pen_id), pens.c.rancho_id == str(ranch_id)).values(**pen_values(data)))
        if not changed.rowcount:
            raise HTTPException(404, "Corral no encontrado")
        return present_pen(connection.execute(select(pens).where(pens.c.id == str(pen_id))).mappings().one())


@router.delete("/corrales/{pen_id}", status_code=204, dependencies=[Edit])
def delete_pen(ranch_id: UUID, pen_id: UUID, engine=Depends(database)):
    with engine.begin() as connection:
        if not connection.execute(pens.delete().where(
                pens.c.id == str(pen_id), pens.c.rancho_id == str(ranch_id))).rowcount:
            raise HTTPException(404, "Corral no encontrado")
    return Response(status_code=204)


@router.get("/sensores-agua", dependencies=[Read])
def list_sensors(ranch_id: UUID, engine=Depends(database)):
    with engine.connect() as connection:
        rows = connection.execute(select(water_sensors).where(
            water_sensors.c.rancho_id == str(ranch_id)).order_by(water_sensors.c.nombre, water_sensors.c.id)).mappings()
        return [present_sensor(row) for row in rows]


@router.post("/sensores-agua", status_code=201, dependencies=[Edit])
def create_sensor(ranch_id: UUID, data: SensorData, engine=Depends(database)):
    sensor_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(water_sensors.insert().values(
            id=sensor_id, rancho_id=str(ranch_id), **data.model_dump()))
        return present_sensor(connection.execute(select(water_sensors).where(
            water_sensors.c.id == sensor_id)).mappings().one())


@router.delete("/sensores-agua/{sensor_id}", status_code=204, dependencies=[Edit])
def delete_sensor(ranch_id: UUID, sensor_id: UUID, engine=Depends(database)):
    with engine.begin() as connection:
        if not connection.execute(water_sensors.delete().where(
                water_sensors.c.id == str(sensor_id), water_sensors.c.rancho_id == str(ranch_id))).rowcount:
            raise HTTPException(404, "Sensor no encontrado")
    return Response(status_code=204)
