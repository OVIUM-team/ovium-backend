from datetime import datetime
from typing import Any, Dict
from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from app.models.audit import sync_operations
from app.schemas.auth import SessionClaims
from app.services.ranch_access import database, get_current_user_session

router = APIRouter(prefix="/sync", tags=["sync"])


class SyncItem(BaseModel):
    id: UUID
    rancho_id: UUID
    tipo: str
    contenido: Dict[str, Any]


@router.post("", status_code=200)
def process_sync(
    item: SyncItem,
    claims: SessionClaims = Depends(get_current_user_session),
    engine=Depends(database),
):
    with engine.begin() as connection:
        existing = connection.execute(
            select(sync_operations).where(sync_operations.c.id == str(item.id))
        ).one_or_none()

        if existing:
            return {
                "status": "already_processed",
                "id": str(item.id),
                "motivo": existing.motivo,
            }

        connection.execute(
            sync_operations.insert().values(
                id=str(item.id),
                usuario_id=claims.sub,
                rancho_id=str(item.rancho_id),
                tipo=item.tipo,
                contenido=item.contenido,
                estado="PROCESADO",
                recibida_en=datetime.now(),
            )
        )

    return {"status": "ok", "id": str(item.id)}
