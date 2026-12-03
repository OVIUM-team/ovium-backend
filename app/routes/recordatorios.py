from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.ranch_modules import reminders
from app.schemas.auth import SessionClaims
from app.schemas.ranch_modules import ReminderCreate, ReminderUpdate
from app.services.ranch_access import RanchPermission, database, require_ranch_access
from app.services.ranch_modules import iso, to_utc_naive, utc_now

# Los recordatorios son personales: cada usuario ve y cambia solo los suyos dentro del rancho.
router = APIRouter(prefix="/ranchos/{ranch_id}/recordatorios", tags=["recordatorios"])
Read = require_ranch_access(RanchPermission.READ)


def present(row):
    return {
        "id": row["id"], "texto": row["texto"], "vence_en": iso(row["vence_en"]),
        "estado": row["estado"], "tipo": row["tipo"], "creado_en": iso(row["creado_en"]),
    }


def own(ranch_id: UUID, claims: SessionClaims, reminder_id: UUID | None = None):
    condition = (reminders.c.rancho_id == str(ranch_id)) & (reminders.c.usuario_id == claims.sub)
    return condition if reminder_id is None else condition & (reminders.c.id == str(reminder_id))


@router.get("")
def list_reminders(ranch_id: UUID, engine=Depends(database), claims: SessionClaims = Depends(Read)):
    with engine.connect() as connection:
        rows = connection.execute(select(reminders).where(own(ranch_id, claims)).order_by(
            reminders.c.vence_en, reminders.c.id)).mappings()
        return [present(row) for row in rows]


@router.post("", status_code=201)
def create_reminder(
    ranch_id: UUID, data: ReminderCreate, engine=Depends(database), claims: SessionClaims = Depends(Read),
):
    try:
        with engine.begin() as connection:
            connection.execute(reminders.insert().values(
                id=str(data.id), rancho_id=str(ranch_id), usuario_id=claims.sub, texto=data.texto,
                vence_en=to_utc_naive(data.vence_en), tipo=data.tipo, estado="pendiente", creado_en=utc_now(),
            ))
            return present(connection.execute(select(reminders).where(
                reminders.c.id == str(data.id))).mappings().one())
    except IntegrityError:
        raise HTTPException(409, "El identificador de recordatorio ya existe") from None


@router.patch("/{reminder_id}")
def update_reminder(
    ranch_id: UUID, reminder_id: UUID, data: ReminderUpdate, engine=Depends(database),
    claims: SessionClaims = Depends(Read),
):
    values = {}
    if data.estado is not None:
        values["estado"] = data.estado
    if data.vence_en is not None:
        values["vence_en"] = to_utc_naive(data.vence_en)
    if not values:
        raise HTTPException(422, "Indica el estado o la nueva fecha y hora")
    with engine.begin() as connection:
        if not connection.execute(reminders.update().where(own(ranch_id, claims, reminder_id)).values(**values)).rowcount:
            raise HTTPException(404, "Recordatorio no encontrado")
        return present(connection.execute(select(reminders).where(
            reminders.c.id == str(reminder_id))).mappings().one())


@router.delete("/{reminder_id}", status_code=204)
def delete_reminder(
    ranch_id: UUID, reminder_id: UUID, engine=Depends(database), claims: SessionClaims = Depends(Read),
):
    with engine.begin() as connection:
        if not connection.execute(reminders.delete().where(own(ranch_id, claims, reminder_id))).rowcount:
            raise HTTPException(404, "Recordatorio no encontrado")
    return Response(status_code=204)
