"""Ovinos registrados por el cliente que esperan aprobación."""
from alembic import op
import sqlalchemy as sa

revision = "0007_solicitud_ovino"
down_revision = "0006_modulos_rancho"
branch_labels = None
depends_on = None

UUID = sa.Uuid(as_uuid=False)


def upgrade():
    op.create_table(
        "solicitud_ovino",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("solicitud_id", UUID, nullable=False),
        sa.Column("rancho_id", UUID, sa.ForeignKey("rancho.id"), nullable=False),
        sa.Column("solicitada_por", UUID, sa.ForeignKey("usuario.id"), nullable=False),
        sa.Column("fecha", sa.DateTime, nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("estado", sa.String(16), nullable=False, server_default="pendiente"),
        sa.Column("sexo", sa.String(32), nullable=False),
        sa.Column("fecha_nacimiento", sa.Date),
        sa.Column("raza", sa.String(100)),
        sa.Column("arete", sa.String(64)),
        sa.Column("siniiga", sa.String(64)),
        sa.Column("folio", sa.String(64)),
        sa.Column("madre_arete", sa.String(64)),
        sa.Column("padre_arete", sa.String(64)),
        sa.Column("animal_id", UUID, sa.ForeignKey("animal.id")),
        sa.CheckConstraint("estado IN ('pendiente','aprobado','rechazado')", name="ck_solicitud_ovino_estado"),
        sa.CheckConstraint("sexo IN ('hembra','macho')", name="ck_solicitud_ovino_sexo"),
        sa.CheckConstraint(
            "arete IS NOT NULL OR siniiga IS NOT NULL OR folio IS NOT NULL", name="ck_solicitud_ovino_identificador"
        ),
    )
    op.create_index("ix_solicitud_ovino_solicitud_id", "solicitud_ovino", ["solicitud_id"])
    op.create_index("ix_solicitud_ovino_rancho_estado", "solicitud_ovino", ["rancho_id", "estado"])


def downgrade():
    op.drop_index("ix_solicitud_ovino_rancho_estado", table_name="solicitud_ovino")
    op.drop_index("ix_solicitud_ovino_solicitud_id", table_name="solicitud_ovino")
    op.drop_table("solicitud_ovino")
