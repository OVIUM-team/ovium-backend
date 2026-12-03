"""Datos de operación del rancho que antes vivían solo en el navegador del portal:
estado de salud, recordatorios, intervalos sanitarios, corrales, sensores de agua y aretes GPS."""
from sqlalchemy import (
    CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric,
    PrimaryKeyConstraint, String, Table, UniqueConstraint, func,
)

from app.models.auth import metadata, uuid

HEALTH_STATES = ("saludable", "observacion", "enfermo", "tratamiento", "recuperacion", "cuarentena")
REMINDER_STATES = ("pendiente", "sonando", "hecho")
HEALTH_EVENT_TYPES = ("vacunacion", "desparasitacion", "vitaminas", "selenio")
DIETS = ("mantenimiento", "gestacion-temprana", "gestacion-tardia", "lactancia", "engorda")
FEEDS = ("forraje", "concentrado", "mineral")


def _in(column, values):
    return f"{column} IN ({','.join(repr(v) for v in values)})"


# Cada cambio de estado es una fila nueva: el estado actual es la más reciente.
health_status = Table(
    "salud_historial", metadata,
    Column("id", uuid, primary_key=True),
    Column("animal_id", ForeignKey("animal.id"), nullable=False),
    Column("estado", String(32), nullable=False),
    Column("nota", String(500), nullable=False, server_default=""),
    Column("fecha", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("registrado_por", ForeignKey("usuario.id"), nullable=False),
    CheckConstraint(_in("estado", HEALTH_STATES), name="ck_salud_estado"),
)
Index("ix_salud_animal_fecha", health_status.c.animal_id, health_status.c.fecha)

reminders = Table(
    "recordatorio", metadata,
    Column("id", uuid, primary_key=True),
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False),
    Column("usuario_id", ForeignKey("usuario.id"), nullable=False),
    Column("texto", String(500), nullable=False),
    Column("vence_en", DateTime, nullable=False),
    Column("estado", String(16), nullable=False, server_default="pendiente"),
    Column("tipo", String(64), nullable=False),
    Column("creado_en", DateTime, nullable=False, server_default=func.current_timestamp()),
    CheckConstraint(_in("estado", REMINDER_STATES), name="ck_recordatorio_estado"),
)
Index("ix_recordatorio_rancho_usuario", reminders.c.rancho_id, reminders.c.usuario_id)

# "Cada cuánto toca" cada tipo de aplicación; lo que falte usa el valor de referencia del portal.
health_intervals = Table(
    "intervalo_sanitario", metadata,
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False),
    Column("tipo", String(32), nullable=False),
    Column("dias", Integer, nullable=False),
    PrimaryKeyConstraint("rancho_id", "tipo"),
    CheckConstraint(_in("tipo", HEALTH_EVENT_TYPES), name="ck_intervalo_tipo"),
    CheckConstraint("dias BETWEEN 1 AND 3650", name="ck_intervalo_dias"),
)

pens = Table(
    "corral", metadata,
    Column("id", uuid, primary_key=True),
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False, index=True),
    Column("nombre", String(100), nullable=False),
    Column("animales", Integer, nullable=False, server_default="0"),
    Column("dieta", String(32), nullable=False, server_default="mantenimiento"),
    *[Column(f"{feed}_kg", Numeric(10, 2), nullable=False, server_default="0") for feed in FEEDS],
    *[Column(f"{feed}_capacidad", Numeric(10, 2), nullable=False, server_default="1") for feed in FEEDS],
    CheckConstraint("animales >= 0", name="ck_corral_animales"),
    CheckConstraint(_in("dieta", DIETS), name="ck_corral_dieta"),
    *[CheckConstraint(f"{feed}_kg >= 0 AND {feed}_capacidad > 0", name=f"ck_corral_{feed}") for feed in FEEDS],
)

water_sensors = Table(
    "sensor_agua", metadata,
    Column("id", uuid, primary_key=True),
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False, index=True),
    Column("nombre", String(100), nullable=False),
    Column("corral", String(100), nullable=False),
    Column("litros", Numeric(10, 2), nullable=False),
    Column("capacidad", Numeric(10, 2), nullable=False),
    CheckConstraint("litros >= 0 AND capacidad > 0", name="ck_sensor_niveles"),
)

# Ovinos que el cliente registra desde el portal: quedan "pendientes" hasta que alguien los apruebe.
# Una fila por ovino; los que se mandan juntos comparten `solicitud_id`. Al aprobarse, `animal_id`
# apunta al animal que se dio de alta.
SHEEP_REQUEST_STATES = ("pendiente", "aprobado", "rechazado")

sheep_requests = Table(
    "solicitud_ovino", metadata,
    Column("id", uuid, primary_key=True),
    Column("solicitud_id", uuid, nullable=False, index=True),
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False),
    Column("solicitada_por", ForeignKey("usuario.id"), nullable=False),
    Column("fecha", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("estado", String(16), nullable=False, server_default="pendiente"),
    Column("sexo", String(32), nullable=False),
    Column("fecha_nacimiento", Date),
    Column("raza", String(100)),
    Column("arete", String(64)),
    Column("siniiga", String(64)),
    Column("folio", String(64)),
    Column("madre_arete", String(64)),
    Column("padre_arete", String(64)),
    Column("animal_id", ForeignKey("animal.id")),
    CheckConstraint(_in("estado", SHEEP_REQUEST_STATES), name="ck_solicitud_ovino_estado"),
    CheckConstraint(_in("sexo", ("hembra", "macho")), name="ck_solicitud_ovino_sexo"),
    CheckConstraint("arete IS NOT NULL OR siniiga IS NOT NULL OR folio IS NOT NULL", name="ck_solicitud_ovino_identificador"),
)
Index("ix_solicitud_ovino_rancho_estado", sheep_requests.c.rancho_id, sheep_requests.c.estado)

# Arete con GPS emparejado a un animal (un arete por animal y un animal por arete).
gps_tags = Table(
    "arete_gps", metadata,
    Column("id", uuid, primary_key=True),
    Column("rancho_id", ForeignKey("rancho.id"), nullable=False),
    Column("animal_id", ForeignKey("animal.id"), nullable=False, unique=True),
    Column("etiqueta", String(100), nullable=False),
    Column("codigo", String(100), nullable=False),
    Column("fecha", DateTime, nullable=False, server_default=func.current_timestamp()),
    UniqueConstraint("rancho_id", "codigo", name="uq_arete_gps_codigo"),
)
