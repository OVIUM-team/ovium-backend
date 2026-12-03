from datetime import datetime
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from app.models.audit import corrections
from app.models.events import births, photos
from app.schemas.auth import SessionClaims
from app.services.ranch_access import database, get_current_user_session

router = APIRouter(prefix="/corrections", tags=["corrections"])

class CorrectionCreate(BaseModel):
    parto_id: UUID
    campo: str
    valor_anterior: str
    valor_nuevo: str
    motivo: str
    foto_evidencia_url: str

@router.post("", status_code=201)
def create_correction(
    data: CorrectionCreate,
    claims: SessionClaims = Depends(get_current_user_session),
    engine=Depends(database),
):
    if claims.rol not in ["tecnico", "asociacion"]:
        raise HTTPException(403, "Solo técnicos o la asociación pueden realizar correcciones auditadas")

    with engine.begin() as connection:
        parto = connection.execute(
            select(births).where(births.c.id == str(data.parto_id))
        ).one_or_none()
        if not parto:
            raise HTTPException(404, "Parto no encontrado")

        corr_id = str(uuid4())
        connection.execute(corrections.insert().values(
            id=corr_id,
            parto_id=str(data.parto_id),
            campo=data.campo,
            valor_anterior=data.valor_anterior,
            valor_nuevo=data.valor_nuevo,
            motivo=data.motivo,
            aprobado_por=claims.sub,
            fecha=datetime.now()
        ))

        connection.execute(photos.insert().values(
            id=str(uuid4()),
            correccion_id=corr_id,
            url=data.foto_evidencia_url,
            registrada_por=claims.sub
        ))

    return {"status": "corrected", "id": corr_id}
