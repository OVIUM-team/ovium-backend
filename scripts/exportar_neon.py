"""Exporta los datos de UN rancho de la base de Neon a un archivo JSON para pasarlos a AWS (RDS).

Se corre DENTRO del repo ovium-backend (rama develop actualizada), en la computadora de quien tiene
la base de Neon. Usa la DATABASE_URL de su .env; la contraseña nunca se imprime ni se guarda en el JSON.

    python scripts/exportar_neon.py --listar                 # muestra los ranchos que hay (nombre y número de animales)
    python scripts/exportar_neon.py --rancho "Mi Rancho"     # genera exportacion_neon.json con ese rancho

El JSON NO incluye usuarios, correos, contraseñas, dueño del rancho ni recordatorios (son personales).
"""
import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from sqlalchemy import create_engine, func, select  # noqa: E402

from app.config import Settings  # noqa: E402
from app.models.animals import animals, breeds, identifiers, removals  # noqa: E402
from app.models.auth import ranches  # noqa: E402
from app.models.events import health_events, weight_types, weights  # noqa: E402

try:
    from app.models.ranch_modules import gps_tags, health_intervals, health_status, pens, water_sensors
except ImportError:  # rama sin los módulos del rancho
    gps_tags = health_intervals = health_status = pens = water_sensors = None


def texto(valor):
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return str(valor)
    return valor


def filas(connection, consulta):
    return [{k: texto(v) for k, v in dict(fila).items()} for fila in connection.execute(consulta).mappings()]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listar", action="store_true")
    parser.add_argument("--rancho", help="Nombre exacto del rancho a exportar")
    parser.add_argument("--salida", default="exportacion_neon.json")
    args = parser.parse_args()

    url = Settings().database_url
    if not url:
        sys.exit("Falta DATABASE_URL en el .env (la de Neon).")
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as c:
        if args.listar or not args.rancho:
            print("Ranchos en la base:")
            for nombre, total in c.execute(
                select(ranches.c.nombre, func.count(animals.c.id))
                .select_from(ranches.outerjoin(animals, animals.c.rancho_id == ranches.c.id))
                .group_by(ranches.c.nombre).order_by(ranches.c.nombre)
            ):
                print(f"  - {nombre}: {total} animales")
            print('\nVuelve a correr con --rancho "Nombre exacto".')
            return

        rancho = c.execute(select(ranches.c.id, ranches.c.nombre, ranches.c.dias_lactancia)
                           .where(ranches.c.nombre == args.rancho)).mappings().one_or_none()
        if rancho is None:
            sys.exit(f'No existe el rancho "{args.rancho}". Usa --listar para ver los nombres.')
        rid = rancho["id"]
        ids_animales = select(animals.c.id).where(animals.c.rancho_id == rid)

        datos = {
            "origen": "neon",
            "rancho": {"nombre": rancho["nombre"], "dias_lactancia": rancho["dias_lactancia"]},
            "animales": filas(c, select(
                animals.c.id, animals.c.sexo, animals.c.estado, animals.c.fecha_nacimiento,
                animals.c.madre_id, animals.c.padre_id, animals.c.etapa_vida, animals.c.estado_reproductivo,
                animals.c.circunferencia_testicular, breeds.c.nombre.label("raza"),
            ).select_from(animals.outerjoin(breeds, breeds.c.id == animals.c.raza_id))
                .where(animals.c.rancho_id == rid).order_by(animals.c.fecha_nacimiento, animals.c.id)),
            "identificadores": filas(c, select(identifiers.c.animal_id, identifiers.c.tipo, identifiers.c.valor)
                                     .where(identifiers.c.animal_id.in_(ids_animales))),
            "pesajes": filas(c, select(weights.c.id, weights.c.animal_id, weights.c.fecha, weights.c.peso,
                                       weight_types.c.codigo.label("tipo"))
                             .select_from(weights.join(weight_types, weight_types.c.id == weights.c.tipo_pesaje_id))
                             .where(weights.c.animal_id.in_(ids_animales)).order_by(weights.c.fecha)),
            "eventos_sanitarios": filas(c, select(health_events.c.id, health_events.c.animal_id, health_events.c.fecha,
                                                  health_events.c.tipo, health_events.c.producto, health_events.c.dosis,
                                                  health_events.c.observaciones)
                                        .where(health_events.c.animal_id.in_(ids_animales))),
            "bajas": filas(c, select(removals.c.id, removals.c.animal_id, removals.c.fecha, removals.c.motivo)
                           .where(removals.c.animal_id.in_(ids_animales))),
        }
        if pens is not None:
            datos["salud"] = filas(c, select(health_status.c.animal_id, health_status.c.estado, health_status.c.nota,
                                             health_status.c.fecha)
                                   .where(health_status.c.animal_id.in_(ids_animales)).order_by(health_status.c.fecha))
            datos["intervalos_sanitarios"] = filas(c, select(health_intervals.c.tipo, health_intervals.c.dias)
                                                   .where(health_intervals.c.rancho_id == rid))
            datos["corrales"] = filas(c, select(pens).where(pens.c.rancho_id == rid))
            datos["sensores_agua"] = filas(c, select(water_sensors).where(water_sensors.c.rancho_id == rid))
            datos["aretes_gps"] = filas(c, select(gps_tags.c.animal_id, gps_tags.c.etiqueta, gps_tags.c.codigo)
                                        .where(gps_tags.c.rancho_id == rid))
        for lista in ("corrales", "sensores_agua"):
            for fila in datos.get(lista, []):
                fila.pop("rancho_id", None)

    Path(args.salida).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Listo: {args.salida}")
    for clave, valor in datos.items():
        if isinstance(valor, list):
            print(f"  {clave}: {len(valor)}")
    print("Revisa que no traiga nada privado y mándaselo a Walter. No incluye usuarios ni contraseñas.")


if __name__ == "__main__":
    main()
