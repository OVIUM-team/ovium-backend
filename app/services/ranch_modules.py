from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.animals import animals


def utc_now() -> datetime:
    """Ahora en UTC sin zona horaria (así se guardan todas las fechas con hora)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise HTTPException(422, "La fecha y hora debe incluir zona horaria (por ejemplo, terminar en Z)")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    return None if value is None else value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def require_animal(connection, ranch_id: UUID, animal_id: UUID, *, active: bool = False):
    """Fila del animal si es de este rancho; 404 si no. Con `active`, 409 si está dado de baja."""
    row = connection.execute(select(animals.c.id, animals.c.estado).where(
        animals.c.id == str(animal_id), animals.c.rancho_id == str(ranch_id),
    )).one_or_none()
    if row is None:
        raise HTTPException(404, "Animal no encontrado")
    if active and row.estado != "activo":
        raise HTTPException(409, "El animal está dado de baja")
    return row
