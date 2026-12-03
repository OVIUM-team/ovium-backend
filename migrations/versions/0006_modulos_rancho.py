"""Salud, recordatorios, intervalos, corrales, sensores de agua y aretes GPS."""
from alembic import op
import sqlalchemy as sa

revision = "0006_modulos_rancho"
down_revision = "0005_alerta_destete"
branch_labels = None
depends_on = None

UUID = sa.Uuid(as_uuid=False)
FEEDS = ("forraje", "concentrado", "mineral")


def _in(column, values):
    return f"{column} IN ({','.join(repr(v) for v in values)})"


def upgrade():
    op.create_table(
        "salud_historial",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("animal_id", UUID, sa.ForeignKey("animal.id"), nullable=False),
        sa.Column("estado", sa.String(32), nullable=False),
        sa.Column("nota", sa.String(500), nullable=False, server_default=""),
        sa.Column("fecha", sa.DateTime, nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("registrado_por", UUID, sa.ForeignKey("usuario.id"), nullable=False),
        sa.CheckConstraint(
            _in("estado", ("saludable", "observacion", "enfermo", "tratamiento", "recuperacion", "cuarentena")),
            name="ck_salud_estado",
        ),
    )
    op.create_index("ix_salud_animal_fecha", "salud_historial", ["animal_id", "fecha"])

    op.create_table(
        "recordatorio",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("usuario_id", UUID, sa.ForeignKey("usuario.id"), nullable=False),
        sa.Column("texto", sa.String(500), nullable=False),
        sa.Column("vence_en", sa.DateTime, nullable=False),
        sa.Column("estado", sa.String(16), nullable=False, server_default="pendiente"),
        sa.Column("tipo", sa.String(64), nullable=False),
        sa.Column("creado_en", sa.DateTime, nullable=False, server_default=sa.func.current_timestamp()),
        sa.CheckConstraint(_in("estado", ("pendiente", "sonando", "hecho")), name="ck_recordatorio_estado"),
    )
    op.create_index("ix_recordatorio_rancho_usuario", "recordatorio", ["rancho_id", "usuario_id"])

    op.create_table(
        "intervalo_sanitario",
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("tipo", sa.String(32), nullable=False),
        sa.Column("dias", sa.Integer, nullable=False),
        sa.PrimaryKeyConstraint("rancho_id", "tipo"),
        sa.CheckConstraint(_in("tipo", ("vacunacion", "desparasitacion", "vitaminas", "selenio")), name="ck_intervalo_tipo"),
        sa.CheckConstraint("dias BETWEEN 1 AND 3650", name="ck_intervalo_dias"),
    )

    op.create_table(
        "corral",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("nombre", sa.String(100), nullable=False),
        sa.Column("animales", sa.Integer, nullable=False, server_default="0"),
        sa.Column("dieta", sa.String(32), nullable=False, server_default="mantenimiento"),
        *[sa.Column(f"{feed}_kg", sa.Numeric(10, 2), nullable=False, server_default="0") for feed in FEEDS],
        *[sa.Column(f"{feed}_capacidad", sa.Numeric(10, 2), nullable=False, server_default="1") for feed in FEEDS],
        sa.CheckConstraint("animales >= 0", name="ck_corral_animales"),
        sa.CheckConstraint(
            _in("dieta", ("mantenimiento", "gestacion-temprana", "gestacion-tardia", "lactancia", "engorda")),
            name="ck_corral_dieta",
        ),
        *[sa.CheckConstraint(f"{feed}_kg >= 0 AND {feed}_capacidad > 0", name=f"ck_corral_{feed}") for feed in FEEDS],
    )
    op.create_index("ix_corral_rancho_id", "corral", ["rancho_id"])

    op.create_table(
        "sensor_agua",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("nombre", sa.String(100), nullable=False),
        sa.Column("corral", sa.String(100), nullable=False),
        sa.Column("litros", sa.Numeric(10, 2), nullable=False),
        sa.Column("capacidad", sa.Numeric(10, 2), nullable=False),
        sa.CheckConstraint("litros >= 0 AND capacidad > 0", name="ck_sensor_niveles"),
    )
    op.create_index("ix_sensor_agua_rancho_id", "sensor_agua", ["rancho_id"])

    op.create_table(
        "arete_gps",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("animal_id", UUID, sa.ForeignKey("animal.id"), nullable=False, unique=True),
        sa.Column("etiqueta", sa.String(100), nullable=False),
        sa.Column("codigo", sa.String(100), nullable=False),
        sa.Column("fecha", sa.DateTime, nullable=False, server_default=sa.func.current_timestamp()),
        sa.UniqueConstraint("rancho_id", "codigo", name="uq_arete_gps_codigo"),
    )


def downgrade():
    op.drop_table("arete_gps")
    op.drop_index("ix_sensor_agua_rancho_id", table_name="sensor_agua")
    op.drop_table("sensor_agua")
    op.drop_index("ix_corral_rancho_id", table_name="corral")
    op.drop_table("corral")
    op.drop_table("intervalo_sanitario")
    op.drop_index("ix_recordatorio_rancho_usuario", table_name="recordatorio")
    op.drop_table("recordatorio")
    op.drop_index("ix_salud_animal_fecha", table_name="salud_historial")
    op.drop_table("salud_historial")
