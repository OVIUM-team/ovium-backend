from datetime import date, datetime, timedelta
from typing import List, Optional
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.animals import animals
from app.models.events import birth_offspring, births, photos
from app.schemas.auth import SessionClaims
from app.services.ranch_access import RanchPermission, database, require_ranch_access

router = APIRouter(prefix="/ranches/{ranch_id}/births", tags=["births"])


def today() -> date:
    return datetime.now(ZoneInfo("America/Mexico_City")).date()


class OffspringCreate(BaseModel):
    animal_id: UUID
    orden: int = Field(gt=0)
    viva: bool = True
    peso_nacimiento: Optional[float] = Field(default=None, gt=0)


class BirthCreate(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    madre_id: UUID
    padre_id: Optional[UUID] = None
    fecha: date
    tipo_parto_id: UUID
    metodo_concepcion_id: UUID
    observaciones: Optional[str] = None
    crias: List[OffspringCreate]
    foto_url: Optional[str] = None


@router.post("", status_code=201)
def create_birth(
    ranch_id: UUID,
    data: BirthCreate,
    claims: SessionClaims = Depends(require_ranch_access(RanchPermission.CAPTURE)),
    engine=Depends(database),
):
    if data.fecha > today():
        raise HTTPException(422, "La fecha del parto no puede ser futura")

    cierre_edicion = datetime.combine(
        data.fecha + timedelta(days=30), datetime.max.time()
    )

    try:
        with engine.begin() as connection:
            madre = connection.execute(
                select(animals.c.id, animals.c.sexo).where(
                    animals.c.id == str(data.madre_id),
                    animals.c.rancho_id == str(ranch_id),
                )
            ).one_or_none()
            if not madre or madre.sexo != "hembra":
                raise HTTPException(
                    400,
                    "La madre debe existir, pertenecer al rancho y ser hembra",
                )

            connection.execute(
                births.insert().values(
                    id=str(data.id),
                    madre_id=str(data.madre_id),
                    padre_id=str(data.padre_id) if data.padre_id else None,
                    fecha=data.fecha,
                    tipo_parto_id=str(data.tipo_parto_id),
                    metodo_concepcion_id=str(data.metodo_concepcion_id),
                    registrado_por=claims.sub,
                    cierre_edicion=cierre_edicion,
                    bloqueado=False,
                    observaciones=data.observaciones,
                )
            )

            for cria in data.crias:
                connection.execute(
                    birth_offspring.insert().values(
                        id=str(uuid4()),
                        parto_id=str(data.id),
                        animal_id=str(cria.animal_id),
                        orden=cria.orden,
                        viva=cria.viva,
                        peso_nacimiento=cria.peso_nacimiento,
                    )
                )

            if data.foto_url:
                connection.execute(
                    photos.insert().values(
                        id=str(uuid4()),
                        parto_id=str(data.id),
                        url=data.foto_url,
                        registrada_por=claims.sub,
                    )
                )
    except IntegrityError as exc:
        raise HTTPException(
            409, "No se pudo registrar el parto por conflicto o referencia inválida"
        ) from exc

    return {"status": "ok", "id": str(data.id)}
