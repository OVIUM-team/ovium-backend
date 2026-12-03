import io
from uuid import UUID
import openpyxl
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from app.models.animals import animals
from app.schemas.auth import SessionClaims
from app.services.ranch_access import RanchPermission, database, require_ranch_access

router = APIRouter(prefix="/ranches/{ranch_id}/export", tags=["export"])


@router.get("/sabana")
def export_sabana(
    ranch_id: UUID,
    claims: SessionClaims = Depends(require_ranch_access(RanchPermission.EXPORT)),
    engine=Depends(database),
):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SABANA OCT 2026"

    headers = [
        "ID", "Rancho ID", "Arete", "Nombre", "Sexo", "Fecha Nacimiento",
        "Raza ID", "Madre ID", "Padre ID", "Estado", "Propietario", "Criador",
        "Col13", "Col14", "Col15", "Col16", "Col17", "Col18",
        "Col19", "Col20", "Col21", "Col22", "Col23", "Col24"
    ]
    ws.append(headers)

    with engine.connect() as connection:
        rows = connection.execute(
            select(animals).where(animals.c.rancho_id == str(ranch_id))
        ).mappings().all()

        for row in rows:
            ws.append([
                str(row.get("id", "")),
                str(row.get("rancho_id", "")),
                row.get("arete", ""),
                row.get("nombre", ""),
                row.get("sexo", ""),
                str(row.get("fecha_nacimiento", "")),
                str(row.get("raza_id", "")),
                str(row.get("madre_id", "")),
                str(row.get("padre_id", "")),
                row.get("estado", ""),
                row.get("propietario", ""),
                row.get("criador", ""),
                "", "", "", "", "", "", "", "", "", "", "", ""
            ])

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)

    headers_resp = {
        "Content-Disposition": f'attachment; filename="SABANA_{ranch_id}.xlsx"'
    }
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers_resp,
    )
