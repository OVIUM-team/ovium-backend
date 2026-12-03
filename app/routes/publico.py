"""Consulta pública de UN animal por su código (arete, SINIIGA, folio o número de chip), sin iniciar sesión.

Solo devuelve datos de registro del animal (sexo, raza, edad, estado, identificadores, padres y número
de crías). No lista animales ni expone datos del dueño: ni el rancho, ni criador o propietario, ni
pesajes, salud, alimento o ubicación. Hay un límite de consultas por visitante para que no se pueda
recorrer el catálogo probando códigos.
"""
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select

from app.models.animals import animals, breeds, identifiers, removals
from app.routes.weights import age_at, today
from app.services.ranch_access import database

router = APIRouter(prefix="/publico", tags=["consulta pública"])

LIMIT = 30          # consultas
WINDOW = 60.0       # por minuto y por dirección
_hits: dict[str, deque] = defaultdict(deque)
COUNTRY = ("484", "MEX", "MX")


def reset_limits():
    _hits.clear()


def viewer_ip(request: Request) -> str:
    """IP del visitante. Detrás de CloudFront, la conexión llega desde una IP de CloudFront y la del
    visitante es la última de X-Forwarded-For (CloudFront la agrega al final). El puerto de la API solo
    acepta tráfico de CloudFront, así que ese valor es confiable; en local se usa la conexión directa."""
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip() if forwarded else ""
    return last or (request.client.host if request.client else "desconocido")


def check_rate(request: Request):
    host = viewer_ip(request)
    now = time.monotonic()
    hits = _hits[host]
    while hits and now - hits[0] > WINDOW:
        hits.popleft()
    if len(hits) >= LIMIT:
        raise HTTPException(429, "Demasiadas consultas; intenta de nuevo en un minuto")
    hits.append(now)


def normalize(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def candidates(code: str) -> set[str]:
    """Mismo criterio que el portal: sin espacios ni guiones, y el país (484, MEX o MX) es opcional."""
    base = normalize(code)
    bare = re.sub(r"^(484|MEX|MX)", "", base)
    result = {base}
    if len(bare) >= 4:
        result |= {bare, *(prefix + bare for prefix in COUNTRY)}
    return result


def normalized_column():
    value = identifiers.c.valor
    for char in ("-", " ", "_", ".", "/"):
        value = func.replace(value, char, "")
    return func.upper(value)


def identifiers_of(connection, animal_id):
    return [dict(row) for row in connection.execute(
        select(identifiers.c.tipo, identifiers.c.valor).where(identifiers.c.animal_id == animal_id)
    ).mappings()]


@router.get("/animales/{codigo}", dependencies=[Depends(check_rate)])
def find_animal(codigo: str, engine=Depends(database)):
    code = codigo.strip()
    if not normalize(code) or len(code) > 64:
        raise HTTPException(422, "Escribe el código del animal")
    with engine.connect() as connection:
        found = connection.scalars(
            select(identifiers.c.animal_id).where(normalized_column().in_(candidates(code))).distinct()
        ).all()
        if not found:
            raise HTTPException(404, "No se encontró ningún animal con ese código")
        if len(found) > 1:
            raise HTTPException(409, "El código coincide con más de un animal; usa el arete o el SINIIGA completo")
        animal = connection.execute(
            select(animals, breeds.c.nombre.label("raza"))
            .select_from(animals.outerjoin(breeds, breeds.c.id == animals.c.raza_id))
            .where(animals.c.id == found[0])
        ).mappings().one()
        removal = None
        if animal["estado"] == "baja":
            removal = connection.execute(select(removals.c.fecha, removals.c.motivo).where(
                removals.c.animal_id == animal["id"]).order_by(removals.c.fecha.desc())).mappings().first()
        parents = {}
        for name in ("madre", "padre"):
            parent_id = animal[f"{name}_id"]
            parents[name] = {"identificadores": identifiers_of(connection, parent_id)} if parent_id else None
        offspring = connection.scalar(select(func.count()).select_from(animals).where(
            (animals.c.madre_id == animal["id"]) | (animals.c.padre_id == animal["id"])))
        return {
            "id": animal["id"], "sexo": animal["sexo"], "raza": animal["raza"],
            "fecha_nacimiento": animal["fecha_nacimiento"], "estado": animal["estado"],
            "estado_reproductivo": animal["estado_reproductivo"],
            "baja": dict(removal) if removal else None,
            "identificadores": identifiers_of(connection, animal["id"]),
            "madre": parents["madre"], "padre": parents["padre"], "crias": offspring,
            "edad_actual": age_at(animal["fecha_nacimiento"], today()),
        }
