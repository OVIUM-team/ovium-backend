from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.models.animals import identifiers
from app.models.ranch_modules import sheep_requests as requests
from app.routes.weights import today
from app.schemas.auth import SessionClaims
from app.schemas.ranch_modules import SheepBatch
from app.services.ranch_access import RanchPermission, database, require_ranch_access
from app.services.ranch_modules import iso, utc_now

router = APIRouter(prefix="/ranchos/{ranch_id}/solicitudes-ovinos", tags=["solicitudes de ovinos"])
Read = Depends(require_ranch_access(RanchPermission.READ))
Capture = require_ranch_access(RanchPermission.CAPTURE)

# Columna de la solicitud que guarda cada tipo de identificador.
COLUMNS = {"arete": "arete", "SINIIGA": "siniiga", "folio": "folio"}


def present(row):
    return {
        "id": row["id"], "solicitud_id": row["solicitud_id"], "estado": row["estado"], "fecha": iso(row["fecha"]),
        "sexo": row["sexo"], "fecha_nacimiento": row["fecha_nacimiento"].isoformat() if row["fecha_nacimiento"] else None,
        "raza": row["raza"], "arete": row["arete"], "siniiga": row["siniiga"], "folio": row["folio"],
        "madre_arete": row["madre_arete"], "padre_arete": row["padre_arete"], "animal_id": row["animal_id"],
    }


def reject_taken_identifiers(connection, batch: SheepBatch):
    """arete y SINIIGA son únicos en todo el sistema: no se acepta uno que ya sea de un animal
    ni uno que ya espera aprobación en otra solicitud."""
    for sheep in batch.ovinos:
        for identifier in sheep.identificadores:
            if identifier.tipo == "folio":
                continue
            value = identifier.valor.lower()
            in_animals = connection.execute(select(identifiers.c.id).where(
                identifiers.c.tipo == identifier.tipo, func.lower(identifiers.c.valor) == value)).first()
            column = requests.c[COLUMNS[identifier.tipo]]
            pending = connection.execute(select(requests.c.id).where(
                func.lower(column) == value, requests.c.estado.in_(("pendiente", "aprobado")))).first()
            if in_animals or pending:
                raise HTTPException(409, f"El {identifier.tipo} {identifier.valor} ya está registrado")


@router.post("", status_code=201)
def create_request(ranch_id: UUID, batch: SheepBatch, claims: SessionClaims = Depends(Capture),
                   engine=Depends(database)):
    """Guarda los ovinos que mandó el cliente como pendientes de aprobación (todavía no son animales)."""
    for sheep in batch.ovinos:
        if sheep.fecha_nacimiento and sheep.fecha_nacimiento > today():
            raise HTTPException(422, "La fecha de nacimiento no puede ser futura")
    request_id = str(uuid4())
    now = utc_now()
    with engine.begin() as connection:
        reject_taken_identifiers(connection, batch)
        for sheep in batch.ovinos:
            by_type = {COLUMNS[i.tipo]: i.valor for i in sheep.identificadores}
            connection.execute(requests.insert().values(
                id=str(uuid4()), solicitud_id=request_id, rancho_id=str(ranch_id), solicitada_por=claims.sub,
                fecha=now, estado="pendiente", sexo=sheep.sexo, fecha_nacimiento=sheep.fecha_nacimiento,
                raza=sheep.raza, madre_arete=sheep.madre_arete, padre_arete=sheep.padre_arete,
                arete=by_type.get("arete"), siniiga=by_type.get("siniiga"), folio=by_type.get("folio")))
        rows = connection.execute(select(requests).where(requests.c.solicitud_id == request_id)
                                  .order_by(requests.c.arete, requests.c.siniiga, requests.c.folio)).mappings()
        return {"id": request_id, "estado": "pendiente", "total": len(batch.ovinos), "ovinos": [present(r) for r in rows]}


@router.get("", dependencies=[Read])
def list_requests(ranch_id: UUID, engine=Depends(database)):
    with engine.connect() as connection:
        rows = connection.execute(select(requests).where(requests.c.rancho_id == str(ranch_id))
                                  .order_by(requests.c.fecha.desc(), requests.c.id)).mappings()
        return [present(row) for row in rows]
